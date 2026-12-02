# Preprocessing: EEG → N1/P2 pipeline + dashboard

This folder turns raw DSI-7 EEG recordings (EDF + Trigger Hub markers) into clean epochs, N1/P2 measurements, grand averages across participants, and a one-page **EEG dashboard** for the neuro-brain team (an Overview tab plus one tab per participant).

```
preprocessing/
├── .venv/                  # the virtual environment (created by you, never committed)
├── config.py               # all settings: paths, filters, trigger codes, ERP windows
├── pipeline.py             # processes every recording (Steps 1–11)
├── grand_average.py        # combines participants (Step 13)
├── amplitude.py            # N1–P2 amplitude per trial, per tone, and the loudness slope (called by pipeline.py)
├── make_dashboard.py       # bundles everything into ../shared/eeg_data.js
├── csv_loader.py           # backup loader, only if an EDF is unusable
├── requirements.txt        # the exact packages everyone installs
├── README.md               # this file
├── data/
│   └── raw/                # the .edf recordings (DATA_DIR), named sub-<ID>_ses-<NN>_run-<NN>_raw.edf; never committed
├── output/                 # created automatically, never committed
│   ├── run_summary.csv     #   one row per recording: OK / FAILED, bad channels, epochs kept
│   ├── dashboard_data/     #   one <recording>.json each, for the dashboard
│   ├── grand_average/      #   grand-average ERPs + all_participants_n1p2_peaks.csv
│   └── <recording>_...     #   clean epochs (.fif), ERPs (.fif/.csv), peaks, settings
├── dashboard/              # the standalone page (display only): open index.html
│   ├── index.html          #   page structure (hand-written)
│   ├── style.css           #   this page's top bar and heading (hand-written)
│   ├── app.js              #   draws the dashboard with the shared renderer (hand-written)
│   ├── DESIGN.md           #   the design explained
│   └── DESIGN.md           #   the design rules (same as web/DESIGN.md)
└── test-files/             # check scripts, one per stage of the pipeline
    └── output/             #   their pictures (created automatically)
```

---

## 1. What is a virtual environment?

A **virtual environment** ("venv") is a private copy of Python that belongs to just this folder. It has its own set of installed packages.

Without one, every package you `pip install` goes into one shared Python on your computer. That causes problems:

- **Projects break each other.** The experiment code (e.g. PsychoPy) may need one version of a package and this pipeline another. Installing one can silently break the other.
- **"Works on my machine."** Four teammates end up with four different package versions and get four different results, or errors.
- **Messy cleanup.** You can't easily undo what you installed globally.

With a venv:

- Everything this pipeline needs lives in `preprocessing/.venv/`, isolated from the rest of the project.
- Everyone installs the **same versions** from `requirements.txt`, so everyone's code behaves the same.
- If it ever gets broken, delete the `.venv` folder and recreate it in two minutes. Nothing else is affected.

