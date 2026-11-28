"""
analyse.py - Rapatrie et analyse les mesures LoRa, puis genere tableaux et graphiques.

Usage (depuis le dossier IOT) :
    python scripts/analyse.py            # recupere les fichiers sur le RPi recepteur puis analyse
    python scripts/analyse.py --local    # analyse seulement les fichiers deja presents dans mesures/

Sorties :
    mesures/paquets.csv          une ligne par paquet recu (RSSI, SNR, numero...)
    mesures/resume.csv           une ligne par point de mesure (moyennes, pertes...)
    rapport/figures/A_*.png      graphiques du test A (distance)
    rapport/figures/B_*.png      graphiques du test B (obstacles)
    rapport/figures/C_*.png      graphiques du test C (SF)
    rapport/tableaux/*.tex       tableaux LaTeX a inclure avec \\input{}
"""
import argparse
import math
import re
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_MESURES = RACINE / "mesures"
DOSSIER_FIG = RACINE / "rapport" / "figures"
DOSSIER_TAB = RACINE / "rapport" / "tableaux"
HOTE_RECEPTEUR = "rpi-youssef"
PERIODE_EMISSION_S = 5.0

RE_LIGNE = re.compile(r"^(\d\d:\d\d:\d\d\.\d{3}) (.*)$")
RE_PAQUET = re.compile(r"Packet RSSI: (-?\d+), RSSI: (-?\d+), SNR: (-?\d+), Length: (\d+)")
RE_SF = re.compile(r"Listening at SF(\d+)")
RE_NUM = re.compile(r"#(\d+)$")


