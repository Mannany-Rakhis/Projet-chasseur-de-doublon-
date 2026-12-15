"""Chasseur de doublons : python3 doublons.py <dossier> [--deplacer] (voir README.md)."""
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
    while a_visiter:
        try:
            with os.scandir(a_visiter.pop()) as entrees:
                for entree in entrees:
                    # Le point couvre .DS_Store, ._*, .git, .Trash et tous les fichiers cachés.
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


def trouver_doublons(dossier):
    """Renvoie (fichiers examinés, [(taille, [chemins triés])]) ; le 1er chemin d'un groupe est gardé."""
    fichiers, taille, inodes = lister_fichiers(dossier), {}, set()
    for chemin, infos in fichiers:
        lien_deja_vu = infos.st_nlink > 1 and (infos.st_dev, infos.st_ino) in inodes
        if infos.st_size > 0 and not lien_deja_vu:  # vide, ou même fichier disque : rien à libérer
            taille[chemin] = infos.st_size
            inodes.add((infos.st_dev, infos.st_ino))
    groupes = regrouper(taille, taille.get)  # (a) même taille
    with ThreadPoolExecutor() as pool:  # hashlib libère le GIL : les threads hachent en parallèle
        for limite in (TAILLE_PARTIELLE, None):  # (b) même début, puis (c) même contenu
            chemins = [chemin for groupe in groupes for chemin in groupe]
            empreintes = dict(zip(chemins, pool.map(hacher, chemins, [limite] * len(chemins))))
            groupes = [sous for groupe in groupes for sous in regrouper(groupe, empreintes.get)]
    return len(fichiers), sorted(((taille[g[0]], g) for g in groupes), key=lambda t: t[1][0])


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
