"""Checks that Steps 1-2 (load + channel setup + linked-ears reference) worked on a real file.

Lives in preprocessing/test-files/. Run with the venv active, from any folder:
    python test-files/check_steps_1_2.py                      # uses the first .edf in DATA_DIR
    python test-files/check_steps_1_2.py /full/path/file.edf  # or a specific file
"""
import sys
from pathlib import Path

# Let this script find config.py and pipeline.py one folder up (in preprocessing/)
TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST_DIR.parent))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mne
import numpy as np

import config as cfg
from pipeline import clean_name, load_raw, setup_channels

mne.set_log_level("ERROR")
EXPECTED = {"F3", "F4", "C3", "C4", "Pz", "P3", "P4"}
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


# ---- pick the file
path = Path(sys.argv[1]) if len(sys.argv) > 1 else next(iter(sorted(cfg.DATA_DIR.glob("*.edf"))), None)
if path is None or not path.exists():
    sys.exit(f"No EDF found. Check DATA_DIR in config.py ({cfg.DATA_DIR}) or pass a path.")
print(f"Checking: {path}\n")

# ---- BEFORE Step 2: keep an untouched copy to compare against
before = mne.io.read_raw_edf(path, preload=True, stim_channel=cfg.STIM_CHANNEL)
before.rename_channels({ch: clean_name(ch) for ch in before.ch_names})

check("Trigger channel found", cfg.STIM_CHANNEL in before.ch_names, f"looking for '{cfg.STIM_CHANNEL}'")
check("Ear channel found", cfg.EAR_REF_CHANNEL in before.ch_names, f"looking for '{cfg.EAR_REF_CHANNEL}'")
check("Sampling rate is 300 Hz", before.info["sfreq"] == 300, f"{before.info['sfreq']} Hz")
if "Pz" in before.ch_names:
    pz_max = np.abs(before.get_data(picks=["Pz"])).max() * 1e6
    check("Raw Pz is all zeros (file is Pz-referenced)", pz_max < 1, f"max {pz_max:.3f} µV")

# ---- Run the real Step 1 + Step 2
raw = setup_channels(load_raw(path))
eeg = set(raw.copy().pick("eeg").ch_names)
print()

check("Exactly the 7 DSI-7 sensors are EEG", eeg == EXPECTED,
      f"got {sorted(eeg)}" + (f", missing {sorted(EXPECTED - eeg)}" if EXPECTED - eeg else "")
      + (f", extra {sorted(eeg - EXPECTED)}" if eeg - EXPECTED else ""))
check("Ear channel removed after re-referencing", cfg.EAR_REF_CHANNEL not in raw.ch_names)
check("Trigger is a stim channel", cfg.STIM_CHANNEL in raw.ch_names
      and raw.get_channel_types([cfg.STIM_CHANNEL])[0] == "stim")
for ch in cfg.NON_EEG:
    if ch in raw.ch_names:
        check(f"'{ch}' is not treated as EEG", raw.get_channel_types([ch])[0] != "eeg")

# The maths: after Step 2, each channel should equal (X - Pz) - (LE - Pz) = X - LE
le = before.get_data(picks=[cfg.EAR_REF_CHANNEL])[0]
for ch in ["C3", "C4", "Pz"]:
    if ch in raw.ch_names and ch in before.ch_names:
        expected = before.get_data(picks=[ch])[0] - le
        err = np.abs(raw.get_data(picks=[ch])[0] - expected).max() * 1e6
        check(f"{ch} = {ch} minus ears (re-reference maths)", err < 1e-3, f"max difference {err:.2e} µV")

if "Pz" in raw.ch_names:
    pz_sd = raw.get_data(picks=["Pz"]).std() * 1e6
    check("Pz now carries a real signal", pz_sd > 0.5, f"SD {pz_sd:.1f} µV")

# Channel size: measured on raw data AND on a 0.5-30 Hz filtered copy.
# Dry sensors drift a lot, which inflates the raw numbers; filtering (Step 4) removes that drift.
names = raw.copy().pick("eeg").ch_names
raw_sd = raw.get_data(picks="eeg").std(axis=1) * 1e6
filt_sd = raw.copy().filter(0.5, 30, picks="eeg").get_data(picks="eeg").std(axis=1) * 1e6
print("\nChannel size (SD, µV):   " + "  ".join(f"{n:>4}" for n in names))
print("  raw (incl. drift):     " + "  ".join(f"{s:4.0f}" for s in raw_sd))
print("  filtered 0.5-30 Hz:    " + "  ".join(f"{s:4.0f}" for s in filt_sd))
med = np.median(filt_sd)
check("Filtered channel sizes are plausible (2-60 µV SD)", bool(np.all((filt_sd > 2) & (filt_sd < 60))),
      ", ".join(f"{n} {s:.0f}" for n, s in zip(names, filt_sd) if not 2 < s < 60) or "all in range")
outliers = [f"{n} ({s / med:.1f}x median)" for n, s in zip(names, filt_sd) if s > 3 * med or s < med / 3]
check("No channel is far noisier or flatter than the others", not outliers, ", ".join(outliers) or "all similar")

pos = np.array([raw.info["chs"][raw.ch_names.index(n)]["loc"][:3] for n in names])
check("Every EEG channel has a head position", bool(np.all(np.isfinite(pos)) and np.all(np.abs(pos).sum(axis=1) > 0)))

# ---- Pictures to look at
out = TEST_DIR / "output"              # test pictures stay inside test-files/
out.mkdir(parents=True, exist_ok=True)
fig = raw.copy().filter(0.5, 30, picks="eeg").plot(duration=10, n_channels=len(raw.ch_names),
                                                    scalings=dict(eeg=50e-6), show=False)
fig.savefig(out / "check_step2_signals.png", dpi=110)
fig = raw.plot_sensors(show_names=True, show=False)
fig.savefig(out / "check_step2_sensors.png", dpi=110)
plt.close("all")

print(f"\n{sum(results)}/{len(results)} checks passed.")
print(f"Look at: {out / 'check_step2_signals.png'} and {out / 'check_step2_sensors.png'}")