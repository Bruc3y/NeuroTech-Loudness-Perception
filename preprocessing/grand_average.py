"""
Description: 
    Combine every participant's ERPs into one result per tone, tone group and overall. 
    Run AFTER pipeline.py from preprocessing/ with the vent active: 
        python grand_average.py

    Reads   OUT_DIR/<participant>-ave.fif (written by pipeline.py, one per recording)
    Writes  OUT_DIR/<grand_average/             
                grand_<level>-ave.fif           Each grand-average ERP (MNE format)
                grand_<level>_erp.csv           Each grand-average ERP as a table (time x channel, uV)
                grand_n1p2_peaks.csv            N1/ P2 measured on the grand averages
                all_participants_n1p2_peaks.csv every participant's N1/P2, one table (for statistics)
     
"""

import warnings

import mne 
import numpy as np
import pandas as pd

import config as cfg
from pipeline import peak_table

mne.set_log_level("ERROR")
MIN_EPOCHS = 10 #a participant's tone is left out if it was feaer clean epochs than this

def load_participants():
    """
    Description: 
        Read every participant's saved ERPs. 

    Input: 
        none (reads OUT_DIR/*-ave.fif)

    Output: 
        dicst {participant: {condition: mne.Evoked}}
    """

    return {f.name.removesuffix("-ave.fif"): {ev.comment: ev for ev in mne.read_evokeds(f)}
            for f in sorted(cfg.OUT_DIR.glob("*-ave.fif"))}

def combine(evokeds):
    """
    Description: 
        Average several ERPs from ONE participant into one, weighted by trial count. 

    Input: 
        evokeds: list of mne.Evoked (same participant, same channels), e.g. 70dB...80dB
    
    Output; 
        mne.Evoked, or None if the list is empty
    """
    return mne.combine_evoked(evokeds, weights = "nave") if evokeds else None

def average_across(evokeds, comment, chans = None): 
    """
    Description: 
        Average ERPs ACROSS participants, each participant counting equally. 
        Channels dropped as bad for some participants are averaged over the participants who have them, so one participant's bad P4 
        doesn't remove P4 for everyone. 

    Input: 
        evokeds: list of mne.Evoked, one per participant
        comment: str. Name for the result 
        chans:   list of str, optional. The channels (and their order) of the result. compute() passes the same 
                 list for every level, so all grand averages share one channel list and can be saved in one 
                 file. A channel no participant has at this level stays in, as NaN with 0 participants. 
                 Default: every channel any of these participants has. 
    
    Output: 
        grand: mne.Evoked. The grand average. grand.name = number of participants. 
        n_per_channel: disct{channel: number of participants contributing}
    """

    if chans is None: 
        chans = []
        for ev in evokeds: 
            chans += [c for c in ev.ch_names if c not in chans]

    times = evokeds[0].times
    stack = np.full((len(evokeds), len(chans), len(times)), np.nan)
    for i, ev in enumerate(evokeds):
        for j, c in enumerate(chans): 
            if c in ev.ch_names: 
                stack[i, j] = ev.data[ev.ch_names.index(c)]

    info = mne.create_info(chans, evokeds[0].info["sfreq"], "eeg")
    with warnings.catch_warnings():     # a channel with no participants at this level averages to NaN on purpose
        warnings.simplefilter("ignore", RuntimeWarning)
        mean = np.nanmean(stack, axis=0)
    grand = mne.EvokedArray(mean, info, tmin = times[0], nave = len(evokeds), comment = comment)
    grand.set_montage(cfg.MONTAGE, on_missing = "ignore")
    return grand, {c: int(np.sum(~np.isnan(stack[:, j, 0]))) for j, c in enumerate(chans)}

