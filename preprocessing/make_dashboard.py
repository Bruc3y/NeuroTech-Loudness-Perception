"""Bundle every participant's results and the grand averages into dashboard/data.js.

Run AFTER pipeline.py, from preprocessing/ with the venv active:
    python make_dashboard.py

Then open dashboard/index.html (or web/index.html) in a browser.

Reads   OUT_DIR/dashboard_data/<participant>.json   (written by pipeline.py)
        OUT_DIR/<participant>-ave.fif               (written by pipeline.py)
        OUT_DIR/run_summary.csv                     (written by pipeline.py)
        OUT_DIR/amplitude/<participant>.json        (written by pipeline.py via amplitude.py)
Writes  SHARED_DATA_JS (default <repo>/shared/eeg_data.js), one line: window.EEG_DATA = {...};
        Both web pages load this same file. Also writes the group amplitude tables to
        OUT_DIR/grand_average/ (all_participants_trial_amplitudes.csv, ..._amplitude_slopes.csv,
        group_amplitude_slopes.csv).
        + the grand-average files from grand_average.py (CSV/FIF) in OUT_DIR/grand_average/
"""
import json
from datetime import datetime

import numpy as np
import pandas as pd
from scipy import stats

import config as cfg
import grand_average as ga
from pipeline import peak_table, settings_dict


def uv(x):
    """Volts -> microvolts, rounded, as a plain list for JSON."""
    return np.round(np.asarray(x) * 1e6, 2).tolist()


def evoked_to_dict(ev):
    """One ERP -> {channel: [µV ...]} for the page."""
    return {c: uv(ev.data[i]) for i, c in enumerate(ev.ch_names)}


def overview_data():
    """Everything the Overview tab shows, built from the grand averages.

    Inputs
        none (reads OUT_DIR via grand_average.compute and run_summary.csv).

    Output
        dict with: run summary rows, grand ERPs per level, each participant's pooled ERP,
        the loudness trend per participant, grand and per-participant peak tables.
    """
    results = ga.compute()
    ga.main(results)                                         # also refresh the CSV/FIF files
    levels, grand, counts, all_peaks = results
    tones = [c for c in cfg.EVENT_ID if c in grand]
    main_ch = [c for c in ("C3", "C4") if c in grand["all_tones"].ch_names]

    # Loudness trend: each participant's mean amplitude per tone, averaged over C3/C4
    sub = all_peaks[(all_peaks.level == "tone") & all_peaks.channel.isin(main_ch)]
    trend = {}
    for comp in ("N1", "P2"):
        d = sub[sub.component == comp].groupby(["participant", "condition"]).mean_uv.mean()
        trend[comp] = {p: [round(float(d.get((p, t), np.nan)), 2) if (p, t) in d.index else None for t in tones]
                       for p in sub.participant.unique()}

    summary_path = cfg.OUT_DIR / "run_summary.csv"
    summary = pd.read_csv(summary_path, dtype=str).fillna("").to_dict(orient="records") if summary_path.exists() else []

    first = next(iter(grand.values()))
    return {
        "t": np.round(first.times * 1000, 1).tolist(),
        "tones": tones,
        "groups": {g: m for g, m in cfg.TONE_GROUPS.items() if g in grand},
        "categories": [c for c in getattr(cfg, "CATEGORY_CODES", {}) if c in grand],
        "trend_channels": main_ch,
        "summary": summary,
        "grand": {name: {"n": int(ev.nave), "n_per_channel": counts[name], "data": evoked_to_dict(ev)}
                  for name, ev in grand.items()},
        "pooled_by_participant": {p: evoked_to_dict(ev) for p, ev in levels["all_tones"].items()},
        "category_by_participant": {c: {p: evoked_to_dict(ev) for p, ev in levels[c].items()}
                                    for c in getattr(cfg, "CATEGORY_CODES", {}) if c in levels},
        "trend": trend,
        "grand_peaks": peak_table(grand).rename(columns={"n_epochs": "n_participants"})
                                        .replace({np.nan: None}).to_dict(orient="records"),
        "min_epochs": ga.MIN_EPOCHS,
    }


