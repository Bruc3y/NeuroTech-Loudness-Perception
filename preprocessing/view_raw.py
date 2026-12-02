import mne
raw = mne.io.read_raw_edf("/Users/lilyh/Documents/USC/Neurotech/2026_Fall/NN_Data-Pipeline/LP_PsychoPy-Test_002_raw.edf", preload=True)
raw.filter(0.1, 30)
raw.plot(duration=20, n_channels=10, block=True)   # click a channel name to mark it bad
print(raw.info["bads"])                          # copy these into BAD_CHANNELS in config.py