"""
scrape_playlists.py
-------------------
Uses yt-dlp to extract ALL playlists from the YouTube channel and,
for each playlist, ALL video titles + URLs within it.

Output:
  playlists.json          - raw list of playlists with basic metadata
  videos_by_playlist.json - full mapping: playlist_name -> [video list]

Usage:
    python scrape_playlists.py

No Selenium or browser required — yt-dlp handles everything.
"""

import json
import logging
import sys
import time
from pathlib import Path

import yt_dlp

# ─── Configuration ─────────────────────────────────────────────────────────────
CHANNEL_PLAYLISTS_URL = "https://www.youtube.com/@roberto.lineros/playlists"

OUTPUT_PLAYLISTS      = Path("playlists.json")
OUTPUT_BY_PLAYLIST    = Path("videos_by_playlist.json")

# Seconds to wait between fetching individual playlists (be polite)
INTER_PLAYLIST_DELAY = 3
# ───────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ─── Common yt-dlp options ─────────────────────────────────────────────────────
BASE_OPTS = {
    "quiet":       True,
    "no_warnings": True,
    "ignoreerrors": True,
    "http_headers": {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )
    },
}


def fetch_channel_playlists() -> list[dict]:
    """
    Fetch the list of all playlists in the channel.
    Returns a list of dicts: {id, title, url, video_count}.
    """
    log.info("Fetching playlist list from channel…")

    opts = {
        **BASE_OPTS,
        "extract_flat": "in_playlist",   # don't recurse into each playlist yet
        "playlistend":  9999,
    }

    playlists = []
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(CHANNEL_PLAYLISTS_URL, download=False)
        if not info:
            log.error("Could not fetch channel playlist page.")
            sys.exit(1)

        entries = info.get("entries") or []
        for entry in entries:
            if not entry:
                continue
            pl_id    = entry.get("id", "")
            pl_title = entry.get("title") or entry.get("playlist_title") or pl_id
            pl_url   = entry.get("url") or f"https://www.youtube.com/playlist?list={pl_id}"
            pl_count = entry.get("playlist_count") or entry.get("n_entries") or 0

            playlists.append({
                "id":          pl_id,
                "title":       pl_title,
                "url":         pl_url,
                "video_count": pl_count,
            })

    log.info("Found %d playlists.", len(playlists))
    return playlists


def fetch_playlist_videos(playlist_url: str, playlist_title: str) -> list[dict]:
    """
    Fetch all video titles + URLs inside a single playlist.
    Returns a list of dicts: {title, url, video_id, playlist}.
    """
    opts = {
        **BASE_OPTS,
        "extract_flat": True,   # get metadata only, no download
        "playlistend":  9999,
    }

    videos = []
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)
        if not info:
            log.warning("No info returned for playlist: %s", playlist_title)
            return []

        entries = info.get("entries") or []
        for entry in entries:
            if not entry:
                continue
            vid_id  = entry.get("id", "")
            vid_url = entry.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
            title   = entry.get("title") or vid_id

            # Normalise URL to standard watch?v= form
            if "watch?v=" not in vid_url and vid_id:
                vid_url = f"https://www.youtube.com/watch?v={vid_id}"

            videos.append({
                "title":    title,
                "url":      vid_url,
                "video_id": vid_id,
                "playlist": playlist_title,
            })

    return videos


def main() -> None:
    # ── Step 1: get all playlists ────────────────────────────────────────────
    playlists = fetch_channel_playlists()
    OUTPUT_PLAYLISTS.write_text(
        json.dumps(playlists, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info("Saved playlist index → %s", OUTPUT_PLAYLISTS)

    # ── Step 2: for each playlist, fetch videos ───────────────────────────────
    videos_by_playlist: dict[str, list] = {}
    total_videos = 0

    for idx, pl in enumerate(playlists, start=1):
        pl_title = pl["title"]
        pl_url   = pl["url"]
        log.info("[%d/%d] Fetching: %s", idx, len(playlists), pl_title)

        videos = fetch_playlist_videos(pl_url, pl_title)
        videos_by_playlist[pl_title] = videos
        total_videos += len(videos)

        log.info("  → %d videos", len(videos))

        # Save incrementally after each playlist (safe in case of interruption)
        OUTPUT_BY_PLAYLIST.write_text(
            json.dumps(videos_by_playlist, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        if idx < len(playlists):
            time.sleep(INTER_PLAYLIST_DELAY)

    # ── Summary ───────────────────────────────────────────────────────────────
    print("\n" + "=" * 65)
    print(f"{'Playlist':<45} {'Videos':>6}")
    print("-" * 65)
    for pl_title, vids in videos_by_playlist.items():
        # Truncate long names for display
        display = pl_title[:43] + ".." if len(pl_title) > 44 else pl_title
        print(f"{display:<45} {len(vids):>6}")
    print("-" * 65)
    print(f"{'TOTAL':<45} {total_videos:>6}")
    print("=" * 65)
    print(f"\n✅  Saved {len(playlists)} playlists  → {OUTPUT_PLAYLISTS.resolve()}")
    print(f"✅  Grouped video list          → {OUTPUT_BY_PLAYLIST.resolve()}")
    print("\nNext step: python download_videos.py --list-playlists")


if __name__ == "__main__":
    main()
