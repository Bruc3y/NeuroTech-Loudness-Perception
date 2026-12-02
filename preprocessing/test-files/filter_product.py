"""Visualise what Steps 1-4 do to the EEG, especially filtering. Writes one HTML page of figures.

Lives in preprocessing/test-files/. Run with the venv active:
    python test-files/visualise_filtering.py                  # first .edf in DATA_DIR
    python test-files/visualise_filtering.py --start 120      # look at 10 s starting at 120 s
    python test-files/visualise_filtering.py --interactive    # also open MNE's scrollable viewer
"""
import argparse
import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST_DIR.parent))

import matplotlib
import mne
import numpy as np

import config as cfg
from pipeline import filter_raw, get_events, load_raw, setup_channels

ap = argparse.ArgumentParser()
ap.add_argument("edf", nargs="?", help="EDF file (default: first in DATA_DIR)")
ap.add_argument("--start", type=float, default=None, help="start of the 10 s window, in seconds")
ap.add_argument("--interactive", action="store_true", help="open MNE's scrollable viewer at the end")
args = ap.parse_args()
if not args.interactive:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

mne.set_log_level("ERROR")
BEFORE, AFTER = "#a3a3a3", "#257de0"           # raw = recessive grey, filtered = blue
INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titlecolor": INK, "axes.titleweight": "bold",
                     "axes.titlelocation": "left", "legend.frameon": False})

# ---- load + Steps 1-4
path = Path(args.edf) if args.edf else next(iter(sorted(cfg.DATA_DIR.glob("*.edf"))))
raw = setup_channels(load_raw(path))
events = get_events(raw)
raw, raw_before = filter_raw(raw)
sf = raw.info["sfreq"]
chans = raw.copy().pick("eeg").ch_names
out = TEST_DIR / "output"
out.mkdir(parents=True, exist_ok=True)

tone_ev = events[np.isin(events[:, 2], list(cfg.EVENT_ID.values()))]
start = args.start if args.start is not None else max(0.0, (tone_ev[0, 0] - raw.first_samp) / sf - 1 if len(tone_ev) else 0)
start = min(start, raw.times[-1] - 10)
i0, i1 = int(start * sf), int((start + 10) * sf)
t = raw.times[i0:i1]
xb = raw_before.get_data(picks=chans)[:, i0:i1] * 1e6
xa = raw.get_data(picks=chans)[:, i0:i1] * 1e6
figs = []


def mark_events(ax, lo, hi, label=False):
    """Line at every trigger; with label=True, its code and name above the axes ("7 · 85dB")."""
    names = {v: k for k, v in getattr(cfg, "ALL_EVENT_CODES", cfg.EVENT_ID).items()}
    for s, _, c in events:
        ts = (s - raw.first_samp) / sf
        if lo <= ts <= hi:
            is_tone = c in cfg.EVENT_ID.values()
            ax.axvline(ts, color=INK if is_tone else MUTED, lw=0.8, ls="-" if is_tone else ":", alpha=0.6)
            if label:
                ax.text(ts, 1.02, f"{c} · {names.get(int(c), c)}", transform=ax.get_xaxis_transform(),
                        ha="center", va="bottom", fontsize=8, color=INK if is_tone else MUTED)


# ---- Figure 1: 10 s of every channel, before vs after
fig, axes = plt.subplots(len(chans), 1, figsize=(13, 1.35 * len(chans) + 1), sharex=True)
for ax, ch, b, a in zip(axes, chans, xb, xa):
    ax.plot(t, b - b.mean(), color=BEFORE, lw=1.0, label="Before (raw, offset removed)")
    ax.plot(t, a, color=AFTER, lw=1.2, label="After 0.1-30 Hz + 60 Hz notch")
    ax.set_ylabel(ch, rotation=0, ha="right", va="center", color=INK, fontweight="bold")
    ax.grid(axis="y", color=GRID, lw=0.6)
    mark_events(ax, t[0], t[-1], label=ax is axes[0])
axes[0].legend(loc="lower left", bbox_to_anchor=(0, 1.22), ncol=2)
axes[0].set_title(f"Same 10 seconds, before and after filtering (µV). Solid lines = tones, dotted = other events; "
                  "labels = trigger code · name", pad=44)
axes[-1].set_xlabel("Time (s)")
fig.tight_layout()
figs.append((fig, "1. Ten seconds of every channel",
             "Grey is the raw signal (with its constant offset removed so it fits); blue is after Step 4. "
             "Slow wandering in grey is drift, which the 0.1 Hz high-pass removes. Each channel has its own scale."))

# ---- Figure 2: zoom on 1 s of C3 to show the 60 Hz fuzz
ch = "C3" if "C3" in chans else chans[0]
ci = chans.index(ch)
z0, z1 = i0 + int(2 * sf), i0 + int(3 * sf)
tz = raw.times[z0:z1]
zb = raw_before.get_data(picks=[ch])[0, z0:z1] * 1e6
za = raw.get_data(picks=[ch])[0, z0:z1] * 1e6
fig, ax = plt.subplots(figsize=(13, 3.6))
ax.plot(tz, zb - zb.mean(), color=BEFORE, lw=1.0, label="Before")
ax.plot(tz, za - za.mean(), color=AFTER, lw=1.6, label="After")
ax.set_title(f"Zoom: 1 second of {ch}. The fast fuzz on the grey line is 60 Hz mains + muscle noise")
ax.set_xlabel("Time (s)")
ax.set_ylabel("µV")
ax.grid(axis="y", color=GRID, lw=0.6)
ax.legend(loc="upper right")
fig.tight_layout()
figs.append((fig, f"2. Zoom on {ch}",
             "Filtering should remove the fine, fast wiggle but keep the slower shape of the signal."))

