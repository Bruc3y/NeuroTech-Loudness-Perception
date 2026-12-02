"""Checks Step 8 (cutting epochs around each tone, baseline correction, rejecting bad epochs).

Lives in preprocessing/test-files/. Run with the venv active:
    python test-files/check_step_8.py                      # first .edf in DATA_DIR
    python test-files/check_step_8.py /full/path/file.edf  # or a specific file
"""
import sys
from collections import Counter
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST_DIR.parent))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mne
import numpy as np

import config as cfg
from pipeline import (filter_raw, find_bad_channels, get_events, handle_bads_and_reference,
                      load_raw, make_epochs, run_ica, setup_channels)

mne.set_log_level("ERROR")
KEPT, DROPPED, LINE = "#257de0", "#d03b3b", "#6b6b6b"
INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.titlelocation": "left", "axes.titleweight": "bold",
                     "legend.frameon": False})
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def note(name, detail=""):
    print(f"[NOTE] {name}" + (f"  ({detail})" if detail else ""))


# ---- Steps 1-7 (already tested)
path = Path(sys.argv[1]) if len(sys.argv) > 1 else next(iter(sorted(cfg.DATA_DIR.glob("*.edf"))), None)
if path is None or not path.exists():
    sys.exit(f"No EDF found. Check DATA_DIR in config.py ({cfg.DATA_DIR}) or pass a path.")
print(f"Checking: {path}\n")
raw = setup_channels(load_raw(path))
events = get_events(raw)
raw, _ = filter_raw(raw)
raw = find_bad_channels(raw)
raw, _, _ = run_ica(raw)
raw = handle_bads_and_reference(raw)
sf = raw.info["sfreq"]
out = TEST_DIR / "output"
out.mkdir(parents=True, exist_ok=True)
report = mne.Report(title=f"Step 8 check - {path.stem}")

# =========================================================== STEP 8
print("\n----- Step 8: epochs -----")
epochs = make_epochs(raw, events)
tone_events = events[np.isin(events[:, 2], list(cfg.EVENT_ID.values()))]
n_total = len(tone_events)
n_kept = len(epochs)
print()

# 1. Structure
check("Only tone conditions became epochs", set(epochs.event_id) <= set(cfg.EVENT_ID),
      f"conditions: {list(epochs.event_id)}")
# MNE logs non-tone events (pictures, prompts...) as "IGNORED"; leave those out
tone_log = [log for log in epochs.drop_log if log != ("IGNORED",)]
check("Every tone event was considered (kept or dropped)", len(tone_log) == n_total,
      f"{len(tone_log)} of {n_total} tones")
expected_len = int(round((cfg.TMAX - cfg.TMIN) * sf)) + 1
check(f"Each epoch runs {cfg.TMIN * 1000:.0f} to {cfg.TMAX * 1000:.0f} ms",
      np.isclose(epochs.tmin, cfg.TMIN, atol=1 / sf) and len(epochs.times) == expected_len,
      f"{len(epochs.times)} samples at {sf:.0f} Hz")
check("Epochs contain EEG channels only (no trigger/Event)",
      set(epochs.get_channel_types()) == {"eeg"}, f"{len(epochs.ch_names)} channels: {epochs.ch_names}")
check("Epochs line up with the tone triggers", np.all(np.isin(epochs.events[:, 0], tone_events[:, 0])))

# 2. Baseline correction: the pre-tone period of every kept epoch should average ~0
data = epochs.get_data(copy=True) * 1e6                     # epochs x channels x times (µV)
bmask = (epochs.times >= (cfg.BASELINE[0] if cfg.BASELINE[0] is not None else epochs.tmin)) & (epochs.times <= cfg.BASELINE[1])
bmean = np.abs(data[:, :, bmask].mean(axis=2)).max() if len(data) else 0
check("Baseline corrected (pre-tone mean = 0 for every epoch and channel)", bmean < 0.01,
      f"largest leftover {bmean:.4f} µV")

# 3. Rejection threshold respected
p2p_kept = np.ptp(data, axis=2).max(axis=1) if len(data) else np.array([0])
check(f"No kept epoch exceeds the {cfg.REJECT_UV} µV limit", p2p_kept.max() <= cfg.REJECT_UV + 1e-6,
      f"largest kept: {p2p_kept.max():.0f} µV")

# 4. How many were dropped, and why
reasons = Counter(r for log in tone_log for r in log)
pct = 100 * (n_total - n_kept) / max(n_total, 1)
check("Less than 25% of epochs dropped", pct < 25, f"{n_total - n_kept} of {n_total} dropped ({pct:.0f}%)")
if reasons:
    print("       Channels that caused drops: " + ", ".join(f"{ch} {n}" for ch, n in reasons.most_common()))
    ranked = reasons.most_common()
    top, top_n = ranked[0]
    second_n = ranked[1][1] if len(ranked) > 1 else 0
    if len(ranked) > 1 and top_n < 1.5 * second_n:
        print("       Drops are spread across all channels: whole-head artifacts (movement, jaw), not one bad sensor.")
    elif top_n > 0.5 * (n_total - n_kept) and (n_total - n_kept) >= 5:
        if top in ("C3", "C4"):
            note(f"{top} caused most of the drops", "it's a main N1/P2 channel: tell the team before dropping it")
        else:
            note(f"{top} caused most of the drops",
                 f"try adding '{top}' for this file in BAD_CHANNELS in config.py, e.g. \"{path.stem}\": ['{top}'], "
                 f"and rerun: one noisy channel shouldn't cost every channel its epochs")

