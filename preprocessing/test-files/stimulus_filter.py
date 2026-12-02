"""Checks that Step 3 (reading triggers) and Step 4 (filtering) worked on a real file.

Lives in preprocessing/test-files/. Run with the venv active, from any folder:
    python test-files/check_steps_3_4.py                      # uses the first .edf in DATA_DIR
    python test-files/check_steps_3_4.py /full/path/file.edf  # or a specific file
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
from pipeline import filter_raw, get_events, load_raw, setup_channels

mne.set_log_level("ERROR")
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def warn(name, detail=""):
    print(f"[NOTE] {name}" + (f"  ({detail})" if detail else ""))


# ---- pick the file and run Steps 1-2 (already tested)
path = Path(sys.argv[1]) if len(sys.argv) > 1 else next(iter(sorted(cfg.DATA_DIR.glob("*.edf"))), None)
if path is None or not path.exists():
    sys.exit(f"No EDF found. Check DATA_DIR in config.py ({cfg.DATA_DIR}) or pass a path.")
print(f"Checking: {path}\n")
raw = setup_channels(load_raw(path))
sf = raw.info["sfreq"]
out = TEST_DIR / "output"
out.mkdir(parents=True, exist_ok=True)

# =========================================================== STEP 3: triggers
print("\n----- Step 3: triggers -----")
events = get_events(raw)
codes, counts = np.unique(events[:, 2], return_counts=True)
found = dict(zip(codes.tolist(), counts.tolist()))
all_codes = getattr(cfg, "ALL_EVENT_CODES", cfg.EVENT_ID)
names = {v: k for k, v in all_codes.items()}

print("\nCode  Name                  Count")
for c, n in found.items():
    print(f"{c:>4}  {names.get(c, '??? not in config'):<20}  {n}")
print()

check("Events were found", len(events) > 0, f"{len(events)} events")
check("Every code in the file is listed in config", set(found) <= set(all_codes.values()),
      f"unknown codes: {sorted(set(found) - set(all_codes.values()))}" if set(found) - set(all_codes.values()) else "")
missing = [k for k, v in cfg.EVENT_ID.items() if v not in found]
check("Every EVENT_ID condition occurs in the file", not missing, f"missing: {missing}" if missing else "")
check("All codes fit the DSI-7's 4-bit trigger range (0-15)", bool(np.all((codes >= 0) & (codes <= 15))))
check("Events are in time order and inside the recording",
      bool(np.all(np.diff(events[:, 0]) > 0) and events[-1, 0] < raw.n_times + raw.first_samp))

# Trials per condition: ERPs get noisy below ~30-50 clean trials
for cond, code in cfg.EVENT_ID.items():
    n = found.get(code, 0)
    if n < 30:
        warn(f"Only {n} '{cond}' trials", "ERPs will be noisy; consider pooling conditions")
counts_ep = [found.get(v, 0) for v in cfg.EVENT_ID.values()]
print(f"       Epoching conditions: {sum(counts_ep)} trials total, "
      f"{min(counts_ep)}-{max(counts_ep)} per condition (before rejection)")

# Timing: how close does anything else come to each tone?
tone_codes = set(cfg.EVENT_ID.values())
is_tone = np.isin(events[:, 2], list(tone_codes))
tone_samps = events[is_tone, 0]
other = events[~is_tone]
win = (cfg.TMIN, cfg.TMAX)
if len(tone_samps) and len(other):
    gaps = []                            # time from each tone to the nearest other event (s)
    for s in tone_samps:
        d = (other[:, 0] - s) / sf
        gaps.append(d[np.argmin(np.abs(d))])
    gaps = np.array(gaps)
    inside = np.sum((gaps > win[0]) & (gaps < win[1]))
    print(f"       Nearest other event to each tone: median {np.median(np.abs(gaps)):.2f} s, "
          f"closest {np.min(np.abs(gaps)):.2f} s")
    check("No picture/prompt/response falls inside a tone's epoch window",
          inside == 0, f"{inside} of {len(tone_samps)} tone epochs contain another event "
          f"between {win[0]} and {win[1]} s" if inside else "")
    pic_codes = [v for k, v in all_codes.items() if k in ("pleasant", "neutral", "unpleasant")]
    if pic_codes:
        pics = events[np.isin(events[:, 2], pic_codes), 0]
        since = [(s - pics[pics < s].max()) / sf for s in tone_samps if np.any(pics < s)]
        if since:
            print(f"       Picture -> tone delay: median {np.median(since):.2f} s, "
                  f"range {np.min(since):.2f}-{np.max(since):.2f} s")

if len(tone_samps) > 1:
    tone_gap = np.min(np.diff(tone_samps)) / sf
    check("Tones are far enough apart that epochs don't overlap", tone_gap > cfg.TMAX - cfg.TMIN,
          f"closest two tones: {tone_gap:.2f} s apart")

print("\nFirst 12 events (time in s, code, name):")
for s, _, c in events[:12]:
    print(f"   {(s - raw.first_samp) / sf:8.2f}  {c:>3}  {names.get(c, '?')}")

fig = mne.viz.plot_events(events, sfreq=sf, first_samp=raw.first_samp,
                          event_id={k: v for k, v in all_codes.items() if v in found}, show=False)
fig.savefig(out / "check_step3_events.png", dpi=110)
plt.close(fig)

# =========================================================== STEP 4: filtering
print("\n----- Step 4: filtering -----")
stim_before = raw.get_data(picks=[cfg.STIM_CHANNEL]).copy()
data_before = raw.get_data(picks="eeg").copy()
raw, raw_before = filter_raw(raw)

check("raw_before is an untouched copy", np.array_equal(raw_before.get_data(picks="eeg"), data_before))
check("Trigger channel unchanged by filtering", np.array_equal(raw.get_data(picks=[cfg.STIM_CHANNEL]), stim_before))
check("Filter settings recorded in raw.info",
      np.isclose(raw.info["highpass"], cfg.L_FREQ) and np.isclose(raw.info["lowpass"], cfg.H_FREQ),
      f"highpass {raw.info['highpass']} Hz, lowpass {raw.info['lowpass']} Hz")


def band_power(r, fmin, fmax):
    psd = r.compute_psd(fmin=1, fmax=min(100, sf / 2 - 1), picks="eeg", n_fft=int(sf * 4))
    f, p = psd.freqs, psd.get_data().mean(axis=0)
    return p[(f >= fmin) & (f <= fmax)].mean()


def db(a, b):
    return 10 * np.log10(a / b)


line_drop = db(band_power(raw_before, cfg.NOTCH - 1, cfg.NOTCH + 1), band_power(raw, cfg.NOTCH - 1, cfg.NOTCH + 1))
high_drop = db(band_power(raw_before, 40, 100), band_power(raw, 40, 100))
keep = db(band_power(raw_before, 5, 20), band_power(raw, 5, 20))
check(f"{cfg.NOTCH:.0f} Hz line noise removed", line_drop > 20, f"reduced by {line_drop:.0f} dB")
check(f"Activity above {cfg.H_FREQ:.0f} Hz removed (40-100 Hz)", high_drop > 20, f"reduced by {high_drop:.0f} dB")
check("ERP frequencies kept (5-20 Hz)", abs(keep) < 1, f"changed by {keep:.2f} dB")

offs = np.abs(raw.get_data(picks="eeg").mean(axis=1)) * 1e6
offs_before = np.abs(data_before.mean(axis=1)) * 1e6
check("Drift/DC offset removed (channel means near 0)", bool(np.all(offs < 2)),
      f"largest offset {offs_before.max():.0f} µV before -> {offs.max():.2f} µV after")

fig, axes = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
for ax, r, title in [(axes[0], raw_before, "Before filtering"), (axes[1], raw, "After filtering")]:
    r.compute_psd(fmax=min(100, sf / 2 - 1), picks="eeg").plot(axes=ax, show=False)
    ax.set_title(title)
fig.savefig(out / "check_step4_spectrum.png", dpi=110)
plt.close("all")

print(f"\n{sum(results)}/{len(results)} checks passed.")
print(f"Look at: {out / 'check_step3_events.png'} and {out / 'check_step4_spectrum.png'}")