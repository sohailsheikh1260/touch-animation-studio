"""Default data seeded into newly created characters.

The create-character drawer used to inline its animation presets, while the
bulk character upload scripts inserted characters with no marking at all.
Keeping the presets and the marking here means every creation path can
produce the same usable character:

- the standard animation presets (idle/walk/...), and
- the Mark-tab body parts, copied from the default marker (markers.id = 1).
"""

import database
from screens.character_details.mark_character import (
    copy_marker_marks,
    default_marker_id,
    seed_default_marks,
)

DEFAULT_ANIMATIONS = {
    "walk": {
        "speed": 0.07,
        "leg_amplitude": 25,
        "arm_amplitude": 18,
        "bob_amount": 12,
        "bob_frequency": 2,
        "mouth_type": "normal",
        "brow_type": 1,
        "is_talking": False,
    },
    "idle": {
        "speed": 0.03,
        "leg_amplitude": 3,
        "arm_amplitude": 5,
        "bob_amount": 4,
        "bob_frequency": 1,
        "mouth_type": "normal",
        "brow_type": 1,
        "is_talking": False,
    },
    "talking": {
        "speed": 0.03,
        "leg_amplitude": 2,
        "arm_amplitude": 8,
        "bob_amount": 3,
        "bob_frequency": 1,
        "mouth_type": "normal",
        "brow_type": 2,
        "is_talking": True,
    },
    "smile": {
        "speed": 0.03,
        "leg_amplitude": 2,
        "arm_amplitude": 6,
        "bob_amount": 3,
        "bob_frequency": 1,
        "mouth_type": "smile",
        "brow_type": 3,
        "is_talking": False,
    },
    "aggressive": {
        "speed": 0.05,
        "leg_amplitude": 15,
        "arm_amplitude": 12,
        "bob_amount": 6,
        "bob_frequency": 2,
        "mouth_type": "aggressive",
        "brow_type": 4,
        "is_talking": True,
    },
}


def seed_default_animations(character_id: int) -> int:
    """Add the standard animation presets the character is missing."""
    existing = {
        row["name"] for row in database.list_character_animations(character_id)
    }
    added = 0
    for name, preset in DEFAULT_ANIMATIONS.items():
        if name in existing:
            continue
        try:
            database.create_character_animation(character_id, name, **preset)
        except Exception:
            continue
        added += 1
    return added


def seed_new_character_defaults(
    character_id: int,
    marker_id: int | None = None,
    *,
    seed_marks: bool = True,
) -> dict:
    """Give a new character its default animations and marking.

    When ``marker_id`` is given that marker's parts are copied. Otherwise the
    default marker (``markers.id = 1``) is copied, so characters never get an
    invented marking. Both paths scale the boxes from the marker image to the
    character image. Names already on the character are kept, so calling this
    again is safe.
    """
    animations = seed_default_animations(character_id)
    if not seed_marks:
        marks = 0
    elif marker_id:
        marks = copy_marker_marks(int(marker_id), character_id)
    else:
        marks = seed_default_marks(character_id)
    return {
        "animations": animations,
        "marks": marks,
        "marker_id": int(marker_id) if marker_id else default_marker_id(),
    }


def resolve_marker(value) -> int | None:
    """Resolve a marker id or (case-insensitive) name to its database id."""
    text = str(value or "").strip()
    if not text:
        return None
    markers = database.list_markers()
    if text.isdigit():
        marker_id = int(text)
        return marker_id if any(int(row["id"]) == marker_id for row in markers) else None
    for row in markers:
        if row["name"].casefold() == text.casefold():
            return int(row["id"])
    return None
