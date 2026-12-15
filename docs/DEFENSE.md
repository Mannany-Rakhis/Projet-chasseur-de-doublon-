# Défense du projet : chasseur de doublons

## 1. Le code, bloc par bloc

Tout tient dans `doublons.py`, avec uniquement la bibliothèque standard de Python.

| Bloc | Rôle, en mots simples |
| ---- | ---------------------- |
| Constantes | `_doublons` (dossier de rangement), 64 Ko (empreinte partielle), 1 Mo (taille d'un bloc de lecture). |
| `avertir` | Écrit `AVERTISSEMENT : ...` sur la sortie d'erreur. Le script continue. |
| `lister_fichiers` | Parcourt les dossiers avec `os.scandir` et une pile de dossiers à visiter. Saute les noms en `.` (`.DS_Store`, `._*`, `.git`, `.Trash`), `_doublons` et les liens symboliques. Renvoie les fichiers triés avec leurs infos (`stat`). |
| `hacher` | SHA-256 des 64 premiers Ko, ou du fichier entier. Utilise `hashlib.file_digest` (Python 3.11+), sinon une boucle `readinto` qui remplit toujours le même tampon de 1 Mo. Renvoie `None` si le fichier est illisible. |
| `regrouper` | Range des chemins dans un dictionnaire selon une clé (taille ou empreinte) et ne garde que les groupes d'au moins 2. |
| `trouver_doublons` | Le cœur du programme : écarte fichiers vides et liens physiques, puis applique les 3 étapes (voir ci-dessous). Ne fait **aucun affichage**. |
| `deplacer` | Réserve un nom libre dans `_doublons` avec `open(cible, "x")`, puis déplace le fichier avec `shutil.move`. |
| `main` | Lit les arguments, appelle `trouver_doublons`, affiche, déplace si `--deplacer`, gère Ctrl+C. |

### Les 3 étapes de `trouver_doublons`

1. **Taille** : `regrouper(taille, taille.get)`. Lire une taille ne coûte rien.
2. **Début** : SHA-256 des 64 premiers Ko, seulement dans les groupes de même taille.
3. **Contenu complet** : SHA-256 de tout le fichier, seulement pour ceux qui ont le même début.

Les étapes 2 et 3 sont la même boucle `for limite in (TAILLE_PARTIELLE, None)`.
`pool.map` répartit le hachage entre plusieurs threads et rend les résultats **dans
l'ordre** : l'affichage est donc toujours le même.

### Deux détails qui protègent les fichiers

- **Liens physiques** : deux chemins peuvent désigner le même fichier sur le disque
  (même `st_dev` et `st_ino`). Ce n'est pas une copie : le déplacer ne libère rien.
  On garde donc un seul chemin par fichier disque.
- **`open(cible, "x")`** : le mode `"x"` crée le fichier seulement s'il n'existe pas, en
  une seule opération. Si un autre programme crée le même nom au même moment, on essaie
  `nom_1`, `nom_2`… Puis `shutil.move` remplace notre fichier vide réservé, et seulement lui.
  Si le déplacement échoue, on efface uniquement cette réservation : la source reste intacte.

## 2. Pourquoi ces choix

- **Python** : lisible, et sa bibliothèque standard fait tout (parcours, SHA-256, threads,
  arguments, tests). Rien à installer.
- **SHA-256** : aucune collision connue. MD5 et SHA-1 ne sont plus sûrs, car on sait
  fabriquer exprès deux fichiers différents qui ont la même empreinte.
- **Taille, puis début, puis tout** : on évite de lire en entier les fichiers qui
  diffèrent déjà par leur taille ou leur début.
- **Threads** : pendant le calcul sur un bloc, `hashlib` libère le GIL (le verrou de
  Python). Plusieurs threads hachent donc vraiment en même temps.
- **Déplacer plutôt que supprimer** : une erreur se rattrape. Sans `--deplacer`, rien ne bouge.
- **`unittest`** : fourni avec Python. Chaque test travaille dans un dossier temporaire.

## 3. Questions probables du jury

1. **Comment savez-vous que deux fichiers sont identiques ?** Même taille, même début,
   puis même SHA-256 calculé sur tout le contenu.
2. **Pourquoi l'empreinte partielle ?** C'est un filtre rapide. La décision finale vient
   toujours du SHA-256 complet : un test vérifie que deux fichiers de même taille et de
   même début, mais à la fin différente, ne sont pas déclarés doublons.
3. **Un fichier de 10 Go ?** Il est lu par blocs : la mémoire reste faible.
4. **Les threads changent-ils le résultat ?** Non. `map` garde l'ordre et on trie les
   groupes. Sur 2000 fichiers, l'ancienne et la nouvelle version affichent exactement la même chose.
5. **Peut-on perdre des données ?** Pas de suppression, pas d'écrasement (`open` en
   mode `"x"`), simulation par défaut. C'est vérifié par des tests.
