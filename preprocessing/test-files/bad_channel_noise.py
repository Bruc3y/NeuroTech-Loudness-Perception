"""Checks Steps 5-7 (bad channels, ICA blink removal, drop bads + reference) and makes an HTML page of figures.

Lives in preprocessing/test-files/. Run with the venv active:
    python test-files/check_steps_5_7.py                      # first .edf in DATA_DIR
    python test-files/check_steps_5_7.py /full/path/file.edf  # or a specific file
"""
import sys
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
                      load_raw, manual_bad_channels, run_ica, setup_channels)

mne.set_log_level("ERROR")
BEFORE, AFTER, FLAG = "#a3a3a3", "#257de0", "#d03b3b"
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


# ---- Steps 1-4 (already tested)
path = Path(sys.argv[1]) if len(sys.argv) > 1 else next(iter(sorted(cfg.DATA_DIR.glob("*.edf"))), None)
if path is None or not path.exists():
    sys.exit(f"No EDF found. Check DATA_DIR in config.py ({cfg.DATA_DIR}) or pass a path.")
print(f"Checking: {path}\n")
raw = setup_channels(load_raw(path))
events = get_events(raw)
raw, _ = filter_raw(raw)
sf = raw.info["sfreq"]
out = TEST_DIR / "output"
out.mkdir(parents=True, exist_ok=True)
report = mne.Report(title=f"Steps 5-7 check - {path.stem}")
all_eeg = raw.copy().pick("eeg").ch_names

# =========================================================== STEP 5: bad channels
print("\n----- Step 5: bad channels -----")
data5 = raw.get_data().copy()
raw = find_bad_channels(raw)
bads = list(raw.info["bads"])
manual = manual_bad_channels(path.stem)
sd = raw.get_data(picks=all_eeg).std(axis=1) * 1e6
med = np.median(sd)

print("\nChannel   SD (µV)   x median   reason")
for ch, s in zip(all_eeg, sd):
    why = ("flat (< 0.5 µV)" if s < 0.5 else "noisy (> 5x median)" if s > 5 * med
           else "listed in BAD_CHANNELS" if ch in manual else "")
    print(f"{ch:<8}  {s:7.1f}   {s / med:7.1f}   {'BAD: ' + why if ch in bads else ''}")
print()

check("Step 5 only marks channels; data unchanged", np.array_equal(raw.get_data(), data5))
check("Bad channels are real EEG channels", set(bads) <= set(all_eeg), f"bads: {bads or 'none'}")
check("Manual BAD_CHANNELS for this file are included", set(manual) & set(all_eeg) <= set(bads),
      f"listed for this file: {manual or 'none'}")
check("At most 1 bad channel (more means the recording may not be usable)", len(bads) <= 1,
      f"{len(bads)} bad")
key_bad = [c for c in ("C3", "C4") if c in bads]
if key_bad:
    note(f"Main N1/P2 channel(s) {key_bad} are bad", "tell the neuro-brain team")
borderline = [ch for ch, s in zip(all_eeg, sd) if ch not in bads and s > 2.5 * med]
if borderline:
    note(f"Borderline noisy (2.5-5x median), kept: {borderline}", "look at them in the figures below")

fig, ax = plt.subplots(figsize=(9, 3.4))
ax.bar(all_eeg, sd, color=[FLAG if c in bads else AFTER for c in all_eeg], width=0.6)
ax.axhline(5 * med, color=MUTED, ls="--", lw=0.8)
ax.text(len(all_eeg) - 0.5, 5 * med, " noisy limit (5x median)", color=MUTED, va="bottom", ha="right", fontsize=9)
for i, s in enumerate(sd):
    ax.text(i, s, f"{s:.0f}", ha="center", va="bottom", color=INK, fontsize=9)
ax.set_ylabel("SD after filtering (µV)")
ax.set_title("Signal size per channel (red = marked bad)")
fig.tight_layout()
report.add_figure(fig, title="Step 5: bad channels",
                  caption="Each bar is a channel's overall signal size. A bar far above the others means poor contact.")
