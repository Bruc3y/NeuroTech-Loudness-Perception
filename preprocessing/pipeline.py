"""
EEG preprocessing pipeline
Input: EEG data (.edf)
Output: clean epochs, N1/ P2 measures and data for dashboard
"""

import json
import re
import traceback
from collections import Counter
from pathlib import Path

import mne
import numpy as np
import pandas as pd

import config as cfg
import amplitude

def load_raw(path):
    """
    Description: 
        Load one EDF recording 

    Inputs: 
        path: str to Path. The .edf file to read

    Output:
        raw: mne.io.Raw. The full recording, loaded into memory (needed for filtering). 
        The trigger channel is read as plain numbers, as it is handled by get_events(). 
    """
    raw = mne.io.read_raw_edf(path, preload=True, stim_channel=None)
    print(raw.info)
    print("Channels:", raw.ch_names)
    print("Sampling rate:", raw.info["sfreq"], "Hz | duration:", round(raw.times[-1], 1), "s")
    return raw

def clean_name(name):
    """
    Description: 
        Strip the EDF label down to the plain electrode name for consistency. 

    Input: 
        name: str. A channel label from the EDF e.g. 'EEG F3-Pz' or "EEG LE-Pz'

    Output:
        str. The plain name ('F3' or 'LE'). Names that don't match are returned unchanged. 
    """
    name = re.sub(r"^EEG\s+", "", name.strip(), flags=re.I)
    return re.sub(r"-(Pz|Ref|REF|LE|A1|A2)$", "", name)

def setup_channels(raw):
    """
    Description: 
        Rename channels, set channel types, switch to a linked-ears reference and add positions.

    Input: 
        raw: mne.io.Raw. Output of load_raw. The DSI-7 file stores every channel relative to Pz, and therefore 
        have all-zero 'Pz' channel and an ear channel 'EEG LE-Pz'.

    Output: 
        raw: mne.io.Raw. The same object, changed in place: 
            - channels renamed to 'F3', 'C4', ...
            - STIM_CHANNEL marked as a trigger, NON_EEG channels marked as not-EEG
            - re-referenced to linked ears (EAR_REF_CHANNEL), which is then removed, leaving the 7 sensors F3, F4, C3, C4, Pz, P3 and P4
            - standard 10-20 head positions attached (MONTAGE)

    Other settings used from config: STIM_CHANNEL, NON_EEG, EAR_REF_CHANNEL, MONTAGE
    Prints a warning if Pz isn't all zeros or if the units look wrong (and rescales uV -> V)
    """
    raw.rename_channels({ch: clean_name(ch) for ch in raw.ch_names})
    types = {ch: "misc" for ch in cfg.NON_EEG if ch in raw.ch_names}
    if cfg.STIM_CHANNEL in raw.ch_names:
        types[cfg.STIM_CHANNEL] = "stim"
    raw.set_channel_types(types)

    #The DSI-7 records every channel against Pz, so Pz is stored as zeros. 
    if cfg.EAR_REF_CHANNEL in raw.ch_names:
        pz_max = np.abs(raw.get_data(picks=["Pz"])).max() if "Pz" in raw.ch_names else 0
        if pz_max > 1e-6:
            print("Warning: Pz is not all zeros; check the reference")
        raw.set_eeg_reference([cfg.EAR_REF_CHANNEL])
        raw.drop_channels([cfg.EAR_REF_CHANNEL])

    raw.set_montage(cfg.MONTAGE, on_missing="warn")
    print("EEG channels:", raw.copy().pick("eeg").ch_names)

    #Sanity check on units: EEG should be 10-50 uV
    sd = raw.get_data(picks="eeg").std()
    print("EEG std:", round(sd * 1e6, 1), "uV")
    if sd > 1e-2:
        print("Warning: values look like uV stored as V. Rescaling by 1e-6")
        raw.apply_function(lambda x: x*1e-6, picks="eeg")
    return raw

