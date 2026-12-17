"""File operations in project folders: never overwrite, compare names case-insensitively.

The NAS is also used from Windows over SMB, where `a.png` and `A.PNG` are the same file.
"""

from pathlib import Path

NAME_ATTEMPTS = 100


def free_name(folder: Path, stem: str, extension: str) -> Path:
    """First of `stem.ext`, `stem-2.ext`, `stem-3.ext` … not taken in folder in any letter case."""
    taken = {entry.name.casefold() for entry in folder.iterdir()}
    candidate, number = f"{stem}.{extension}", 1
    while candidate.casefold() in taken:
        number += 1
        candidate = f"{stem}-{number}.{extension}"
    return folder / candidate


def place_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path:
    """Move temp to the next free name; the name is reserved atomically, so nothing is overwritten."""
    for _ in range(NAME_ATTEMPTS):
        target = free_name(folder, stem, extension)
        try:
            with open(target, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            continue
        temp.replace(target)
        return target
    raise OSError(f"no free name for {stem}.{extension}")
