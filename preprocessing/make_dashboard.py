"""
Description: 
    Bundles every participant's results and the grand averages into dashboard/data.js

    Run AFTER pipeline.py, from preprocessing. with the venv active: 
        python make_dashboard.py
    
    Then open dashboard/index.html in a browser. 

Reads
    OUT_DIR/dashboard_data/<participant>.json   (written by pipeline.py)
    OUT_DIR/<participant>-ave.fif               (written by pipeline.py)
    OUT_DIR/run_summary.csv                     (written by pipeline.py)

Writes
    DASHBOARD_DIR/data.js   one line: window.EEG_DATA = {...};
    + the grand-average files from grand_average.py (CSV/ FIF) in OUT_DIR/grand_average/
"""

import json
from datetime import datetime

import numpy as np
import pandas as pd

import config as cfg
import grand_average as ga
from pipeline import peak_table, settings_dict

def uv(x): 
    """
    Descripition: 
        Converts volts into microvolts, rounded, as a plain list for JSOn. 
    """

    return np.round(np.asarray(x) * 1e6, 2).tolist()

def evoked_to_dict(ev): 
    """
    Description: 
        Formats one ERP into {channel: [uV ...]} for the page. 
    """

    return {c: uv(ev.data[i]) for i, c in enumerate(ev.ch_names)}

def overview_data():
    """
    Description: 
        Everything the Overview tag shows, built from the grand averages

    Input: 
        none (reads OUT_DIR via grand_average.compute and run_summary.csv)

    Output: 
        dict with: run summary rows, grand ERPs per level, each participant's pooled ERP, 
        the loudness trend per participant, grand and per-participant peak tables. 
    """

    results = ga.compute()
    ga.main(results)
    levels, grand, counts, all_peaks = results
    tones = [c for c in cfg.EVENT_ID if c in grand]
    main_ch = [c for c in ("C3", "C4") if c in grand["all_tones"].ch_names]

    #Loudness trend: each participant's mean amplitude per tone, averaged over C3/ C4
    sub = all_peaks[(all_peaks.level == "tone") & all_peaks.channel.isin(main_ch)]
    trend = {}
    for comp in ("N1", "P2"): 
        d = sub[sub.component == comp].groupby(["participant", "condition"]).mean_uv.mean()
        trend[comp] = {p: [round(float(d.get((p, t), np.nan)), 2 ) if (p, t) in d.index else None for t in tones]
                       for p in sub.participant.unique()}

    summary_path = cfg.OUT_DIR / "run_summary.csv"
    summary = pd.read_csv(summary_path, dtype = str).fillna("").to_dict(orient="records") if summary_path.exists() else[]

    first = next(iter(grand.values()))

    return{
        "t": np.round(first.times * 1000, 1).tolist(),
        "tones": tones,
        "groups": {g: m for g, m in cfg.TONE_GROUPS.items() if g in grand},
        "trend_channels": main_ch,
        "summary": summary,
        "grand": {name: {"n": int(ev.nave), "n_per_channel": counts[name], "data": evoked_to_dict(ev)}
                  for name, ev in grand.items()},
        "pooled_by_participant": {p: evoked_to_dict(ev) for p, ev in levels["all_tones"].items()},
        "trend": trend,
        "grand_peaks": peak_table(grand).rename(columns={"n_epochs": "n_participants"})
                                        .replace({np.nan: None}).to_dict(orient="records"),
        "min_epochs": ga.MIN_EPOCHS,
    }

def main():
    files = sorted((cfg.OUT_DIR / "dashboard_data").glob("*.json"))

    if not files: 
        raise SystemExit(f"No participant data in {cfg.OUT_DIR / 'dashboard_data'}. Run pipeline.py first.")
    participants = [json.loads(f.read_text()) for f in files]

    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "settings": settings_dict(),
        "windows": {"N1": [w * 1000 for w in cfg.N1_WINDOW], "P2": [w * 1000 for w in cfg.P2_WINDOW]},
        "erp_channels": cfg.ERP_CHANNELS,
        "overview": overview_data(),
        "participants": participants,
    }

    cfg.DASHBOARD_DIR.mkdir(parents = True, exist_ok = True)
    out = cfg.DASHBOARD_DIR / "data.js"
    out.write_text("window.EEG_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n")

    print(f"\nDashboard data for {len(participants)} participant(s) written to {out} "
          f"({out.stat().st_size / 1e6:.1f} MB)")
    print(f"Open {cfg.DASHBOARD_DIR / 'index.html'} in a browser.")

if __name__ == "__main__":
    main()