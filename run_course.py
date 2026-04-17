"""
run_course.py
-------------
All-in-one orchestrator: download → rename → VLC playlist for any course.

Automatically detects the course code and year from the playlist title,
so in most cases you only need --playlist.

Usage:
    python run_course.py --playlist "2021-01 DAFI-00440-C3 Dinámica"
    python run_course.py --playlist "Dinámica 2021"          # partial match
    python run_course.py --list-playlists                    # browse available

Override auto-detected values if needed:
    python run_course.py --playlist "..." --course DAFI-00440 --year 2021

Options:
    --playlist NAME   Playlist to process (partial name match OK)
    --course CODE     Override auto-detected course code for filenames
    --year YYYY       Override auto-detected year for filenames
    --quality Q       Video quality: best (default), 720p, 480p, 360p
    --audio-only      Download audio only (MP3)
    --limit N         Download only first N videos (for testing)
    --skip-download   Skip download step (rename + playlist only)
    --skip-rename     Skip rename step
    --skip-playlist   Skip VLC playlist generation step
    --dry-run         Preview rename without applying it
    --list-playlists  Show all available playlists and exit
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

# ─── Shared constants ──────────────────────────────────────────────────────────
VIDEOS_BY_PLAYLIST_JSON = Path("videos_by_playlist.json")
DOWNLOAD_DIR            = Path("downloads")
DOWNLOAD_LOG            = Path("downloaded_titles.txt")
DELAY_MIN, DELAY_MAX    = 5, 15

MONTH_MAP = {
    "enero": "01", "febrero": "02", "marzo": "03", "abril": "04",
    "mayo": "05", "junio": "06", "julio": "07", "agosto": "08",
    "septiembre": "09", "octubre": "10", "noviembre": "11", "diciembre": "12",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def load_playlists() -> dict[str, list]:
    if not VIDEOS_BY_PLAYLIST_JSON.exists():
        log.error("videos_by_playlist.json not found. Run: python scrape_playlists.py")
        sys.exit(1)
    return json.loads(VIDEOS_BY_PLAYLIST_JSON.read_text(encoding="utf-8"))


def find_playlist(playlists: dict, query: str) -> tuple[str, list]:
    if query in playlists:
        return query, playlists[query]
    q = query.lower()
    matches = [(n, v) for n, v in playlists.items() if q in n.lower()]
    if len(matches) == 1:
        log.info("Matched playlist: '%s'", matches[0][0])
        return matches[0]
    if not matches:
        log.error("No playlist matching '%s'. Use --list-playlists.", query)
        sys.exit(1)
    log.error("Ambiguous query '%s'. Matches:\n%s", query,
              "\n".join(f"  • {m[0]}" for m in matches))
    sys.exit(1)


def auto_detect(pl_name: str) -> tuple[str, str]:
    """Detect course code and year from playlist title."""
    year_m   = re.search(r"\b(20\d{2})\b", pl_name)
    course_m = re.search(r"([A-Z]+-\d+)", pl_name)
    year   = year_m.group(1)   if year_m   else "0000"
    course = course_m.group(1) if course_m else "COURSE"
    return course, year


def list_playlists() -> None:
    playlists = load_playlists()
    print("\n🎬  Available playlists:\n")
    print(f"{'#':<4} {'Playlist name':<52} {'Videos':>6}")
    print("-" * 64)
    for idx, (name, vids) in enumerate(playlists.items(), 1):
        d = (name[:50] + "..") if len(name) > 51 else name
        print(f"{idx:<4} {d:<52} {len(vids):>6}")
    print(f"\nUsage: python run_course.py --playlist \"<name>\"")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — DOWNLOAD
# ══════════════════════════════════════════════════════════════════════════════

def build_ydl_opts(output_dir: Path, audio_only: bool, quality: str) -> dict:
    if audio_only:
        fmt = "bestaudio[ext=m4a]/bestaudio"
    elif quality == "720p":
        fmt = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]"
    elif quality == "480p":
        fmt = "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]"
    elif quality == "360p":
        fmt = "bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360]"
    else:
        fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    return {
        "format": fmt,
        "outtmpl": str(output_dir / "%(title)s.%(ext)s"),
        "merge_output_format": "mp4",
        "ignoreerrors": True,
        "quiet": False,
        "progress": True,
        "ratelimit": 2_000_000,
        "retries": 5,
        "fragment_retries": 5,
        "sleep_interval": 3,
        "max_sleep_interval": 6,
        "http_headers": {
            "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/122.0.0.0 Safari/537.36"),
        },
        "postprocessors": [] if not audio_only else [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }


def already_downloaded(out_dir: Path, title: str) -> bool:
    safe = re.sub(r'[\\/*?:"<>|]', "_", title)[:100]
    return any(list(out_dir.glob(f"{safe}*.{ext}")) for ext in ("mp4", "mkv", "webm", "m4a", "mp3"))


def step_download(videos: list, out_dir: Path, audio_only: bool,
                  quality: str, limit: int | None) -> None:
    if limit:
        videos = videos[:limit]
        log.info("Limited to first %d videos.", limit)

    out_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = DOWNLOAD_LOG.read_text(encoding="utf-8").splitlines() if DOWNLOAD_LOG.exists() else []
    success = skipped = 0
    failed: list[str] = []

    for idx, video in enumerate(videos, 1):
        title = video.get("title", "Unknown")
        url   = video["url"]
        log.info("[%d/%d] %s", idx, len(videos), title)

        if already_downloaded(out_dir, title):
            log.info("  ↳ Already downloaded, skipping.")
            skipped += 1
            continue

        ydl_opts = build_ydl_opts(out_dir, audio_only, quality)
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ret = ydl.download([url])
            if ret == 0:
                success += 1
                downloaded.append(title)
                DOWNLOAD_LOG.write_text("\n".join(downloaded), encoding="utf-8")
                log.info("  ✅  Downloaded → %s/", out_dir.name)
            else:
                failed.append(url)
        except Exception as exc:
            log.error("  ❌  Failed: %s", exc)
            failed.append(url)

        if idx < len(videos):
            delay = random.uniform(DELAY_MIN, DELAY_MAX)
            log.info("  ⏳  Waiting %.1f s…", delay)
            time.sleep(delay)

    print(f"\n── Download complete ──  ✅ {success}  ⏩ {skipped}  ❌ {len(failed)}")
    if failed:
        Path("failed_downloads.txt").write_text("\n".join(failed), encoding="utf-8")
        print(f"   Failed URLs → failed_downloads.txt")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — RENAME
# ══════════════════════════════════════════════════════════════════════════════

def parse_filename(stem: str) -> dict | None:
    date_m = re.search(r"(\d{1,2})[⧸\s]+([A-Za-záéíóú]+)\s*[.,]?\s*Clase",
                       stem, re.IGNORECASE)
    if not date_m:
        return None
    day       = date_m.group(1).zfill(2)
    month_num = MONTH_MAP.get(date_m.group(2).lower().strip())
    if not month_num:
        return None
    clase_m = re.search(r"Clase\s+(\d+)", stem, re.IGNORECASE)
    if not clase_m:
        return None
    return {"day": day, "month_num": month_num, "clase_num": clase_m.group(1).zfill(2)}


def step_rename(folder: Path, course_code: str, year: str, dry_run: bool) -> None:
    mp4_files = sorted(folder.glob("*.mp4"))
    if not mp4_files:
        log.warning("No .mp4 files found in %s — skipping rename.", folder)
        return

    renamed = skipped = errors = 0
    print(f"\n── Renaming {len(mp4_files)} files  {'(DRY RUN)' if dry_run else ''} ──")

    for path in mp4_files:
        parts = parse_filename(path.stem)
        if not parts:
            print(f"  ⚠️  Cannot parse: {path.name}")
            errors += 1
            continue
        new_name = f"{course_code}_{year}{parts['month_num']}{parts['day']}_Clase_{parts['clase_num']}{path.suffix}"
        new_path = path.parent / new_name
        print(f"  {path.name[:60]:<62} → {new_name}")
        if new_path == path:
            skipped += 1
        elif not dry_run:
            if new_path.exists():
                print(f"    ⚠️  Target exists, skipping.")
                errors += 1
            else:
                path.rename(new_path)
                renamed += 1
        else:
            renamed += 1

    print(f"\n── Rename complete ──  ✅ {renamed}  ⏩ {skipped}  ⚠️ {errors}")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — VLC PLAYLIST
# ══════════════════════════════════════════════════════════════════════════════

def step_make_playlist(folder: Path) -> None:
    mp4_files = sorted(folder.glob("*.mp4"))
    if not mp4_files:
        log.warning("No .mp4 files found — skipping playlist generation.")
        return

    out = folder / f"{folder.name}.m3u"
    lines = ["#EXTM3U"]
    for f in mp4_files:
        lines.append(f"#EXTINF:-1,{f.stem}")
        lines.append(str(f.resolve()))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n── VLC playlist ──")
    print(f"  🎬  {out.name}  ({len(mp4_files)} files)")
    print(f"  Open with:  vlc \"{out.resolve()}\"")


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Download + rename + VLC playlist for any YouTube course playlist."
    )
    p.add_argument("--list-playlists", action="store_true",
                   help="Show all available playlists and exit")
    p.add_argument("--playlist",  type=str, default=None, metavar="NAME",
                   help="Playlist name or partial match")
    p.add_argument("--course",    type=str, default=None, metavar="CODE",
                   help="Course code override (auto-detected from playlist title)")
    p.add_argument("--year",      type=str, default=None, metavar="YYYY",
                   help="Year override (auto-detected from playlist title)")
    p.add_argument("--quality",   type=str, default="best",
                   choices=["best", "720p", "480p", "360p"])
    p.add_argument("--audio-only",    action="store_true")
    p.add_argument("--limit",         type=int, default=None)
    p.add_argument("--skip-download", action="store_true")
    p.add_argument("--skip-rename",   action="store_true")
    p.add_argument("--skip-playlist", action="store_true")
    p.add_argument("--dry-run",       action="store_true",
                   help="Preview rename without applying changes")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    if args.list_playlists:
        list_playlists()
        sys.exit(0)

    if not args.playlist:
        print("❌  Please specify --playlist NAME  (or use --list-playlists)")
        sys.exit(1)

    # ── Resolve playlist ──────────────────────────────────────────────────────
    playlists    = load_playlists()
    pl_name, videos = find_playlist(playlists, args.playlist)

    # ── Auto-detect course + year ─────────────────────────────────────────────
    auto_course, auto_year = auto_detect(pl_name)
    course_code = args.course or auto_course
    year        = args.year   or auto_year

    # Folder name = sanitised playlist title
    safe_name = re.sub(r'[\\/*?:"<>|]', "_", pl_name)[:80]
    out_dir   = DOWNLOAD_DIR / safe_name

    print("\n" + "═" * 64)
    print(f"  Playlist  : {pl_name}")
    print(f"  Videos    : {len(videos)}")
    print(f"  Course    : {course_code}  (auto={'yes' if not args.course else 'NO — overridden'})")
    print(f"  Year      : {year}          (auto={'yes' if not args.year   else 'NO — overridden'})")
    print(f"  Folder    : {out_dir}")
    print("═" * 64 + "\n")

    # ── Step 1 — Download ─────────────────────────────────────────────────────
    if not args.skip_download:
        print("▶  STEP 1/3 — Downloading videos…\n")
        step_download(videos, out_dir, args.audio_only, args.quality, args.limit)
    else:
        print("⏩  STEP 1/3 — Download skipped.")

    # ── Step 2 — Rename ───────────────────────────────────────────────────────
    if not args.skip_rename:
        print("\n▶  STEP 2/3 — Renaming files…")
        step_rename(out_dir, course_code, year, args.dry_run)
    else:
        print("⏩  STEP 2/3 — Rename skipped.")

    # ── Step 3 — VLC playlist ─────────────────────────────────────────────────
    if not args.skip_playlist and not args.dry_run:
        print("\n▶  STEP 3/3 — Generating VLC playlist…")
        step_make_playlist(out_dir)
    else:
        print("⏩  STEP 3/3 — Playlist skipped.")

    print("\n✅  All done!\n")


if __name__ == "__main__":
    main()