6. **Pourquoi ignorer les liens physiques ?** C'est le même fichier sur le disque : le
   « ranger » ne libérerait aucune place.
7. **Et les fichiers illisibles ?** Avertissement, puis le script continue (testé).
8. **Ctrl+C ?** Le message « Interrompu (Ctrl+C). » s'affiche et le code de sortie est
   130, sans trace d'erreur Python. C'est testé en simulant l'interruption.
9. **Quel fichier est gardé ?** Le premier par ordre alphabétique. C'est simple et prévisible.
10. **Limites ?** Testé seulement sous Windows 11 avec Python 3.15.2 ; macOS, Linux et
    Python 3.9 restent à tester. Le test avec un vrai lien symbolique est sauté sur
    cette machine (Windows le refuse sans droits spéciaux).

## 4. Chiffres à citer (mesurés)

- **Taille des fichiers :** `doublons.py` passe de 186 à 146 lignes, les tests de 207 à 148 lignes.
- **Temps sur 2000 fichiers (1,5 Go, 200 doublons), médiane de 3 passages :**

  | Version            | Temps  |
  |--------------------|--------|
  | Ancienne           | 10,9 s |
  | Nouvelle, 1 thread | 8,2 s  |
  | Nouvelle           | 1,85 s |

  Machine de mesure : Windows 11, 8 cœurs.
- **Tests :** 12 tests, 11 réussis et 1 sauté (le vrai lien symbolique).

## 5. Démo de 5 minutes (bash)

### Minute 0 à 1 : créer le dossier de test

```bash
mkdir -p demo/photos demo/sauvegarde demo/telechargements demo/documents demo/.git
echo "photo de vacances" > demo/photos/vacances.jpg
cp demo/photos/vacances.jpg demo/sauvegarde/vacances.jpg
cp demo/photos/vacances.jpg "demo/telechargements/vacances (1).jpg"
cp demo/photos/vacances.jpg demo/.git/vacances.jpg
cp demo/photos/vacances.jpg demo/._vacances.jpg
echo "Rapport final" > demo/documents/rapport.txt
cp demo/documents/rapport.txt demo/documents/rapport_v2.txt
echo "Notes uniques" > demo/documents/notes.txt
ln demo/documents/notes.txt demo/documents/notes_lien.txt
touch demo/vide.txt
```

**Minute 1 à 2 : simulation.** `python3 doublons.py demo`
Attendu : 8 fichiers examinés, 2 groupes, 3 doublons, « Simulation : aucun fichier n'a été modifié ».
Les copies dans `.git` et `._vacances.jpg`, le lien physique et le fichier vide n'apparaissent pas.

**Minute 2 à 3 : déplacement.** `python3 doublons.py demo --deplacer` puis `find demo -type f | sort`
Attendu : les 3 doublons sont dans `demo/_doublons/...`, et les originaux sont toujours en place.

**Minute 3 à 4 : sécurité.** `python3 doublons.py demo` affiche « Aucun doublon trouvé. ».
Puis :

```bash
cp demo/photos/vacances.jpg demo/sauvegarde/vacances.jpg
python3 doublons.py demo --deplacer
```

Attendu : `-> _doublons/sauvegarde/vacances_1.jpg` (pas d'écrasement).

**Minute 4 à 5 : tests et erreur.** `python3 -m unittest discover -s tests -v` puis
`python3 doublons.py inexistant` (message d'erreur, code de sortie 2).
Pour finir : `rm -rf demo`.
