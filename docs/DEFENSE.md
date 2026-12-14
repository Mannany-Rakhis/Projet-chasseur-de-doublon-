# Défense du projet : chasseur de doublons

Ce document sert à préparer la présentation devant le jury : explication du code,
justification des choix, questions probables et scénario de démo.

---

## 1. Le code, bloc par bloc

Tout le programme tient dans `doublons.py` (moins de 200 lignes, commentaires compris). On le lit de haut en bas.

### Les imports

Uniquement des modules fournis avec Python :

| Module      | À quoi il sert ici                                          |
|-------------|-------------------------------------------------------------|
| `argparse`  | lire la ligne de commande (`<dossier>`, `--deplacer`, `--help`) |
| `hashlib`   | calculer l'empreinte SHA-256                                |
| `os`        | parcourir les dossiers (`os.walk`), tester si un chemin existe |
| `shutil`    | déplacer un fichier (`shutil.move`)                         |
| `stat`      | la constante « fichier caché » de Windows                   |
| `sys`       | écrire les avertissements sur la sortie d'erreur, code de sortie |
| `pathlib`   | manipuler les chemins proprement (`Path`)                   |

### Les constantes

- `DOSSIER_DOUBLONS = "_doublons"` : le nom du dossier de rangement, écrit une seule fois.
- `TAILLE_BLOC = 1024 * 1024` : on lit les fichiers par morceaux de 1 Mo.

### `avertir(message)`

Affiche `AVERTISSEMENT : ...` sur la **sortie d'erreur** (`stderr`). Le script
continue ensuite : un problème sur un fichier ne bloque pas les autres.

### `est_cache(chemin)` et `a_ignorer(chemin)`

- `est_cache` répond « oui » si le nom commence par un point (convention Linux/macOS,
  par exemple `.git`) ou si Windows a mis l'attribut « caché » sur le fichier.
  `st_file_attributes` n'existe que sous Windows ; `getattr(..., 0)` donne 0 ailleurs.
- `a_ignorer` regroupe les trois règles : c'est `_doublons`, c'est un lien symbolique,
  ou c'est caché.

### `lister_fichiers(dossier)`

- `os.walk` visite le dossier et tous ses sous-dossiers.
- La ligne `sous_dossiers[:] = [...]` modifie la liste **sur place** : `os.walk` ne
  descendra pas dans les dossiers retirés (cachés, liens, `_doublons`).
- Pour chaque fichier, on garde seulement les vrais fichiers non ignorés.
- Si un dossier ne peut pas être ouvert, `os.walk` appelle `signaler_dossier_illisible`,
  qui affiche un avertissement.
- La liste est triée pour que le résultat soit toujours le même d'une exécution à l'autre.

### `calculer_sha256(chemin)`

- On ouvre le fichier en mode binaire (`"rb"`).
- Boucle : on lit un bloc de 1 Mo, on le donne à l'empreinte avec `update`, et on
  recommence jusqu'à recevoir un bloc vide (fin du fichier).
- Résultat : 64 caractères hexadécimaux. Un fichier de 10 Go n'occupe donc jamais
  plus d'1 Mo en mémoire pendant la lecture.

### `trouver_doublons(dossier)` : le cœur du programme

1. **Regrouper par taille** dans un dictionnaire `{taille: [chemins]}`.
   Deux fichiers de tailles différentes ne peuvent pas être identiques : inutile de
   les lire. Les fichiers vides (taille 0) sont ignorés.
2. **Pour chaque taille partagée par au moins 2 fichiers**, calculer le SHA-256 et
   regrouper dans `{empreinte: [chemins]}`.
3. Chaque empreinte qui a au moins 2 chemins est un **groupe de doublons**.
   Les chemins sont triés : le premier est l'original gardé.

Si un fichier est illisible (`OSError`, par exemple `PermissionError`), on affiche un
avertissement et on passe au suivant.

### `destination_libre(chemin)`

Tant que le chemin de destination existe déjà, on essaie `nom_1.ext`, `nom_2.ext`…
C'est ce qui garantit qu'on **n'écrase jamais** un fichier.

### `deplacer(dossier, chemin)`