def compute():
    """
    Description: 
        Build every level (each tone, each tone group, all tones pooled, each picture category) per participant and averaged. 

    Input: 
        none (reads OUT_DIR/*-ave.fif and TONE_GROUPS from config.py)

    Output: 
        levels:     dict {level: {participant: mne.Evoked}}. Each participant's ERP at each level. 
        grand:      dict {level: mne.Evoked}. The grand averages
        counts:     dict{level: {channel: participants contributing}}
        all_peaks:  DataFrame. Every participant's N1/ P2 at every level (columns as peak_table, 
                    plus 'participant' and 'level' = 'tone', 'group', 'all' or 'category')
    """

    parts = load_participants()

    if not parts: 
        raise SystemExit(f"No *-ave.fif files in {cfg.OUT_DIR}. Run pipeline.py first.")

    levels = {}

    for p, evs in parts.items():
        for cond in cfg.EVENT_ID:
            if cond in evs and evs[cond].nave >= MIN_EPOCHS: 
                levels.setdefault(cond, {})[p] = evs[cond]

        for group, members in cfg.TONE_GROUPS.items():
            ev = combine([evs[c] for c in members if c in evs])
            if ev is not None: 
                levels.setdefault(group, {})[p] = ev

        ev = combine([evs[c] for c in cfg.EVENT_ID if c in evs])
        if ev is not None: 
            levels.setdefault("all_tones", {})[p] = ev

        #Picture categories (all tone levels pooled), saved by pipeline.export in the same -ave.fif
        for cat in getattr(cfg, "CATEGORY_CODES", {}):
            if cat in evs and evs[cat].nave >= MIN_EPOCHS:
                levels.setdefault(cat, {})[p] = evs[cat]

    #One channel list for every level: participants can lack different channels (dropped as bad), and a level
    #can leave a participant out (too few epochs). Without this, a level could lack a channel that the others
    #have, and the dashboard (which reads every channel at every level) would break. A channel with no
    #participants at a level stays in as NaN, with 0 in counts. 
    all_chans = []
    for evs in parts.values(): 
        for ev in evs.values(): 
            all_chans += [c for c in ev.ch_names if c not in all_chans]

    grand, counts, rows = {}, {}, []

    for name, by_p in levels.items():
        grand[name], counts[name] = average_across(list(by_p.values()), name, all_chans)
        kind = ("tone" if name in cfg.EVENT_ID else "all" if name == "all_tones"
                else "category" if name in getattr(cfg, "CATEGORY_CODES", {}) else "group")

        for p, ev in by_p.items():
            t = peak_table({name: ev})
            t.insert(0, "participant", p)
            t.insert(2, "level", kind)
            rows.append(t)

    return levels, grand, counts, pd.concat(rows, ignore_index = True)


def main(results = None): 
    """
    Description: 
        Compute the grand averages (or reuse results from compute()) and save them as files.
    """

    levels, grand, counts, all_peaks = results or compute()

    out = cfg.OUT_DIR / "grand_average"
    out.mkdir(parents=True, exist_ok = True)

    print("Level        participants  trials per participant")

    for name, by_p in levels.items():
        naves = [int(round(ev.nave)) for ev in by_p.values()]
        print(f"{name:<12} {len(by_p):>12}  {min(naves)}-{max(naves)}")

    peak_table(grand).rename(columns={"n_epochs": "n_participants"}).to_csv(out / "grand_n1p2_peaks.csv", index=False)
    all_peaks.to_csv(out / "all_participants_n1p2_peaks.csv", index=False)
    
    # One FIF per level: levels can have different channels (a channel dropped as bad in one
    # recording is missing from a level that only that recording reaches), and one FIF file
    # must hold the same channels in every ERP.
    (out / "grand-ave.fif").unlink(missing_ok=True)  # replaced by the per-level files below
    for name, ev in grand.items():
        mne.write_evokeds(out / f"grand_{name}-ave.fif", ev, overwrite=True)
        ev.to_data_frame().to_csv(out / f"grand_{name}_erp.csv", index=False)
    print(f"\nSaved to {out}/")

if __name__ == "__main__": 
    main()