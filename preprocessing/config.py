#All pipeline settings live here, so the report can show excatly what was done. 

from pathlib import Path

#Folder path settings
ROOT = Path(__file__).resolve().parent #points to the peprocessing/ folder
DATA_DIR = ROOT / "data" / "raw" #where .edf files live, named sub-<ID>_ses-<NN>_run-<NN>_raw.edf (README "File naming")
OUT_DIR = ROOT / "output" #where to save processed files and reports

#Recordings left out of the analysis and the dashboard, by file name without .edf. pipeline.py skips them
#even if they are still in DATA_DIR and deletes their old results from OUT_DIR, on every machine.
EXCLUDED_RECORDINGS = [
    "mvp_bruce-12_2_26_raw",
    "mvp_bruce_12_1_26_raw",
]

#Channels 
STIM_CHANNEL = "Trigger" #trigger channel name: check raw.ch_names
NON_EEG = ["Event"] #auxillary channels for testing 
BAD_CHANNELS = {
    "all": [],
} #channels to drop before processing (e.g., noisy channels); key = recording name, e.g. "sub-P001_ses-01_run-01_raw": ["P4"]
INTERPOLATE_BADS = False #drop bad channels
MONTAGE = "colin27_1020"
EAR_REF_CHANNEL = "LE"

#Filter variables
NOTCH = 60.0
L_FREQ = 0.1 #high-pass: removes slow drift 
H_FREQ = 30.0 #low-pass: removes high frequency noise such as muscle noise
ICA_L_FREQ = 1.0 #stronger high-pass used only on the copy that fits ICA

#ICA (blink removal)
ICA_N_COMPONENTS = 0.99 #keep components explaining 99% of variance 
EOG_PROXY = ["F3", "F4"] #channels to use for blink detection
ICA_EOG_THRESHOLD = 0.7
USE_ICA = True #set false if the removed components don't clearly look like blinks

#Reference 
REFERENCE = [] #Keeps the headset's linked-ears reference

#Epochs
#Trigger codes from psychopy_pilot.py (5-level design, December 2026). Tone codes give the level only;
#the image category is the image code (1-3) sent just before the tone in the same trial.
#Recordings from the old 2-level design (codes 4-9 = pleasant/neutral/unpleasant x 70/90) use
#different meanings and must not be put in DATA_DIR.
ALL_EVENT_CODES = {"pleasant": 1, "neutral": 2, "unpleasant": 3, "70dB": 4, "75dB": 5,
            "80dB": 6, "85dB": 7, "90dB": 8, "break_start": 9, "loudness_prompt": 10,
            "loudness_response": 11, "run_start": 12, "run_complete": 13, "abort": 14,
            "baseline_start": 15} #event codes for epoching

#Old-design recordings are kept in data/old_design/ (outside DATA_DIR), e.g. LP_PsychoPy-Test_002_raw.
EVENT_ID = {"70dB": 4, "75dB": 5, "80dB": 6, "85dB": 7, "90dB": 8} #only the tones are used for ERP analysis
#Picture category (the independent variable): the image code sent just before each tone, in the same trial.
#Each tone epoch is labelled with it (epochs.metadata["category"]).
CATEGORY_CODES = {"pleasant": 1, "neutral": 2, "unpleasant": 3}

TMIN, TMAX = -0.2, 0.6 #seconds around each sound onset
BASELINE = (None, 0) #subtract mean of the pre-stimulus period 
REJECT_UV = 150 #drop epochs whose peak-to-peak amplitude exceeds this 
TRIGGER_DELAY_S = 0.0 #measured delay between trigger and actual sound onset

#ERP measurement
N1_WINDOW = (0.08, 0.15) #seconds
P2_WINDOW = (0.15, 0.25) 
ERP_CHANNELS = ["C3", "C4", "F3", "F4", "Pz"] #No Fz/ Cz on the headset, C3/ C4 are closest to the vertex
TOPO_TIMES = [0.1, 0.2] #times for the scalp maps (N1, P2)

#Whole-recording view on the participant page
RECORDING_VIEW_SFREQ = 50 #Hz; the whole run is resampled to this rate for drawing only (analysis uses full rate)
REST_BASELINE_S = 30 #length of the eyes-open baseline that starts at code 15 (psychopy_pilot.py)

#Making summary across participants and for compiling a dashboard
TONE_GROUPS = {"quieter": ["70dB", "75dB", "80dB"],
               "louder": ["85dB", "90dB"]}

DASHBOARD_DIR = ROOT / "dashboard"
# ONE shared data file read by BOTH web pages (preprocessing/dashboard/ and web/), so they stay in sync
# and neither page depends on the other. make_dashboard.py writes it; never edit it by hand.
SHARED_DATA_JS = ROOT.parent / "shared" / "eeg_data.js"

# --- Amplitude (amplitude.py) -----------------------------------------------
# Loudness value of each tone, used for the slope. Replace with the real levels (e.g. dB) when known,
# and set LOUDNESS_UNIT to match. Default numbering assumes EVENT_ID runs quiet -> loud.
# 5-level design: 70, 75, 80, 85, 90 dB (codes 4-8).
LOUDNESS_LEVELS = {"70dB": 70, "75dB": 75, "80dB": 80, "85dB": 85, "90dB": 90}
LOUDNESS_UNIT = "dB"              # e.g. "dB" once LOUDNESS_LEVELS holds dB values
N_PERMUTATIONS = 2000             # permutations for each participant's slope p-value
MAIN_CHANNELS = ["C3", "C4"]      # pre-chosen main measure = average of these, channel "C3/C4" (closest to Cz on a DSI-7);
                                  # the other ERP_CHANNELS are secondary
