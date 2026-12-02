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

Called from pipeline.process():
    trials, levels, slopes = amplitude.compute(epochs, events, peaks)
    amplitude.save(subject, trials, levels, slopes)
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


def trial_amplitudes(epochs, events):
    """Measure N1, P2 and N1–P2 window means on every kept epoch.

    Inputs
        epochs : mne.Epochs from make_epochs (kept trials only).
        events : numpy array from get_events (all codes), used to number the tones in order.

    Output
        pandas DataFrame, one row per kept trial x ERP channel, with columns
        tone_number (1 = first tone played, counting dropped ones too; use it to match rows of
        PsychoPy's own data file), time_s (seconds from the start of the recording), condition,
        level, channel, n1_mean_uv, p2_mean_uv, n1p2_mean_uv (= p2 − n1).
    """
    levels = loudness_levels()
    code_to_cond = {v: k for k, v in epochs.event_id.items()}
    chans = [c for c in cfg.ERP_CHANNELS if c in epochs.ch_names]
    data = epochs.get_data(picks=chans) * 1e6                       # trials x channels x times, µV
    t = epochs.times
    n1 = data[:, :, (t >= cfg.N1_WINDOW[0]) & (t <= cfg.N1_WINDOW[1])].mean(axis=2)
    p2 = data[:, :, (t >= cfg.P2_WINDOW[0]) & (t <= cfg.P2_WINDOW[1])].mean(axis=2)

    tone_samples = np.sort(events[np.isin(events[:, 2], list(cfg.EVENT_ID.values())), 0])
    sf = epochs.info["sfreq"]
    rows = []
    for i, (sample, _, code) in enumerate(epochs.events):
        cond = code_to_cond[code]
        for j, ch in enumerate(chans):
            rows.append(dict(tone_number=int(np.searchsorted(tone_samples, sample)) + 1,
                             time_s=round(sample / sf, 3),        # EDF recordings start at sample 0
                             condition=cond, level=levels.get(cond, np.nan), channel=ch,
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


def compute(epochs, events, peaks):
    """All three amplitude measures for one participant.

    Inputs
        epochs, events, peaks : from make_epochs, get_events and measure_erps.

    Outputs
        trials, levels, slopes_df : DataFrames from trial_amplitudes, level_summary and slopes.
    """
    trials = trial_amplitudes(epochs, events)
    levels = level_summary(trials, peaks)
    return trials, levels, slopes(trials, levels)


def save(subject, trials, levels, slopes_df):
    """Write the amplitude results for one participant.

    Inputs
        subject : str. The recording's name (EDF file name without .edf).
        trials, levels, slopes_df : from compute.

    Output
        Path of OUT_DIR/amplitude/<subject>.json (read by make_dashboard.py). Also writes
        <subject>_trial_amplitudes.csv, <subject>_level_amplitudes.csv and
        <subject>_amplitude_slopes.csv to OUT_DIR/amplitude/ for the analysis team.
    """
    out = cfg.OUT_DIR / "amplitude"
    out.mkdir(parents=True, exist_ok=True)
    trials.to_csv(out / f"{subject}_trial_amplitudes.csv", index=False)
    levels.to_csv(out / f"{subject}_level_amplitudes.csv", index=False)
    slopes_df.to_csv(out / f"{subject}_amplitude_slopes.csv", index=False)

    def records(df):
        return df.replace({np.nan: None}).to_dict(orient="records")

    data = {
        "subject": subject,
        "level_values": loudness_levels(),
        "level_unit": getattr(cfg, "LOUDNESS_UNIT", "step"),
        # compact per-channel columns, so the page can draw every trial
        "trials": {ch: {k: d[k].tolist() for k in ("tone_number", "condition", "level",
                                                     "n1_mean_uv", "p2_mean_uv", "n1p2_mean_uv")}
                   for ch, d in trials.groupby("channel")},
        "levels": records(levels),
        "slopes": records(slopes_df),
    }
    path = out / f"{subject}.json"
    path.write_text(json.dumps(data))
    return path
