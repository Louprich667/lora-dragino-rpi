#!/bin/bash
# =====================================================================
#  mesure.sh  -  enregistre un point de mesure LoRa (cote RECEPTEUR)
#
#  Usage :  ./mesure.sh <test> <distance_m> "<obstacle>" [duree_s]
#
#    test       : A = distance, B = obstacles, C = spreading factor
#    distance_m : distance emetteur-recepteur en metres (ex : 10)
#    obstacle   : description libre (ex : "aucun", "mur beton", "porte")
#    duree_s    : duree d'ecoute en secondes (defaut 110 s = ~20 paquets)
#
#  Exemples :
#    ./mesure.sh A 10 "aucun"
#    ./mesure.sh B 5 "mur beton"
#    ./mesure.sh C 30 "2 murs" 60
#
#  La mesure tourne en arriere-plan : elle continue meme si le SSH coupe.
#    ./mesure.sh stop       -> arrete la mesure (ou l'emetteur) en cours
#    ./mesure.sh liste      -> liste les fichiers deja enregistres
#    ./mesure.sh etat       -> montre ce qui tourne et le SF actuel
#
#  Raccourcis (a utiliser sur le RPi EMETTEUR) :
#    ./mesure.sh emetteur ["YA"] -> lance l'emetteur en arriere-plan
#    ./mesure.sh sf 9            -> regle SF9 dans main.c et recompile
#                                   (a faire sur LES DEUX RPi)
# =====================================================================

APP_DIR="$HOME/dragino_rpi-lora-tranceiver/dragino_lora_app"
APP="$APP_DIR/dragino_lora_app"
OUT_DIR="$HOME/mesures"
mkdir -p "$OUT_DIR"
# Linux tronque le nom des processus a 15 caracteres : on cherche donc sur la
# ligne de commande complete (-f), en ne visant que le programme lui-meme.
MOTIF='^[^ ]*dragino_lora_app (rec|sender)'

usage() { sed -n '3,28p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
sf_actuel() { grep -oP '^sf_t sf = SF\K[0-9]+' "$APP_DIR/main.c"; }

case "$1" in
  stop)
    pkill -INT -f "$MOTIF" && echo "Programme LoRa arrete." || echo "Rien ne tournait."
    exit 0 ;;
  liste)
    ls -1 "$OUT_DIR"; exit 0 ;;
  etat)
    echo "SF dans main.c : SF$(sf_actuel)"
    pgrep -af "$MOTIF" || echo "Aucun programme LoRa en cours."
    exit 0 ;;
  emetteur)
    if pgrep -f "$MOTIF" >/dev/null; then echo "ERREUR : un programme LoRa tourne deja (./mesure.sh stop)."; exit 1; fi
    cd "$APP_DIR" && setsid nohup ./dragino_lora_app sender "${2:-YA}" > "$HOME/emetteur.log" 2>&1 &
    sleep 7; tail -n 4 "$HOME/emetteur.log"
    echo "Emetteur lance en arriere-plan (SF$(sf_actuel)). Suivi : tail -f ~/emetteur.log"
    exit 0 ;;
  sf)
    case "$2" in 7|8|9|10|11|12) ;; *) echo "Usage : ./mesure.sh sf <7..12>"; exit 1 ;; esac
    if pgrep -f "$MOTIF" >/dev/null; then echo "ERREUR : arretez d'abord le programme LoRa (./mesure.sh stop)."; exit 1; fi
    sed -i "s/^sf_t sf = SF[0-9]*;/sf_t sf = SF$2;/" "$APP_DIR/main.c"
    make -s -C "$APP_DIR" && echo "OK : SF$(sf_actuel) compile. N'oubliez pas l'autre RPi !"
    exit 0 ;;
  ""|-h|--help)
    usage ;;
esac

TEST="$1"; DIST="$2"; OBST="$3"; DUREE="${4:-110}"
[ -z "$DIST" ] || [ -z "$OBST" ] && usage
case "$TEST" in A|B|C) ;; *) echo "Le test doit etre A, B ou C."; exit 1 ;; esac

if pgrep -f "$MOTIF" >/dev/null; then
  echo "ERREUR : un programme LoRa tourne deja sur ce RPi (Ctrl+C dessus ou ./mesure.sh stop)."
  exit 1
fi

SF=$(sf_actuel)
SLUG=$(echo "$OBST" | iconv -f utf-8 -t ascii//TRANSLIT 2>/dev/null | tr -cs 'A-Za-z0-9' '_' | sed 's/_$//')
FICHIER="$OUT_DIR/${TEST}_SF${SF}_${DIST}m_${SLUG}_$(date +%H%M%S).txt"

{
  echo "# test=$TEST"
  echo "# sf_main_c=$SF"
  echo "# distance_m=$DIST"
  echo "# obstacle=$OBST"
  echo "# duree_s=$DUREE"
  echo "# debut=$(date -Iseconds)"
  echo "# hote=$(hostname)"
} > "$FICHIER"

# Lancement detache (setsid + nohup) : survit a une coupure SSH.
# Chaque ligne du programme est horodatee (HH:MM:SS.mmm).
setsid nohup bash -c '
  timeout --signal=INT "$1" "$2" rec 2>&1 | while IFS= read -r l; do
    printf "%s %s\n" "$(date +%H:%M:%S.%3N)" "$l"
  done >> "$3"
  echo "# fin=$(date -Iseconds)" >> "$3"
' _ "$DUREE" "$APP" "$FICHIER" >/dev/null 2>&1 &

echo "=============================================================="
echo " Mesure lancee : test $TEST | SF$SF | ${DIST} m | $OBST | ${DUREE} s"
echo " Fichier : $FICHIER"
echo " (Ctrl+C ici arrete seulement l'affichage, PAS la mesure)"
echo "=============================================================="
sleep 1
# Affichage en direct jusqu'a la fin de la mesure
timeout $((DUREE + 3)) tail -n +1 -f "$FICHIER" | grep --line-buffered -E 'Listening|Payload|Bilan|PERDU|CRC|etrangere|fin='
echo
echo "Mesure terminee -> $FICHIER"
