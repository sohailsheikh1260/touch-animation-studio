"""Turn a script scene JSON payload into video-export clip data.

The script scene format is deliberately small::

    {"name": ..., "start": 0, "end": 5,
     "character": [{"characterId": 1, "animation": "idle", ...}],
     "backgoundId": [{"backgoundId": 1, ...}]}

This module resolves those IDs to the app's character/background assets and
builds the ``scene_clips`` list expected by
``screens.project_details.video_exporter.ExportWorker``. Dialog text becomes a
subtitle overlay during the character's time range.
"""

import json

import database
from screens.background import image_store as background_store
from screens.character import image_store as character_store
from screens.project_details.video_exporter import ExportWorker

SCENE_WIDTH = 1280
SCENE_HEIGHT = 720

__all__ = [
    "ExportWorker",
    "SCENE_HEIGHT",
    "SCENE_WIDTH",
    "build_scene_clips",
]


def _number(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _time_range(item: dict, data: dict) -> tuple[float, float]:
    """Absolute start time + duration for one JSON entry."""
    scene_start = _number(data.get("start"), 0.0)
    scene_end = _number(data.get("end"), scene_start + 3.0)
    start = _number(item.get("start"), scene_start)
    end = _number(item.get("end"), scene_end)
    return start, max(0.1, end - start)


def _position(item: dict) -> dict:
    return {
        "x_offset": _number(item.get("startX"), 0.0),
        "y_offset": _number(item.get("startY"), 0.0),
        "x_end": _number(item.get("endX"), 0.0),
        "y_end": _number(item.get("endY"), 0.0),
    }


def _character_asset(character_id: int) -> tuple[dict, str]:
    """Resolve a character ID into stage path, animations and body parts."""
    row = database.get_character(character_id)
    if row is None:
        raise ValueError(f"Character ID {character_id} does not exist.")

    path = ""
    if row["image_path"]:
        candidate = character_store.absolute_path(row["image_path"])
        if candidate.is_file():
            path = str(candidate)

    animations: list[dict] = []
    try:
        for item in database.list_character_ik_animations(character_id):
            animations.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "speed": float(item["speed"]),
                    "leg_amplitude": 0.0,
                    "arm_amplitude": 0.0,
                    "bob_amount": 0.0,
                    "bob_frequency": 1.0,
                    "anim_type": item["anim_type"],
                    "duration": float(item["duration"]),
                    "loop": bool(item["loop"]),
                    "payload": item["payload"],
                }
            )
    except Exception:
        animations = []
    if not animations:
        try:
            for item in database.list_character_animations(character_id):
                animations.append(
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "speed": float(item["speed"]),
                        "leg_amplitude": float(item["leg_amplitude"]),
                        "arm_amplitude": float(item["arm_amplitude"]),
                        "bob_amount": float(item["bob_amount"]),
                        "bob_frequency": float(item["bob_frequency"]),
                    }
                )
        except Exception:
            animations = []

    parts: list[dict] = []
    try:
        rows = database.list_character_parts(character_id)
    except Exception:
        rows = []
    for item in rows:
        try:
            payload = json.loads(item["payload"]) if item["payload"] else {}
        except (ValueError, TypeError):
            payload = {}
        if not payload.get("visible", True):
            continue
        left = int(payload.get("left") or payload.get("x") or 0)
        top = int(payload.get("top") or payload.get("y") or 0)
        width = int(payload.get("width") or 0)
        height = int(payload.get("height") or 0)
        if width <= 0 or height <= 0:
            continue
        parts.append(
            {"left": left, "top": top, "w": width, "h": height, "x": left, "y": top}
        )

    extras: dict = {
        "cid": int(character_id),
        "path": path,
        "name": row["name"],
        "anims": animations,
        "parts": parts,
    }
    if path:
        extras["stage_path"] = path
    return extras, row["name"]


def _background_asset(background_id: int) -> tuple[str, str]:
    row = database.get_background(background_id)
    if row is None:
        raise ValueError(f"Background ID {background_id} does not exist.")
    path = ""
    if row["image_path"]:
        candidate = background_store.absolute_path(row["image_path"])
        if candidate.is_file():
            path = str(candidate)
    return path, row["name"]


def _base_clip(kind: str, start: float, duration: float, path: str, name: str) -> dict:
    return {
        "start": start,
        "duration": duration,
        "kind": kind,
        "path": path,
        "name": name,
        "text": "",
        "x_offset": 0.0,
        "y_offset": 0.0,
        "x_end": None,
        "y_end": None,
        "size_scale": 1.0,
        "anim_speed": 1.0,
        "zoom_start": 1.0,
        "zoom_end": None,
        "flip_h": False,
        "flip_v": False,
    }


def build_scene_clips(
    data: dict,
    width: int = SCENE_WIDTH,
    height: int = SCENE_HEIGHT,
) -> list[dict]:
    """Build the export payload for one scene JSON object.

    Raises ValueError when the payload is not an object or an asset ID does
    not exist, so the UI can show a useful message instead of exporting a
    broken video.
    """
    if not isinstance(data, dict):
        raise ValueError("Scene JSON must be an object.")

    clips: list[dict] = []

    for item in data.get("character") or []:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("characterId", item.get("character_id"))
        if raw_id in (None, ""):
            raise ValueError("A character entry is missing 'characterId'.")
        try:
            character_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid characterId: {raw_id!r}") from exc

        start, duration = _time_range(item, data)
        extras, name = _character_asset(character_id)
        clip = _base_clip("character", start, duration, extras["path"], name)
        clip.update(_position(item))
        clip["size_scale"] = max(
            0.1, _number(item.get("sizeScale", item.get("size")), 1.0)
        )
        clip["anim_speed"] = max(0.1, _number(item.get("speed"), 1.0))
        clip["animation"] = str(item.get("animation") or "idle")
        clip.update(extras)
        clips.append(clip)

        dialog = str(item.get("dialog") or "").strip()
        if dialog:
            subtitle = _base_clip("text", start, duration, "", "Dialog")
            subtitle["text"] = dialog
            subtitle["y_offset"] = height * 0.32
            subtitle["size_scale"] = 0.7
            clips.append(subtitle)

    for item in data.get("backgoundId") or []:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("backgoundId", item.get("backgroundId"))
        if raw_id in (None, ""):
            raise ValueError("A background entry is missing 'backgoundId'.")
        try:
            background_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid backgoundId: {raw_id!r}") from exc

        start, duration = _time_range(item, data)
        path, name = _background_asset(background_id)
        clip = _base_clip("background", start, duration, path, name)
        clip.update(_position(item))
        clip["size_scale"] = max(
            0.1, _number(item.get("sizeScale", item.get("size")), 1.0)
        )
        clip["anim_speed"] = max(0.1, _number(item.get("speed"), 1.0))
        clips.append(clip)

    return clips