def get_events(raw):
    """
    Description: 
        Read the Trigger Hub codes and turn them into an events array. 
        The trigger channel is cleaned in place first: undoing any uV scaling and rounding to whole numbers.
        If there's no trigger channel, EDF annotations are used. 

    Input: 
        raw: mne.io.Raw. Output of setup_channels. 

    Output: 
        events: numpy array, shape (n_events, 3). One row per trigger: 
            [sample number, 0, code] e.g. [1020, 0, 7] = code 7 (85dB) at sample 1020. 
            Includes ALL codes (pictures, tones, prompts...), picks out tones at make_epochs()

    Other settings used from config: STIM_CHANNEL, TRIGGER_DELAY_S (shifts every event later by this many seconds).
    Prints how many times each code occurs. 
    """
    if cfg.STIM_CHANNEL in raw.ch_names:
        trig = raw.get_data(picks=[cfg.STIM_CHANNEL])[0]
        scale = 1e6 if 0 < np.abs(trig).max() < 1e-2 else 1.0 
        raw.apply_function(lambda x: np.round(x*scale), picks=[cfg.STIM_CHANNEL])
        events = mne.find_events(raw, stim_channel=cfg.STIM_CHANNEL, shortest_event=1)

    elif len(raw.annotations):
        events, _ = mne.events_from_annotations(raw)
    else:
        raise ValueError(f"no trigger channel '{cfg.STIM_CHANNEL}' and no annotations in this file")

    if len(events) == 0: 
        raise ValueError(f"trigger channel '{cfg.STIM_CHANNEL}' contains no events")

    events[:, 0] += int(round(cfg.TRIGGER_DELAY_S * raw.info["sfreq"])) 
    codes, counts = np.unique(events[:, 2], return_counts=True)
    print("Event codes found:", dict(zip(codes.tolist(), counts.tolist())))
    return events

def filter_raw(raw):
    """
    Description: 
        Remove mains noise, slow drift and high-frequency noise. 

    Input: 
        raw: mne.io.Raw. Output of setup_channels (with events already read)

    Output: 
        raw: mne.io.Raw. The same object, filtered in place (EEG channels only):
            NOTCH Hz notch, then L_FREQ-H_FREQ Hz band-pass.
        raw_before: mne.io.Raw. An unfiltered copy, kept for the before/ after in the dashboard. 

    Other settings used from config: NOTCH, L_FREQ, H_FREQ
    """
    raw_before = raw.copy()
    raw.notch_filter(cfg.NOTCH, picks="eeg")
    raw.filter(cfg.L_FREQ, cfg.H_FREQ, picks="eeg")
    return raw, raw_before

def manual_bad_channels(subject):
    """
    Description: 
        Helper function for find_bad_channels(). Look up the channels marked bad by hand for one recording. 

    Input: 
        subject: str. The recording's file name without .edf.

    Output: 
        List of str. Channels listed in config.BAD_CHANNELS for this recording, plus any listed under "all". 
        BAD_CHANNELS may also be a plain list, which then applies to every recording. 
    """
    if isinstance(cfg.BAD_CHANNELS, dict):
        return list(cfg.BAD_CHANNELS.get("all", [])) + list(cfg.BAD_CHANNELS.get(subject, []))
    return list(cfg.BAD_CHANNELS)

def find_bad_channels(raw):
    """
    Description: 
        Mark channels that are flat (no contact) or far noisier than the rest. 
        Rules: 
            flat = SD below 0.5 uV; noisy = SD above 5x the median channel; plus any channel listed 
            by hand in BAD_CHANNELS for this recording (see manual_bad_channels)
            Prints the bad channels found. 

    Input: 
        raw: mne.io.Raw. Output of filter_raw.

    Output: 
        raw: mne.io.Raw. The same object with raw.info["bads"] set to the list of bad channel names. 
        The data itself is NOT changed, but rather handle_bads_and_reference() decides it. 
    """
    subject = Path(raw.filenames[0]).stem if raw.filenames and raw.filenames[0] else ""
    sd = raw.get_data(picks="eeg").std(axis=1)
    names = np.array(mne.pick_info(raw.info, mne.pick_types(raw.info, eeg=True)).ch_names)
    flat = names[sd < 0.5e-6]
    noisy = names[sd > 5*np.median(sd)]
    manual = [c for c in manual_bad_channels(subject) if c in names]
    bads = sorted({str(c) for c in (*flat, *noisy, *manual)})
    raw.info["bads"] = bads
    print("Bad channels:", bads or "none")
    return raw

