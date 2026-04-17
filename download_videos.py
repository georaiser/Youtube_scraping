"""
download_videos.py
------------------
Downloads videos using yt-dlp.
Can filter by course code (from videos_by_course.json)
or by playlist name (from videos_by_playlist.json).

Usage:
    python download_videos.py [options]

Options:
    --list-courses             List all course codes and exit
    --course COURSE_CODE       Download only videos from a course (e.g. DAFI-02255)
    --list-playlists           List all playlists and exit
    --playlist "PLAYLIST NAME" Download only videos from a specific playlist
    --limit N                  Download only the first N videos (testing)
    --audio-only               Download audio only (saved as MP3)
    --quality QUALITY          Video quality: best (default), 720p, 480p, 360p

Examples:
    python download_videos.py --list-playlists
    python download_videos.py --playlist "DAFI-02255 Introducción a la física de partículas (2024)"
    python download_videos.py --list-courses
    python download_videos.py --course DAFI-604 --quality 720p
    python download_videos.py --limit 5

Prerequisites:
    pip install yt-dlp
    Run scrape_playlists.py to generate videos_by_playlist.json  (recommended)
    Run scrape_channel.py + group_by_course.py for course-based filtering
"""

import argparse
import json
import logging
import random
import re
import sys
import time
from pathlib import Path

import yt_dlp

# ─── Configuration ────────────────────────────────────────────────────────────
VIDEOS_JSON             = Path("videos.json")
VIDEOS_BY_COURSE_JSON   = Path("videos_by_course.json")
VIDEOS_BY_PLAYLIST_JSON = Path("videos_by_playlist.json")
DOWNLOAD_DIR            = Path("downloads")
DOWNLOAD_LOG            = Path("downloaded_titles.txt")

# Polite delay range (seconds) between each download — randomised to look human
DELAY_MIN = 5
DELAY_MAX = 15
# ──────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download YouTube videos — filter by playlist or course code."
    )
    # ── playlist filtering ─────────────────────────────────────────────────────
    parser.add_argument(
        "--list-playlists", action="store_true",
        help="Print all available playlists and their video counts, then exit",
    )
    parser.add_argument(
        "--playlist", type=str, default=None, metavar="PLAYLIST_NAME",
        help='Download only videos from this playlist (exact name or partial match)',
    )
    # ── course filtering ───────────────────────────────────────────────────────
    parser.add_argument(
        "--list-courses", action="store_true",
        help="Print all available course codes and their video counts, then exit",
    )
    parser.add_argument(
        "--course", type=str, default=None, metavar="COURSE_CODE",
        help="Download only videos from this course (e.g. DAFI-02255)",
    )
    # ── general options ────────────────────────────────────────────────────────
    parser.add_argument("--limit",      type=int,   default=None,  help="Max videos to download")
    parser.add_argument("--audio-only", action="store_true",       help="Download audio only")
    parser.add_argument(
        "--quality", type=str, default="best",
        choices=["best", "720p", "480p", "360p"],
        help="Video quality preset (default: best)",
    )
    return parser.parse_args()


def load_courses() -> dict[str, list]:
    """Load videos_by_course.json. Raises SystemExit if missing."""
    if not VIDEOS_BY_COURSE_JSON.exists():
        log.error(
            "videos_by_course.json not found. Run: python group_by_course.py"
        )
        sys.exit(1)
    return json.loads(VIDEOS_BY_COURSE_JSON.read_text(encoding="utf-8"))


def list_courses() -> None:
    """Print available courses and exit."""
    courses = load_courses()
    print("\n📚  Available courses in videos_by_course.json:\n")
    print(f"{'Course code':<20} {'Videos':>6}")
    print("-" * 28)
    for code, vids in sorted(courses.items()):
        print(f"{code:<20} {len(vids):>6}")
    total = sum(len(v) for v in courses.values())
    print("-" * 28)
    print(f"{'TOTAL':<20} {total:>6}")
    print("\nUsage example:")
    print("  python download_videos.py --course DAFI-02255\n")


def load_playlists() -> dict[str, list]:
    """Load videos_by_playlist.json. Raises SystemExit if missing."""
    if not VIDEOS_BY_PLAYLIST_JSON.exists():
        log.error(
            "videos_by_playlist.json not found. Run: python scrape_playlists.py"
        )
        sys.exit(1)
    return json.loads(VIDEOS_BY_PLAYLIST_JSON.read_text(encoding="utf-8"))


