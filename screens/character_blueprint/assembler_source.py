"""Blueprint data source for the Assembler and Animation tabs.

The Assembler reuses the character-details Skeleton tab (`SkeletonPage`) but
assembles a blueprint instead of a character:

- bones:            blueprint_skeleton_bones
- body-part crops:  blueprint_marker_parts (boxes over the blueprint image)
- attached images:  blueprint_skeleton_bone_images
- image storage:    character_blueprints/ (the blueprint's own image)

The Animation tab reuses the character-details AnimationPage UI but with
blueprint data instead of character data.

The character-details Skeleton tab keeps its default source, so it is not
affected by any of this.
"""

import json

from PySide6.QtGui import QPixmap

import database
from screens.character_blueprint import image_store

_KIND = "Blueprint"


def load_blueprint_skeleton_data(blueprint) -> dict:
    """Load everything the Skeleton-tab UI needs for a blueprint.

    Mirrors `screens.character_details.skeleton_loader.load_character_skeleton_data`
    with the blueprint tables, returning the same dict shape.
    """
    result = {
        "bones": [],
        "bone_map": {},
        "bone_id_to_name": {},
        "part_crops": {},
        "bone_images": {},
        "locked_bones": set(),
        "locked_images": {},
        "part_layers": {},
        "part_locks": {},
        "part_visible": {},
    }

    if not blueprint or not blueprint.get("id"):
        return result

    bp_id = blueprint["id"]

    # 1. The blueprint's own bones.
    rows = database.list_blueprint_skeleton_bones(bp_id)
    if rows:
        result["bones"] = list(rows)
        result["bone_map"] = {b["bone_name"]: b for b in result["bones"]}
        result["bone_id_to_name"] = {
            b["id"]: b["bone_name"] for b in result["bones"] if b["id"] is not None
        }
        result["locked_bones"] = {
            b["bone_name"]
            for b in result["bones"]
            if "is_locked" in b.keys() and b["is_locked"]
        }

    if not result["bones"]:
        return result

    # 2. Body-part crops come from the blueprint marker boxes over its image.
    image_path = blueprint.get("image_path")
    if image_path:
        stage_pix = QPixmap()
        path = image_store.absolute_path(image_path)
        if path.is_file():
            stage_pix = QPixmap(str(path))

        if not stage_pix.isNull():
            for row in database.list_blueprint_marker_parts(bp_id):
                data = json.loads(row["payload"]) if row["payload"] else {}
                part_name = row["part_name"]

                src_left = int(data.get("left") or data.get("x") or 0)
                src_top = int(data.get("top") or data.get("y") or 0)
                w = int(data.get("width") or 0)
                h = int(data.get("height") or 0)

                try:
                    layer = int(row["layer_index"])
                except (IndexError, KeyError, TypeError, ValueError):
                    layer = int(data.get("z", 0) or 0)
                result["part_layers"][part_name] = layer

                try:
                    locked = bool(int(row["is_locked"]))
                except (IndexError, KeyError, TypeError, ValueError):
                    locked = bool(data.get("locked", False))
                result["part_locks"][part_name] = locked

                result["part_visible"][part_name] = bool(data.get("visible", True))

                if w <= 0 or h <= 0:
                    continue

                crop = stage_pix.copy(src_left, src_top, w, h)
                if not crop.isNull():
                    result["part_crops"][part_name] = crop

    # 3. Attached bone images (part + offsets per blueprint bone).
    bone_ids = list(result["bone_id_to_name"].keys())
    if bone_ids:
        by_bone = database.list_blueprint_skeleton_bone_images(bone_ids)
        for bone_id, records in by_bone.items():
            bone_name = result["bone_id_to_name"].get(bone_id)
            if not bone_name:
                continue
            result["bone_images"][bone_name] = [
                {
                    "id": row["id"],
                    "part": row["part_name"],
                    "dx": float(row["image_dx"] or 0.0),
                    "dy": float(row["image_dy"] or 0.0),
                    "index": int(row["image_index"] or 0),
                    "is_locked": bool(row["is_locked"]),
                    "part_locked": bool(
                        result["part_locks"].get(row["part_name"], False)
                    ),
                    "part_visible": bool(
                        result["part_visible"].get(row["part_name"], True)
                    ),
                }
                for row in records
            ]
        locked_images: dict[str, set[int]] = {}
        for bone_name, records in result["bone_images"].items():
            locked_ids = {rec["id"] for rec in records if rec.get("is_locked")}
            if locked_ids:
                locked_images[bone_name] = locked_ids
        result["locked_images"] = locked_images

    return result


