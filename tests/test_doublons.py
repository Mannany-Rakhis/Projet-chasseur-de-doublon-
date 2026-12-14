"""Tests du chasseur de doublons (unittest, sur des dossiers temporaires).

Lancement depuis la racine du projet : python -m unittest discover -s tests -v
"""

import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Permet d'importer doublons.py, qui se trouve dans le dossier parent.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import doublons  # noqa: E402


def ecrire(chemin, contenu):
    """Crée un fichier (et ses dossiers parents) avec le contenu donné."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)


def lancer(*arguments):
    """Lance main() et renvoie (code de retour, sortie standard, sortie d'erreur)."""
    sortie, erreurs = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreurs):
        code = doublons.main([str(a) for a in arguments])
    return code, sortie.getvalue(), erreurs.getvalue()


def etat_du_dossier(dossier):
    """Photographie du dossier : {chemin relatif: contenu} de tous les fichiers."""
    return {
        p.relative_to(dossier).as_posix(): p.read_bytes()
        for p in Path(dossier).rglob("*")
        if p.is_file()
    }


class TestDoublons(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.dossier = Path(self._temp.name).resolve()

    def tearDown(self):
        self._temp.cleanup()

    def groupes_relatifs(self):
        """Lance trouver_doublons et renvoie les groupes en chemins relatifs."""
        with contextlib.redirect_stderr(io.StringIO()):
            _, groupes = doublons.trouver_doublons(self.dossier)
        return [[p.relative_to(self.dossier).as_posix() for p in chemins] for _, chemins in groupes]

    # --- Empreinte SHA-256 ---------------------------------------------

    def test_sha256_gros_fichier_lu_par_blocs(self):
        contenu = os.urandom(3 * doublons.TAILLE_BLOC + 123)  # plus de 3 blocs
        ecrire(self.dossier / "gros.bin", contenu)
        self.assertEqual(
            doublons.calculer_sha256(self.dossier / "gros.bin"),
            hashlib.sha256(contenu).hexdigest(),
        )

    # --- Détection -----------------------------------------------------

    def test_trouve_doublons_dans_les_sous_dossiers(self):
        ecrire(self.dossier / "a.txt", b"bonjour")
        ecrire(self.dossier / "sous" / "b.txt", b"bonjour")
        ecrire(self.dossier / "sous" / "profond" / "c.txt", b"bonjour")
        ecrire(self.dossier / "unique.txt", b"autre chose")
        self.assertEqual(self.groupes_relatifs(), [["a.txt", "sous/b.txt", "sous/profond/c.txt"]])

    def test_meme_taille_mais_contenu_different(self):
        ecrire(self.dossier / "a.txt", b"aaaa")
        ecrire(self.dossier / "b.txt", b"bbbb")
        self.assertEqual(self.groupes_relatifs(), [])

    def test_fichiers_vides_ignores(self):
        ecrire(self.dossier / "vide1.txt", b"")
        ecrire(self.dossier / "vide2.txt", b"")
        self.assertEqual(self.groupes_relatifs(), [])

    def test_ignore_fichiers_et_dossiers_caches(self):
        ecrire(self.dossier / "a.txt", b"secret")
        ecrire(self.dossier / ".cache.txt", b"secret")
        ecrire(self.dossier / ".git" / "b.txt", b"secret")
        self.assertEqual(self.groupes_relatifs(), [])

    @unittest.skipUnless(sys.platform == "win32", "attribut « caché » propre à Windows")
    def test_ignore_attribut_cache_windows(self):
        import ctypes

        ecrire(self.dossier / "a.txt", b"secret")
        ecrire(self.dossier / "b.txt", b"secret")
        FILE_ATTRIBUTE_HIDDEN = 2
        ctypes.windll.kernel32.SetFileAttributesW(str(self.dossier / "b.txt"), FILE_ATTRIBUTE_HIDDEN)
        self.assertEqual(self.groupes_relatifs(), [])

    def test_ignore_liens_symboliques(self):
        ecrire(self.dossier / "a.txt", b"contenu")
        try:
            os.symlink(self.dossier / "a.txt", self.dossier / "lien.txt")
        except (OSError, NotImplementedError):
            self.skipTest("création de liens symboliques non autorisée sur cette machine")
        self.assertEqual(self.groupes_relatifs(), [])

    def test_ignore_liens_symboliques_simules(self):
        # Sous Windows, créer un vrai lien demande des droits spéciaux :
        # on fait donc « croire » au programme que lien.txt est un lien.
        ecrire(self.dossier / "a.txt", b"contenu")
        ecrire(self.dossier / "lien.txt", b"contenu")
        vraie_methode = Path.is_symlink

        def faux_is_symlink(chemin):
            return chemin.name == "lien.txt" or vraie_methode(chemin)

        with mock.patch.object(Path, "is_symlink", faux_is_symlink):
            self.assertEqual(self.groupes_relatifs(), [])

    def test_ignore_le_dossier_doublons(self):
        ecrire(self.dossier / "a.txt", b"contenu")
        ecrire(self.dossier / "_doublons" / "a.txt", b"contenu")
        self.assertEqual(self.groupes_relatifs(), [])

    def test_fichier_illisible_avertit_sans_arreter(self):
        ecrire(self.dossier / "a.txt", b"x")
        ecrire(self.dossier / "b.txt", b"x")
        ecrire(self.dossier / "illisible.txt", b"x")
        vraie_fonction = doublons.calculer_sha256

        def fausse_lecture(chemin):
            if chemin.name == "illisible.txt":
                raise PermissionError(13, "Permission refusée")
            return vraie_fonction(chemin)

        with mock.patch.object(doublons, "calculer_sha256", side_effect=fausse_lecture):
            code, sortie, erreurs = lancer(self.dossier)
        self.assertEqual(code, 0)
        self.assertIn("AVERTISSEMENT", erreurs)
        self.assertIn("illisible.txt", erreurs)
        self.assertIn("doublon : b.txt", sortie)

    # --- Simulation et déplacement -------------------------------------

    def test_sans_option_rien_n_est_modifie(self):
        ecrire(self.dossier / "a.txt", b"pareil")
        ecrire(self.dossier / "sous" / "b.txt", b"pareil")
        avant = etat_du_dossier(self.dossier)
        code, sortie, _ = lancer(self.dossier)
        self.assertEqual(code, 0)
        self.assertIn("doublon : " + str(Path("sous/b.txt")), sortie)
        self.assertEqual(etat_du_dossier(self.dossier), avant)
        self.assertFalse((self.dossier / "_doublons").exists())

    def test_deplacer_garde_l_original_et_range_le_doublon(self):
        ecrire(self.dossier / "a.txt", b"pareil")
        ecrire(self.dossier / "sous" / "b.txt", b"pareil")
        lancer(self.dossier, "--deplacer")
        self.assertEqual(
            etat_du_dossier(self.dossier),
            {"a.txt": b"pareil", "_doublons/sous/b.txt": b"pareil"},
        )

    def test_deplacer_n_ecrase_jamais(self):
        ecrire(self.dossier / "a.txt", b"pareil")
        ecrire(self.dossier / "b.txt", b"pareil")
        ecrire(self.dossier / "_doublons" / "b.txt", b"ancien fichier a garder")
        lancer(self.dossier, "--deplacer")
        self.assertEqual(
            etat_du_dossier(self.dossier),
            {
                "a.txt": b"pareil",
                "_doublons/b.txt": b"ancien fichier a garder",
                "_doublons/b_1.txt": b"pareil",
            },
        )

    def test_deuxieme_passage_ne_trouve_plus_rien(self):
        ecrire(self.dossier / "a.txt", b"pareil")
        ecrire(self.dossier / "b.txt", b"pareil")
        lancer(self.dossier, "--deplacer")
        _, sortie, _ = lancer(self.dossier, "--deplacer")
        self.assertIn("Aucun doublon trouvé.", sortie)

    def test_aucun_fichier_supprime(self):
        contenus = [b"un", b"un", b"un", b"deux", b"deux", b"trois"]
        for i, contenu in enumerate(contenus):
            ecrire(self.dossier / f"d{i % 2}" / f"f{i}.txt", contenu)
        lancer(self.dossier, "--deplacer")
        apres = etat_du_dossier(self.dossier)
        self.assertEqual(len(apres), len(contenus))  # même nombre de fichiers
        self.assertEqual(sorted(apres.values()), sorted(contenus))  # mêmes contenus

    # --- Arguments -----------------------------------------------------

    def test_dossier_inexistant(self):
        with self.assertRaises(SystemExit) as contexte:
            lancer(self.dossier / "nexiste_pas")
        self.assertEqual(contexte.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