fig.savefig(out / "check_step5_channels.png", dpi=120)

# =========================================================== STEP 6: ICA
print("\n----- Step 6: ICA (blink removal) -----")
before_ica = raw.copy()
stim_before = raw.get_data(picks=[cfg.STIM_CHANNEL]).copy()
raw, ica, raw_ica = run_ica(raw)
good = [c for c in all_eeg if c not in bads]

check("ICA fitted on the good channels only", ica.n_components_ <= len(good),
      f"{ica.n_components_} components from {len(good)} good channels")
check("Removed components are valid indices", all(0 <= i < ica.n_components_ for i in ica.exclude),
      f"removed: {ica.exclude or 'none'}")
check("Trigger channel untouched by ICA", np.array_equal(raw.get_data(picks=[cfg.STIM_CHANNEL]), stim_before))
if not cfg.USE_ICA:
    check("USE_ICA = False, so the data is unchanged", np.allclose(raw.get_data(), before_ica.get_data()))
elif not ica.exclude:
    note("ICA found no blink components", f"no component correlated > {cfg.ICA_EOG_THRESHOLD} with "
         f"{cfg.EOG_PROXY}; fine if few blinks were detected below, otherwise Step 8 rejection must catch them")
else:
    if len(ica.exclude) > 2:
        note(f"{len(ica.exclude)} components removed", "more than usual: check they all look like blinks")
    # A blink component should load most heavily on the front of the head
    mix = np.abs(ica.get_components())          # channels x components
    names = ica.ch_names
    front = [names.index(c) for c in names if c.startswith("F")]
    back = [names.index(c) for c in names if c.startswith("P")]
    for comp in ica.exclude:
        f, b = mix[front, comp].mean(), mix[back, comp].mean()
        check(f"Removed component {comp} is strongest at the front (blink-like)", f > b,
              f"front {f:.2f} vs back {b:.2f}")

# How much did ICA change each channel? Blinks are frontal, so F3/F4 should change most.
diff = (before_ica.get_data(picks=good) - raw.get_data(picks=good)).std(axis=1) * 1e6
print("\nChannel   removed by ICA (µV SD)")
for ch, d in zip(good, diff):
    print(f"{ch:<8}  {d:6.2f}")
if ica.exclude and cfg.USE_ICA:
    fr = [d for c, d in zip(good, diff) if c.startswith("F")]
    pa = [d for c, d in zip(good, diff) if c.startswith("P")]
    if fr and pa:
        check("ICA removed more at the front than the back", np.mean(fr) > np.mean(pa),
              f"front {np.mean(fr):.1f} µV vs back {np.mean(pa):.1f} µV")

# Blink-locked average before vs after ICA
proxy = next((c for c in cfg.EOG_PROXY if c in good), None)
blinks = mne.preprocessing.find_eog_events(before_ica, ch_name=proxy) if proxy else np.empty((0, 3))
print(f"\nBlinks detected on {proxy}: {len(blinks)} (~{len(blinks) / (raw.times[-1] / 60):.0f} per minute)")
if len(blinks) >= 5:
    kw = dict(tmin=-0.5, tmax=0.5, baseline=(-0.5, -0.3), picks=good, preload=True, reject=None)
    bb = mne.Epochs(before_ica, blinks, **kw).average()
    ba = mne.Epochs(raw, blinks, **kw).average()
    show = [c for c in ("F3", "F4", "C3", "C4", "Pz") if c in good]
    fig, axes = plt.subplots(1, len(show), figsize=(3 * len(show), 3.2), sharey=True)
    for ax, c in zip(np.atleast_1d(axes), show):
        ax.axhline(0, color=GRID, lw=1)
        ax.plot(bb.times * 1000, bb.copy().pick([c]).data[0] * 1e6, color=BEFORE, lw=1.8, label="Before ICA")
        ax.plot(ba.times * 1000, ba.copy().pick([c]).data[0] * 1e6, color=AFTER, lw=2, label="After ICA")
        ax.set_title(c)
        ax.set_xlabel("ms from blink")
    np.atleast_1d(axes)[0].set_ylabel("µV")
    np.atleast_1d(axes)[-1].legend(loc="upper right")
    fig.suptitle(f"Average of {len(blinks)} blinks: grey = before ICA, blue = after", x=0.01, ha="left",
                 fontweight="bold")
    fig.tight_layout()
    report.add_figure(fig, title="Step 6: blinks before vs after ICA",
                      caption="If ICA worked, the big grey bump (a blink) is mostly gone in blue, especially at F3/F4. "
                              "If blue still has the bump, epoch rejection in Step 8 has to catch those blinks.")
    fig.savefig(out / "check_step6_blinks.png", dpi=120)
