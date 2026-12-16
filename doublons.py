"""Chasseur de doublons.

Commande : python3 doublons.py <dossier> [--deplacer].
Voir README.md pour les exemples d'utilisation et les détails du fonctionnement.
"""
import argparse
import hashlib
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

DOSSIER_DOUBLONS = "_doublons"
TAILLE_PARTIELLE = 64 * 1024  # étape (b) : on ne hache que les 64 premiers Ko
TAILLE_BLOC = 1024 * 1024  # étape (c) : lecture par blocs de 1 Mo, jamais tout le fichier en mémoire


def avertir(message):
    print(f"AVERTISSEMENT : {message}", file=sys.stderr)


def lister_fichiers(dossier):
    """Renvoie [(chemin, stat)] des fichiers normaux, triés, sans suivre les liens symboliques."""
    fichiers, a_visiter = [], [dossier]
    # Parcours en profondeur non récursif : évite une saturation de la pile Python.
    while a_visiter:
        try:
            with os.scandir(a_visiter.pop()) as entrees:
                for entree in entrees:
                    # Ignore les éléments cachés, le dossier de destination et les liens symboliques.
                    if entree.name.startswith(".") or entree.name == DOSSIER_DOUBLONS or entree.is_symlink():
                        continue
                    if entree.is_dir(follow_symlinks=False):
                        a_visiter.append(entree.path)
                    elif entree.is_file(follow_symlinks=False):
                        infos = entree.stat(follow_symlinks=False)
                        if infos.st_nlink != 1:  # sous Windows, scandir ne remplit pas ces champs
                            infos = os.stat(entree.path, follow_symlinks=False)
                        fichiers.append((entree.path, infos))
        except OSError as erreur:
            avertir(f"illisible, ignoré : {erreur.filename} ({erreur.strerror})")
    return sorted(fichiers, key=lambda fichier: fichier[0])


def hacher(chemin, limite=None):
    """SHA-256 des `limite` premiers octets, ou du fichier entier ; None si le fichier est illisible."""
    try:
        with open(chemin, "rb") as fichier:
            if limite:
                return hashlib.sha256(fichier.read(limite)).hexdigest()
            if hasattr(hashlib, "file_digest"):  # Python 3.11 et plus
                return hashlib.file_digest(fichier, "sha256").hexdigest()
            empreinte, tampon = hashlib.sha256(), bytearray(TAILLE_BLOC)
            while n := fichier.readinto(tampon):
                empreinte.update(memoryview(tampon)[:n])  # memoryview : le bloc n'est pas recopié
            return empreinte.hexdigest()
    except OSError as erreur:
        avertir(f"illisible, ignoré : {chemin} ({erreur.strerror})")
        return None


def regrouper(chemins, cle):
    """Regroupe les chemins de même clé ; ne garde que les groupes d'au moins 2 (clé None exclue)."""
    groupes = {}
    for chemin in chemins:
        groupes.setdefault(cle(chemin), []).append(chemin)
    return [groupe for valeur, groupe in groupes.items() if valeur is not None and len(groupe) > 1]


def fichiers_utiles(fichiers):
    """Retire les fichiers vides et les liens physiques déjà vus ; renvoie {chemin: taille}."""
    tailles, deja_vus = {}, set()
    for chemin, infos in fichiers:
        # Les liens physiques représentent plusieurs chemins vers le même contenu disque.
        # Ne conserver qu'une occurrence évite de déplacer ou afficher inutilement ces doublons.
        lien_deja_vu = infos.st_nlink > 1 and (infos.st_dev, infos.st_ino) in deja_vus
        if infos.st_size > 0 and not lien_deja_vu:  # vide, ou même fichier disque : rien à libérer
            tailles[chemin] = infos.st_size
            deja_vus.add((infos.st_dev, infos.st_ino))
    return tailles


def groupes_par_taille(tailles):
    """Regroupe les chemins de même taille ; garde les groupes d'au moins 2."""
    return regrouper(tailles, tailles.get)