- Calcule la destination : `_doublons` + le chemin relatif du fichier
  (`sauvegarde\vacances.jpg` devient `_doublons\sauvegarde\vacances.jpg`).
  On garde ainsi la trace de l'endroit d'où vient le fichier.
- Crée les dossiers nécessaires (`mkdir(parents=True, exist_ok=True)`).
- Déplace le fichier avec `shutil.move`.

### `main(arguments=None)`

- Décrit les arguments avec `argparse` (ce qui donne `--help` gratuitement).
- Vérifie que le dossier existe ; sinon message d'erreur et code de sortie 2.
- Appelle `trouver_doublons`, puis affiche chaque groupe : « gardé », puis « doublon »
  (simulation) ou « déplacé » (avec `--deplacer`).
- Affiche un résumé. Si un déplacement échoue, avertissement et on continue.
- Le paramètre `arguments` permet aux tests d'appeler `main([...])` directement.

### `if __name__ == "__main__":`

Ce bloc ne s'exécute que si on lance le fichier directement
(`python doublons.py ...`), pas quand les tests l'importent.

---

## 2. Pourquoi ces choix

**Pourquoi Python ?**
Lisible, installé sur beaucoup de machines, et sa bibliothèque standard contient tout
ce qu'il faut (parcours de dossiers, SHA-256, déplacement de fichiers, arguments,
tests). Aucune dépendance à installer : moins de risques et une installation immédiate.

**Pourquoi SHA-256 ?**
- Il résume n'importe quel fichier en 256 bits. Deux contenus différents qui donnent
  la même empreinte (une « collision »), on n'en connaît aucun exemple pour SHA-256.
- MD5 et SHA-1 sont plus anciens et on sait fabriquer des collisions exprès : quelqu'un
  pourrait créer deux fichiers différents vus comme « identiques ».
- SHA-256 est disponible directement dans `hashlib`.

**Pourquoi comparer la taille d'abord ?**
Lire la taille d'un fichier est instantané, calculer son empreinte oblige à lire tout
le fichier. On ne calcule l'empreinte que s'il existe un autre fichier de même taille.

**Pourquoi lire par blocs ?**
Pour ne jamais charger un gros fichier entier en mémoire.

**Pourquoi déplacer au lieu de supprimer ?**
Une erreur de suppression est définitive. Un déplacement se rattrape : l'utilisateur
vérifie `_doublons` et décide lui-même. Et sans `--deplacer`, rien ne bouge du tout.

**Pourquoi ignorer cachés, liens symboliques et fichiers vides ?**
- Cachés : souvent des fichiers système ou de configuration (`.git`) qu'il ne faut pas toucher.
- Liens symboliques : ils pointent vers un autre fichier ; les suivre pourrait compter
  le même fichier deux fois, ou sortir du dossier analysé.
- Vides : tous les fichiers vides sont « identiques », mais les déplacer n'apporte rien
  et peut casser un programme qui en a besoin.

**Pourquoi `unittest` ?**
Il est fourni avec Python, donc les tests se lancent sans rien installer. Chaque test
travaille dans un dossier temporaire qui est effacé à la fin.

---

## 3. Questions probables du jury

1. **Comment savez-vous que deux fichiers sont identiques ?**
   Même taille, puis même empreinte SHA-256, calculée sur tout le contenu.

2. **Deux fichiers différents peuvent-ils avoir la même empreinte ?**
   En théorie oui, mais aucune collision SHA-256 n'est connue. Le risque est négligeable
   pour notre usage.

3. **Que se passe-t-il avec un fichier de plusieurs gigaoctets ?**
   Il est lu par blocs de 1 Mo : la mémoire utilisée reste faible. Un test vérifie que
   la lecture par blocs donne la même empreinte que la lecture en une fois.

4. **Votre outil peut-il perdre des données ?**
   Il ne supprime jamais et n'écrase jamais (suffixe `_1`, `_2`…). Sans `--deplacer`,
   il ne modifie rien. Ces trois points sont vérifiés par des tests.

5. **Quel fichier est gardé ?**
   Le premier par ordre alphabétique du chemin. C'est simple et prévisible ; choisir le
   plus ancien est dans la roadmap.