print("\nCondition    total  kept  dropped")
rows = []
for cond, code in cfg.EVENT_ID.items():
    total = int(np.sum(tone_events[:, 2] == code))
    kept = len(epochs[cond]) if cond in epochs.event_id else 0
    rows.append((cond, total, kept))
    print(f"{cond:<12} {total:5d} {kept:5d}  {total - kept:4d} ({100 * (total - kept) / max(total, 1):.0f}%)")
print()
for cond, total, kept in rows:
    if kept < 10:
        check(f"'{cond}' has at least 10 clean epochs", False, f"only {kept}")
    elif kept < 30:
        note(f"'{cond}' has only {kept} clean epochs", "its ERP will be noisy; ~30+ is better")
drop_rates = [100 * (t - k) / t for _, t, k in rows if t]
if drop_rates and max(drop_rates) - min(drop_rates) > 15:
    worst = rows[int(np.argmax(drop_rates))][0]
    note(f"Uneven loss between conditions ({min(drop_rates):.0f}%-{max(drop_rates):.0f}%)",
         f"most lost in {worst}. If the loud tones lose more, people may be flinching: tell the neuro-brain team")

# ---- What-if: how many would each threshold keep?
everything = mne.Epochs(raw, events, event_id={k: v for k, v in cfg.EVENT_ID.items() if v in events[:, 2]},
                        tmin=cfg.TMIN, tmax=cfg.TMAX, baseline=cfg.BASELINE, picks="eeg",
                        reject=None, preload=True)
p2p_all = np.ptp(everything.get_data(copy=True), axis=2).max(axis=1) * 1e6
print("If REJECT_UV were...   " + "   ".join(f"{t} µV: {100 * np.mean(p2p_all > t):.0f}% dropped"
                                            for t in (100, 150, 200)))

# ---- Figures
fig, ax = plt.subplots(figsize=(10, 3.6))
names = [r[0] for r in rows]
kept = np.array([r[2] for r in rows])
dropped = np.array([r[1] - r[2] for r in rows])
ax.bar(names, kept, color=KEPT, width=0.6, label="Kept")
ax.bar(names, dropped, bottom=kept + 0.3, color=DROPPED, width=0.6, label="Dropped")
for i, (k, d) in enumerate(zip(kept, dropped)):
    ax.text(i, k + d + 0.5, f"{k}/{k + d}", ha="center", va="bottom", color=INK, fontsize=9)
ax.axhline(30, color=LINE, ls="--", lw=0.8)
ax.text(len(names) - 0.5, 30, " 30 = rough minimum for a clean ERP", color=MUTED, ha="right", va="bottom", fontsize=9)
ax.set_ylabel("Epochs")
ax.set_title("Epochs kept vs dropped per tone")
ax.legend(loc="upper left", ncol=2)
fig.tight_layout()
fig.savefig(out / "check_step8_counts.png", dpi=120)
report.add_figure(fig, title="Kept vs dropped per condition",
                  caption="Blue = clean epochs that go into the ERP. Red = rejected. Loss should be similar across tones.")

fig, ax = plt.subplots(figsize=(10, 3.6))
bins = np.linspace(0, max(np.percentile(p2p_all, 99), cfg.REJECT_UV * 1.5), 50)
ax.hist(p2p_all[p2p_all <= cfg.REJECT_UV], bins=bins, color=KEPT, label="Kept")
ax.hist(p2p_all[p2p_all > cfg.REJECT_UV], bins=bins, color=DROPPED, label="Dropped")
ax.axvline(cfg.REJECT_UV, color=INK, lw=1)
ax.text(cfg.REJECT_UV, ax.get_ylim()[1], f" limit {cfg.REJECT_UV} µV", color=INK, va="top")
ax.set_xlabel("Biggest swing in the epoch, lowest to highest point, on the worst channel (µV)")
ax.set_ylabel("Epochs")
ax.set_title("How big each epoch's largest swing is")
ax.legend(loc="upper right")
fig.tight_layout()
fig.savefig(out / "check_step8_threshold.png", dpi=120)
report.add_figure(fig, title="Rejection threshold",
                  caption="Most epochs should sit in one clump well left of the line; artifacts form a tail to the right. "
                          "If the line cuts through the middle of the clump, the threshold is too strict.")

if len(epochs):
    ch = next((c for c in ("C3", "C4") if c in epochs.ch_names), epochs.ch_names[0])
    fig = epochs.plot_image(picks=[ch], show=False, title=f"{ch}: every kept epoch (rows) and their average (bottom)",
                            vmin=-30, vmax=30)[0]
    fig.savefig(out / "check_step8_image.png", dpi=120)
    report.add_figure(fig, title=f"All epochs at {ch}",
                      caption="Each row is one tone, coloured by voltage. A consistent blue band ~100 ms (N1) and red band "
                              "~200 ms (P2) across rows means the response is reliable. A row that stands out is a leftover artifact.")
    report.add_epochs(epochs, title="MNE epochs summary (incl. drop log)")
plt.close("all")

report.save(out / "check_step8.html", overwrite=True, open_browser=False)
print(f"\n{sum(results)}/{len(results)} checks passed.")
print(f"Open in a browser: {out / 'check_step8.html'}")