def find_playlist(playlists: dict[str, list], query: str) -> tuple[str, list]:
    """
    Find a playlist by exact name or case-insensitive partial match.
    Returns (playlist_name, video_list).
    Raises SystemExit if no match or ambiguous.
    """
    # Exact match first
    if query in playlists:
        return query, playlists[query]

    # Case-insensitive partial match
    q_lower = query.lower()
    matches = [(name, vids) for name, vids in playlists.items() if q_lower in name.lower()]

    if len(matches) == 1:
        name, vids = matches[0]
        log.info("Matched playlist: '%s'", name)
        return name, vids
    elif len(matches) == 0:
        log.error(
            "No playlist matching '%s'. Run --list-playlists to see available names.", query
        )
        sys.exit(1)
    else:
        log.error(
            "Ambiguous playlist query '%s' — multiple matches:\n%s\nPlease be more specific.",
            query,
            "\n".join(f"  • {m[0]}" for m in matches),
        )
        sys.exit(1)


def list_playlists() -> None:
    """Print available playlists and exit."""
    playlists = load_playlists()
    print("\n🎬  Available playlists in videos_by_playlist.json:\n")
    print(f"{'#':<4} {'Playlist name':<50} {'Videos':>6}")
    print("-" * 62)
    for idx, (name, vids) in enumerate(playlists.items(), start=1):
        display = name[:48] + ".." if len(name) > 49 else name
        print(f"{idx:<4} {display:<50} {len(vids):>6}")
    total = sum(len(v) for v in playlists.values())
    print("-" * 62)
    print(f"{'':4} {'TOTAL':<50} {total:>6}")
    print("\nUsage example:")
    print('  python download_videos.py --playlist "DAFI-02255 Introducción a la física de partículas (2024)"')
    print('  python download_videos.py --playlist "Dinámica Clásica 2025"  # partial match also works\n')


def course_code_from_title(title: str) -> str:
    """Extract a course code like DAFI-00605 from the video title for sub-folder grouping."""
    match = re.match(r"([A-Z]+-\d+)", title)
    return match.group(1) if match else "Otros"


