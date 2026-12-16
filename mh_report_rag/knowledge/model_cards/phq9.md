# Intended use
Screening for depressive symptoms. The report scores PHQ-9 by adding the nine answers. No machine learning model is used.

# Notebook experiment (phq9.ipynb)
Data: "PHQ-9_Dataset_5th Edition.csv", 682 rows, 679 after removing duplicates. Inputs: nine answers coded 0 to 3. Output: severity band.
Test accuracy: logistic regression 0.971, random forest 0.787, decision tree 0.610. Applying the score cut-offs directly matched every label, so a model adds nothing.
