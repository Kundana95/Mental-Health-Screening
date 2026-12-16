# EEG image module

This is a separate experimental EEG waveform-image similarity service used by Mindful. It is not a diagnostic system. Its model was trained on a small research dataset, and the supplied configuration records that it did not perform better than chance on unseen participants. The interface must show that limitation with every result.

## Files

- `eeg_api.py` — FastAPI service and `POST /api/schizophrenia/eeg/analyze` endpoint.
- `eeg_inference.py` — image checks, trace processing, and model inference.
- `eeg_image_model_v2.joblib` — required model artifact; distributed separately from Git in the Mindful handover ZIP.
- `eeg_image_model_v2_config.json` — preprocessing, compatibility, validation, and disclaimer metadata.
- `requirements.txt` — isolated Python dependency pins.
- `tests/test_context_api.py` — three unittest cases for request/context behavior; model inference is mocked in these tests.

The earlier handoff README referenced `test_predict.py`, `test_images/`, and `validation_results_v2.csv`. Those files are not present in this package and are not included in the handover archive. No participant EEG dataset is supplied. Do not invent replacement validation data or describe synthetic image testing as clinical validation.

## Install the separate environment

From this directory, using Python 3.13 (64-bit):

```powershell
py -3.13 -m venv .eegvenv
.\.eegvenv\Scripts\python.exe -m pip install --upgrade pip
.\.eegvenv\Scripts\python.exe -m pip install -r requirements.txt
```

Keep this environment separate from the main backend environment. The EEG package pins its own NumPy, SciPy, scikit-learn, and joblib versions. The backend launcher starts this service on `127.0.0.1:8001`.

## Run and test

```powershell
.\.eegvenv\Scripts\python.exe -m uvicorn eeg_api:app --host 127.0.0.1 --port 8001
```

In a second terminal, run the available request/context tests:

```powershell
.\.eegvenv\Scripts\python.exe -m unittest discover -s tests -v
```

The API accepts 1–5 JPG/JPEG/PNG images plus calibration values (sensitivity, paper speed, duration, and montage). It returns an experimental category or `unable`, a model similarity value that is not an illness probability, compatibility details, and explicit validation limitations. Preserve these labels, field semantics, preprocessing, and abstention checks.

The app applies local consent and age rules to optional narrative reporting. EEG images are processed by the separate inference endpoint; do not send them to Gemini or another external provider. The `.env` loader is shared with the main backend, but model inference does not require a Gemini key.