def build_ydl_opts(output_dir: Path, audio_only: bool, quality: str) -> dict:
    """Build the yt-dlp options dictionary."""

    # Format selector
    if audio_only:
        fmt = "bestaudio[ext=m4a]/bestaudio"
    elif quality == "best":
        fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    elif quality == "720p":
        fmt = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]"
    elif quality == "480p":
        fmt = "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]"
    else:  # 360p
        fmt = "bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360]"

    return {
        "format":           fmt,
        "outtmpl":          str(output_dir / "%(title)s.%(ext)s"),
        "merge_output_format": "mp4",
        "ignoreerrors":     True,   # skip unavailable videos instead of crashing
        "no_warnings":      False,
        "quiet":            False,
        "progress":         True,
        # Throttle & retry settings — helps avoid bans
        "ratelimit":        2_000_000,  # 2 MB/s max
        "retries":          5,
        "fragment_retries": 5,
        "sleep_interval":   3,
        "max_sleep_interval": 6,
        # Cookies / headers to appear more like a browser
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
        },
        # Post-processing
        "postprocessors": [] if not audio_only else [
            {
                "key":            "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }


def already_downloaded(output_dir: Path, title: str) -> bool:
    """Return True if a file matching the title already exists in output_dir."""
    safe_title = re.sub(r'[\\/*?:"<>|]', "_", title)[:100]
    for ext in ("mp4", "mkv", "webm", "m4a", "mp3"):
        if list(output_dir.glob(f"{safe_title}*.{ext}")):
            return True
    return False


def download_video(url: str, title: str, output_dir: Path, ydl_opts: dict) -> bool:
    """Download a single video. Returns True on success."""
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ret = ydl.download([url])
            return ret == 0
    except Exception as exc:
        log.error("Failed to download %s — %s", url, exc)
        return False


def main() -> None:
    args = parse_args()

    # ── --list-playlists ──────────────────────────────────────────────────────
    if args.list_playlists:
        list_playlists()
        sys.exit(0)

    # ── --list-courses ────────────────────────────────────────────────────────
    if args.list_courses:
        list_courses()
        sys.exit(0)

    # ── Decide which videos to download ──────────────────────────────────────
    subfolder_override: str | None = None   # used as download sub-directory name

    if args.playlist:
        # ── Filter by playlist (preferred — uses real playlist names) ─────────
        playlists = load_playlists()
        pl_name, videos = find_playlist(playlists, args.playlist)
        subfolder_override = re.sub(r'[\\/*?:"<>|]', "_", pl_name)[:80]
        log.info(
            "Playlist filter active: '%s' — %d videos selected.",
            pl_name, len(videos),
        )
    elif args.course:
        # ── Filter by course code ─────────────────────────────────────────────
        courses = load_courses()
        course_key = args.course.upper()
        if course_key not in courses:
            available = ", ".join(sorted(courses.keys()))
            log.error(
                "Course '%s' not found. Available courses: %s",
                course_key, available,
            )
            sys.exit(1)
        videos = courses[course_key]
        log.info(
            "Course filter active: '%s' — %d videos selected.",
            course_key, len(videos),
        )
    else:
        # ── No filter: download everything from videos.json ───────────────────
        if not VIDEOS_JSON.exists():
            log.error(
                "videos.json not found. Run scrape_channel.py first to collect video URLs."
            )
            sys.exit(1)
        videos = json.loads(VIDEOS_JSON.read_text(encoding="utf-8"))
        log.info("Loaded %d videos from %s", len(videos), VIDEOS_JSON)

    if args.limit:
        videos = videos[: args.limit]
        log.info("Limiting to first %d videos (--limit flag).", args.limit)

    DOWNLOAD_DIR.mkdir(exist_ok=True)

    # Track downloaded titles for the log
    downloaded_titles: list[str] = []
    if DOWNLOAD_LOG.exists():
        downloaded_titles = DOWNLOAD_LOG.read_text(encoding="utf-8").splitlines()

    success_count  = 0
    skipped_count  = 0
    failed_urls: list[str] = []

    for idx, video in enumerate(videos, start=1):
        title    = video.get("title", "Unknown")
        url      = video["url"]
        # Use playlist name as subfolder if available, else fall back to course code
        if subfolder_override:
            out_dir = DOWNLOAD_DIR / subfolder_override
        else:
            course  = video.get("playlist") or course_code_from_title(title)
            safe    = re.sub(r'[\\/*?:"<>|]', "_", course)[:80]
            out_dir = DOWNLOAD_DIR / safe
        out_dir.mkdir(parents=True, exist_ok=True)

        log.info("[%d/%d] %s", idx, len(videos), title)

        # Skip if already downloaded
        if already_downloaded(out_dir, title):
            log.info("  ↳ Already downloaded, skipping.")
            skipped_count += 1
            continue

        ydl_opts = build_ydl_opts(out_dir, args.audio_only, args.quality)
        ok = download_video(url, title, out_dir, ydl_opts)

        if ok:
            success_count += 1
            downloaded_titles.append(title)
            # Persist the log after each successful download
            DOWNLOAD_LOG.write_text("\n".join(downloaded_titles), encoding="utf-8")
            log.info("  ✅  Downloaded successfully → %s/", out_dir.name)
        else:
            failed_urls.append(url)
            log.warning("  ❌  Download failed: %s", url)

        # Polite delay between requests
        if idx < len(videos):
            delay = random.uniform(DELAY_MIN, DELAY_MAX)
            log.info("  ⏳  Waiting %.1f s before next download…", delay)
            time.sleep(delay)

    # ── Summary ────────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print(f"✅  Downloaded : {success_count}")
    print(f"⏩  Skipped    : {skipped_count} (already present)")
    print(f"❌  Failed     : {len(failed_urls)}")
    print(f"📂  Output dir : {DOWNLOAD_DIR.resolve()}")
    print(f"📝  Title log  : {DOWNLOAD_LOG.resolve()}")

    if failed_urls:
        failed_log = Path("failed_downloads.txt")
        failed_log.write_text("\n".join(failed_urls), encoding="utf-8")
        print(f"⚠️   Failed URLs saved to: {failed_log}")

    print("=" * 60)


if __name__ == "__main__":
    main()
