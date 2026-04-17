"""
make_playlist.py
----------------
Creates a VLC-compatible .m3u playlist from all .mp4 files
in a given download folder, sorted in chronological order.

Usage:
    python make_playlist.py [--folder PATH] [--output FILE]

Options:
    --folder PATH    Source folder (default: auto-detect first in downloads/)
    --output FILE    Output .m3u file (default: <folder_name>.m3u, saved in the folder)
    --relative       Use relative paths instead of absolute (default: absolute)
"""

import argparse
import sys
from pathlib import Path

DEFAULT_DOWNLOADS = Path("downloads")


def make_m3u(folder: Path, output: Path, use_relative: bool) -> None:
    mp4_files = sorted(folder.glob("*.mp4"))   # alphabetical = chronological after rename
    if not mp4_files:
        print(f"❌  No .mp4 files found in: {folder}")
        sys.exit(1)

    lines = ["#EXTM3U\n"]
    for f in mp4_files:
        # #EXTINF: duration (unknown = -1), display title
        title = f.stem
        lines.append(f"#EXTINF:-1,{title}")
        lines.append(str(f if use_relative else f.resolve()))

    output.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n🎬  VLC playlist created!")
    print(f"   Files   : {len(mp4_files)}")
    print(f"   Saved → : {output.resolve()}\n")
    print("Open in VLC:  vlc \"" + str(output.resolve()) + "\"")


def main() -> None:
    # Default folder: first subdirectory in downloads/
    default_folder = None
    if DEFAULT_DOWNLOADS.is_dir():
        subdirs = [d for d in DEFAULT_DOWNLOADS.iterdir() if d.is_dir()]
        if subdirs:
            default_folder = subdirs[0]

    parser = argparse.ArgumentParser(description="Generate a VLC .m3u playlist from a folder.")
    parser.add_argument("--folder",   type=Path, default=default_folder, help="Folder with .mp4 files")
    parser.add_argument("--output",   type=Path, default=None,           help="Output .m3u path")
    parser.add_argument("--relative", action="store_true",               help="Use relative paths in playlist")
    args = parser.parse_args()

    if not args.folder or not args.folder.is_dir():
        print("❌  No valid folder found. Use --folder PATH")
        sys.exit(1)

    out = args.output or (args.folder / f"{args.folder.name}.m3u")
    make_m3u(args.folder, out, args.relative)


if __name__ == "__main__":
    main()
