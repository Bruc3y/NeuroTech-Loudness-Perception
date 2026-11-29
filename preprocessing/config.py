#All pipeline settings live here, so the report can show excatly what was done. 

from pathlib import Path

#Folder path settings
ROOT = Path(__file__).resolve().parent #points to the peprocessing/ folder
DATA_DIR = ROOT / "data" / "raw" #where .edf files live
OUT_DIR = ROOT / "output" #where to save processed files and reports 

#Channels 
STIM_CHANNEL = "Trigger" #trigger channel name: check raw.ch_names
NON_EEG = ["Event"] #auxillary channels for testing 
BAD_CHANNELS = {
    "all": [],
    "LP_PsychoPy-Test_002_raw": ["P4"]
} #channels to drop before processing (e.g., noisy channels)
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
ALL_EVENT_CODES = {"pleasant": 1, "neutral": 2, "unpleasant": 3, "tone_1": 4, "tone_2": 5, 
            "tone_3": 6, "tone_4": 7, "tone_5": 8, "tone_6": 9, "loudness_prompt": 10, 
            "loudness_response": 11, "unknown_12":12, "unknown_13": 13, "unknown_15": 15} #event codes for epoching

EVENT_ID = {"tone_1": 4, "tone_2": 5, "tone_3": 6, "tone_4": 7, "tone_5": 8, "tone_6": 9} #only the tones are used for ERP analysis

TMIN, TMAX = -0.2, 0.6 #seconds around each sound onset
BASELINE = (None, 0) #subtract mean of the pre-stimulus period 
REJECT_UV = 150 #drop epochs whose peak-to-peak amplitude exceeds this 
TRIGGER_DELAY_S = 0.0 #measured delay between trigger and actual sound onset

#ERP measurement
N1_WINDOW = (0.08, 0.15) #seconds
P2_WINDOW = (0.15, 0.25) 
ERP_CHANNELS = ["C3", "C4", "F3", "F4", "Pz"] #No Fz/ Cz on the headset, C3/ C4 are closest to the vertex
TOPO_TIMES = [0.1, 0.2] #times for the scalp maps (N1, P2)

#Making summary across participants and for compiling a dashboard
TONE_GROUPS = {"quieter": ["tone_1", "tone_2", "tone_3"],
               "louder": ["tone_4", "tone_5", "tone)6"]}

DASHBOARD_DIR = ROOT / "dashboard"