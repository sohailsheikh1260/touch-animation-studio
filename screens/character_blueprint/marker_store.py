"""Marker store that binds the Mark tab UI to a blueprint.

The blueprint details screen reuses `MarkCharacterPage` (the same canvas and
markup-box UI used by markers), but the boxes live in the dedicated
`blueprint_marker_parts` table and are scoped by blueprint id. The blueprint's
own image is the canvas background, so no separate marker row is needed.
"""

from config import BODY_PARTS
import database
from screens.character_blueprint import image_store

KIND = "Marker"
ICON = "📍"


class BlueprintMarkerStore:
    """Same interface as MarkerMarkStore, backed by blueprint markup rows."""

    kind = KIND
    icon = ICON
    part_names = BODY_PARTS
    image_store = image_store  # screens.character_blueprint.image_store
    fill_canvas = True  # blueprint image is rendered over the full canvas

    def get_owner(self, owner_id: int):
        return database.get_character_blueprint(owner_id)

    def list_parts(self, owner_id: int) -> list:
        return database.list_blueprint_marker_parts(owner_id)

    def get_part(self, part_id: int):
        return database.get_blueprint_marker_part(part_id)

    def create_part(
        self, owner_id: int, part_name: str, note: str = "", payload: str = "{}"
    ):
        return database.create_blueprint_marker_part(
            owner_id, part_name, note, payload
        )

    def update_part(
        self, part_id: int, part_name: str, note: str = "", payload: str = "{}"
    ):
        return database.update_blueprint_marker_part(
            part_id, part_name, note, payload
        )

    def delete_part(self, part_id: int) -> None:
        database.delete_blueprint_marker_part(part_id)

    def set_part_locked(self, part_id: int, locked: bool) -> None:
        database.set_blueprint_marker_part_locked(part_id, locked)

    def bump_part_layer(self, part_id: int, delta: int):
        return database.bump_blueprint_marker_part_layer(part_id, delta)

    def export_owner(self, owner_id: int, parent) -> None:
        """Blueprint markers have no export file yet - interface parity."""
        return None

    def import_owner(self, owner_id: int, parent) -> bool:
        """Blueprint markers have no import file yet - interface parity."""
        return False