else:
    note("Too few blinks detected to plot a blink average")

report.add_ica(ica, title="Step 6: ICA components", inst=raw_ica)

# =========================================================== STEP 7: drop bads + reference
print("\n----- Step 7: bad channels + reference -----")
before7 = raw.copy()
raw = handle_bads_and_reference(raw)
remaining = raw.copy().pick("eeg").ch_names

if cfg.INTERPOLATE_BADS:
    check("Bad channels were interpolated (kept, no longer marked bad)",
          set(bads) <= set(remaining) and not raw.info["bads"])
else:
    check("Bad channels were dropped", not (set(bads) & set(raw.ch_names)), f"dropped: {bads or 'none'}")
check("No channels still marked bad", not raw.info["bads"])
check("At least 5 EEG channels left", len(remaining) >= 5, f"{len(remaining)}: {remaining}")
erp_left = [c for c in cfg.ERP_CHANNELS if c in remaining]
check("C3 or C4 still available for N1/P2", any(c in remaining for c in ("C3", "C4")), f"ERP channels left: {erp_left}")
if cfg.REFERENCE == []:
    same = all(np.allclose(raw.get_data(picks=[c]), before7.get_data(picks=[c])) for c in remaining)
    check("REFERENCE = [] left the linked-ears data unchanged", same)
check("Trigger channel still present", cfg.STIM_CHANNEL in raw.ch_names)

# 10 s around the first blink: before Steps 5-7 vs after
t0 = max(0, (blinks[0, 0] - raw.first_samp) / sf - 5) if len(blinks) else 0
t0 = min(t0, raw.times[-1] - 10)
i0, i1 = int(t0 * sf), int((t0 + 10) * sf)
t = raw.times[i0:i1]
fig, axes = plt.subplots(len(all_eeg), 1, figsize=(13, 1.3 * len(all_eeg) + 1), sharex=True)
for ax, c in zip(axes, all_eeg):
    ax.plot(t, before_ica.get_data(picks=[c])[0, i0:i1] * 1e6, color=BEFORE, lw=1.0)
    if c in raw.ch_names:
        ax.plot(t, raw.get_data(picks=[c])[0, i0:i1] * 1e6, color=AFTER, lw=1.2)
    else:
        ax.text(0.5, 0.5, "dropped (bad channel)", transform=ax.transAxes, ha="center", color=FLAG, fontweight="bold")
    ax.set_ylabel(c, rotation=0, ha="right", va="center", color=INK, fontweight="bold")
    ax.grid(axis="y", color=GRID, lw=0.6)
axes[0].set_title("10 s around a blink: grey = after filtering only, blue = after Steps 5-7 (µV)")
axes[-1].set_xlabel("Time (s)")
fig.tight_layout()
report.add_figure(fig, title="Steps 5-7: before vs after",
                  caption="Blinks show up as big slow bumps, largest at F3/F4. Dropped channels are labelled.")
fig.savefig(out / "check_steps5-7_signals.png", dpi=120)
plt.close("all")

report.save(out / "check_steps5-7.html", overwrite=True, open_browser=False)
print(f"\n{sum(results)}/{len(results)} checks passed.")
print(f"Open in a browser: {out / 'check_steps5-7.html'}")