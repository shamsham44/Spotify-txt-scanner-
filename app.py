from __future__ import annotations

import os
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable

import pytesseract
import streamlit as st
from dotenv import load_dotenv
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from rapidfuzz import fuzz
import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth


load_dotenv()

SCOPES = "user-library-read user-library-modify"
MIN_LINE_LENGTH = 3
MAX_RESULTS_PER_QUERY = 5
NOISE_PATTERNS = (
	r"^side\s+[ab]\b",
	r"^disc\s+\d+\b",
	r"^track\s+\d+\b",
	r"^spotify\b",
	r"^scan\s+to\b",
	r"^follow\b",
	r"^www\.",
	r"^http",
)
STOP_WORDS = {
	"album",
	"live",
	"tour",
	"tickets",
	"presented",
	"featuring",
	"friday",
	"saturday",
	"sunday",
}


@dataclass
class TrackCandidate:
	query: str
	spotify_id: str
	title: str
	artists: str
	album: str
	score: int
	url: str


def get_env(name: str) -> str:
	value = os.getenv(name, "").strip()
	if not value:
		raise RuntimeError(
			f"Missing {name}. Add it to your local .env file before starting the app."
		)
	return value


def cache_path() -> str:
	return str(Path(".spotify_cache").resolve())


def get_spotify_client() -> spotipy.Spotify:
	auth_manager = SpotifyOAuth(
		client_id=get_env("SPOTIPY_CLIENT_ID"),
		client_secret=get_env("SPOTIPY_CLIENT_SECRET"),
		redirect_uri=get_env("SPOTIPY_REDIRECT_URI"),
		scope=SCOPES,
		cache_handler=CacheFileHandler(cache_path=cache_path()),
		open_browser=True,
	)
	return spotipy.Spotify(auth_manager=auth_manager)


def preprocess_image(image: Image.Image) -> Image.Image:
	grayscale = ImageOps.grayscale(image)
	resized = grayscale.resize(
		(max(1200, grayscale.width * 2), max(1200, grayscale.height * 2))
	)
	contrast = ImageEnhance.Contrast(resized).enhance(1.8)
	sharpened = contrast.filter(ImageFilter.SHARPEN)
	return sharpened


def extract_text(image: Image.Image) -> str:
	processed = preprocess_image(image)
	return pytesseract.image_to_string(processed, config="--psm 6")


def normalize_line(line: str) -> str:
	line = line.strip()
	line = re.sub(r"^[\W_]+|[\W_]+$", "", line)
	line = re.sub(r"\s+", " ", line)
	return line


def looks_like_noise(line: str) -> bool:
	lowered = line.lower()
	if len(line) < MIN_LINE_LENGTH:
		return True
	if sum(ch.isdigit() for ch in line) > len(line) * 0.4:
		return True
	if len(line.split()) == 1 and lowered in STOP_WORDS:
		return True
	return any(re.search(pattern, lowered) for pattern in NOISE_PATTERNS)


def extract_queries(text: str) -> list[str]:
	seen: set[str] = set()
	queries: list[str] = []
	for raw_line in text.splitlines():
		line = normalize_line(raw_line)
		if not line or looks_like_noise(line):
			continue
		if len(re.findall(r"[A-Za-z]", line)) < 3:
			continue
		lowered = line.lower()
		if lowered in seen:
			continue
		seen.add(lowered)
		queries.append(line)
	return queries


def candidate_score(query: str, track: dict) -> int:
	title = track.get("name", "")
	artists = " ".join(artist["name"] for artist in track.get("artists", []))
	album = track.get("album", {}).get("name", "")
	combined = f"{title} {artists} {album}".strip()
	return max(
		fuzz.token_set_ratio(query, combined),
		fuzz.partial_ratio(query, combined),
		fuzz.token_sort_ratio(query, f"{title} {artists}".strip()),
	)


def search_tracks(sp: spotipy.Spotify, query: str) -> list[TrackCandidate]:
	variants = [query]
	if " - " in query:
		left, right = query.split(" - ", 1)
		variants.extend([left.strip(), right.strip(), f"track:{right.strip()} artist:{left.strip()}"])
	elif " by " in query.lower():
		parts = re.split(r"\s+by\s+", query, maxsplit=1, flags=re.IGNORECASE)
		if len(parts) == 2:
			variants.append(f"track:{parts[0].strip()} artist:{parts[1].strip()}")

	matches: dict[str, TrackCandidate] = {}
	for variant in variants:
		result = sp.search(q=variant, type="track", limit=MAX_RESULTS_PER_QUERY)
		for item in result.get("tracks", {}).get("items", []):
			score = candidate_score(query, item)
			existing = matches.get(item["id"])
			if existing and existing.score >= score:
				continue
			matches[item["id"]] = TrackCandidate(
				query=query,
				spotify_id=item["id"],
				title=item["name"],
				artists=", ".join(artist["name"] for artist in item.get("artists", [])),
				album=item.get("album", {}).get("name", ""),
				score=score,
				url=item.get("external_urls", {}).get("spotify", ""),
			)
	return sorted(matches.values(), key=lambda candidate: candidate.score, reverse=True)