def run_ica(raw):
    """
    Description: 
        Find and remove blink activity with ICA (independent component analysis)
        A component is removed if it correlates more than ICA_EOG_THRESHOLD with the frontal channels in EOG_PROXY 
        (blinks show up most strongly there). Nothing is removed if USE_ICA is False. 
        Prints the removed components. 

    Input: 
        raw: mne.io.Raw. Output of find_bad_channels (bad channels are left out of the ICA fit)

    Output: 
        raw: mne.io.Raw. The same object with blink components removed
        ica: mne.preprocessing.ICA. The fitted ICA; ica.exclude lists the removed components. 
        raw_ica: mne.io.Raw. The 1 Hz high-passed copy ICA was fitted on (used by the check scripts)

    Other settings used from config: ICA_L_FREQ, ICA_N_COMPONENTS, EOG_PROXY, ICA_EOG_THRESHOLD, USE_ICA
    """
    raw_ica = raw.copy().filter(cfg.ICA_L_FREQ, None, picks="eeg")
    ica = mne.preprocessing.ICA(n_components=cfg.ICA_N_COMPONENTS, method="fastica", rng=97, max_iter = "auto")
    ica.fit(raw_ica, picks="eeg")

    proxies = [ch for ch in cfg.EOG_PROXY if ch in raw.ch_names and ch not in raw.info["bads"]]
    if cfg.USE_ICA and proxies: 
        eeg_idx, _ = ica.find_bads_eog(raw_ica, ch_name=proxies, measure="correlation", threshold=cfg.ICA_EOG_THRESHOLD)
        ica.exclude = [int(i) for i in eeg_idx]
    print("ICA components removed:", ica.exclude)
    ica.apply(raw)
    return raw, ica, raw_ica

def handle_bads_and_reference(raw):
    """
    Description: 
        Deal with bad channels and set the final reference. 

    Input: 
        raw: mne.io.Raw. Output of run_ica, with raw.info["bads"] set by find_bad_channels()

    Output: 
        raw: mne.io.Raw. The same object, changed in place: bad channels dropped (or rebuilt from neighbours if 
        INTERPOLATE_BADS is True), then re-referenced to REFERENCE. With REFERENCE=[] the linked-ears reference is kept. 

    Other settings used from config: INTERPOLTE_BADS, REFERENCE
    """
    if raw.info["bads"]:
        if cfg.INTERPOLATE_BADS:
            raw.interpolate_bads(reset_bads = True)
        else:
            print("Bad channels dropped:", raw.info["bads"])
            raw.drop_channels(raw.info["bads"])
    raw.set_eeg_reference(cfg.REFERENCE)
    return raw

def tone_categories(events):
    """
    Description: 
        Find the picture category of every tone: the image code (CATEGORY_CODES) sent before it in the 
        same trial. A tone with no image code since the previous tone gets None.

    Input: 
        events: numpy array from get_events (all codes)

    Output: 
        list of str or None, one per tone event (EVENT_ID codes), in recording order.
    """
    by_code = {v: k for k, v in getattr(cfg, "CATEGORY_CODES", {}).items()}
    tone_codes = set(cfg.EVENT_ID.values())
    out, current = [], None
    for _, _, code in events:
        if code in by_code:
            current = by_code[code]
        elif code in tone_codes:
            out.append(current)
            current = None
    return out

