@echo off
REM Ouvre Windows Terminal avec les deux Raspberry Pi cote a cote
REM (gauche : RPi Youssef en vert / droite : RPi Amine en bleu)
start "" wt -p "RPi Youssef (192.168.1.8)" ; split-pane -V -p "RPi Amine (192.168.1.120)"