# ---- Figure 3: spectrum before vs after
fmax = min(100, sf / 2 - 1)
pb = raw_before.compute_psd(fmin=0.1, fmax=fmax, picks="eeg", n_fft=int(sf * 8))
pa = raw.compute_psd(fmin=0.1, fmax=fmax, picks="eeg", n_fft=int(sf * 8))
fig, ax = plt.subplots(figsize=(13, 4.2))
ax.plot(pb.freqs, 10 * np.log10(pb.get_data().mean(0) * 1e12), color=BEFORE, lw=1.6, label="Before")
ax.plot(pa.freqs, 10 * np.log10(pa.get_data().mean(0) * 1e12), color=AFTER, lw=2.0, label="After")
for f, lab in [(cfg.L_FREQ, f"high-pass {cfg.L_FREQ} Hz"), (cfg.H_FREQ, f"low-pass {cfg.H_FREQ:.0f} Hz"),
               (cfg.NOTCH, f"notch {cfg.NOTCH:.0f} Hz")]:
    ax.axvline(f, color=MUTED, lw=0.8, ls="--")
    ax.text(f, ax.get_ylim()[1], f" {lab}", color=MUTED, va="top", fontsize=9)
ax.axvspan(1, 15, color=AFTER, alpha=0.06, lw=0)
ax.text(1.1, ax.get_ylim()[0], " where N1/P2 lives (~1-15 Hz)", color=AFTER, va="bottom", fontsize=9)
ax.set_xscale("log")
ax.set_xticks([0.1, 0.5, 1, 2, 5, 10, 20, 30, 60, 100])
ax.set_xticklabels(["0.1", "0.5", "1", "2", "5", "10", "20", "30", "60", "100"])
ax.set_xlabel("Frequency (Hz, log scale)")
ax.set_ylabel("Power (dB, µV²/Hz)")
ax.set_title("Frequency content, averaged over channels. Blue should match grey between the dashed lines")
ax.grid(axis="y", color=GRID, lw=0.6)
ax.legend(loc="upper right", bbox_to_anchor=(1, 0.9))
fig.tight_layout()
figs.append((fig, "3. Frequency spectrum",
             "Below the high-pass and above the low-pass, blue drops away; the 60 Hz spike disappears; "
             "in the N1/P2 band the two lines should overlap."))

# ---- Figure 4: quick ERP preview - all tones averaged, before vs after filtering
if len(tone_ev):
    erp_ch = [c for c in cfg.ERP_CHANNELS if c in chans][:2] or chans[:2]
    kw = dict(event_id={"tone": 1}, tmin=cfg.TMIN, tmax=cfg.TMAX, baseline=cfg.BASELINE, picks=erp_ch,
              preload=True, reject=None)
    ev1 = tone_ev.copy()
    ev1[:, 2] = 1
    eb = mne.Epochs(raw_before, ev1, **kw).average()
    ea = mne.Epochs(raw, ev1, **kw).average()
    fig, axes = plt.subplots(1, len(erp_ch), figsize=(13, 3.8), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, c in zip(axes, erp_ch):
        ax.axhline(0, color=GRID, lw=1)
        ax.axvline(0, color=INK, lw=0.8)
        for (lo, hi), lab in [(cfg.N1_WINDOW, "N1"), (cfg.P2_WINDOW, "P2")]:
            ax.axvspan(lo * 1000, hi * 1000, color=AFTER, alpha=0.06, lw=0)
            ax.text((lo + hi) / 2 * 1000, 1, lab, transform=ax.get_xaxis_transform(), ha="center",
                    va="top", color=AFTER, fontsize=9)
        ax.plot(eb.times * 1000, eb.copy().pick([c]).data[0] * 1e6, color=BEFORE, lw=1.6, label="Before")
        ax.plot(ea.times * 1000, ea.copy().pick([c]).data[0] * 1e6, color=AFTER, lw=2.0, label="After")
        ax.set_title(f"{c}: all {len(tone_ev)} tones averaged")
        ax.set_xlabel("Time from tone onset (ms)")
        ax.grid(axis="y", color=GRID, lw=0.6)
    axes[0].set_ylabel("µV")
    axes[-1].legend(loc="lower right")
    fig.tight_layout()
    figs.append((fig, "4. Early ERP preview (not final)",
                 "All tones pooled, no blink removal or epoch rejection yet. Filtering should make the "
                 "dip (N1, ~100 ms) and bump (P2, ~200 ms) easier to see, not change their timing."))

# ---- save PNGs + one HTML page
report = mne.Report(title=f"Filtering preview - {path.stem}")
report.add_html(f"<p>File: <code>{path.name}</code> &middot; window {start:.1f}-{start + 10:.1f} s &middot; "
                f"filters: high-pass {cfg.L_FREQ} Hz, low-pass {cfg.H_FREQ} Hz, notch {cfg.NOTCH} Hz</p>",
                title="About this page")
for i, (fig, title, caption) in enumerate(figs, 1):
    fig.savefig(out / f"filtering_{i}.png", dpi=120)
    report.add_figure(fig, title=title, caption=caption)
report.save(out / "filtering_preview.html", overwrite=True, open_browser=False)
print(f"\nSaved: {out / 'filtering_preview.html'} (open in a browser) and filtering_1-{len(figs)}.png")

if args.interactive:
    plt.close("all")
    print("Opening the viewer: scroll with arrow keys, close the window to finish.")
    raw.plot(duration=10, start=start, n_channels=len(raw.ch_names), events=events,
             scalings=dict(eeg=40e-6), block=True, title="After filtering")