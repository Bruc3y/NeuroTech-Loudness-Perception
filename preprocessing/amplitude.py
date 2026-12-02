"""N1–P2 amplitude measures for each participant.

Three measures (see the research notes in CLAUDE.md for why):
  1. PER TRIAL:  mean voltage in the N1 window and in the P2 window on every kept epoch,
                 and N1–P2 = P2 mean − N1 mean. Window means (not peaks) because single-trial
                 peaks are biased by noise and by trial-to-trial latency jitter.
  2. PER LEVEL:  for each loudness level, (a) the average of the per-trial N1–P2 values and
                 (b) the classic N1–P2 PEAK-TO-PEAK measured on the averaged ERP
                 (P2 peak − N1 peak), comparable with published loudness (LDAEP) studies.
  3. PER PARTICIPANT: the loudness slope, i.e. how much N1–P2 grows per loudness step,
                 from a trial-level regression (amplitude ~ level + tone_number, to absorb
                 habituation), with a permutation p-value. This p-value is about THIS
                 participant only; group conclusions come from make_dashboard.py.

  4. PER PICTURE CATEGORY: measures 2 and 3 again within each category (pleasant, neutral,
                 unpleasant), from the category each tone epoch carries in epochs.metadata.

Main measure, fixed in advance: the average of MAIN_CHANNELS (C3 and C4, the closest sites to Cz on
a DSI-7), added as one more channel "C3/C4". The single channels are secondary.

Called from pipeline.process():
    trials, levels, slopes, by_cat = amplitude.compute(epochs, events, peaks)
    amplitude.save(subject, trials, levels, slopes, by_cat)
"""
import json

import numpy as np
import pandas as pd

import config as cfg


def loudness_levels():
    """Loudness value for each condition, e.g. {"tone_1": 1, ..., "tone_6": 6} or dB values.

    Inputs
        none (reads LOUDNESS_LEVELS from config.py; if missing, tones are numbered 1, 2, 3 ...
        in EVENT_ID order, which assumes EVENT_ID is ordered quiet -> loud).

    Output
        dict {condition: number}.
    """
    default = {c: i + 1 for i, c in enumerate(cfg.EVENT_ID)}
    return dict(getattr(cfg, "LOUDNESS_LEVELS", default))


def main_channels(available):
    """MAIN_CHANNELS that are present (a channel dropped as bad is left out), in config order."""
    return [c for c in getattr(cfg, "MAIN_CHANNELS", []) if c in available]


def main_channel_peaks(epochs):
    """N1 and P2 peaks on the averaged ERP of the main-channel average (e.g. "C3/C4"), per tone.

    Inputs
        epochs : mne.Epochs from make_epochs.

    Output
        pandas DataFrame in the peak_table format (condition, channel, component, peak_uv), so
        level_summary can give "C3/C4" a peak-to-peak value like the single channels. Same rules as
        pipeline.peak_table: NaN if the window never goes below 0 (N1) / above 0 (P2).
        Empty if fewer than two main channels are present.
    """
    main = main_channels(epochs.ch_names)
    if len(main) < 2:
        return pd.DataFrame()
    t, rows = epochs.times, []
    for cond in epochs.event_id:
        if not len(epochs[cond]):
            continue
        signal = epochs[cond].average(picks=main).data.mean(axis=0)
        for comp, (t0, t1) in [("N1", cfg.N1_WINDOW), ("P2", cfg.P2_WINDOW)]:
            y = signal[(t >= t0) & (t <= t1)]
            i = np.argmin(y) if comp == "N1" else np.argmax(y)
            has_peak = y[i] < 0 if comp == "N1" else y[i] > 0
            rows.append(dict(condition=cond, channel="/".join(main), component=comp,
                             peak_uv=round(y[i] * 1e6, 2) if has_peak else np.nan))
    return pd.DataFrame(rows)