def make_epochs(raw, events):
    """
    Description: 
        Cut a window around every tone, baseline-correct it, and reject artifacts. 
        Prints how many epochs were kept per condition. 

    Input: 
        raw:    mne.io.Raw. Output of handle_bads_and_reference.
        events: numpy array from get_events (all codes; only EVENT_ID codes are used). 

    Output: 
        epochs: mne.Epochs. One epoch per kept tone, TMIN to TMAX seconds around onset, EEG 
        channels only, labelled by condition (e.g. epochs["85dB"]). Epochs whose 
        peak-to-peak amplitude exceeds REJECT_UV on any channel are dropped;
        epochs.drop_log records why. 
        epochs.metadata has one row per epoch: condition, category (picture category, from
        tone_categories) and tone_number (1 = first tone played, counting dropped ones).

    Other settings used from config: EVENT_ID, CATEGORY_CODES, TMIN, TMAX, BASELINE, REJECT_UV

    """
    event_id = {k: v for k, v in cfg.EVENT_ID.items() if v in events[:, 2]}
    tones = events[np.isin(events[:, 2], list(event_id.values()))]
    names = {v: k for k, v in event_id.items()}
    metadata = pd.DataFrame({"condition": [names[c] for c in tones[:, 2]],
                             "category": tone_categories(events),
                             "tone_number": np.arange(1, len(tones) + 1)})
    epochs = mne.Epochs(raw, tones, event_id = event_id, tmin=cfg.TMIN, tmax=cfg.TMAX, metadata = metadata,
                        baseline=cfg.BASELINE, picks = "eeg", reject=dict(eeg=cfg.REJECT_UV * 1e-6), preload=True)
    for cond in event_id: 
        print(f"Condition '{cond}': {len(epochs[cond])} epochs")
    for cat in getattr(cfg, "CATEGORY_CODES", {}):
        print(f"Category '{cat}': {int((epochs.metadata.category == cat).sum())} epochs")
    if metadata.category.isna().any():
        print(f"Warning: {int(metadata.category.isna().sum())} tone(s) have no image code before them")
    return epochs

def category_erps(epochs):
    """
    Description: 
        Average epochs into one ERP per picture category, all tone levels pooled. 

    Input: 
        epochs: mne.Epochs. Output of make_epochs (with metadata). 

    Output: 
        dict {category: mne.Evoked}, comment = category name. Categories with no kept epochs are left out.
    """
    out = {}
    for cat in getattr(cfg, "CATEGORY_CODES", {}):
        sel = np.flatnonzero(epochs.metadata.category.to_numpy() == cat)
        if len(sel):
            ev = epochs[sel].average()
            ev.comment = cat
            out[cat] = ev
    return out

def measure_erps(epochs):
    """
    Description: 
        Average epochs into one ERP per condition and measure N1 and P2. 

    Input: 
        epochs: mne.Epochs. Output of make_epochs. 

    Output: 
        evokeds: dict {condition name: mne.Evoked}. The average ERP for each tone. 
        peaks: pandas DataFrame from peak_table (one row per condition x channel x component). 

    Other settings used from config: ERP_CHANNELS, N1_WINDOW, P2_WINDOW
    """
    evokeds = {cond: epochs[cond].average() for cond in epochs.event_id}
    return evokeds, peak_table(evokeds)

def peak_table(evokeds):
    """
    Description: 
        Measure N1 and P2 in a set of ERPs (also used by grand_average.py)
    
    Input: 
        evokeds: dict {condition name: mne.Evoked}

    Output: 
        pandas DataFrame, now row per condition x channel x component, with columns condition, channel, 
        component ('N1' or 'P2'), peak_latency_ms, peak_uv, mean_uv (averaged over the whole window), 
        and n_epochs (trials averaged). 
        Peak values are NaN if the window never goes below 0 (N1) / above 0 (P2).
    """

    rows = []
    for cond, ev in evokeds.items():
        for ch in [c for c in cfg.ERP_CHANNELS if c in ev.ch_names]:
            signal = ev.data[ev.ch_names.index(ch)]
            for comp, (t0, t1) in [("N1", cfg.N1_WINDOW), ("P2", cfg.P2_WINDOW)]:
                in_win = (ev.times >= t0) & (ev.times <= t1)
                t, y = ev.times[in_win], signal[in_win]
                i = np.argmin(y) if comp == "N1" else np.argmax(y) #N1 = lowest, P2 = highest
                #No real N1 if the window never goes below 0 (or P2 never above 0): record NaN
                has_peak = y[i] < 0 if comp == "N1" else y[i] > 0
                rows.append(dict(condition = cond, channel = ch, component = comp,
                peak_latency_ms = t[i] * 1000 if has_peak else np.nan,
                peak_uv=y[i] * 1e6 if has_peak else np.nan,
                mean_uv=y.mean() * 1e6, n_epochs = ev.nave))

    return pd.DataFrame(rows).round(2)

