"""
rename_files.py
---------------
Renames downloaded mp4 files in a playlist folder to a clean format:
    {COURSE}_{YYYYMMDD}_{Clase_XX}.mp4

Handles all naming quirks found in the folder:
  - DAFI-002255 (extra zero) → normalised to the --course value you specify
  - ⧸ (U+29F8 big solidus) used instead of / in dates
  - Separator may be '. ', ', ', or ' '
  - Trailing spaces before the separator ("25⧸Junio . Clase")
  - Extra suffixes like "(Última)"
  - Spanish month names → month number

Usage:
    python rename_files.py --course DAFI-00440 --year 2021 [--folder PATH] [--dry-run]

Options:
    --course CODE   Course code to use in the new filename (e.g. DAFI-02255)
    --year YYYY     Year of the recordings (e.g. 2021)
    --folder PATH   Target folder (default: auto-detect first match in downloads/)
    --output FILE   Output .m3u file (default: <folder_name>.m3u, saved in the folder)
    --dry-run       Print what would be renamed without doing it
"""

import argparse
import re
import sys
from pathlib import Path

# ── Spanish month names → zero-padded month number ───────────────────────────
MONTH_MAP = {
    "enero":      "01",
    "febrero":    "02",
    "marzo":      "03",
    "abril":      "04",
    "mayo":       "05",
    "junio":      "06",
    "julio":      "07",
    "agosto":     "08",
    "septiembre": "09",
    "octubre":    "10",
    "noviembre":  "11",
    "diciembre":  "12",
}

# Default folder (relative to script location)
DEFAULT_FOLDER = Path("downloads") / "2021-01 DAFI-02255 Introducción a la Física de Partículas"


def parse_filename(stem: str) -> dict | None:
    """
    Parse a video stem into {day, month_num, clase_num} or return None.

    Handles patterns like:
      DAFI-02255 Introducción a la Física de Partículas. 22⧸Marzo. Clase 00
      DAFI-002255 Introducción a la Física de Partículas. 26⧸Marzo. Clase 02
      DAFI-02255 Introducción a la Física de Particulas. 29 Marzo. Clase 03
      DAFI-02255 Introducción a la Física de Partículas. 25⧸Junio . Clase 34
      DAFI-02255 Introducción a la Física de Particulas. 12⧸Julio. Clase 36 (Última)
    """
    # ── 1. Extract date part: DD⧸Month or DD Month ────────────────────────────
    # The ⧸ character is U+29F8 (BIG SOLIDUS), also used as plain space in one file
    date_match = re.search(
        r"(\d{1,2})[⧸\s]+([A-Za-záéíóú]+)\s*[.,]?\s*Clase",
        stem,
        re.IGNORECASE,
    )
    if not date_match:
        return None

    day        = date_match.group(1).zfill(2)
    month_name = date_match.group(2).lower().strip()
    month_num  = MONTH_MAP.get(month_name)
    if not month_num:
        return None

    # ── 2. Extract Clase number ───────────────────────────────────────────────
    clase_match = re.search(r"Clase\s+(\d+)", stem, re.IGNORECASE)
    if not clase_match:
        return None
    clase_num = clase_match.group(1).zfill(2)

    return {"day": day, "month_num": month_num, "clase_num": clase_num}


def build_new_name(parts: dict, ext: str, course_code: str, year: str) -> str:
    date_str = f"{year}{parts['month_num']}{parts['day']}"
    return f"{course_code}_{date_str}_Clase_{parts['clase_num']}{ext}"


def rename_folder(folder: Path, dry_run: bool, course_code: str, year: str) -> None:
    mp4_files = sorted(folder.glob("*.mp4"))
    if not mp4_files:
        print(f"No .mp4 files found in: {folder}")
        sys.exit(1)

    print(f"\n📂  Folder : {folder}")
    print(f"{'Mode':<10}: {'DRY RUN (no changes)' if dry_run else 'LIVE (files will be renamed)'}\n")
    print(f"{'#':<4} {'Old name':<75} {'New name'}")
    print("-" * 130)

    renamed = 0
    skipped = 0
    errors  = 0

    for idx, path in enumerate(mp4_files, start=1):
        parts = parse_filename(path.stem)
        if not parts:
            print(f"{idx:<4} ⚠️  Could not parse: {path.name}")
            errors += 1
            continue

        new_name = build_new_name(parts, path.suffix, course_code, year)
        new_path = path.parent / new_name

        # Truncate display of long old names
        old_display = (path.name[:72] + "...") if len(path.name) > 74 else path.name
        print(f"{idx:<4} {old_display:<75} → {new_name}")

        if new_path == path:
            skipped += 1
            continue

        if not dry_run:
            if new_path.exists():
                print(f"     ⚠️  Target already exists, skipping: {new_name}")
                errors += 1
            else:
                path.rename(new_path)
                renamed += 1
        else:
            renamed += 1   # count as "would rename" in dry-run

    print("-" * 130)
    label = "Would rename" if dry_run else "Renamed"
    print(f"\n✅  {label}   : {renamed}")
    print(f"⏩  Already OK : {skipped}")
    print(f"⚠️  Errors     : {errors}\n")
    if dry_run:
        print("Run without --dry-run to apply changes.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Rename playlist video files to clean format.")
    parser.add_argument(
        "--course", type=str, required=True, metavar="CODE",
        help="Course code to use in new filename (e.g. DAFI-02255, DAFI-00440)",
    )
    parser.add_argument(
        "--year", type=str, required=True, metavar="YYYY",
        help="Year of the recordings (e.g. 2021)",
    )
    parser.add_argument(
        "--folder", type=Path, default=None,
        help="Folder to rename (default: first subfolder found in downloads/)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview changes without renaming",
    )
    args = parser.parse_args()

    # Auto-detect folder if not specified
    folder = args.folder
    if not folder:
        subdirs = [d for d in Path("downloads").iterdir() if d.is_dir()] if Path("downloads").is_dir() else []
        if not subdirs:
            print("❌  No folder specified and no subfolders found in downloads/")
            sys.exit(1)
        folder = subdirs[0]

    if not folder.is_dir():
        print(f"❌  Folder not found: {folder}")
        sys.exit(1)

    rename_folder(folder, args.dry_run, args.course, args.year)


if __name__ == "__main__":
    main()