6. **Et si un fichier est verrouillé ou sans droit de lecture ?**
   Avertissement, puis le script continue. Testé avec un test automatique et en vrai
   avec un fichier verrouillé par un autre programme sous Windows.

7. **Pourquoi ne pas tout simplement comparer les noms ?**
   Deux fichiers de même nom peuvent être différents, et deux copies peuvent avoir des
   noms différents (`vacances (1).jpg`). Seul le contenu fait foi.

8. **Si je relance l'outil, va-t-il re-déplacer ce qui est dans `_doublons` ?**
   Non, `_doublons` est ignoré. Après un déplacement, une seconde analyse affiche
   « Aucun doublon trouvé. » (testé).

9. **Comment avez-vous testé ?**
   16 tests `unittest` sur des dossiers temporaires : détection, sous-dossiers, gros
   fichier, fichiers cachés, liens, fichiers vides, fichier illisible, simulation,
   déplacement, non-écrasement, aucun fichier perdu, dossier inexistant.
   Plus la démo réelle décrite ci-dessous.

10. **Quelles sont les limites ?**
    Choix de l'original simpliste, pas d'annulation automatique, jonctions Windows non
    traitées à part, testé uniquement sous Windows 11 avec Python 3.15.2.

---

## 4. Scénario de démo (5 minutes)

Les commandes sont pour **PowerShell**, lancées depuis la racine du projet.
Le dossier `demo/` est ignoré par git.

### Minute 0 à 1 : créer le dossier de test

```powershell
New-Item -ItemType Directory demo\photos, demo\sauvegarde, demo\telechargements, demo\documents, demo\.cache | Out-Null
Set-Content demo\photos\vacances.jpg "photo de vacances"
Copy-Item demo\photos\vacances.jpg demo\sauvegarde\vacances.jpg
Copy-Item demo\photos\vacances.jpg "demo\telechargements\vacances (1).jpg"
Copy-Item demo\photos\vacances.jpg demo\.cache\vacances.jpg
Set-Content demo\documents\rapport.txt "Rapport final"
Copy-Item demo\documents\rapport.txt demo\documents\rapport_v2.txt
Set-Content demo\documents\notes.txt "Notes uniques"
New-Item -ItemType File demo\vide.txt | Out-Null
```

À dire : « La photo existe en 4 exemplaires, dont un dans un dossier caché.
Le rapport existe en 2 exemplaires. Il y a aussi un fichier unique et un fichier vide. »

### Minute 1 à 2 : simulation

```powershell
python doublons.py demo
```

Résultat attendu : 7 fichiers examinés, 2 groupes, 3 doublons, et le message
« Simulation : aucun fichier n'a été modifié. »

À montrer : la copie dans `.cache` n'apparaît pas (dossier caché), ni `vide.txt`.

### Minute 2 à 3 : déplacement

```powershell
python doublons.py demo --deplacer
Get-ChildItem demo -Recurse -File -Force | Select-Object FullName
```

Résultat attendu : les 3 doublons sont dans `demo\_doublons\...`, chacun dans un
sous-dossier qui rappelle son origine. Les originaux et `notes.txt` sont toujours là.

### Minute 3 à 4 : sécurité

```powershell
python doublons.py demo
```

Résultat attendu : « Aucun doublon trouvé. » (`_doublons` est ignoré).

Puis on recrée une copie et on relance le déplacement :

```powershell
Copy-Item demo\photos\vacances.jpg demo\sauvegarde\vacances.jpg
python doublons.py demo --deplacer
```

Résultat attendu :
`déplacé : sauvegarde\vacances.jpg -> _doublons\sauvegarde\vacances_1.jpg`.
À dire : « Le fichier déjà présent dans `_doublons` n'a pas été écrasé. »

### Minute 4 à 5 : tests et erreur

```powershell
python -m unittest discover -s tests -v
python doublons.py inexistant
```

Résultat attendu : `OK (skipped=1)`, puis
`doublons.py: error: 'inexistant' n'est pas un dossier`.

### Après la démo

```powershell
Remove-Item -Recurse -Force demo
```
