# Émission / réception LoRa point à point — Raspberry Pi + Dragino LoRa v1.4

Projet IoT : liaison LoRa simple (sans LoRaWAN) entre deux Raspberry Pi 3 A+ équipés d'un shield
Dragino LoRa v1.4 (puce Semtech SX1276), puis étude expérimentale de la portée (distance,
obstacles, spreading factor).

**Auteurs :** Youssef Lourich, Amine El Jazzar

## Contenu du dépôt

| Dossier / fichier | Contenu |
|---|---|
| `rapport/rapport.tex`, `rapport/rapport.pdf` | Le rapport (LaTeX) et sa version compilée |
| `rapport/figures/` | Captures et graphiques inclus dans le rapport |
| `code/main.c` | **Programme LoRa modifié** (version qui tourne sur les RPi) |
| `code/main.c.orig` | Version d'origine du dépôt [gwendal-lv/dragino_rpi-lora-tranceiver](https://github.com/gwendal-lv/dragino_rpi-lora-tranceiver) |
| `code/regdump.c` | Outil de diagnostic : relit les registres du SX1276 |
| `scripts/mesure.sh` | Prise de mesure sur le RPi récepteur |
| `scripts/analyse.py` | Analyse des mesures (pandas) → tableaux et graphiques du rapport |
| `mesures/` | Fichiers de mesure bruts et CSV (créé par `analyse.py`) |
| `Ouvrir_les_2_RPi.bat` | Ouvre deux terminaux SSH colorés (un par RPi) dans Windows Terminal |

## Modifications apportées à `main.c`

Voir `diff code/main.c.orig code/main.c` :

1. **Bug du SF corrigé** : `SetupLoRa()` configurait le SF, le CRC et le sync word alors que la
   puce était encore en mode FSK, si bien que ces réglages étaient ignorés (toujours SF7, sans CRC).
   Correctif : appel de `opmodeLora()` juste après `opmode(OPMODE_SLEEP)`.
2. **Fin de chaîne** : ajout de `payload[receivedCount] = '\0'` dans `receive()` (sinon des
   caractères parasites s'affichaient après le message).
3. **Numérotation des paquets** : l'émetteur envoie `message#N`, le récepteur détecte les paquets
   perdus et affiche un bilan (reçus / perdus / erreurs CRC).
4. **Affichage ligne par ligne** (`setvbuf`) pour enregistrer proprement avec `| tee`.

## Installer sur un RPi

```bash
git clone https://github.com/gwendal-lv/dragino_rpi-lora-tranceiver
cp code/main.c dragino_rpi-lora-tranceiver/dragino_lora_app/main.c   # version modifiée
cd dragino_rpi-lora-tranceiver/dragino_lora_app && make
cp scripts/mesure.sh ~ && chmod +x ~/mesure.sh
```
Prérequis : SPI activé (`sudo raspi-config nonint do_spi 0`) et WiringPi 3.10 (arm64).

## Prendre des mesures

**Sur le RPi émetteur (fixe)** :
```bash
./mesure.sh emetteur "YA"     # lance l'émetteur en arrière-plan
./mesure.sh stop              # l'arrête
```

**Sur le RPi récepteur (mobile)**, une commande par point (≈ 2 min, ~20 paquets) :
```bash
./mesure.sh A 10 "aucun"            # test A : distance (ici 10 m)
./mesure.sh B 5 "etagere livres"    # test B : obstacle à distance fixe
./mesure.sh C 70 "limite"           # test C : même point, SF différents
```
La mesure continue même si le SSH coupe. `./mesure.sh etat` montre ce qui tourne.

**Changer de SF (test C)**, sur **les deux** RPi : `./mesure.sh stop`, puis `./mesure.sh sf 9`,
puis relancer l'émetteur.

## Analyser

Sur le PC (Python + pandas + matplotlib) :
```bash
python scripts/analyse.py          # récupère les mesures sur le RPi puis analyse
python scripts/analyse.py --local  # analyse seulement les fichiers de mesures/
```
Produit `mesures/paquets.csv` (un paquet par ligne), `mesures/resume.csv` (un point par ligne),
les graphiques dans `rapport/figures/` et les tableaux LaTeX dans `rapport/tableaux/`.

Le script suppose un alias SSH `rpi-youssef` pour le récepteur (`~/.ssh/config`) ; sinon,
copier les fichiers `~/mesures/*.txt` du RPi dans `mesures/` et utiliser `--local`.

## Compiler le rapport

```bash
cd rapport
pdflatex -output-directory=build rapport.tex   # deux fois
```