def trial_amplitudes(epochs, events):
    """Measure N1, P2 and N1–P2 window means on every kept epoch.

    Inputs
        epochs : mne.Epochs from make_epochs (kept trials only).
        events : numpy array from get_events (all codes), used to number the tones in order.

    Output
        pandas DataFrame, one row per kept trial x channel (ERP_CHANNELS plus the average of
        MAIN_CHANNELS, e.g. "C3/C4"), with columns
        tone_number (1 = first tone played, counting dropped ones too; use it to match rows of
        PsychoPy's own data file), time_s (seconds from the start of the recording), condition,
        category (picture category, from epochs.metadata; None if unknown),
        level, channel, n1_mean_uv, p2_mean_uv, n1p2_mean_uv (= p2 − n1).
    """
    levels = loudness_levels()
    code_to_cond = {v: k for k, v in epochs.event_id.items()}
    chans = [c for c in cfg.ERP_CHANNELS if c in epochs.ch_names]
    data = epochs.get_data(picks=chans) * 1e6                       # trials x channels x times, µV
    t = epochs.times
    n1 = data[:, :, (t >= cfg.N1_WINDOW[0]) & (t <= cfg.N1_WINDOW[1])].mean(axis=2)
    p2 = data[:, :, (t >= cfg.P2_WINDOW[0]) & (t <= cfg.P2_WINDOW[1])].mean(axis=2)

    # The average of the main channels (e.g. "C3/C4") is added as one more "channel": it is the
    # pre-chosen main measure for the statistics.
    main = main_channels(chans)
    if len(main) > 1:
        idx = [chans.index(c) for c in main]
        n1 = np.column_stack([n1, n1[:, idx].mean(axis=1)])
        p2 = np.column_stack([p2, p2[:, idx].mean(axis=1)])
        chans = chans + ["/".join(main)]

    tone_samples = np.sort(events[np.isin(events[:, 2], list(cfg.EVENT_ID.values())), 0])
    sf = epochs.info["sfreq"]
    meta = epochs.metadata
    cats = meta.category.tolist() if meta is not None and "category" in meta else [None] * len(epochs)
    rows = []
    for i, (sample, _, code) in enumerate(epochs.events):
        cond = code_to_cond[code]
        for j, ch in enumerate(chans):
            rows.append(dict(tone_number=int(np.searchsorted(tone_samples, sample)) + 1,
                             time_s=round(sample / sf, 3),        # EDF recordings start at sample 0
                             condition=cond, category=cats[i], level=levels.get(cond, np.nan), channel=ch,
                             n1_mean_uv=n1[i, j], p2_mean_uv=p2[i, j], n1p2_mean_uv=p2[i, j] - n1[i, j]))
    return pd.DataFrame(rows).round(3)


def level_summary(trials, peaks):
    """N1–P2 per loudness level and channel.

    Inputs
        trials : DataFrame from trial_amplitudes.
        peaks  : DataFrame from measure_erps / peak_table (peaks measured on the averaged ERPs).

    Output
        pandas DataFrame, one row per condition x channel: condition, level, channel, n_trials,
        n1p2_mean_uv (average of per-trial N1–P2 window means = the same measure on the average),
        n1p2_mean_sd_uv (trial-to-trial SD), n1p2_peak_to_peak_uv (P2 peak − N1 peak on the
        averaged ERP; NaN if either peak is missing).
    """
    g = trials.groupby(["condition", "channel"])
    out = g.agg(level=("level", "first"), n_trials=("n1p2_mean_uv", "size"),
                n1p2_mean_uv=("n1p2_mean_uv", "mean"), n1p2_mean_sd_uv=("n1p2_mean_uv", "std")).reset_index()
    pk = peaks.pivot_table(index=["condition", "channel"], columns="component", values="peak_uv").reset_index()
    if {"N1", "P2"} <= set(pk.columns):
        pk["n1p2_peak_to_peak_uv"] = pk["P2"] - pk["N1"]
        out = out.merge(pk[["condition", "channel", "n1p2_peak_to_peak_uv"]], on=["condition", "channel"], how="left")
    else:
        out["n1p2_peak_to_peak_uv"] = np.nan
    return out.sort_values(["channel", "level"]).round(3).reset_index(drop=True)


def _slope_with_order(y, level, order):
    """Least-squares slope of y on level, with tone order as a second predictor (habituation)."""
    X = np.column_stack([np.ones_like(level), level - level.mean(), order - order.mean()])
    return np.linalg.lstsq(X, y, rcond=None)[0][1]


def slopes(trials, levels_df, n_perm=None, seed=97):
    """Loudness slope per channel and measure, with a within-participant permutation test.

    Inputs
        trials    : DataFrame from trial_amplitudes.
        levels_df : DataFrame from level_summary.
        n_perm    : number of permutations (default config.N_PERMUTATIONS or 2000).
        seed      : random seed, so results are reproducible.

    Output
        pandas DataFrame, one row per channel x measure (n1_mean_uv, p2_mean_uv, n1p2_mean_uv):
        slope_per_level (µV per loudness unit, from the trial-level regression),
        p_perm (two-sided permutation p: loudness labels shuffled across this participant's trials,
        tone order kept), n_trials, n_levels, and slope_peak_to_peak (descriptive slope of the
        averaged-ERP N1–P2 peak-to-peak across levels, only for measure n1p2_mean_uv).
    """
    n_perm = n_perm or getattr(cfg, "N_PERMUTATIONS", 2000)
    rng = np.random.default_rng(seed)
    rows = []
    for ch, d in trials.groupby("channel"):
        d = d.dropna(subset=["level"])
        level = d.level.to_numpy(float)
        order = d.tone_number.to_numpy(float)
        if len(np.unique(level)) < 2:
            continue
        perms = [rng.permutation(level) for _ in range(n_perm)]
        lv = levels_df[(levels_df.channel == ch)].dropna(subset=["n1p2_peak_to_peak_uv"])
        for measure in ("n1_mean_uv", "p2_mean_uv", "n1p2_mean_uv"):
            y = d[measure].to_numpy(float)
            b = _slope_with_order(y, level, order)
            null = np.array([_slope_with_order(y, pl, order) for pl in perms])
            p = (np.sum(np.abs(null) >= abs(b)) + 1) / (n_perm + 1)
            ptp = (np.polyfit(lv.level, lv.n1p2_peak_to_peak_uv, 1)[0]
                   if measure == "n1p2_mean_uv" and len(lv) >= 2 else np.nan)
            rows.append(dict(channel=ch, measure=measure, slope_per_level=b, p_perm=p,
                             n_trials=len(d), n_levels=int(len(np.unique(level))), slope_peak_to_peak=ptp))
    return pd.DataFrame(rows).round(4)


