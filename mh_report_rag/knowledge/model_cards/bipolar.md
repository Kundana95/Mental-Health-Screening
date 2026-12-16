# Status
Shown only as a fixed experimental note (see policy.py). The type label is never shown.

# Notebook experiment (bipolar.ipynb)
Data: "Dataset-Mental-Disorders.csv", 120 records. Inputs: Sadness, Euphoric, Exhausted, Sleep dissorder, Mood Swing, Aggressive Response, Admit Mistakes, Overthinking, Concentration, Optimisim. Output: Bipolar Type 1, Bipolar Type 2 or No Bipolar Indication.
Random forest (300 trees): training accuracy 0.978, test accuracy 1.0 on 30 rows.

# Limitations
Very small sample. Not a validated instrument. The "model scores" are uncalibrated and must not be read as probabilities of illness.