def amplitude_overview(participants):
    """Group-level N1–P2 amplitude results, from every participant's amplitude.py output.

    Inputs
        participants : list of participant dicts (each with an "amplitude" entry, may be None).

    Output
        dict with: per-participant slopes, the group test of the slopes (one-sample t-test
        against 0 across participants; needs 3+ participants), and per-level N1–P2 values per
        participant and averaged. None if no participant has amplitude data.
        Also saves the combined CSV tables to OUT_DIR/grand_average/.
    """
    amp = [p["amplitude"] for p in participants if p.get("amplitude")]
    if not amp:
        return None
    out_dir = cfg.OUT_DIR / "grand_average"
    out_dir.mkdir(parents=True, exist_ok=True)
    folder = cfg.OUT_DIR / "amplitude"
    pd.concat([pd.read_csv(f).assign(participant=f.name.removesuffix("_trial_amplitudes.csv"))
               for f in sorted(folder.glob("*_trial_amplitudes.csv"))]).to_csv(
        out_dir / "all_participants_trial_amplitudes.csv", index=False)
    slopes = pd.DataFrame([dict(participant=a["subject"], **s) for a in amp for s in a["slopes"]])
    levels = pd.DataFrame([dict(participant=a["subject"], **lv) for a in amp for lv in a["levels"]])
    slopes.to_csv(out_dir / "all_participants_amplitude_slopes.csv", index=False)

    group = []
    for (ch, measure), d in slopes.groupby(["channel", "measure"]):
        v = d.slope_per_level.dropna().to_numpy()
        t, p = stats.ttest_1samp(v, 0) if len(v) >= 3 else (np.nan, np.nan)
        group.append(dict(channel=ch, measure=measure, n_participants=len(v), mean_slope=v.mean(),
                          sd_slope=v.std(ddof=1) if len(v) > 1 else np.nan, t=t, p=p,
                          n_significant_individually=int((d.p_perm < 0.05).sum())))
    group = pd.DataFrame(group).round(4)
    group.to_csv(out_dir / "group_amplitude_slopes.csv", index=False)

    conds = [c for c in cfg.EVENT_ID if c in set(levels.condition)]
    by_p = {}
    for (p, ch), d in levels.groupby(["participant", "channel"]):
        d = d.set_index("condition")
        by_p.setdefault(ch, {})[p] = {k: [None if pd.isna(d[k].get(c, np.nan)) else round(float(d[k][c]), 3) for c in conds]
                                       for k in ("n1p2_mean_uv", "n1p2_peak_to_peak_uv")}
    return {
        "categories": category_overview(amp, conds),
        "conditions": conds,
        "level_values": [amp[0]["level_values"].get(c) for c in conds],
        "level_unit": amp[0]["level_unit"],
        "slopes": slopes.replace({np.nan: None}).to_dict(orient="records"),
        "group": group.replace({np.nan: None}).to_dict(orient="records"),
        "levels_by_participant": by_p,
    }


def category_overview(amp, conds):
    """Group-level N1–P2 results within each picture category.

    Inputs
        amp   : list of amplitude.py outputs (one per participant).
        conds : tone conditions in order (e.g. ["70dB", ..., "90dB"]).

    Output
        dict with: levels_by_participant {category: {channel: {participant: [N1–P2 per tone]}}},
        group (one row per category x channel: participants, mean N1–P2 over all tones, mean slope,
        SD, t and p of a one-sample t-test of the slopes against 0, needs 3+ participants).
        None if no participant has category data. Also saves group_category_slopes.csv.
    """
    levels = pd.DataFrame([dict(participant=a["subject"], **r) for a in amp for r in a.get("category_levels", [])])
    slopes = pd.DataFrame([dict(participant=a["subject"], **r) for a in amp for r in a.get("category_slopes", [])])
    if levels.empty:
        return None
    by_p = {}
    for (cat, ch, p), d in levels.groupby(["category", "channel", "participant"]):
        d = d.set_index("condition").n1p2_mean_uv
        by_p.setdefault(cat, {}).setdefault(ch, {})[p] = [None if c not in d.index else round(float(d[c]), 3) for c in conds]

    group = []
    n1p2 = slopes[slopes.measure == "n1p2_mean_uv"] if not slopes.empty else slopes
    for (cat, ch), d in levels.groupby(["category", "channel"]):
        per_p = d.groupby("participant").apply(lambda x: np.average(x.n1p2_mean_uv, weights=x.n_trials))
        v = (n1p2[(n1p2.category == cat) & (n1p2.channel == ch)].slope_per_level.dropna().to_numpy()
             if not n1p2.empty else np.array([]))
        t, pval = stats.ttest_1samp(v, 0) if len(v) >= 3 else (np.nan, np.nan)
        group.append(dict(category=cat, channel=ch, n_participants=int(per_p.size),
                          n_trials=int(d.n_trials.sum()), mean_n1p2_uv=per_p.mean(),
                          mean_slope=v.mean() if len(v) else np.nan,
                          sd_slope=v.std(ddof=1) if len(v) > 1 else np.nan, t=t, p=pval))
    group = pd.DataFrame(group).round(4)
    group.to_csv(cfg.OUT_DIR / "grand_average" / "group_category_slopes.csv", index=False)
    order = [c for c in getattr(cfg, "CATEGORY_CODES", {}) if c in by_p]
    return {"categories": order, "levels_by_participant": by_p,
            "group": group.replace({np.nan: None}).to_dict(orient="records")}


def main():
    files = sorted((cfg.OUT_DIR / "dashboard_data").glob("*.json"))
    if not files:
        raise SystemExit(f"No participant data in {cfg.OUT_DIR / 'dashboard_data'}. Run pipeline.py first.")
    participants = [json.loads(f.read_text()) for f in files]
    for p in participants:                                   # attach amplitude.py results, if present
        amp_file = cfg.OUT_DIR / "amplitude" / f"{p['subject']}.json"
        p["amplitude"] = json.loads(amp_file.read_text()) if amp_file.exists() else None
    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "settings": settings_dict(),
        "windows": {"N1": [w * 1000 for w in cfg.N1_WINDOW], "P2": [w * 1000 for w in cfg.P2_WINDOW]},
        "erp_channels": cfg.ERP_CHANNELS,
        "overview": {**overview_data(), "amplitude": amplitude_overview(participants)},
        "participants": participants,
    }
    out = cfg.SHARED_DATA_JS
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("window.EEG_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n")
    print(f"\nDashboard data for {len(participants)} participant(s) written to {out} "
          f"({out.stat().st_size / 1e6:.1f} MB)")
    print(f"Open {cfg.DASHBOARD_DIR / 'index.html'} (or web/index.html) in a browser.")


if __name__ == "__main__":
    main()