class BlueprintSkeletonSource:
    """Store interface used by the character-details SkeletonPage."""

    def __init__(self) -> None:
        self._subject = None
        self._part_names: list[str] = []

    @property
    def part_names(self) -> list[str]:
        """Return the list of available body part names for this blueprint."""
        return self._part_names

    def _blueprint_id(self) -> int | None:
        if not self._subject:
            return None
        return self._subject.get("id")

    def load(self, subject) -> dict:
        self._subject = subject or self._subject
        result = load_blueprint_skeleton_data(self._subject or {})
        # Fetch distinct part names from the blueprint's marker parts
        if self._subject and self._subject.get("id"):
            try:
                parts = database.list_blueprint_marker_parts(self._subject["id"])
                self._part_names = list(
                    sorted(set(
                        p["part_name"] for p in parts if p["part_name"]
                    ))
                )
            except Exception:
                self._part_names = []
        return result

    def reload(self, subject) -> dict:
        return self.load(subject)

    def add_image(self, bone_id: int):
        return database.add_blueprint_skeleton_bone_image(
            bone_id, None, 0.0, 0.0, 0
        )

    def update_image(
        self,
        image_id: int,
        part_name: str | None,
        image_dx: float = 0.0,
        image_dy: float = 0.0,
        image_index: int = 0,
        is_locked: int = 0,
    ) -> None:
        database.update_blueprint_skeleton_bone_image(
            image_id, part_name, image_dx, image_dy, image_index, is_locked
        )

    def delete_image(self, image_id: int) -> None:
        database.delete_blueprint_skeleton_bone_image(image_id)

    def bump_part_layer(self, part_name: str, delta: int):
        bp_id = self._blueprint_id()
        if bp_id is None:
            return None
        return database.bump_blueprint_marker_part_layer_by_name(
            int(bp_id), part_name, delta
        )

    def set_part_locked(self, part_name: str, locked: bool) -> bool:
        bp_id = self._blueprint_id()
        if bp_id is None:
            return False
        return database.set_blueprint_marker_part_locked_by_name(
            int(bp_id), part_name, locked
        )

    def set_part_visible(self, part_name: str, visible: bool) -> bool:
        bp_id = self._blueprint_id()
        if bp_id is None:
            return False
        return database.set_blueprint_marker_part_visible_by_name(
            int(bp_id), part_name, visible
        )

    def set_bone_locked(self, bone_id: int, locked: bool) -> None:
        database.set_blueprint_skeleton_bone_locked(bone_id, locked)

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
            bone_id, bone_name, parent_name, x_offset, y_offset, length, angle,
            z_order,
        )

    def empty_message(self, subject) -> str:
        return (
            "Add bones in the Skeleton tab first"
            if subject and (subject.get("id") or subject.get("name"))
            else f"No {_KIND.lower()} selected"
        )

    def info_text(self, subject, bones) -> str:
        name = (subject or {}).get("name") or _KIND
        return f"{_KIND}: {name}\nBones: {len(bones)}"