# ---------------------------------------------------------------------------
# 1. Recuperation et lecture des fichiers
# ---------------------------------------------------------------------------
def rapatrier():
    DOSSIER_MESURES.mkdir(exist_ok=True)
    print(f"Recuperation des mesures depuis {HOTE_RECEPTEUR}:~/mesures ...")
    r = subprocess.run(["scp", "-q", "-o", "BatchMode=yes",
                        f"{HOTE_RECEPTEUR}:mesures/*.txt", str(DOSSIER_MESURES)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  (scp a echoue - analyse des fichiers locaux uniquement)\n  ", r.stderr.strip())


def lire_fichier(chemin: Path):
    meta, paquets = {}, []
    nb_crc, nb_etrangers, sf_reel = 0, 0, None
    en_attente = None  # mesures du paquet dont on attend la ligne Payload
    t_premiere, t_derniere = None, None

    for brut in chemin.read_text(encoding="utf-8", errors="replace").splitlines():
        if brut.startswith("# ") and "=" in brut:
            k, v = brut[2:].split("=", 1)
            meta[k.strip()] = v.strip()
            continue
        m = RE_LIGNE.match(brut)
        if not m:
            continue
        heure, txt = m.groups()
        t_premiere = t_premiere or heure
        t_derniere = heure
        if (s := RE_SF.search(txt)):
            sf_reel = int(s.group(1))
        elif txt.startswith("CRC error"):
            nb_crc += 1
        elif (p := RE_PAQUET.search(txt)):
            en_attente = dict(heure=heure, packet_rssi=int(p.group(1)), rssi_bruit=int(p.group(2)),
                              snr=int(p.group(3)), longueur=int(p.group(4)))
        elif txt.startswith("Payload:") and en_attente is not None:
            payload = txt[len("Payload:"):].strip()
            n = RE_NUM.search(payload)
            if n:
                en_attente.update(payload=payload, numero=int(n.group(1)))
                paquets.append(en_attente)
            else:
                nb_etrangers += 1
            en_attente = None

    return meta, paquets, nb_crc, nb_etrangers, sf_reel, t_premiere


def secondes(hhmmss):
    h, m, s = hhmmss.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def pertes_aux_bords(paquets, t_debut, duree):
    """Paquets perdus avant le 1er recu et apres le dernier recu (deduits des heures,
    l'emetteur envoyant toutes les PERIODE_EMISSION_S secondes)."""
    if not paquets or t_debut is None or math.isnan(duree):
        return 0
    t0 = secondes(t_debut)
    t_fin = t0 + duree
    avant = secondes(paquets[0]["heure"]) - t0
    apres = t_fin - secondes(paquets[-1]["heure"])
    return int(max(avant, 0) // PERIODE_EMISSION_S) + int(max(apres, 0) // PERIODE_EMISSION_S)


def compter_pertes(numeros):
    """Paquets attendus / perdus d'apres la numerotation (gere un redemarrage de l'emetteur)."""
    if not numeros:
        return 0, 0
    attendus, debut, prec = 0, numeros[0], numeros[0]
    for n in numeros[1:]:
        if n <= prec:                       # emetteur relance -> nouveau segment
            attendus += prec - debut + 1
            debut = n
        prec = n
    attendus += prec - debut + 1
    return attendus, attendus - len(numeros)


def charger_tout():
    lignes_paquets, lignes_resume = [], []
    fichiers = sorted(DOSSIER_MESURES.glob("*.txt"))
    if not fichiers:
        sys.exit(f"Aucun fichier de mesure dans {DOSSIER_MESURES}")

    for f in fichiers:
        meta, paquets, nb_crc, nb_etr, sf_reel, t_debut = lire_fichier(f)
        test = meta.get("test", "?")
        dist = float(meta.get("distance_m", "nan"))
        obst = meta.get("obstacle", "?")
        sf = sf_reel or int(meta.get("sf_main_c", 0))
        duree = float(meta.get("duree_s", "nan"))

        for p in paquets:
            lignes_paquets.append(dict(fichier=f.name, test=test, sf=sf, distance_m=dist,
                                       obstacle=obst, **p))

        nums = [p["numero"] for p in paquets]
        attendus, perdus = compter_pertes(nums)
        bords = pertes_aux_bords(paquets, t_debut, duree)
        attendus, perdus = attendus + bords, perdus + bords
        if not paquets:  # rien recu : on estime le nombre envoye d'apres la duree
            attendus = int(duree // PERIODE_EMISSION_S) if not math.isnan(duree) else 0
            perdus = attendus
        rssi = [p["packet_rssi"] for p in paquets]
        snr = [p["snr"] for p in paquets]
        lignes_resume.append(dict(
            fichier=f.name, test=test, sf=sf, distance_m=dist, obstacle=obst,
            recus=len(paquets), attendus=attendus, perdus=perdus,
            taux_perte_pct=100 * perdus / attendus if attendus else np.nan,
            crc_err=nb_crc, etrangers=nb_etr,
            rssi_moy=np.mean(rssi) if rssi else np.nan, rssi_std=np.std(rssi) if rssi else np.nan,
            rssi_min=min(rssi) if rssi else np.nan, rssi_max=max(rssi) if rssi else np.nan,
            snr_moy=np.mean(snr) if snr else np.nan, snr_std=np.std(snr) if snr else np.nan,
            bruit_moy=np.mean([p["rssi_bruit"] for p in paquets]) if paquets else np.nan,
        ))

    return pd.DataFrame(lignes_paquets), pd.DataFrame(lignes_resume)


# ---------------------------------------------------------------------------
# 2. Tableaux LaTeX (sans dependance externe)
# ---------------------------------------------------------------------------
def tableau_latex(df, colonnes, entetes, legende, label, fichier):
    def fmt(v):
        if isinstance(v, float):
            return "--" if math.isnan(v) else f"{v:.1f}"
        return str(v).replace("_", r"\_").replace("%", r"\%").replace("#", r"\#")
    lignes = [r"\begin{table}[H]", r"\centering", r"\begin{tabular}{" + "l" * len(colonnes) + "}",
              r"\toprule", " & ".join(entetes) + r" \\", r"\midrule"]
    for _, r in df.iterrows():
        lignes.append(" & ".join(fmt(r[c]) for c in colonnes) + r" \\")
    lignes += [r"\bottomrule", r"\end{tabular}", rf"\caption{{{legende}}}", rf"\label{{{label}}}",
               r"\end{table}"]
    DOSSIER_TAB.mkdir(parents=True, exist_ok=True)
    (DOSSIER_TAB / fichier).write_text("\n".join(lignes) + "\n", encoding="utf-8")


COLS = ["recus", "attendus", "taux_perte_pct", "crc_err", "rssi_moy", "rssi_std", "snr_moy"]
ENTETES = ["Reçus", "Envoyés", "Perte (\\%)", "CRC", "RSSI moy. (dBm)", "$\\sigma$ RSSI", "SNR moy. (dB)"]


# ---------------------------------------------------------------------------
# 3. Graphiques
# ---------------------------------------------------------------------------
def style():
    plt.rcParams.update({"figure.dpi": 130, "axes.grid": True, "grid.alpha": 0.3,
                         "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})


def graph_distance(paq, res):
    a = res[res.test == "A"].sort_values("distance_m")
    if a.empty:
        return
    tableau_latex(a, ["distance_m", "obstacle"] + COLS, ["Distance (m)", "Obstacle"] + ENTETES,
                  "Test A : influence de la distance.", "tab:A", "A_distance.tex")

    fig, ax = plt.subplots(3, 1, figsize=(7, 8.5), sharex=True)
    for sf, g in a.groupby("sf"):
        ax[0].errorbar(g.distance_m, g.rssi_moy, yerr=g.rssi_std, marker="o", capsize=3, label=f"SF{sf}")
        ax[1].errorbar(g.distance_m, g.snr_moy, yerr=g.snr_std, marker="s", capsize=3, label=f"SF{sf}")
        ax[2].plot(g.distance_m, g.taux_perte_pct, marker="^", label=f"SF{sf}")

    # Ajustement du modele log-distance : RSSI = A - 10 n log10(d)
    ok = a.dropna(subset=["rssi_moy"])
    ok = ok[ok.distance_m > 0]
    if len(ok) >= 2:
        x = np.log10(ok.distance_m.values)
        pente, origine = np.polyfit(x, ok.rssi_moy.values, 1)
        n = -pente / 10
        d = np.logspace(np.log10(ok.distance_m.min()), np.log10(ok.distance_m.max()), 50)
        ax[0].plot(d, origine + pente * np.log10(d), "k--", lw=1,
                   label=f"ajustement log-distance (n = {n:.2f})")
        espace_libre = ok.rssi_moy.values[0] - 20 * np.log10(d / ok.distance_m.values[0])
        ax[0].plot(d, espace_libre, ":", color="grey", lw=1, label="espace libre (n = 2)")
        (DOSSIER_TAB / "A_exposant_n.txt").write_text(f"{n:.3f}\n", encoding="utf-8")
        print(f"  Exposant d'affaiblissement estime : n = {n:.2f}")

    ax[0].set_ylabel("Packet RSSI (dBm)")
    ax[1].axhline(-7.5, color="r", ls="--", lw=1, label="limite SF7 (-7,5 dB)")
    ax[1].set_ylabel("SNR (dB)")
    ax[2].set_ylabel("Paquets perdus (%)")
    ax[2].set_ylim(-5, 105)
    ax[2].set_xlabel("Distance émetteur - récepteur (m)")
    for x_ in ax:
        x_.set_xscale("log")
        x_.legend(fontsize=8)
    fig.suptitle("Test A - Influence de la distance")
    fig.tight_layout()
    fig.savefig(DOSSIER_FIG / "A_distance.png")
    plt.close(fig)

    # Dispersion paquet par paquet
    pa = paq[paq.test == "A"]
    if not pa.empty:
        fig, axb = plt.subplots(figsize=(7, 3.5))
        dists = sorted(pa.distance_m.unique())
        axb.boxplot([pa[pa.distance_m == d].packet_rssi for d in dists],
                    tick_labels=[f"{d:g}" for d in dists])
        axb.set_xlabel("Distance (m)")
        axb.set_ylabel("Packet RSSI (dBm)")
        axb.set_title("Test A - Dispersion du RSSI à chaque distance")
        fig.tight_layout()
        fig.savefig(DOSSIER_FIG / "A_dispersion.png")
        plt.close(fig)


def graph_obstacles(res):
    b = res[res.test == "B"].copy()
    if b.empty:
        return
    ref_mask = b.obstacle.str.lower().isin(["aucun", "vue directe", "reference", "référence"])
    ref = b[ref_mask].rssi_moy.mean() if ref_mask.any() else np.nan
    b["attenuation_db"] = ref - b.rssi_moy
    b = b.sort_values("rssi_moy", ascending=False)
    tableau_latex(b, ["obstacle", "distance_m"] + COLS + ["attenuation_db"],
                  ["Obstacle", "Dist. (m)"] + ENTETES + ["Atténuation (dB)"],
                  "Test B : influence des obstacles (atténuation par rapport à la vue directe).",
                  "tab:B", "B_obstacles.tex")

    fig, ax = plt.subplots(1, 2, figsize=(10, 4), gridspec_kw={"width_ratios": [2, 1]})
    b = b.sort_values("attenuation_db")
    noms = [f"{o}  ({r:.0f} dBm)" for o, r in zip(b.obstacle, b.rssi_moy)]
    couleurs = ["tab:green" if m else "tab:blue" for m in ref_mask[b.index]]
    barres = ax[0].barh(noms, b.attenuation_db, xerr=b.rssi_std, color=couleurs, capsize=3)
    ax[0].bar_label(barres, labels=[f"{v:+.1f} dB" for v in b.attenuation_db], padding=8, fontsize=8)
    ax[0].set_xlabel("Atténuation par rapport à la vue directe (dB)")
    ax[0].set_xlim(min(0, b.attenuation_db.min()) - 2, b.attenuation_db.max() * 1.25 + 3)
    ax[0].invert_yaxis()
    barres = ax[1].barh(noms, b.taux_perte_pct, color="tab:red")
    ax[1].bar_label(barres, labels=[f"{v:.0f} %" for v in b.taux_perte_pct], padding=3, fontsize=8)
    ax[1].set_xlabel("Paquets perdus (%)")
    ax[1].set_xlim(0, 110)
    ax[1].invert_yaxis()
    ax[1].set_yticklabels([])
    fig.suptitle("Test B - Influence des obstacles")
    fig.tight_layout()
    fig.savefig(DOSSIER_FIG / "B_obstacles.png")
    plt.close(fig)


def graph_sf(res):
    c = res[res.test == "C"].sort_values("sf")
    if c.empty:
        return
    tableau_latex(c, ["sf", "obstacle"] + COLS, ["SF", "Position"] + ENTETES,
                  "Test C : influence du facteur d'étalement à position fixe.", "tab:C", "C_sf.tex")
    lim_snr = {7: -7.5, 8: -10, 9: -12.5, 10: -15, 11: -17.5, 12: -20}

    fig, ax = plt.subplots(1, 3, figsize=(11, 3.6))
    lab = [f"SF{s}" for s in c.sf]
    ax[0].bar(lab, c.rssi_moy, yerr=c.rssi_std, capsize=3, color="tab:blue")
    ax[0].set_ylabel("Packet RSSI moyen (dBm)")
    ax[0].set_title("Puissance reçue")
    ax[1].bar(lab, c.snr_moy, yerr=c.snr_std, capsize=3, color="tab:orange", label="SNR mesuré")
    ax[1].plot(lab, [lim_snr.get(s, np.nan) for s in c.sf], "r_", ms=25, mew=2,
               label="SNR minimal décodable")
    ax[1].set_ylabel("SNR (dB)")
    ax[1].set_title("Rapport signal/bruit")
    ax[1].legend(fontsize=8)
    ax[2].bar(lab, c.taux_perte_pct, color="tab:red")
    ax[2].set_ylim(0, 100)
    ax[2].set_ylabel("Paquets perdus (%)")
    ax[2].set_title("Fiabilité")
    fig.suptitle("Test C - Influence du spreading factor")
    fig.tight_layout()
    fig.savefig(DOSSIER_FIG / "C_sf.png")
    plt.close(fig)


def graph_synthese(paq, res):
    """Graphique de synthese, tous tests confondus : relation RSSI / SNR / pertes."""
    if paq.empty:
        return
    sensib = {7: -123, 8: -126, 9: -129, 10: -132, 11: -134.5, 12: -137}
    fig, ax = plt.subplots(1, 3, figsize=(13, 4))

    # 1) SNR en fonction du RSSI, paquet par paquet
    for sf, g in paq.groupby("sf"):
        ax[0].scatter(g.packet_rssi, g.snr, s=12, alpha=0.6, label=f"SF{sf}")
    bruit = paq.rssi_bruit.mean()
    ax[0].axvline(bruit, color="grey", ls="--", lw=1, label=f"bruit moyen ({bruit:.0f} dBm)")
    ax[0].set_xlabel("Packet RSSI (dBm)")
    ax[0].set_ylabel("SNR (dB)")
    ax[0].set_title("SNR en fonction de la puissance reçue")
    ax[0].legend(fontsize=8)

    # 2) Taux de perte en fonction du RSSI moyen de chaque point
    for sf, g in res.dropna(subset=["rssi_moy"]).groupby("sf"):
        l = ax[1].scatter(g.rssi_moy, g.taux_perte_pct, s=30, label=f"SF{sf}")
        if sf in sensib:
            ax[1].axvline(sensib[sf], color=l.get_facecolor()[0], ls=":", lw=1)
    ax[1].set_xlabel("Packet RSSI moyen du point (dBm)")
    ax[1].set_ylabel("Paquets perdus (%)")
    ax[1].set_ylim(-5, 105)
    ax[1].set_title("Pertes en fonction du RSSI\n(pointillés : sensibilité théorique)")
    ax[1].legend(fontsize=8)

    # 3) Fluctuations : ecart de chaque paquet au RSSI moyen de son point
    ecart = paq.packet_rssi - paq.groupby("fichier").packet_rssi.transform("mean")
    ax[2].hist(ecart, bins=range(int(ecart.min()) - 1, int(ecart.max()) + 2), color="tab:purple",
               edgecolor="white")
    ax[2].set_xlabel("Écart au RSSI moyen du point (dB)")
    ax[2].set_ylabel("Nombre de paquets")
    ax[2].set_title(f"Fluctuations du RSSI (σ = {ecart.std():.1f} dB)")

    fig.tight_layout()
    fig.savefig(DOSSIER_FIG / "synthese.png")
    plt.close(fig)


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="ne pas recuperer les fichiers sur le RPi")
    ap.add_argument("--racine", help="dossier de travail alternatif (pour les essais)")
    args = ap.parse_args()

    global DOSSIER_MESURES, DOSSIER_FIG, DOSSIER_TAB
    if args.racine:
        r = Path(args.racine)
        DOSSIER_MESURES, DOSSIER_FIG, DOSSIER_TAB = r / "mesures", r / "figures", r / "tableaux"

    if not args.local:
        rapatrier()
    DOSSIER_FIG.mkdir(parents=True, exist_ok=True)
    DOSSIER_TAB.mkdir(parents=True, exist_ok=True)
    style()

    paq, res = charger_tout()
    paq.to_csv(DOSSIER_MESURES / "paquets.csv", index=False)
    res.to_csv(DOSSIER_MESURES / "resume.csv", index=False)

    pd.set_option("display.width", 200)
    print("\nResume par point de mesure :")
    print(res[["fichier", "recus", "attendus", "taux_perte_pct", "crc_err", "etrangers",
               "rssi_moy", "snr_moy"]].round(1).to_string(index=False))

    graph_distance(paq, res)
    graph_obstacles(res)
    graph_sf(res)
    graph_synthese(paq, res)
    print(f"\nCSV      -> {DOSSIER_MESURES}")
    print(f"Figures  -> {DOSSIER_FIG}")
    print(f"Tableaux -> {DOSSIER_TAB}")


if __name__ == "__main__":
    main()
