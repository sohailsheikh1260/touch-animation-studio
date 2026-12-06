#!/usr/bin/env python
"""Apply the default marker's marking to existing characters.

Characters should not get an invented marking. This walks every character and
sets its auto-generated marks to the exact `marker_parts` geometry of the
default marker (`markers.id = 1`, scaled to each character image). Marks the
user dragged or edited are left untouched; marker parts missing on a character
are added.

Usage (from the project root):
    python scripts/repair_marks.py
"""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import database  # noqa: E402  - project root must be on sys.path first
from screens.character_details.mark_character import (  # noqa: E402
    repair_default_marks,
)


def main() -> int:
    database.init_db()
    total = 0
    touched = 0
    for character in database.list_characters():
        changed = repair_default_marks(character["id"])
        if changed:
            touched += 1
            total += changed
            print(f"  {character['name']}: moved {changed} mark(s)")
    print(f"Done: repaired {total} mark(s) on {touched} character(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
