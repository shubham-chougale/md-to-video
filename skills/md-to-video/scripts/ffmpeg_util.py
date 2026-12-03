"""Locate ffmpeg/ffprobe, even right after a winget install.

winget updates PATH for new shells only, so a terminal opened before the
install will not see ffmpeg. We check PATH first, then the usual winget folder.
"""
import glob
import os
import shutil


def _winget_candidates(exe):
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    pattern = os.path.join(base, "Gyan.FFmpeg*", "*", "bin", exe + ".exe")
    return sorted(glob.glob(pattern), reverse=True)


def find_tool(name):
    """Return the full path of 'ffmpeg' or 'ffprobe', or None."""
    found = shutil.which(name)
    if found:
        return found
    candidates = _winget_candidates(name)
    return candidates[0] if candidates else None