def settings_dict():
    """
    Description: 
        Helper function for export() and make_dashboard.py. Collect every setting from config.py, for the report and settings.json

    Input: 
        none (reads config.py)

    Output:
        dict {setting name: value}. All UPPER_CASE names in config.py; paths become strings
    """
    return {k: (str(v) if not isinstance(v, (int, float, list, dict, tuple, type(None))) else v)
            for k, v in vars(cfg).items() if k.isupper()}

def uv(x):
    """
    Description: 
        Converting volts into microvolts, rounding as a plain list of JSON.  
    """

    return np.round(np.asarray(x) * 1e6, 2).tolist()

def recording_view(raw_pre_ica, events):
    """
    Description: 
        The whole recording, every channel, plus every trigger, for the participant page. 

    Input: 
        raw_pre_ica: mne.io.Raw. Filtered copy taken just before run_ica (all sensors, bad ones marked). 
        events:      numpy array from get_events (all codes). 

    Output: 
        dict with: 
            sfreq:    the drawing rate (RECORDING_VIEW_SFREQ; the data is resampled with anti-alias filtering)
            t0:       time of the first sample (s)
            data:     {channel: [whole µV ...]}, each channel's mean removed
            bad:      channels marked bad
            events:   [{t, code, name, trial}] for every trigger. trial = 1, 2, ... counted by image codes 
                      (0 before the first image); tone events also carry category
            baseline: [start, end] of the eyes-open baseline (s), or None if code 15 is missing
    """
    sf = raw_pre_ica.info["sfreq"]
    view = raw_pre_ica.copy().pick("eeg")
    view.resample(min(cfg.RECORDING_VIEW_SFREQ, sf), npad="auto")
    names = {v: k for k, v in cfg.ALL_EVENT_CODES.items()}
    cat_codes = set(getattr(cfg, "CATEGORY_CODES", {}).values())
    tone_codes = set(cfg.EVENT_ID.values())
    cats = iter(tone_categories(events))

    out_events, trial, baseline = [], 0, None
    for s, _, c in events:
        c = int(c)
        t = round((s - raw_pre_ica.first_samp) / sf, 3)
        trial += c in cat_codes
        ev = {"t": t, "code": c, "name": names.get(c, str(c)), "trial": trial}
        if c in tone_codes:
            ev["category"] = next(cats)
        if c == cfg.ALL_EVENT_CODES.get("baseline_start") and baseline is None:
            baseline = [t, round(t + cfg.REST_BASELINE_S, 3)]
        out_events.append(ev)

    data = view.get_data() * 1e6
    return {
        "sfreq": view.info["sfreq"],
        "t0": round(float(view.times[0]), 3),
        "data": {ch: np.round(data[i] - data[i].mean()).astype(int).tolist() for i, ch in enumerate(view.ch_names)},
        "bad": list(raw_pre_ica.info["bads"]),
        "events": out_events,
        "baseline": baseline,
    }

