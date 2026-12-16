# Status
Excluded from user-facing reports.

# Notebook experiment (sctizo.ipynb)
Data: Reddit Mental Health Dataset (Low et al., Zenodo record 3941387). Posts from the schizophrenia community against personalfinance, relationships, meditation and teaching, balanced to 15,370 posts and split by author. Inputs: free text. Output: closer to schizophrenia-community or general-community posts.
Word2Vec with linear SVM: accuracy 0.938, F1 0.939.

# Limitations
The label is the community a post came from, not a diagnosis. The comparison communities include no other mental health topics. A sample post about grief and suicidal thoughts was classed as schizophrenia-community.
