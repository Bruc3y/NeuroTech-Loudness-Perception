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

def load_raw(path):
    raw = mne.io.read_raw_edf(path, preload=True, stim_channel=None)
    print(raw.info)
    print("Channels:", raw.ch_names)
    print("Sampling rate:", raw.info["sfreq"], "Hz | duration:", round(raw.times[-1], 1), "s")
    return raw

def clean_name(name):
    name = re.sub(r"^EEG\s+", "", name.strip(), flags=re.I)
    return re.sub(r"-(Pz|Ref|REF|LE|A1|A2)$", "", name)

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

def get_events(raw):
    if cfg.STIM_CHANNEL in raw.ch_names:
        trig = raw.get_data(picks=[cfg.STIM_CHANNEL])[0]
        scale = 1e6 if 0 < np.abs(trig).max() < 1e-2 else 1.0 
        raw.apply_function(lambda x: np.round(x*scale), picks=[cfg.STIM_CHANNEL])
        events = mne.find_events(raw, stim_channel=cfg.STIM_CHANNEL, shortest_event=1)
    else:
        events, _ = mne.events_from_annotations(raw)

    events[:, 0] += int(round(cfg.TRIGGER_DELAY_S * raw.info["sfreq"])) 
    codes, counts = np.unique(events[:, 2], return_counts=True)
    print("Event codes found:", dict(zip(codes.tolist(), counts.tolist())))
    return events

def filter_raw(raw):
    raw_before = raw.copy()
    raw.notch_filter(cfg.NOTCH, picks="eeg")
    raw.filter(cfg.L_FREQ, cfg.H_FREQ, picks="eeg")
    return raw, raw_before

def find_bad_channels(raw):
    sd = raw.get_data(picks="eeg").std(axis=1)
    names = np.array(mne.pick_info(raw.info, mne.pick_types(raw.info, eeg=True)).ch_names)
    flat = names[sd < 0.5e-6]
    noisy = names[sd > 5*np.median(sd)]
    bads = sorted({str(c) for c in (*flat, *noisy, *cfg.BAD_CHANNELS)})
    raw.info["bads"] = bads
    print("Bad channels:", bads or "none")
    return raw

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

def handle_bads_and_reference(raw):
    if raw.info["bads"]:
        if cfg.INTERPOLATE_BADS:
            raw.interpolate_bads(reset_bads = True)
        else:
            print("Bad channels dropped:", raw.info["bads"])
            raw.drop_channels(raw.info["bads"])
    raw.set_eeg_reference(cfg.REFERENCE)
    return raw


