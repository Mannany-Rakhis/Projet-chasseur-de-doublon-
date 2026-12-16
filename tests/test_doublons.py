"""Tests du chasseur de doublons. Lancement : python3 -m unittest discover -s tests -v"""
import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # pour importer doublons.py
import doublons  # noqa: E402

GROS = doublons.TAILLE_PARTIELLE + 1000  # plus grand que l'empreinte partielle


class TestDoublons(unittest.TestCase):
    def setUp(self):
        # Chaque test utilise un dossier temporaire isolé pour éviter les effets croisés.
        temporaire = tempfile.TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.dossier = Path(temporaire.name).resolve()

    def ecrire(self, relatif, contenu):
        # Crée aussi les sous-dossiers nécessaires avant d'écrire le fichier.
        chemin = self.dossier / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        return chemin

    def lancer(self, *options):
        """Lance main() ; renvoie (code de retour, sortie, erreurs)."""
        # Capture les flux pour vérifier précisément les sorties sans les afficher.
        sortie, erreurs = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreurs):
            code = doublons.main([str(self.dossier), *options])
        return code, sortie.getvalue(), erreurs.getvalue()

    def groupes(self):
        """Groupes trouvés, en chemins relatifs avec des « / »."""
        with contextlib.redirect_stderr(io.StringIO()):
            _, groupes = doublons.trouver_doublons(str(self.dossier))
        return [[Path(c).relative_to(self.dossier).as_posix() for c in g] for _, g in groupes]

    def contenu(self):
        """Photographie du dossier : {chemin relatif: contenu}."""
        return {p.relative_to(self.dossier).as_posix(): p.read_bytes()
                for p in self.dossier.rglob("*") if p.is_file()}

    def test_sha256_par_blocs_avec_et_sans_file_digest(self):
        # Le contenu dépasse largement la taille d'un bloc pour exercer la lecture progressive.
        donnees = os.urandom(3 * doublons.TAILLE_BLOC + 123)
        chemin = self.ecrire("gros.bin", donnees)
        attendu = hashlib.sha256(donnees).hexdigest()
        self.assertEqual(doublons.hacher(chemin), attendu)
        if hasattr(hashlib, "file_digest"):  # on teste aussi la boucle readinto (Python < 3.11)
            # Simule une ancienne version de Python sans hashlib.file_digest().
            with mock.patch.object(doublons, "hashlib", mock.Mock(wraps=hashlib, spec=["sha256"])):
                self.assertEqual(doublons.hacher(chemin), attendu)

    def test_doublons_dans_les_sous_dossiers(self):
        self.ecrire("a.txt", b"bonjour")
        self.ecrire("sous/b.txt", b"bonjour")
        self.ecrire("sous/profond/c.txt", b"bonjour")
        self.ecrire("unique.txt", b"autre chose")
        self.assertEqual(self.groupes(), [["a.txt", "sous/b.txt", "sous/profond/c.txt"]])

    def test_meme_taille_meme_debut_fin_differente(self):
        # Les deux premiers fichiers ont un même préfixe long ; seul le dernier octet diffère.
        debut = os.urandom(GROS - 1)
        self.ecrire("a.bin", debut + b"A")
        self.ecrire("b.bin", debut + b"A")
        self.ecrire("c.bin", debut + b"C")  # même taille, mêmes 64 premiers Ko
        self.assertEqual(self.groupes(), [["a.bin", "b.bin"]])

    def test_fichiers_ignores(self):
        # Tous ces chemins doivent rester hors de l'analyse.
        for relatif in [".DS_Store", "._a.txt", ".git/a.txt", ".Trash/a.txt", "_doublons/a.txt"]:
            self.ecrire(relatif, b"meme contenu")
        self.ecrire("a.txt", b"meme contenu")
        self.ecrire("vide1.txt", b"")
        self.ecrire("vide2.txt", b"")
        self.assertEqual(self.groupes(), [])

    def test_lien_physique_n_est_pas_un_doublon(self):
        original = self.ecrire("a.txt", b"contenu")
        os.link(original, self.dossier / "lien_physique.txt")
        self.assertEqual(self.groupes(), [])
        self.ecrire("vraie_copie.txt", b"contenu")  # une vraie copie reste un doublon
        self.assertEqual(self.groupes(), [["a.txt", "vraie_copie.txt"]])

    def test_lien_symbolique_ignore(self):
        original = self.ecrire("a.txt", b"contenu")
        try:
            # Crée aussi une boucle de dossier pour vérifier qu'elle n'est pas suivie.
            os.symlink(original, self.dossier / "lien.txt")
            os.symlink(self.dossier, self.dossier / "boucle", target_is_directory=True)
        except OSError:
            self.skipTest("liens symboliques non autorisés sur cette machine")
        self.assertEqual(self.groupes(), [])

    def test_noms_avec_accents(self):
        # Vérifie l'encodage des chemins et leur conservation dans les sous-dossiers.
        self.ecrire("été/photo é.txt", b"pareil")
        self.ecrire("noël.txt", b"pareil")
        _, sortie, _ = self.lancer("--deplacer")
        self.assertIn(f"déplacé : {Path('été/photo é.txt')}", sortie)
        self.assertEqual(self.contenu(), {"noël.txt": b"pareil", "_doublons/été/photo é.txt": b"pareil"})

    def test_fichier_illisible_avertit_sans_arreter(self):
        # Simule une erreur de lecture sur un seul fichier, sans bloquer les autres.
        for nom in ["a.txt", "b.txt", "illisible.txt"]:
            self.ecrire(nom, b"x")

        def faux_open(chemin, *args):
            # Déclenche seulement sur le fichier prévu comme illisible.
            if chemin.endswith("illisible.txt"):
                raise PermissionError(13, "Permission refusée")
            return open(chemin, *args)

        with mock.patch.object(doublons, "open", faux_open, create=True):
            code, sortie, erreurs = self.lancer()
        self.assertEqual(code, 0)
        self.assertIn("AVERTISSEMENT : illisible, ignoré", erreurs)
        self.assertIn("doublon : b.txt", sortie)

    def test_simulation_ne_modifie_rien(self):
        self.ecrire("a.txt", b"pareil")
        self.ecrire("sous/b.txt", b"pareil")
        # Prend une photographie avant l'appel pour comparer ensuite tous les contenus.
        avant = self.contenu()
        self.assertEqual(self.lancer()[0], 0)
        self.assertEqual(self.contenu(), avant)

    def test_deplacer_sans_ecraser_ni_perdre(self):
        self.ecrire("a.txt", b"pareil")
        self.ecrire("b.txt", b"pareil")
        self.ecrire("_doublons/b.txt", b"ancien, a garder")
        self.lancer("--deplacer")
        self.assertEqual(self.contenu(), {"a.txt": b"pareil", "_doublons/b.txt": b"ancien, a garder",
                                          "_doublons/b_1.txt": b"pareil"})
        # Un second passage ne doit plus trouver de doublon après le déplacement.
        self.assertIn("Aucun doublon trouvé.", self.lancer("--deplacer")[1])  # 2e passage

    def test_ctrl_c_propre(self):
        for i in range(50):
            self.ecrire(f"f{i}.txt", b"pareil")
        with mock.patch.object(doublons, "hacher", side_effect=KeyboardInterrupt):
            code, _, erreurs = self.lancer()
        self.assertEqual(code, 130)
        self.assertEqual(erreurs.strip(), "Interrompu (Ctrl+C).")

    def test_dossier_inexistant(self):
        with self.assertRaises(SystemExit) as contexte, contextlib.redirect_stderr(io.StringIO()):
            doublons.main([str(self.dossier / "nexiste_pas")])
        self.assertEqual(contexte.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
