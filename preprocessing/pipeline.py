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
    raw = mne.io.read_raw_edf(path, preload=True, stim_channel=cfg.STIM_CHANNEL)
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