# Brewery Scale-Up Calculator

Streamlit app for scaling benchtop recipes to production brews (metric, °Plato).
Accounts for efficiency, evaporation, wort losses, packaging yield, hop utilisation and yeast pitching.

## Run locally
    pip install -r requirements.txt
    streamlit run brewery_scaleup.py

## Deploy (Streamlit Community Cloud)
1. Push these files to a GitHub repo (private is fine).
2. At share.streamlit.io choose "Create app", select the repo.
3. Main file path: `brewery_scaleup.py`. In Advanced settings pick Python 3.12 or 3.13.
4. Deploy. Use the app's Share settings to restrict who can view it.