def export_dashboard_data(subject, raw_before, raw_pre_ica, raw, events, epochs, evokeds, peaks, ica, cat_evokeds):
    """
    Description: 
        Save everything the dashboard needs to show for one recording, as a JSON file. 

    Input: 
        subject:        str. The recording's name
        raw_before:     mne.io.Raw. Unfiltered copy from filter_raw
        raw_pre_ica:    mne.io.Raw. Copy taken just before run_ica (filtered, bad channels marked)
        raw:            mne.io.Raw. Fully cleaned data from handle_bads_and_reference
        events:         numpy array from get_events
        epochs:         mne.Epochs from make_epochs
        evokeds:        dict from measure_erps
        peaks:          DataFrame from measure_erps
        ica:            mne.preprocessing.ICA from run_ica
        cat_evokeds:    dict from category_erps
    
    Output: 
        Path of the written file, OUT_DIR/dashboard_data/<subject>.json, containing: 
        info, settings, a 10 s signal snippet before/ after cleaning, spectra before/ after,
        the average blink before/ after ICA, epochs kept/ dropped, ERps and the peak table, 
        the whole recording (see recording_view) and the ERP of each picture category. 
        Units: uV for signals, ms for times, dB for spectra. 
    """

    sf = raw.info["sfreq"]
    all_eeg = raw_before.copy().pick("eeg").ch_names #every sensor, including the bad ones
    names = {v: k for k, v in getattr(cfg, "ALL_EVENT_CODES", cfg.EVENT_ID).items()}
    tone_ev = events[np.isin(events[:, 2], list(cfg.EVENT_ID.values()))]

    #10-second snippet, starting 1s before the first tone; every 2nd sample is plenty to draw
    start = max(0.0, (tone_ev[0, 0] - raw.first_samp) / sf - 1) if len(tone_ev) else 0.0
    start = min(start, raw.times[-1] - 10)
    i0, i1, step = int(start * sf), int((start + 10) * sf), 2
    snippet = {"t": np.round(raw.times[i0:i1:step], 3).tolist(), "before": {}, "after": {},
               "events": [{"t": round((s - raw.first_samp) / sf, 3), "code": int(c),
                           "name": names.get(int(c), str(c)), "tone": int(c) in cfg.EVENT_ID.values()}
                           for s, _, c in events if i0 <= s - raw.first_samp < i1]}

    for ch in all_eeg:
        b = raw_before.get_data(picks = [ch])[0, i0:i1:step]
        snippet["before"][ch] = uv(b-b.mean())
        snippet["after"][ch] =  uv(raw.get_data(picks=[ch])[0, i0:i1:step]) if ch in raw.ch_names else None

    #Spectra: average over channels, in dB
    def spectrum(r): 
        psd = r.compute_psd(fmin=0.5, fmax=min(100, sf / 2 - 1), picks="eeg", n_fft = int(sf*4))
        return psd.freqs, 10 * np.log10(psd.get_data().mean(axis=0) * 1e12)
    f, before_db = spectrum(raw_before)
    _, after_db = spectrum(raw)

    #Average blink before vs after ICA (blinks found on the first usable frontal channel)
    blinks = {"n": 0}
    good = [c for c in all_eeg if c not in raw_pre_ica.info["bads"]]
    proxy = next((c for c in cfg.EOG_PROXY if c in good), None)

    if proxy: 
        found = mne.preprocessing.find_eog_events(raw_pre_ica, ch_name = proxy, verbose = False)
        blinks = {"n": int(len(found)), "per_minute": round(len(found) / (raw.times[-1] / 60), 1)}
        if len(found) >= 5: 
            kw = dict(tmin = -0.5, tmax = 0.5, baseline = (-0.5, -0.3), picks = good, preload = True,
                      reject = None, verbose = False)
            
            b = mne.Epochs(raw_pre_ica, found, **kw).average()
            a = mne.Epochs(raw, found, **{**kw, "picks": [c for c in good if c in raw.ch_names]}).average()
            blinks.update(t=np.round(b.times * 1000, 1).tolist(),
                          before = {c: uv(b.data[b.ch_names.index(c)]) for c in b.ch_names},
                          after = {c: uv(a.data[a.ch_names.index(c)]) for c in a.ch_names})

    #Epochs kept/ dropped per tone, and which channels caused the drops
    tone_log = [log for log in epochs.drop_log if log != ("IGNORED",)]
    counts = {cond: {"total": int(np.sum(events[:, 2] == code)),
                     "kept": len(epochs[cond]) if cond in epochs.event_id else 0}
            for cond, code in cfg.EVENT_ID.items()}

    #ERPs per tone + all tones pooled, every channel
    erp_set = {**evokeds, "all_tones": epochs.average()}
    erps = {cond: {"nave": int(ev.nave), "data": {c: uv(ev.data[i]) for i, c in enumerate(ev.ch_names)}}
            for cond, ev in erp_set.items()}

    #ERPs per picture category (all tone levels pooled), and epochs kept/ total per category
    cats = tone_categories(events)
    kept_cats = epochs.metadata.category.tolist()
    by_category = {"counts": {c: {"total": cats.count(c), "kept": kept_cats.count(c)} for c in getattr(cfg, "CATEGORY_CODES", {})},
                   "erp": {c: {"nave": int(ev.nave), "data": {ch: uv(ev.data[i]) for i, ch in enumerate(ev.ch_names)}}
                           for c, ev in cat_evokeds.items()}}

    #2D sensor positions for the head maps (x/y from the montage, head radius -1)
    pos3d = raw_before.get_montage().get_positions()["ch_pos"]
    radius = max(np.hypot(*pos3d[c][:2]) for c in all_eeg if c in pos3d) or 1
    positions = {c: [round(pos3d[c][0] / radius * 0.8, 3), round(pos3d[c][1] / radius * 0.8, 3)]
                 for c in all_eeg if c in pos3d}

    data = {
        "subject": subject,
        "info": {"sfreq": sf, "duration_s": round(raw.times[-1], 1), "channels": all_eeg,
                 "bad_channels": list(raw_pre_ica.info["bads"]), "ica_removed": [int(i) for i in ica.exclude],
                 "n_ica_components": int(ica.n_components_),
                 "event_counts": {names.get(int(c), str(c)): int(n)
                                  for c, n in zip(*np.unique(events[:, 2], return_counts=True))}},
        "snippet": snippet,
        "spectrum": {"f": np.round(f, 2).tolist(), "before": np.round(before_db, 2).tolist(),
                     "after": np.round(after_db, 2).tolist()},
        "blinks": blinks,
        "epochs": {"counts": counts, "drop_reasons": dict(Counter(r for log in tone_log for r in log)),
                   "reject_uv": cfg.REJECT_UV},
        "erp": {"t": np.round(epochs.times * 1000, 1).tolist(), "conditions": erps},
        "positions": positions,
        "peaks": peaks.replace({np.nan: None}).to_dict(orient="records"),
        "recording": recording_view(raw_pre_ica, events),
        "by_category": by_category,
    }

    out = cfg.OUT_DIR / "dashboard_data"
    out.mkdir(parents = True, exist_ok = True)
    path = out / f"{subject}.json"
    path.write_text(json.dumps(data))
    return path

