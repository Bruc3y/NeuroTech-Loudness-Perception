"""
EEG preprocessing pipeline
Input: EEG data (.edf)
Output: clean epochs, N1/ P2 measures and an HTML report 
"""

import json
import re

import matplotlib
matplotlib.use("Agg") #draw figures without opening a window
import matplotlib.pyplot as plt
import mne
import numpy as np
import pandas as pd

import config as cfg

"""
Description: 
    Load one EDF recording 

Inputs: 
    path: str to Path. The .edf file to read

Output:
    raw: mne.io.Raw. The full recording, loaded into memory (needed for filtering). 
    The trigger channel is read as plain numbers, as it is handled by get_events(). 
"""
def load_raw(path):
    raw = mne.io.read_raw_edf(path, preload=True, stim_channel=None)
    print(raw.info)
    print("Channels:", raw.ch_names)
    print("Sampling rate:", raw.info["sfreq"], "Hz | duration:", round(raw.times[-1], 1), "s")
    return raw

"""
Description: 
    Strip the EDF label down to the plain electrode name for consistency. 

Input: 
    name: str. A channel label from the EDF e.g. 'EEG F3-Pz' or "EEG LE-Pz'

Output:
    str. The plain name ('F3' or 'LE'). Names that don't match are returned unchanged. 
"""
def clean_name(name):
    name = re.sub(r"^EEG\s+", "", name.strip(), flags=re.I)
    return re.sub(r"-(Pz|Ref|REF|LE|A1|A2)$", "", name)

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
def setup_channels(raw):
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

"""
Description: 
    Read the Trigger Hub codes and turn them into an events array. 
    The trigger channel is cleaned in place first: undoing any uV scaling and rounding to whole numbers.
    If there's no trigger channel, EDF annotations are used. 

Input: 
    raw: mne.io.Raw. Output of setup_channels. 

Output: 
    events: numpy array, shape (n_events, 3). One row per trigger: 
        [sample number, 0, code] e.g. [1020, 0, 7] = code 7 (tone_4) at sample 1020. 
        Includes ALL codes (pictures, tones, prompts...), picks out tones at make_epochs()

Other settings used from config: STIM_CHANNEL, TRIGGER_DELAY_S (shifts every event later by this many seconds).
Prints how many times each code occurs. 
"""
def get_events(raw):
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

"""
Description: 
    Remove mains noise, slow drift and high-frequency noise. 

Input: 
    raw: mne.io.Raw. Output of setup_channels (with events already read)

Output: 
    raw: mne.io.Raw. The same object, filtered in place (EEG channels only):
        NOTCH Hz notch, then L_FREQ-H_FREQ Hz band-pass.
    raw_before: mne.io.Raw. An unfiltered copy, kept for the before/ after spectrum in the report. 

Other settings used from config: NOTCH, L_FREQ, H_FREQ
"""
def filter_raw(raw):
    raw_before = raw.copy()
    raw.notch_filter(cfg.NOTCH, picks="eeg")
    raw.filter(cfg.L_FREQ, cfg.H_FREQ, picks="eeg")
    return raw, raw_before

"""
Description: 
    Helper function for find_bad_channels(). Look up the channels marked bad by hand for one recording. 

Input: 
    subject: str. The recording's file name without .edf.

Output: 
    List of str. Channels listed in config.BAD_CHANNELS for this recording, plus any listed under "all". 
    BAD_CHANNELS may also be a plain list, which then applies to every recording. 
"""
def manual_bad_channels(subject):
    if isinstance(cfg.BAD_CHANNELS, dict):
        return list(cfg.BAD_CHANNELS.get("all", [])) + list(cfg.BAD_CHANNELS.get(subject, []))
    return list(cfg.BAD_CHANNELS)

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
def find_bad_channels(raw):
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
    raw_ica: mne.io.Raw. The 1 Hz high-passed copy ICA was fitted on (used by the report)

Other settings used from config: ICA_L_FREQ, ICA_N_COMPONENTS, EOG_PROXY, ICA_EOG_THRESHOLD, USE_ICA
"""
def run_ica(raw):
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
def handle_bads_and_reference(raw):
    if raw.info["bads"]:
        if cfg.INTERPOLATE_BADS:
            raw.interpolate_bads(reset_bads = True)
        else:
            print("Bad channels dropped:", raw.info["bads"])
            raw.drop_channels(raw.info["bads"])
    raw.set_eeg_reference(cfg.REFERENCE)
    return raw

"""
Description: 
    Cut a window around every tone, baseline-correct it, and reject artifacts. 
    Prints how many epochs were kept per condition. 

Inputs: 
    raw: mne.io.Raw. Output of handle_bads_and_reference.
    events: mne.Epochs. One epoch per kept tone, TMIN to TMAX seconds, around onset, EEG channels only, labelled by condition. 
    Epochs whose peak-to-peak amplitude exceeds REJECT_UV on any channel are dropped; epochs.drop_log records why. 

Other settings used from config: EVENT_ID, TMIN, TMAX, BASELINE, REJECT_UV

"""
def make_epochs(raw, events):
    event_id = {k: v for k, v in cfg.EVENT_ID.items() if v in events[:, 2]}
    epochs = mne.Epochs(raw, events, event_id = event_id, tmin=cfg.TMIN, tmax=cfg.TMAX, 
                        baseline=cfg.BASELINE, picks = "eeg", reject=dict(eeg=cfg.REJECT_UV * 1e-6), preload=True)
    for cond in event_id: 
        print(f"Condition '{cond}': {len(epochs[cond])} epochs")
    return epochs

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
def measure_erps(epochs):
    evokeds = {cond: epochs[cond].average() for cond in epochs.event_id}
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
                rows.append(dict(condition=cond, channel=ch, component = comp, 
                                peak_latency_ms = t[i] * 1000 if has_peak else np.nan, 
                                peak_uv = y[i] * 1e6 if has_peak else np.nan,
                                mean_uv = y.mean() * 1e6, n_epochs = ev.nave))
    return evokeds, pd.DataFrame(rows).round(2)