def category_summary(trials):
    """N1–P2 per tone level and loudness slope, within each picture category.

    Inputs
        trials : DataFrame from trial_amplitudes (with a category column).

    Output
        dict with two DataFrames:
          levels : one row per category x condition x channel: category, condition, level, channel,
                   n_trials, n1p2_mean_uv, n1p2_mean_sd_uv
          slopes : as slopes(), one row per category x channel x measure, plus a category column
                   (no peak-to-peak slope: there is no averaged ERP per category x level)
    """
    d = trials.dropna(subset=["category"])
    if d.empty:
        return {"levels": pd.DataFrame(), "slopes": pd.DataFrame()}
    levels = (d.groupby(["category", "condition", "channel"])
               .agg(level=("level", "first"), n_trials=("n1p2_mean_uv", "size"),
                    n1p2_mean_uv=("n1p2_mean_uv", "mean"), n1p2_mean_sd_uv=("n1p2_mean_uv", "std"))
               .reset_index().sort_values(["category", "channel", "level"]).round(3).reset_index(drop=True))
    no_ptp = pd.DataFrame(columns=["channel", "level", "n1p2_peak_to_peak_uv"])
    parts = [slopes(g, no_ptp).assign(category=cat) for cat, g in d.groupby("category")]
    parts = [x for x in parts if not x.empty]
    slopes_df = (pd.concat(parts, ignore_index=True).drop(columns="slope_peak_to_peak")
                 if parts else pd.DataFrame())
    return {"levels": levels, "slopes": slopes_df}


def compute(epochs, events, peaks):
    """All amplitude measures for one participant.

    Inputs
        epochs, events, peaks : from make_epochs, get_events and measure_erps.

    Outputs
        trials, levels, slopes_df : DataFrames from trial_amplitudes, level_summary and slopes.
        by_cat : dict from category_summary.
    """
    trials = trial_amplitudes(epochs, events)
    levels = level_summary(trials, pd.concat([peaks, main_channel_peaks(epochs)], ignore_index=True))
    return trials, levels, slopes(trials, levels), category_summary(trials)


def save(subject, trials, levels, slopes_df, by_cat=None):
    """Write the amplitude results for one participant.

    Inputs
        subject : str. The recording's name (EDF file name without .edf).
        trials, levels, slopes_df, by_cat : from compute.

    Output
        Path of OUT_DIR/amplitude/<subject>.json (read by make_dashboard.py). Also writes
        <subject>_trial_amplitudes.csv, <subject>_level_amplitudes.csv and
        <subject>_amplitude_slopes.csv, <subject>_category_amplitudes.csv and
        <subject>_category_slopes.csv to OUT_DIR/amplitude/ for the analysis team.
    """
    out = cfg.OUT_DIR / "amplitude"
    out.mkdir(parents=True, exist_ok=True)
    trials.to_csv(out / f"{subject}_trial_amplitudes.csv", index=False)
    levels.to_csv(out / f"{subject}_level_amplitudes.csv", index=False)
    slopes_df.to_csv(out / f"{subject}_amplitude_slopes.csv", index=False)
    by_cat = by_cat or {"levels": pd.DataFrame(), "slopes": pd.DataFrame()}
    by_cat["levels"].to_csv(out / f"{subject}_category_amplitudes.csv", index=False)
    by_cat["slopes"].to_csv(out / f"{subject}_category_slopes.csv", index=False)

    def records(df):
        return df.replace({np.nan: None}).to_dict(orient="records")

    data = {
        "subject": subject,
        "level_values": loudness_levels(),
        "level_unit": getattr(cfg, "LOUDNESS_UNIT", "step"),
        # compact per-channel columns, so the page can draw every trial
        "trials": {ch: {k: d[k].tolist() for k in ("tone_number", "condition", "category", "level",
                                                     "n1_mean_uv", "p2_mean_uv", "n1p2_mean_uv")}
                   for ch, d in trials.groupby("channel")},
        "levels": records(levels),
        "slopes": records(slopes_df),
        "category_levels": records(by_cat["levels"]),
        "category_slopes": records(by_cat["slopes"]),
    }
    path = out / f"{subject}.json"
    path.write_text(json.dumps(data))
    return path