def export(subject, epochs, evokeds, peaks, cat_evokeds = None):
    """
    Description: 
        Save the cleaned data and measures for the analysis team. 

    Input: 
        subject:    str. Prefix for the file names
        epochs:     mne.Epochs from make_epochs
        evokeds:    dict from measure_erps
        peaks:      DataFrame from measure_erps
        cat_evokeds: dict from category_erps (saved in -ave.fif too, after the tone levels)

    Output: 
        None. Writes to OUT_DIR: 
        <subject>_clean-epo.fif         every clean single-trial epoch
        <subject>-ave.fif               the averaged ERPs
        <subject>_<condition>_erp.csv   each averaged ERP as a table (time x channel, uV)
        <subject>_n1p2_peaks.csv        the peak table
        <subject>_settings.json         every setting used
    """

    out = cfg.OUT_DIR
    epochs.save(out / f"{subject}_clean-epo.fif", overwrite=True)
    mne.write_evokeds(out / f"{subject}-ave.fif", list(evokeds.values()) + list((cat_evokeds or {}).values()), overwrite = True)

    for cond, ev in evokeds.items():
        ev.to_data_frame().to_csv(out / f"{subject}_{cond}_erp.csv", index = False)
    peaks.to_csv(out / f"{subject}_n1p2_peaks.csv", index = False)
    (out / f"{subject}_settings.json").write_text(json.dumps(settings_dict(), indent = 2))