def garder_meme_empreinte(groupes, limite, pool):
    """Re-découpe chaque groupe selon l'empreinte (partielle si limite, sinon complète).

    Tous les fichiers sont envoyés au pool d'un coup pour que les threads restent occupés.
    Un fichier illisible a l'empreinte None : regrouper() le retire de son groupe.
    """
    chemins = []
    for groupe in groupes:
        chemins.extend(groupe)
    empreintes = dict(zip(chemins, pool.map(hacher, chemins, [limite] * len(chemins))))
    nouveaux_groupes = []
    for groupe in groupes:
        nouveaux_groupes.extend(regrouper(groupe, empreintes.get))
    return nouveaux_groupes


def trouver_doublons(dossier):
    """Renvoie (fichiers examinés, [(taille, [chemins triés])]) ; le 1er chemin d'un groupe est gardé."""
    fichiers = lister_fichiers(dossier)
    tailles = fichiers_utiles(fichiers)  # sans fichiers vides ni liens physiques
    groupes = groupes_par_taille(tailles)  # étape 1 : même taille
    with ThreadPoolExecutor() as pool:  # hashlib libère le GIL : les threads hachent en parallèle
        # Les empreintes partielles éliminent rapidement les fichiers de tailles identiques
        # mais dont le début diffère, avant le coût du hachage complet.
        groupes = garder_meme_empreinte(groupes, TAILLE_PARTIELLE, pool)  # étape 2 : mêmes 64 premiers Ko
        groupes = garder_meme_empreinte(groupes, None, pool)  # étape 3 : même SHA-256 complet
    return len(fichiers), sorted(((tailles[g[0]], g) for g in groupes), key=lambda t: t[1][0])


def deplacer(dossier, chemin):
    """Range un doublon dans _doublons en gardant son sous-dossier ; renvoie la destination."""
    relatif = os.path.relpath(chemin, dossier)
    base, extension = os.path.splitext(os.path.join(dossier, DOSSIER_DOUBLONS, relatif))
    os.makedirs(os.path.dirname(base), exist_ok=True)
    cible, numero = base + extension, 0
    while True:
        try:  # mode "x" : création atomique qui échoue si le nom existe, même créé à l'instant
            open(cible, "x").close()
            break
        except FileExistsError:
            numero += 1
            cible = f"{base}_{numero}{extension}"
    try:
        shutil.move(chemin, cible)  # renommage, ou copie puis effacement de la source si autre disque
    except OSError:
        os.remove(cible)  # on ne retire que notre propre réservation ; la source est intacte
        raise
    return cible


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Trouve les fichiers en double (même contenu, SHA-256).")
    parser.add_argument("dossier", help="dossier à analyser (sous-dossiers compris)")
    parser.add_argument("--deplacer", action="store_true", help="range les doublons dans <dossier>/_doublons")
    args = parser.parse_args(arguments)
    if not os.path.isdir(args.dossier):
        parser.error(f"'{args.dossier}' n'est pas un dossier")
    dossier = os.path.abspath(args.dossier)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # nom non UTF-8 : affiché avec « ? » au lieu de planter
    try:
        nb_fichiers, groupes = trouver_doublons(dossier)
        print(f"Dossier analysé : {dossier}\nFichiers examinés : {nb_fichiers}")
        nb_doublons = total = 0
        for numero, (taille, chemins) in enumerate(groupes, start=1):
            print(f"\nGroupe {numero} : {len(chemins)} fichiers identiques ({taille} octets chacun)")
            print(f"  gardé   : {os.path.relpath(chemins[0], dossier)}")
            for chemin in chemins[1:]:
                relatif = os.path.relpath(chemin, dossier)
                if not args.deplacer:
                    print(f"  doublon : {relatif}")
                else:
                    try:
                        cible = deplacer(dossier, chemin)
                    except OSError as erreur:
                        avertir(f"impossible de déplacer {relatif} ({erreur})")
                        continue
                    print(f"  déplacé : {relatif} -> {os.path.relpath(cible, dossier)}")
                nb_doublons, total = nb_doublons + 1, total + taille
    except KeyboardInterrupt:
        print("\nInterrompu (Ctrl+C).", file=sys.stderr)
        return 130
    if not groupes:
        print("\nAucun doublon trouvé.")
    elif args.deplacer:
        print(f"\n{nb_doublons} doublon(s) déplacé(s) dans {DOSSIER_DOUBLONS} ({total} octets).")
    else:
        print(f"\n{nb_doublons} doublon(s) dans {len(groupes)} groupe(s) ({total} octets).")
        print("Simulation : aucun fichier n'a été modifié. Ajoutez --deplacer pour les ranger.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