def resolve_queries(sp: spotipy.Spotify, queries: Iterable[str], threshold: int) -> tuple[list[TrackCandidate], list[str]]:
	accepted: list[TrackCandidate] = []
	unmatched: list[str] = []
	seen_ids: set[str] = set()
	for query in queries:
		matches = search_tracks(sp, query)
		if not matches or matches[0].score < threshold:
			unmatched.append(query)
			continue
		best = matches[0]
		if best.spotify_id in seen_ids:
			continue
		seen_ids.add(best.spotify_id)
		accepted.append(best)
	return accepted, unmatched


def get_saved_track_ids(sp: spotipy.Spotify, track_ids: list[str]) -> set[str]:
	saved: set[str] = set()
	for index in range(0, len(track_ids), 50):
		batch = track_ids[index:index + 50]
		results = sp.current_user_saved_tracks_contains(batch)
		saved.update(track_id for track_id, is_saved in zip(batch, results) if is_saved)
	return saved


def save_tracks(sp: spotipy.Spotify, track_ids: list[str]) -> int:
	added = 0
	for index in range(0, len(track_ids), 50):
		batch = track_ids[index:index + 50]
		sp.current_user_saved_tracks_add(batch)
		added += len(batch)
	return added


def image_preview_bytes(image: Image.Image) -> bytes:
	buffer = BytesIO()
	image.save(buffer, format="PNG")
	return buffer.getvalue()


def render_header() -> None:
	st.set_page_config(page_title="SoundSYNC", page_icon=":notes:", layout="wide")
	st.title("SoundSYNC")
	st.caption(
		"Upload an album cover, flyer, or gig poster. OCR pulls the text, Spotify search ranks likely tracks, and one click adds the best matches to your Liked Songs."
	)


def render_setup_help() -> None:
	with st.expander("Setup", expanded=False):
		st.markdown(
			"""
1. Create a Spotify app at https://developer.spotify.com/dashboard.
2. Add a redirect URI such as `http://127.0.0.1:8888/callback`.
3. Put these values in your local `.env` file:
   - `SPOTIPY_CLIENT_ID`
   - `SPOTIPY_CLIENT_SECRET`
   - `SPOTIPY_REDIRECT_URI`
4. Install Tesseract OCR and make sure `tesseract` is on your PATH.
			"""
		)


def main() -> None:
	render_header()
	render_setup_help()

	col_left, col_right = st.columns([1.1, 0.9], gap="large")
	with col_right:
		match_threshold = st.slider("Match confidence threshold", 50, 95, 72)
		st.metric("Spotify scope", "Liked Songs read/write")
		st.metric("OCR engine", "Tesseract")

	uploaded_file = col_left.file_uploader(
		"Upload artwork or poster",
		type=["png", "jpg", "jpeg", "webp"],
		help="Best results come from high-contrast images with readable track text.",
	)

	if uploaded_file is None:
		st.info("Upload an image to start.")
		return

	image = Image.open(uploaded_file)
	col_left.image(image_preview_bytes(image), caption="Uploaded image", use_container_width=True)

	try:
		sp = get_spotify_client()
	except Exception as exc:
		st.error(str(exc))
		return

	if st.button("Scan image", type="primary", use_container_width=True):
		with st.spinner("Running OCR and Spotify matching..."):
			raw_text = extract_text(image)
			queries = extract_queries(raw_text)
			matches, unmatched = resolve_queries(sp, queries, threshold=match_threshold)
			st.session_state["raw_text"] = raw_text
			st.session_state["queries"] = queries
			st.session_state["matches"] = matches
			st.session_state["unmatched"] = unmatched

	raw_text = st.session_state.get("raw_text")
	queries = st.session_state.get("queries", [])
	matches = st.session_state.get("matches", [])
	unmatched = st.session_state.get("unmatched", [])

	if raw_text:
		with st.expander("OCR text", expanded=False):
			st.code(raw_text)

	if queries:
		st.subheader("Detected lines")
		st.write(", ".join(queries))

	if matches:
		st.subheader("Best Spotify matches")
		match_rows = []
		for candidate in matches:
			match_rows.append(
				{
					"OCR line": candidate.query,
					"Track": candidate.title,
					"Artists": candidate.artists,
					"Album": candidate.album,
					"Score": candidate.score,
					"Spotify URL": candidate.url,
				}
			)
		st.dataframe(match_rows, use_container_width=True, hide_index=True)

		saved_ids = get_saved_track_ids(sp, [candidate.spotify_id for candidate in matches])
		new_track_ids = [candidate.spotify_id for candidate in matches if candidate.spotify_id not in saved_ids]
		st.caption(
			f"{len(matches)} matches accepted, {len(saved_ids)} already liked, {len(new_track_ids)} ready to add."
		)
		if new_track_ids and st.button("Add new matches to Liked Songs", use_container_width=True):
			count = save_tracks(sp, new_track_ids)
			st.success(f"Added {count} tracks to your Liked Songs.")
		elif not new_track_ids:
			st.info("Everything matched here is already in your Liked Songs.")

	if unmatched:
		st.subheader("Needs manual review")
		st.write(", ".join(unmatched))


if __name__ == "__main__":
	main()
