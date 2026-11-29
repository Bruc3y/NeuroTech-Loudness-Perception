# Preprocessing: EEG → N1/P2 report pipeline

This folder turns raw EEG recordings (EDF + Trigger Hub markers) into clean epochs, N1/P2 measurements, and an HTML report for the neuro-brain team. For the step-by-step walkthrough, see the **build guide** (`N1P2_pipeline_build_guide.html`).

```
preprocessing/
├── .venv/              # the virtual environment
├── config.py           # all settings: paths, filters, trigger codes, ERP windows
├── pipeline.py         # the processing steps
├── csv_loader.py       # backup loader, only if an EDF is unusable
├── requirements.txt    # the exact packages everyone installs
├── output/             # reports + exported files (created automatically)
└── README.md           # this file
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
4. Work as normal:
   ```bash
   python pipeline.py
   ```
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
3. Choose the one whose path contains `preprocessing/.venv`.
4. New terminals in VS Code will now activate it automatically.

**Jupyter notebooks** (handy for viewing data interactively)

With the venv active:

```bash
pip install ipykernel
python -m ipykernel install --user --name neurotech-eeg --display-name "Neurotech EEG"
```

Then pick the **"Neurotech EEG"** kernel in Jupyter or VS Code's notebook view.

---

## 5. Team rules

| Do | Don't |
|----|-------|
| Create your own `.venv` from `requirements.txt` | Share, zip, email or commit the `.venv/` folder (it only works on the machine that made it) |
| Activate before running or installing anything | `pip install` without `(.venv)` showing |
| Change settings in `config.py` | Hard-code paths or numbers inside `pipeline.py` |
| Tell the team when you add a package (see below) | Install the pipeline's packages into PsychoPy's / the experiment's Python |

### Adding a new package

1. Activate the venv and install it: `pip install some-package`
2. Add it to `requirements.txt` (pin the version if it matters, e.g. `some-package==2.1.*`).
3. Commit `requirements.txt` and tell the team.
4. Everyone else runs: `pip install -r requirements.txt`

### After pulling new changes

If `requirements.txt` changed, re-run (with the venv active):

```bash
pip install -r requirements.txt
```

---

## 6. Running the pipeline

1. Check the paths and settings in `config.py` (data folder, trigger channel name, `EVENT_ID` codes).
2. With the venv active, from `preprocessing/`:
   ```bash
   python pipeline.py
   ```
3. Open `output/<recording>_report.html` in any browser.

The pipeline **only reads** the raw EDF files. It never modifies or moves them. Everything it creates goes into `output/`.
