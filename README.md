# Vet case helper

Enter the temperature and tick the signs. The app ranks likely cattle and buffalo diseases and shows
the confirming test, treatment, dose and cautions from `disease_table.xlsx`.
It is decision support for a veterinarian. The veterinarian makes the diagnosis.

## Run on Windows

    pip install -r requirements.txt
    streamlit run app.py

## Change or add diseases

1. Edit the Claude sheet, then download it as .xlsx.
2. Save it in this folder as `disease_table.xlsx`, replacing the old file.

A new disease needs one row in **Diseases** and one column in **Sign scores** with the same name.
A new sign needs one row in **Sign scores**. No code change is needed.
Rows marked **Remove** are hidden. The app says what is wrong if the names do not match.
The app's banned-drug list and the anthrax alert are in `engine.py`, not in the Drug rules tab.

## Where cases are saved

- On your PC: `cases.csv` in this folder.
- On Streamlit Cloud: in a separate **private** repo, never in this public one. Create a private repo
  called `vet-cases` with a README, then fill the app secrets as in `.streamlit/secrets.toml.example`.
  Without this, Streamlit Cloud deletes saved cases when it restarts.

## Test

    pip install pytest
    pytest
