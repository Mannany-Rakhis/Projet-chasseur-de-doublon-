# Chasseur de doublons

Un outil en ligne de commande qui trouve les fichiers en double dans un dossier.

## Le problème

Photos copiées deux fois, téléchargements répétés, « rapport_v2 » identique à « rapport »…
Les doublons prennent de la place, et le nom d'un fichier ne prouve rien : seul le contenu compte.

## Ce que fait l'outil

- Il parcourt un dossier et tous ses sous-dossiers, sans suivre les liens symboliques.
- Il compare le **contenu** des fichiers en trois étapes, de la moins chère à la plus chère :
  1. **taille** : deux fichiers de tailles différentes ne peuvent pas être identiques ;
  2. **empreinte partielle** : SHA-256 des 64 premiers Ko, seulement pour les fichiers de même taille ;
  3. **SHA-256 complet**, lu par blocs, seulement pour ceux qui ont le même début.
- Les empreintes sont calculées en parallèle (plusieurs threads).
- Par défaut, il **affiche** les doublons sans rien modifier.
- Avec `--deplacer`, il les range dans `<dossier>/_doublons` en gardant leurs sous-dossiers.

## Prérequis et installation

Python 3 (le code vise Python 3.9 et plus), bibliothèque standard uniquement :
rien à installer avec `pip`.

**Windows (PowerShell)**

```powershell
git clone https://github.com/Mannany-Rakhis/Projet-chasseur-de-doublon-.git
cd Projet-chasseur-de-doublon-
python --version
python doublons.py --help
```

Si `python` ouvre le Microsoft Store, utilisez `py` à la place.

**Linux et macOS**

```bash
git clone https://github.com/Mannany-Rakhis/Projet-chasseur-de-doublon-.git
cd Projet-chasseur-de-doublon-
python3 --version
python3 doublons.py --help
```

## Utilisation

| Windows (PowerShell)                        | Linux et macOS                               | Effet                                          |
|---------------------------------------------|----------------------------------------------|------------------------------------------------|
| `python doublons.py <dossier>`              | `python3 doublons.py <dossier>`              | affiche les doublons, ne touche à rien         |
| `python doublons.py <dossier> --deplacer`   | `python3 doublons.py <dossier> --deplacer`   | range les doublons dans `<dossier>/_doublons`  |

## Essayer avec un dossier de démonstration

Toutes les commandes se lancent depuis la racine du projet. Le dossier `demo/` est ignoré par Git.
Le dossier de démonstration contient deux documents copiés dans `Sauvegardes` et une facture unique.

### 1. Créer le dossier

**Windows (PowerShell)**

```powershell
$d = "demo\Documents_Entreprise"
mkdir "$d\Contrats", "$d\Factures", "$d\Rapports", "$d\Sauvegardes"
"Contrat de maintenance 2026" | Set-Content "$d\Contrats\Contrat_maintenance_2026.txt"
Copy-Item "$d\Contrats\Contrat_maintenance_2026.txt" "$d\Sauvegardes\"
"Rapport d'activite T3 2025" | Set-Content "$d\Rapports\Rapport_activite_T3.txt"
Copy-Item "$d\Rapports\Rapport_activite_T3.txt" "$d\Sauvegardes\"
"Facture 2026-001" | Set-Content "$d\Factures\Facture_2026-001.txt"
```

**Linux et macOS**

```bash
d=demo/Documents_Entreprise
mkdir -p $d/{Contrats,Factures,Rapports,Sauvegardes}
echo "Contrat de maintenance 2026" > $d/Contrats/Contrat_maintenance_2026.txt
cp $d/Contrats/Contrat_maintenance_2026.txt $d/Sauvegardes/
echo "Rapport d'activite T3 2025" > $d/Rapports/Rapport_activite_T3.txt
cp $d/Rapports/Rapport_activite_T3.txt $d/Sauvegardes/
echo "Facture 2026-001" > $d/Factures/Facture_2026-001.txt
```

### 2. Simulation (rien n'est modifié)

```powershell
python doublons.py demo\Documents_Entreprise
```

```bash
python3 doublons.py demo/Documents_Entreprise
```

Sortie obtenue sous Linux (Python 3.13). Sous Windows, les chemins utilisent des `\` ; seul le chemin
de la première ligne est raccourci ici.

```text
Dossier analysé : .../demo/Documents_Entreprise
Fichiers examinés : 5

Groupe 1 : 2 fichiers identiques (28 octets chacun)
  gardé   : Contrats/Contrat_maintenance_2026.txt
  doublon : Sauvegardes/Contrat_maintenance_2026.txt

