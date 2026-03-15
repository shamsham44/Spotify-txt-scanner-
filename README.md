# SoundSYNC

SoundSYNC is a small OCR-to-Spotify prototype built around a simple frustration: you spot songs on an album cover, a setlist poster, or a gig flyer, and the only way to save them is usually to search Spotify one track at a time.

This app turns that into a single flow. Upload an image, extract the text, clean it into likely song queries, match the best Spotify candidates, and send the hits straight to your Liked Songs.

It is part product idea, part working prototype: a lightweight music-discovery tool for turning text in the real world into playable tracks with almost no manual search.

## What it does

- Uploads an image of an album cover, flyer, or poster
- Runs OCR with Tesseract to extract text from the image
- Filters noisy OCR output into likely track lines
- Searches Spotify for each extracted line
- Uses fuzzy matching to score the best candidate per line
- De-duplicates matches and checks whether a track is already liked
- Adds the new matches to your Spotify Liked Songs via the Spotify Web API

## Pipeline

1. The app preprocesses the uploaded image to improve OCR readability.
2. Tesseract extracts raw text from the image.
3. The text is cleaned into likely song or artist-title lines.
4. Each line is searched on Spotify with a few query variants.
5. Fuzzy matching ranks the best result for each line.
6. High-confidence matches are kept, deduplicated, and added to Liked Songs.

## Stack

- Streamlit for the UI
- Spotipy for Spotify OAuth and API calls
- Tesseract OCR via `pytesseract`
- Pillow for image preprocessing
- RapidFuzz for fuzzy matching
- python-dotenv for local secrets loading

## Local setup

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Install Tesseract OCR

SoundSYNC depends on the Tesseract binary being installed on your machine and available on your PATH.

On Windows, install Tesseract and confirm this works in a terminal:

```bash
tesseract --version
```

If Tesseract is installed but not on PATH, add it before running the app.

### 3. Create a Spotify developer app

Create an app at the Spotify Developer Dashboard:

https://developer.spotify.com/dashboard

Add a redirect URI such as:

```text
http://127.0.0.1:8888/callback
```

### 4. Add environment variables

Create a `.env` file in the project root using `.env.example` as a template.

Required values:

- `SPOTIPY_CLIENT_ID`
- `SPOTIPY_CLIENT_SECRET`
- `SPOTIPY_REDIRECT_URI`

The app also loads `spotify.env` if you already have credentials there, but `.env` is the cleaner default for GitHub-ready setup.

## Run the app

```bash
streamlit run app.py
```

The first authenticated request will open Spotify login in your browser. After approval, Spotipy stores a local token cache file so you do not need to re-auth every run.

## How to use it

1. Start the Streamlit app.
2. Upload an image containing track names or artist and song text.
3. Click `Scan image`.
4. Review the extracted OCR text and the matched Spotify tracks.
5. Click `Add new matches to Liked Songs` to save anything not already in your library.

## Project files

- `app.py`: main Streamlit app
- `spotify_test.py`: simple Spotify auth smoke test
- `requirements.txt`: Python dependencies
- `.env.example`: template for local secrets
- `.gitignore`: ignores secrets, caches, and local artifacts

## Notes and limitations

- OCR quality depends heavily on image quality, contrast, and typography.
- Poster text with dates, venues, and promo copy will produce some noise; the app filters obvious junk, but it is still a heuristic.
- Matching uses fuzzy ranking, so false positives are possible on messy OCR.
- This prototype adds tracks to Liked Songs only. It does not create playlists yet.

## Future work

- Add a live camera workflow, similar to Google Lens, so you can scan text on the go instead of uploading a saved image.
- Add a one-tap flow where pressing a single Go button scans the text, resolves the songs, and sends them straight into your music app.

## Smoke test

To verify Spotify auth independently from Streamlit:

```bash
python spotify_test.py
```

That script authenticates, fetches your account info, and prints your saved-track count.