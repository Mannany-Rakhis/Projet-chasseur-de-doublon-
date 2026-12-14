"""Chasseur de doublons.

Trouve les fichiers identiques dans un dossier (et ses sous-dossiers)
en comparant leur empreinte SHA-256. Peut ensuite les déplacer dans
<dossier>/_doublons. Ne supprime et n'écrase jamais aucun fichier.

Usage : python doublons.py <dossier> [--deplacer]
"""

import argparse
import hashlib
import os
import shutil
import stat
import sys
from pathlib import Path

DOSSIER_DOUBLONS = "_doublons"  # nom du dossier où l'on range les doublons
TAILLE_BLOC = 1024 * 1024  # on lit les fichiers par blocs de 1 Mo


def avertir(message):
    """Affiche un avertissement sur la sortie d'erreur, sans arrêter le script."""
    print(f"AVERTISSEMENT : {message}", file=sys.stderr)


def est_cache(chemin):
    """Vrai si le nom commence par un point, ou si Windows le marque « caché »."""
    if chemin.name.startswith("."):
        return True
    try:
        # st_file_attributes n'existe que sous Windows : sinon on prend 0.
        attributs = getattr(chemin.lstat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributs & stat.FILE_ATTRIBUTE_HIDDEN)


def a_ignorer(chemin):
    """Vrai pour les éléments que l'on ne doit jamais analyser."""
    return chemin.name == DOSSIER_DOUBLONS or chemin.is_symlink() or est_cache(chemin)


def signaler_dossier_illisible(erreur):
    """Appelée par os.walk quand un dossier ne peut pas être ouvert."""
    avertir(f"dossier illisible, ignoré : {erreur.filename} ({erreur.strerror})")


def lister_fichiers(dossier):
    """Renvoie la liste triée des fichiers à analyser dans le dossier."""
    fichiers = []
    for racine, sous_dossiers, noms in os.walk(dossier, onerror=signaler_dossier_illisible):
        racine = Path(racine)
        # On modifie la liste « sur place » : os.walk ne visitera pas les dossiers retirés.
        sous_dossiers[:] = [nom for nom in sous_dossiers if not a_ignorer(racine / nom)]
        for nom in noms:
            chemin = racine / nom
            if not a_ignorer(chemin) and chemin.is_file():
                fichiers.append(chemin)
    return sorted(fichiers)


def calculer_sha256(chemin):
    """Calcule l'empreinte SHA-256 d'un fichier, en le lisant bloc par bloc."""
    empreinte = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        while True:
            bloc = fichier.read(TAILLE_BLOC)
            if not bloc:  # bloc vide = fin du fichier
                break
            empreinte.update(bloc)
    return empreinte.hexdigest()


def trouver_doublons(dossier):
    """Renvoie (nombre de fichiers examinés, liste des groupes de doublons).

    Chaque groupe est un couple (taille en octets, liste triée des chemins).
    Le premier chemin de la liste est l'original que l'on garde.
    """
    fichiers = lister_fichiers(dossier)

    # Étape 1 : regrouper par taille. Deux fichiers de tailles différentes
    # ne peuvent pas être identiques, inutile de calculer leur empreinte.
    par_taille = {}
    for chemin in fichiers:
        try:
            taille = chemin.stat().st_size
        except OSError as erreur:
            avertir(f"fichier illisible, ignoré : {chemin} ({erreur.strerror})")
            continue
        if taille > 0:  # les fichiers vides sont ignorés
            par_taille.setdefault(taille, []).append(chemin)

    # Étape 2 : parmi les fichiers de même taille, regrouper par SHA-256.
    groupes = []
    for taille, meme_taille in par_taille.items():
        if len(meme_taille) < 2:
            continue
        par_empreinte = {}
        for chemin in meme_taille:
            try:
                empreinte = calculer_sha256(chemin)
            except OSError as erreur:
                avertir(f"fichier illisible, ignoré : {chemin} ({erreur.strerror})")
                continue
            par_empreinte.setdefault(empreinte, []).append(chemin)
        for chemins in par_empreinte.values():
            if len(chemins) > 1:
                groupes.append((taille, sorted(chemins)))

    groupes.sort(key=lambda groupe: groupe[1][0])  # ordre stable pour l'affichage
    return len(fichiers), groupes


def destination_libre(chemin):
    """Renvoie un chemin qui n'existe pas encore (ajoute _1, _2... si besoin)."""
    candidat = chemin
    numero = 1
    while os.path.lexists(candidat):
        candidat = chemin.with_name(f"{chemin.stem}_{numero}{chemin.suffix}")
        numero += 1
    return candidat


def deplacer(dossier, chemin):
    """Déplace un doublon dans <dossier>/_doublons en gardant ses sous-dossiers."""
    cible = destination_libre(dossier / DOSSIER_DOUBLONS / chemin.relative_to(dossier))
    cible.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(chemin), str(cible))
    return cible


def main(arguments=None):
    parser = argparse.ArgumentParser(
        description="Trouve les fichiers en double (même contenu, comparé par SHA-256)."
    )
    parser.add_argument("dossier", help="dossier à analyser (sous-dossiers compris)")
    parser.add_argument(
        "--deplacer",
        action="store_true",
        help=f"déplace les doublons dans <dossier>/{DOSSIER_DOUBLONS} (sinon : simple affichage)",
    )
    args = parser.parse_args(arguments)

    dossier = Path(args.dossier).resolve()
    if not dossier.is_dir():
        parser.error(f"'{args.dossier}' n'est pas un dossier")

    nb_fichiers, groupes = trouver_doublons(dossier)
    print(f"Dossier analysé : {dossier}")
    print(f"Fichiers examinés : {nb_fichiers}")

    nb_doublons = 0
    total_octets = 0
    for numero, (taille, chemins) in enumerate(groupes, start=1):
        print(f"\nGroupe {numero} : {len(chemins)} fichiers identiques ({taille} octets chacun)")
        print(f"  gardé   : {chemins[0].relative_to(dossier)}")
        for chemin in chemins[1:]:
            relatif = chemin.relative_to(dossier)
            if args.deplacer:
                try:
                    cible = deplacer(dossier, chemin)
                except OSError as erreur:
                    avertir(f"impossible de déplacer {relatif} ({erreur})")
                    continue
                print(f"  déplacé : {relatif} -> {cible.relative_to(dossier)}")
            else:
                print(f"  doublon : {relatif}")
            nb_doublons += 1
            total_octets += taille

    print()
    if not groupes:
        print("Aucun doublon trouvé.")
    elif args.deplacer:
        print(f"{nb_doublons} doublon(s) déplacé(s) dans {DOSSIER_DOUBLONS} ({total_octets} octets).")
        print("Vérifiez ce dossier avant de le supprimer vous-même.")
    else:
        print(f"{nb_doublons} doublon(s) dans {len(groupes)} groupe(s) ({total_octets} octets).")
        print("Simulation : aucun fichier n'a été modifié. Ajoutez --deplacer pour les ranger.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