> **Think of it like this:** `requirements.txt` is the recipe, `.venv/` is the kitchen each person builds from that recipe. We share the recipe (it's committed to Git); everyone builds their own kitchen (`.venv/` is never shared).

---

## 2. First-time setup (once per computer)

### Prerequisite: Python 3.10 or newer

Check what you have:

```bash
python3 --version      # macOS / Linux
py --version           # Windows
```

If it's missing or older than 3.10, install it from <https://www.python.org/downloads/>. On Windows, tick **"Add python.exe to PATH"** during installation.

### Create and fill the environment

Run these from inside the `preprocessing/` folder.

**macOS / Linux**

```bash
cd path/to/your-project/preprocessing
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

**Windows (PowerShell)**

```powershell
cd path\to\your-project\preprocessing
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**Windows (Command Prompt)**: same, but activate with `.venv\Scripts\activate.bat`.

### Check it worked

```bash
python -c "import mne; print(mne.__version__)"
```

You should see `1.13.x`.

---

## 3. Everyday use: before you start coding

Every time you open a **new terminal** to work on this pipeline:

1. Go to the folder:
   ```bash
   cd path/to/your-project/preprocessing
   ```
2. **Activate** the environment:
   - macOS / Linux: `source .venv/bin/activate`
   - Windows PowerShell: `.venv\Scripts\Activate.ps1`
3. Confirm it's active. Your prompt now starts with `(.venv)`:
   ```
   (.venv) you@laptop preprocessing %
   ```
4. Work as normal, e.g. `python pipeline.py` (see Section 6 for the full run).
5. When you're done (optional, or just close the terminal):
   ```bash
   deactivate
   ```

> **Golden rule:** if you don't see `(.venv)` at the start of your prompt, activate before running or installing anything.

### Not sure which Python you're using?

```bash
which python        # macOS / Linux
where python        # Windows
```

The path should point inside `preprocessing/.venv/`.

---

## 4. Using it in VS Code or Jupyter

**VS Code**

1. Open the `preprocessing/` folder (or the whole project).
2. Press `Ctrl+Shift+P` (`Cmd+Shift+P` on Mac) → **Python: Select Interpreter**.
3. Choose the one whose path contains `preprocessing/.venv` (if it isn't listed: **Enter interpreter path…** → `preprocessing/.venv/bin/python`).
4. New terminals in VS Code will now activate it automatically.
5. Check the bottom-right corner of the window while a `.py` file is open: it should say `.venv`, not `base` or `conda`.

> **Yellow squiggles under `import mne` / `numpy` / `pandas`, but the code runs fine?** VS Code is checking your code with a different Python (often conda's `base`) from the one the terminal runs it with. Do the steps above; if the squiggles stay, `Cmd+Shift+P` → **Developer: Reload Window**.

**Jupyter notebooks** (handy for viewing data interactively)

With the venv active:

```bash
pip install ipykernel
python -m ipykernel install --user --name neurotech-eeg --display-name "Neurotech EEG"
```

Then pick the **"Neurotech EEG"** kernel in Jupyter or VS Code's notebook view.

---
## Adding a new package

1. Activate the venv and install it: `pip install some-package`
2. Add it to `requirements.txt` (pin the version if it matters, e.g. `some-package==2.1.*`).
3. Commit `requirements.txt` and tell the team.
4. Everyone else runs: `pip install -r requirements.txt`

## After pulling new changes

If `requirements.txt` changed, re-run (with the venv active):

```bash
pip install -r requirements.txt
```

---

## 6. Running the pipeline

### Before the first run: `config.py`

| Setting | What to set |
|---------|-------------|
| `DATA_DIR` | The folder holding the `.edf` files. With the layout above: `ROOT / "data" / "raw"` (`ROOT` = this folder). Point it at the folder, not a file. |
| `STIM_CHANNEL`, `NON_EEG`, `EAR_REF_CHANNEL` | `"Trigger"`, `["Event"]`, `"LE"` for our DSI-7 files |
| `EVENT_ID` / `ALL_EVENT_CODES` | Trigger codes from the PsychoPy experiment (only the tones go in `EVENT_ID`) |
| `BAD_CHANNELS` | Channels to drop by hand, **per recording**: `{"all": [], "sub-P001_ses-01_run-01_raw": ["P4"]}` (file name without `.edf`) |
| `TONE_GROUPS` | Which tones count as "quieter" and "louder", in the real quiet → loud order |

> **Loudness conditions (final design):** five levels, one trigger code each: 4 = 70 dB, 5 = 75, 6 = 80, 7 = 85, 8 = 90 (`EVENT_ID` / `LOUDNESS_LEVELS`). Picture category is marked by the image codes 1/2/3.
>
> **Old-design recordings:** `LP_PsychoPy-Test_002_raw` was recorded with the earlier 2-level pilot (codes 4–9 = picture category × 70/90). Its codes mean something else, so it lives in `data/old_design/`, outside `DATA_DIR`, and is not processed.

Check `DATA_DIR` finds your files:

```bash
python -c "import config; print(config.DATA_DIR); print(list(config.DATA_DIR.glob('*.edf')))"
```

### Every run

With the venv active, from `preprocessing/`:

```bash
python pipeline.py          # process every .edf in DATA_DIR
python make_dashboard.py    # grand averages + bundle everything into ../shared/eeg_data.js
open dashboard/index.html   # Mac (Windows: start dashboard\index.html)
```

- `pipeline.py` ends with a **run summary**: one row per recording, `OK` or `FAILED` with the reason. A failed file is skipped; the others still run.
- **Pilot settings (temporary):** while the only recordings are short pilot runs (3 tones per level), run `python pilot.py` instead of `make_dashboard.py`. It is the same build, except that a level counts with 1+ clean epochs instead of 10, so the per-level graphs aren't empty. The station's Refresh uses it automatically while the file exists. Delete `pilot.py` once full recordings (15 tones per level) exist.
- `make_dashboard.py` also runs the grand average, so you don't need `python grand_average.py` separately (run it alone only if you want just the CSV/FIF files).
- Added a recording? Rerun both commands and reload the page (hard refresh, `Cmd+Shift+R`, if the numbers look old).
- Only changed the page's design? Just reload: no need to rerun Python.
- The same dashboard also opens inside the study station: start the station (`start-mac.command`), then choose **Dashboard** in the sidebar menu. Both pages read the same files in the repo's `shared/` folder, so there is nothing to copy: `eeg_data.js` (GENERATED by `make_dashboard.py`; never edit or commit), `eeg_dashboard.js` and `eeg_dashboard.css` (the dashboard itself) and `tokens.css` (colours and fonts). Neither page loads anything from the other's folder. After new recordings are saved to `DATA_DIR`, click **Refresh** on the station's dashboard: it runs `pipeline.py` and then `make_dashboard.py` with this folder's `.venv` and reloads the page when done (log: `output/dashboard_refresh.log`). The standalone `dashboard/index.html` has no Refresh button, because a page opened from disk can't run Python. Keep the rules in `eeg_dashboard.css` scoped under `.dash`, so they don't restyle the station (see `DESIGN.md`).

The pipeline **only reads** the raw EDF files. It never modifies or moves them. Everything it creates goes into `output/` and `../shared/eeg_data.js`.

### Checking each stage (`test-files/`)

Each script runs the pipeline up to a stage on one recording and prints PASS / FAIL / NOTE lines, plus pictures in `test-files/output/`. They use the first `.edf` in `DATA_DIR`, or pass a path: `python test-files/check_step_8.py '/path/to/file.edf'`.

| Script | Checks |
|--------|--------|
| `check_steps_1_2.py` | Loading, channel names, linked-ears reference, sensor positions |
| `check_steps_3_4.py` | Trigger codes and counts, event timing, filtering |
| `inspect_unknown_codes.py` | Where unexplained trigger codes occur |
| `visualise_filtering.py` | Before/after filtering pictures (`--interactive` for a scrollable viewer) |
| `check_steps_5_7.py` | Bad channels, ICA blink removal, dropping bads |
| `check_step_8.py` | Epochs: baseline, rejection, kept vs dropped, which channels caused drops |
| `check_step_9.py` | ERPs and the N1/P2 peak table, signal-to-noise, split-half reliability |
| `make_dashboard_test.py` | `shared/eeg_data.js` is complete, both pages load it, and the numbers (including N1–P2 amplitude) agree (run after `pipeline.py`) |