def load_blueprint_ik_animation_data(blueprint) -> dict:
    """Load everything the Animation-tab UI needs for a blueprint.

    Mirrors `screens.character_details.skeleton_loader.load_character_skeleton_data`
    with the blueprint tables, returning the same dict shape that
    `AnimationPage.set_character` expects.
    """
    result = {
        "bones": [],
        "bone_map": {},
        "bone_id_to_name": {},
        "part_crops": {},
        "bone_images": {},
        # Animation tab should not be blocked by skeleton/blueprint locks.
        "locked_bones": set(),
        "locked_images": {},
        "part_layers": {},
        "part_locks": {},
        "part_visible": {},
    }

    if not blueprint or not blueprint.get("id"):
        return result

    bp_id = blueprint["id"]

    # 1. The blueprint's own bones.
    rows = database.list_blueprint_skeleton_bones(bp_id)
    if rows:
        result["bones"] = list(rows)
        result["bone_map"] = {b["bone_name"]: b for b in result["bones"]}
        result["bone_id_to_name"] = {
            b["id"]: b["bone_name"] for b in result["bones"] if b["id"] is not None
        }
        # Intentionally ignore blueprint skeleton locks in Animation tab.
        result["locked_bones"] = set()

    if not result["bones"]:
        return result

    # 2. Body-part crops come from the blueprint marker boxes over its image.
    image_path = blueprint.get("image_path")
    if image_path:
        from screens.character_blueprint import image_store

        stage_pix = QPixmap()
        path = image_store.absolute_path(image_path)
        if path.is_file():
            stage_pix = QPixmap(str(path))

        if not stage_pix.isNull():
            for row in database.list_blueprint_marker_parts(bp_id):
                data = json.loads(row["payload"]) if row["payload"] else {}
                part_name = row["part_name"]

                src_left = int(data.get("left") or data.get("x") or 0)
                src_top = int(data.get("top") or data.get("y") or 0)
                w = int(data.get("width") or 0)
                h = int(data.get("height") or 0)

                try:
                    layer = int(row["layer_index"])
                except (IndexError, KeyError, TypeError, ValueError):
                    layer = int(data.get("z", 0) or 0)
                result["part_layers"][part_name] = layer

                try:
                    locked = bool(int(row["is_locked"]))
                except (IndexError, KeyError, TypeError, ValueError):
                    locked = bool(data.get("locked", False))
                result["part_locks"][part_name] = locked

                result["part_visible"][part_name] = bool(data.get("visible", True))

                if w <= 0 or h <= 0:
                    continue

                crop = stage_pix.copy(src_left, src_top, w, h)
                if not crop.isNull():
                    result["part_crops"][part_name] = crop

    # 3. Attached bone images (part + offsets per blueprint bone).
    bone_ids = list(result["bone_id_to_name"].keys())
    if bone_ids:
        by_bone = database.list_blueprint_skeleton_bone_images(bone_ids)
        for bone_id, records in by_bone.items():
            bone_name = result["bone_id_to_name"].get(bone_id)
            if not bone_name:
                continue
            result["bone_images"][bone_name] = [
                {
                    "id": row["id"],
                    "part": row["part_name"],
                    "dx": float(row["image_dx"] or 0.0),
                    "dy": float(row["image_dy"] or 0.0),
                    "index": int(row["image_index"] or 0),
                    "is_locked": bool(row["is_locked"]),
                    "part_locked": bool(
                        result["part_locks"].get(row["part_name"], False)
                    ),
                    "part_visible": bool(
                        result["part_visible"].get(row["part_name"], True)
                    ),
                }
                for row in records
            ]
        locked_images: dict[str, set[int]] = {}
        for bone_name, records in result["bone_images"].items():
            locked_ids = {rec["id"] for rec in records if rec.get("is_locked")}
            if locked_ids:
                locked_images[bone_name] = locked_ids
        result["locked_images"] = locked_images

    return result


class BlueprintAnimationSource:
    """Store interface used by the character-details AnimationPage for a blueprint.

    Mirrors `BlueprintSkeletonSource` but loads data via
    `load_blueprint_ik_animation_data` so the AnimationPage works with blueprint
    skeleton/marker/bone-image data.
    """

    def __init__(self) -> None:
        self._subject = None

    def _blueprint_id(self) -> int | None:
        if not self._subject:
            return None
        return self._subject.get("id")

    def load(self, subject) -> dict:
        self._subject = subject or self._subject
        return load_blueprint_ik_animation_data(self._subject or {})

    def reload(self, subject) -> dict:
        return self.load(subject)

    def add_image(self, bone_id: int):
        return database.add_blueprint_skeleton_bone_image(
            bone_id, None, 0.0, 0.0, 0
        )

    def update_image(
        self,
        image_id: int,
        part_name: str | None,
        image_dx: float = 0.0,
        image_dy: float = 0.0,
        image_index: int = 0,
        is_locked: int = 0,
    ) -> None:
        database.update_blueprint_skeleton_bone_image(
            image_id, part_name, image_dx, image_dy, image_index, is_locked
        )

    def delete_image(self, image_id: int) -> None:
        database.delete_blueprint_skeleton_bone_image(image_id)

    def bump_part_layer(self, part_name: str, delta: int):
        bp_id = self._blueprint_id()
        if bp_id is None:
            return None
        return database.bump_blueprint_marker_part_layer_by_name(
            int(bp_id), part_name, delta
        )

    def set_part_locked(self, part_name: str, locked: bool) -> bool:
        bp_id = self._blueprint_id()
        if bp_id is None:
            return False
        return database.set_blueprint_marker_part_locked_by_name(
            int(bp_id), part_name, locked
        )

    def set_part_visible(self, part_name: str, visible: bool) -> bool:
        bp_id = self._blueprint_id()
        if bp_id is None:
            return False
        return database.set_blueprint_marker_part_visible_by_name(
            int(bp_id), part_name, visible
        )

    def set_bone_locked(self, bone_id: int, locked: bool) -> None:
        database.set_blueprint_skeleton_bone_locked(bone_id, locked)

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
            bone_id, bone_name, parent_name, x_offset, y_offset, length, angle,
            z_order,
        )

    def empty_message(self, subject) -> str:
        return (
            "Add bones in the Animation tab first"
            if subject and (subject.get("id") or subject.get("name"))
            else f"No {_KIND.lower()} selected"
        )

    def info_text(self, subject, bones) -> str:
        name = (subject or {}).get("name") or _KIND
        return f"{_KIND}: {name}\nBones: {len(bones)}"