Groupe 2 : 2 fichiers identiques (27 octets chacun)
  gardé   : Rapports/Rapport_activite_T3.txt
  doublon : Sauvegardes/Rapport_activite_T3.txt

2 doublon(s) dans 2 groupe(s) (55 octets).
Simulation : aucun fichier n'a été modifié. Ajoutez --deplacer pour les ranger.
```

`Factures/Facture_2026-001.txt` n'apparaît pas : son contenu est unique.

### 3. Déplacer les doublons

```powershell
python doublons.py demo\Documents_Entreprise --deplacer
```

```bash
python3 doublons.py demo/Documents_Entreprise --deplacer
```

Les deux doublons sont rangés dans `Documents_Entreprise/_doublons/Sauvegardes/`, les originaux ne bougent pas :

```text
  gardé   : Contrats/Contrat_maintenance_2026.txt
  déplacé : Sauvegardes/Contrat_maintenance_2026.txt -> _doublons/Sauvegardes/Contrat_maintenance_2026.txt
...
2 doublon(s) déplacé(s) dans _doublons (55 octets).
```

### 4. Vérifier le résultat, puis nettoyer

```powershell
dir demo\Documents_Entreprise -Recurse -File    # vérifier
Remove-Item demo -Recurse                       # supprimer la démo
```

```bash
find demo/Documents_Entreprise -type f | sort   # vérifier
rm -r demo                                      # supprimer la démo
```

## Lancer les tests

Les 12 tests utilisent `unittest` (bibliothèque standard) et travaillent sur des dossiers temporaires.
Lancez-les depuis la racine du projet, là où se trouvent `doublons.py` et le dossier `tests`.

**Windows (PowerShell)**

```powershell
git pull
python -m unittest discover -s tests -v
```

**Linux et macOS**

```bash
git pull
python3 -m unittest discover -s tests -v
```

Résultat attendu :

```text
Ran 12 tests in 0.0xxs

OK
```

Ils vérifient notamment : deux fichiers de même taille et de même début mais de fin différente,
les liens physiques et symboliques, les noms avec accents, les fichiers illisibles, la simulation,
le déplacement sans écrasement ni perte, Ctrl+C et un dossier inexistant.

Si vous voyez `Start directory is not importable: 'tests'`, vous n'êtes pas à la racine du projet :
vérifiez avec `dir` (PowerShell) ou `ls` (Linux) que le dossier `tests` est bien là.

## Sécurité et limites

### Garanti et vérifié par les tests

- Sans `--deplacer`, aucun fichier n'est modifié.
- Aucun fichier n'est supprimé ni écrasé : si le nom est pris dans `_doublons`,
  le doublon devient `nom_1.ext`, `nom_2.ext`…
- Ignorés : les noms commençant par un point (`.DS_Store`, `._*`, `.git`, `.Trash`…),
  `_doublons`, les liens symboliques, les fichiers vides et les liens physiques
  (même fichier sur le disque : le déplacer ne libère aucune place).
- Un fichier illisible affiche un `AVERTISSEMENT` et le script continue.
- Ctrl+C arrête le script avec un message court, sans trace d'erreur Python
  (vérifié en simulant l'interruption, pas avec une vraie frappe au clavier).

### Limites

- Les 12 tests réussissent sous **Windows 11 avec Python 3.15.2** et sous **Linux avec Python 3.13**.
  macOS et Python 3.9 n'ont pas été testés.
- Sur une machine Windows qui refuse de créer des liens symboliques, le test correspondant est sauté.
- Le fichier gardé est le premier chemin par ordre alphabétique, pas forcément le plus ancien.
- Pas de commande d'annulation : vérifiez `_doublons` puis supprimez-le vous-même.
- Lancez l'outil sur vos propres dossiers, jamais sur un dossier système.

## Performances

Mesure sur un dossier de test de 2000 fichiers (1,5 Go, dont 200 doublons), Windows 11,
8 cœurs, cache disque chaud, médiane de 3 passages :

| Version                                        | Temps  |
|------------------------------------------------|--------|
| Ancienne (taille puis SHA-256, un seul thread) | 10,9 s |
| Nouvelle, limitée à 1 thread                   | 8,2 s  |
| Nouvelle (3 étapes + threads)                  | 1,85 s |

Les deux versions affichent exactement le même résultat.

## Roadmap

1. Tester sous macOS et avec Python 3.9.
2. Choisir quel fichier garder : le plus ancien, ou au choix de l'utilisateur.
3. Exporter le rapport en CSV.
4. Ajouter une commande d'annulation qui remet les fichiers de `_doublons` à leur place.
