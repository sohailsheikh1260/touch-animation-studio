"""Bone store that binds the skeleton editor UI to a blueprint.

The blueprint details screen reuses `SkeletonDetailsPage` (the Skeleton Master
UI), but bones live in the dedicated `blueprint_skeleton_bones` table and are
scoped by blueprint id instead of by a skeleton template.

Body parts are dynamically fetched from `blueprint_marker_parts` table, so
the part dropdowns in the bone list reflect only the parts stored under this
blueprint (unlike the default store which uses the hardcoded `BODY_PARTS` list).
"""

import database


class BlueprintSkeletonStore:
    """Same interface as the default store, backed by blueprint bone rows."""

    def __init__(self) -> None:
        self._blueprint_id: int | None = None
        self._display_name = "Skeleton"
        self._part_names_list: list[str] = []

    def set_blueprint(self, blueprint_id: int, name: str = "") -> None:
        self._blueprint_id = blueprint_id
        self._display_name = f"{name} Skeleton" if name else "Skeleton"
        # Fetch distinct part names from the blueprint's marker parts.
        # The rows are sqlite3.Row objects, so they must be read with [] -
        # they have no .get() method.
        try:
            parts = database.list_blueprint_marker_parts(blueprint_id)
            self._part_names_list = list(
                sorted(set(
                    p["part_name"] for p in parts if p["part_name"]
                ))
            )
        except Exception:
            self._part_names_list = []

    def get_owner(self, owner_id: int):
        return {"id": int(owner_id), "name": self._display_name}

    def list_bones(self, owner_id: int) -> list:
        return database.list_blueprint_skeleton_bones(owner_id)

    def get_bone(self, bone_id: int):
        return database.get_blueprint_skeleton_bone(bone_id)

    def create_bone(
        self,
        owner_id: int,
        bone_name: str,
        parent_name: str | None = None,
        x_offset: float = 0.0,
        y_offset: float = 0.0,
        length: float = 50.0,
        angle: float = 0.0,
        z_order: int = 0,
    ):
        return database.create_blueprint_skeleton_bone(
            owner_id, bone_name, parent_name, x_offset, y_offset, length, angle, z_order
        )

    def update_bone(
        self,
        bone_id: int,
        bone_name: str,
        parent_name: str | None = None,
        x_offset: float = 0.0,
        y_offset: float = 0.0,
        length: float = 50.0,
        angle: float = 0.0,
        z_order: int = 0,
    ) -> None:
        database.update_blueprint_skeleton_bone(
            bone_id, bone_name, parent_name, x_offset, y_offset, length, angle, z_order
        )

    def delete_bone(self, bone_id: int) -> None:
        database.delete_blueprint_skeleton_bone(bone_id)

    @property
    def part_names(self) -> list[str]:
        """Return the list of available body part names for this blueprint."""
        return self._part_names_list
