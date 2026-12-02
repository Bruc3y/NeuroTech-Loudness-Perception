"""Checks Step 9 (averaging epochs into ERPs and measuring N1/P2) and plots the loudness effect.

Lives in preprocessing/test-files/. Run with the venv active:
    python test-files/check_step_9.py                      # first .edf in DATA_DIR
    python test-files/check_step_9.py /full/path/file.edf  # or a specific file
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
                      load_raw, make_epochs, measure_erps, run_ica, setup_channels)

mne.set_log_level("ERROR")
# ordinal blue ramp: quietest (light) -> loudest (dark)
RAMP = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e"]
INK, MUTED, GRID, BLUE, GREY = "#1f1f1f", "#6b6b6b", "#e6e6e6", "#257de0", "#a3a3a3"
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


# ---- Steps 1-8 (already tested)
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
epochs = make_epochs(raw, events)
out = TEST_DIR / "output"
out.mkdir(parents=True, exist_ok=True)
report = mne.Report(title=f"Step 9 check - {path.stem}")

# =========================================================== STEP 9
print("\n----- Step 9: ERPs and N1/P2 -----")
evokeds, peaks = measure_erps(epochs)
conds = list(evokeds)
chans = [c for c in cfg.ERP_CHANNELS if c in epochs.ch_names]
main = [c for c in ("C3", "C4") if c in chans] or chans[:1]
print()

# 1. The averaging itself
check("One ERP per condition", conds == list(epochs.event_id), f"{conds}")
check("Each ERP averages all of its clean epochs",
      all(evokeds[c].nave == len(epochs[c]) for c in conds),
      ", ".join(f"{c}: {evokeds[c].nave}" for c in conds))
c0 = conds[0]
check("ERP = mean of the epochs (recomputed independently)",
      np.allclose(evokeds[c0].data, epochs[c0].get_data(copy=True).mean(axis=0)))

# 2. The peak table
cols = {"condition", "channel", "component", "peak_latency_ms", "peak_uv", "mean_uv", "n_epochs"}
check("Peak table has the expected columns", cols <= set(peaks.columns), f"{list(peaks.columns)}")
check("One row per condition x channel x component", len(peaks) == len(conds) * len(chans) * 2,
      f"{len(peaks)} rows = {len(conds)} conditions x {len(chans)} channels x 2")
n1, p2 = peaks[peaks.component == "N1"], peaks[peaks.component == "P2"]
n1_ok = n1.peak_latency_ms.dropna().between(cfg.N1_WINDOW[0] * 1000 - 1, cfg.N1_WINDOW[1] * 1000 + 1).all()
p2_ok = p2.peak_latency_ms.dropna().between(cfg.P2_WINDOW[0] * 1000 - 1, cfg.P2_WINDOW[1] * 1000 + 1).all()
check("All N1 and P2 latencies fall inside their windows", n1_ok and p2_ok)
check("Amplitudes are in a believable range (< 50 µV)", peaks[["peak_uv", "mean_uv"]].abs().max().max() < 50,
      f"largest {peaks[['peak_uv', 'mean_uv']].abs().max().max():.1f} µV")

# Recompute one row by hand with plain numpy
row = peaks[(peaks.condition == c0) & (peaks.channel == main[0]) & (peaks.component == "N1")].iloc[0]
ev = evokeds[c0]
w = (ev.times >= cfg.N1_WINDOW[0]) & (ev.times <= cfg.N1_WINDOW[1])
y = ev.data[ev.ch_names.index(main[0]), w] * 1e6
check(f"Hand-computed N1 at {main[0]} matches the table",
      np.isclose(y.min(), row.peak_uv, atol=0.01) and np.isclose(y.mean(), row.mean_uv, atol=0.01),
      f"peak {y.min():.2f} vs {row.peak_uv:.2f} µV, mean {y.mean():.2f} vs {row.mean_uv:.2f} µV")

# 3. Is the response real? (data quality, reported as notes)
print()
for c in main:
    sub = peaks[peaks.channel == c]
    neg = (sub[sub.component == "N1"].peak_uv < 0).mean()
    pos = (sub[sub.component == "P2"].peak_uv > 0).mean()
    if neg < 1 or pos < 1:
        note(f"At {c}, N1 is negative in {neg:.0%} and P2 positive in {pos:.0%} of tones",
             "expected 100%; the response may be weak or noisy")
edge = peaks[((peaks.component == "N1") & peaks.peak_latency_ms.round().isin(
    [round(cfg.N1_WINDOW[0] * 1000), round(cfg.N1_WINDOW[1] * 1000)])) |
    ((peaks.component == "P2") & peaks.peak_latency_ms.round().isin(
        [round(cfg.P2_WINDOW[0] * 1000), round(cfg.P2_WINDOW[1] * 1000)]))]
edge = edge[edge.channel.isin(main)]
if len(edge):
    note(f"{len(edge)} peak(s) at C3/C4 sit exactly on a window edge (probably no clear peak there)",
         ", ".join(f"{r.condition} {r.channel} {r.component}" for r in edge.itertuples()))

# Signal-to-noise: N1 size vs the wobble in the pre-tone baseline, all tones pooled
pooled = epochs.average()
base = pooled.copy().crop(cfg.TMIN, 0).data.std(axis=1) * 1e6
for c in main:
    i = pooled.ch_names.index(c)
    n1_size = abs(pooled.copy().pick([c]).crop(*cfg.N1_WINDOW).data.min()) * 1e6
    snr = n1_size / base[i]
    (check if snr >= 3 else note)(f"N1 at {c} stands out from the noise (all tones pooled)",
                                  *([snr >= 3] if snr >= 3 else []),
                                  f"N1 {n1_size:.1f} µV vs baseline noise {base[i]:.1f} µV = {snr:.1f}x; 3x+ is clear")

# Split-half reliability: do odd and even trials give the same ERP?
data = epochs.get_data(copy=True)
odd, even = data[0::2].mean(0), data[1::2].mean(0)
win = (epochs.times >= 0) & (epochs.times <= 0.3)
for c in main:
    i = epochs.ch_names.index(c)
    r = np.corrcoef(odd[i, win], even[i, win])[0, 1]
    (check if r >= 0.5 else note)(f"ERP at {c} is reproducible (odd vs even trials, 0-300 ms)",
                                  *([r >= 0.5] if r >= 0.5 else []), f"r = {r:.2f}; 0.5+ is good")

# 4. The loudness effect (information for the neuro-brain team, not pass/fail)
print("\nMean amplitude (µV) by tone, averaged over " + "/".join(main) + ":")
levels = np.arange(1, len(conds) + 1)
trend = {}
for comp in ("N1", "P2"):
    vals = [peaks[(peaks.condition == c) & (peaks.component == comp) & peaks.channel.isin(main)].mean_uv.mean()
            for c in conds]
    trend[comp] = vals
    slope = np.polyfit(levels, vals, 1)[0] if len(conds) > 2 else np.nan
    print(f"   {comp}: " + "  ".join(f"{c} {v:5.2f}" for c, v in zip(conds, vals)) + f"   slope {slope:+.2f} µV per step")
print("   If tone_1 -> tone_6 is quiet -> loud, a bigger response for louder tones means N1 more negative "
      "(negative slope) and P2 more positive (positive slope).")

# ---- Figures
fig, axes = plt.subplots(1, len(main), figsize=(6.5 * len(main), 4), sharey=True)
for ax, c in zip(np.atleast_1d(axes), main):
    ax.axhline(0, color=GRID, lw=1)
    ax.axvline(0, color=INK, lw=0.8)
    for (lo, hi), lab in [(cfg.N1_WINDOW, "N1"), (cfg.P2_WINDOW, "P2")]:
        ax.axvspan(lo * 1000, hi * 1000, color=BLUE, alpha=0.06, lw=0)
        ax.text((lo + hi) / 2 * 1000, 1, lab, transform=ax.get_xaxis_transform(), ha="center", va="top",
                color=MUTED, fontsize=9)
    for k, cond in enumerate(conds):
        e = evokeds[cond]
        ax.plot(e.times * 1000, e.copy().pick([c]).data[0] * 1e6, color=RAMP[k % len(RAMP)], lw=1.8,
                label=f"{cond} (n={e.nave})")
    ax.set_title(f"ERP at {c}, one line per tone")
    ax.set_xlabel("Time from tone onset (ms)")
    ax.grid(axis="y", color=GRID, lw=0.6)
np.atleast_1d(axes)[0].set_ylabel("µV")
np.atleast_1d(axes)[-1].legend(loc="lower right", fontsize=8)
fig.tight_layout()
fig.savefig(out / "check_step9_erps.png", dpi=120)
report.add_figure(fig, title="ERPs per tone", caption="Light = tone_1, dark = tone_6. "
                  "Look for a dip in the N1 band and a bump in the P2 band.")

fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
for ax, comp in zip(axes, ("N1", "P2")):
    ax.axhline(0, color=GRID, lw=1)
    ax.plot(levels, trend[comp], color=BLUE, lw=2, marker="o", ms=8, mec="white", mew=2)
    for x, v in zip(levels, trend[comp]):
        ax.text(x, v, f" {v:.1f}", color=INK, fontsize=9, va="bottom")
    ax.set_xticks(levels, conds)
    ax.set_title(f"{comp} mean amplitude by tone ({'/'.join(main)})")
    ax.set_ylabel("µV")
    ax.grid(axis="y", color=GRID, lw=0.6)
fig.tight_layout()
fig.savefig(out / "check_step9_loudness.png", dpi=120)
report.add_figure(fig, title="Loudness effect", caption="If the tones go from quiet to loud, N1 should get more "
                  "negative and P2 more positive from left to right. One participant is only a first look.")

c = main[0]
i = epochs.ch_names.index(c)
fig, ax = plt.subplots(figsize=(9, 3.4))
ax.axhline(0, color=GRID, lw=1)
ax.plot(epochs.times * 1000, odd[i] * 1e6, color=GREY, lw=1.8, label="Odd trials")
ax.plot(epochs.times * 1000, even[i] * 1e6, color=BLUE, lw=1.8, label="Even trials")
ax.set_title(f"Split-half check at {c}: two independent halves of the data")
ax.set_xlabel("Time from tone onset (ms)")
ax.set_ylabel("µV")
ax.legend(loc="lower right")
fig.tight_layout()
fig.savefig(out / "check_step9_splithalf.png", dpi=120)
report.add_figure(fig, title="Split-half reliability", caption="If both halves show the same dip and bump, the "
                  "ERP is real and not noise.")

fig = pooled.plot_topomap(times=cfg.TOPO_TIMES, show=False)
report.add_figure(fig, title="Scalp maps (all tones pooled)", caption="Only 7 sensors: read as rough trends.")
report.add_html(peaks.to_html(index=False), title="Peak table")
plt.close("all")
report.save(out / "check_step9.html", overwrite=True, open_browser=False)
print(f"\n{sum(results)}/{len(results)} checks passed.")
print(f"Open in a browser: {out / 'check_step9.html'}")