def process(path):
    """
    Description: 
        The whole pipeline put together in a sequence. 

    Input: 
        Path. The .edf file to process. 

    Output: 
        dict. One row for the run summary: file, bad channels, ICA components removed, 
        epochs kept/ total per condition. Dashboard data and exported files go to OUT_DIR.
    """

    subject = path.stem
    print(f"\n===== {subject} =====")
    raw = setup_channels(load_raw(path))
    events = get_events(raw)
    raw, raw_before = filter_raw(raw)
    raw = find_bad_channels(raw)
    bads = list(raw.info["bads"])
    raw_pre_ica = raw.copy()
    raw, ica, raw_ica = run_ica(raw)
    raw = handle_bads_and_reference(raw)
    epochs = make_epochs(raw, events)
    evokeds, peaks = measure_erps(epochs)
    cat_evokeds = category_erps(epochs)
    
    print(peaks)

    export_dashboard_data(subject, raw_before, raw_pre_ica, raw, events, epochs, evokeds, peaks, ica, cat_evokeds)
    export(subject, epochs, evokeds, peaks, cat_evokeds)
    trials, levels, slopes, by_cat = amplitude.compute(epochs, events, peaks)    # N1–P2 amplitude measures
    amplitude.save(subject, trials, levels, slopes, by_cat)

    row = {"file": subject, "status": "OK", "bad_channels": " ".join(bads) or "-",
           "ica_removed": len(ica.exclude)}
    
    for cond, code in cfg.EVENT_ID.items():
        total = int(np.sum(events[:, 2] == code))
        kept = len(epochs[cond]) if cond in epochs.event_id else 0
        row[cond] = f"{kept}/{total}"
    return row

def remove_stale_outputs(keep):
    """
    Description:
        Delete the saved results of every recording not in keep (removed from DATA_DIR or listed in
        EXCLUDED_RECORDINGS), so the grand average and the dashboard no longer include them.

    Input:
        keep: set of str. Recording names (file stems) whose results stay.

    Output:
        list of str. The recording names whose results were deleted.
    """

    folders = [cfg.OUT_DIR, cfg.OUT_DIR / "dashboard_data", cfg.OUT_DIR / "amplitude"]
    found = {f.name.removesuffix("-ave.fif") for f in cfg.OUT_DIR.glob("*-ave.fif")}
    found |= {f.stem for folder in folders[1:] for f in folder.glob("*.json")}
    stale = sorted(found - keep)

    def owner(name, stems):
        return any(name == f"{s}.json" or name.startswith((f"{s}-", f"{s}_")) for s in stems)

    for folder in folders:
        for f in folder.glob("*"):
            if f.is_file() and owner(f.name, stale) and not owner(f.name, keep):
                f.unlink()
    return stale

def run_all():
    """
    Description:
        Process every .edf in DATA_DIR, except those in EXCLUDED_RECORDINGS. A file that fails is
        reported and skipped, not fatal. First deletes the results of recordings no longer processed.

    Input:
        none (reads DATA_DIR, OUT_DIR and EXCLUDED_RECORDINGS from config.py)

    Output:
        pandas DataFrame. The run summary, one row per file (also saved as OUT_DIR/run_summary.csv and printed).
        Epoch columns read "kept/total".
    """

    cfg.OUT_DIR.mkdir(parents=True, exist_ok = True)
    excluded = set(getattr(cfg, "EXCLUDED_RECORDINGS", []))
    files = sorted(f for f in cfg.DATA_DIR.glob("*.edf") if f.stem not in excluded)

    if not files:
        print(f"No .edf files found in {cfg.DATA_DIR.resolve()}")
        return pd.DataFrame()

    removed = remove_stale_outputs({f.stem for f in files})
    if removed:
        print(f"Removed old results of {len(removed)} recording(s) no longer processed: {', '.join(removed)}")

    rows = []
    for f in files: 
        try: 
            rows.append(process(f))
        
        except Exception as err: 
            traceback.print_exc()
            rows.append({"file": f.stem, "status": f"FAILED: {type(err).__name__}: {err}"})

    summary = pd.DataFrame(rows, dtype = object).fillna("")
    summary.to_csv(cfg.OUT_DIR / "run_summary.csv", index = False)
    
    print("\n===== Run summary (epochs = kept/total) =====")
    print(summary.to_string(index=False))
    failed = (summary.status != "OK").sum()

    print(f"\n{len(files) - failed} of {len(files)} files processed. Summary saved to "
          f"{cfg.OUT_DIR / 'run_summary.csv'}")

    return summary

if __name__ == "__main__":
    run_all()