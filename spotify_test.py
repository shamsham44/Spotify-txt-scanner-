from __future__ import annotations

from pathlib import Path
import os

from dotenv import load_dotenv
import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth


load_dotenv()
load_dotenv("spotify.env", override=False)


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing {name}. Add it to .env or spotify.env.")
    return value


def main() -> None:
    sp = spotipy.Spotify(
        auth_manager=SpotifyOAuth(
            client_id=require_env("SPOTIPY_CLIENT_ID"),
            client_secret=require_env("SPOTIPY_CLIENT_SECRET"),
            redirect_uri=require_env("SPOTIPY_REDIRECT_URI"),
            scope="user-library-read",
            cache_handler=CacheFileHandler(cache_path=str(Path(".spotify_cache_test").resolve())),
            open_browser=True,
        )
    )

    user = sp.current_user()
    liked = sp.current_user_saved_tracks(limit=1)
    print(f"Authenticated as: {user.get('display_name') or user['id']}")
    print(f"Country: {user.get('country', 'unknown')}")
    print(f"Saved tracks available: {liked.get('total', 0)}")


if __name__ == "__main__":
    main()

