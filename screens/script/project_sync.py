"""Two-way sync between script scenes and a project's timeline clips.

A script can be linked to one project (``scripts.project_id``). Each script
scene owns a time range plus character/background arrays. The project timeline
owns absolute-time clips. This module translates between the two shapes:

* script -> project: Save JSON / AI scenes replace the clips inside that
  scene's time range, keeping audio and clips outside the range untouched;
* project -> script: a timeline persist refreshes the arrays (and range) of
  scenes linked to that project, and creates "Timeline N" scenes for clips
  that are not covered by any scene yet.

A module-level guard prevents the two directions from triggering each other.
"""

from __future__ import annotations

from contextlib import contextmanager

import database

_SYNCING = False


@contextmanager
def _guard():
    global _SYNCING
    if _SYNCING:
        yield False
        return
    _SYNCING = True
    try:
        yield True
    finally:
        _SYNCING = False


def _number(value, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result


def _range(start, duration) -> tuple[float, float]:
    start = _number(start)
    end = start + max(0.0, _number(duration))
    return start, end


def _overlaps(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    """True when two half-open time ranges share any time."""
    return a_start < b_end and b_start < a_end


def _row_range(row) -> tuple[float, float]:
    return _range(row["start"], row["duration"])


def _row_overlaps(row, start: float, end: float) -> bool:
    row_start, row_end = _row_range(row)
    return _overlaps(row_start, row_end, start, end)


def _clip_tuple(row) -> tuple:
    """Turn a DB clip row back into the 18-field tuple save_clips expects."""
    keys = row.keys()
    return (
        "scene" if row["kind"] == "scene" else "audio",
        row["asset_kind"],
        int(row["asset_id"]),
        float(row["start"]),
        float(row["duration"]),
        int(row["track"]) if "track" in keys else 0,
        row["animation"] if "animation" in keys else "idle",
        float(row["x_offset"]) if "x_offset" in keys else 0.0,
        float(row["y_offset"]) if "y_offset" in keys else 0.0,
        float(row["size_scale"]) if "size_scale" in keys else 1.0,
        row["x_end"] if "x_end" in keys else None,
        row["y_end"] if "y_end" in keys else None,
        float(row["anim_speed"]) if "anim_speed" in keys else 1.0,
        float(row["zoom_start"]) if "zoom_start" in keys else 1.0,
        row["zoom_end"] if "zoom_end" in keys else None,
        row["text"] if "text" in keys else "",
        bool(row["flip_h"]) if "flip_h" in keys else False,
        bool(row["flip_v"]) if "flip_v" in keys else False,
    )


# -------------------------------------------------------------- script -> DB
def _scene_start_end(data: dict) -> tuple[float, float]:
    start = _number(data.get("start"))
    end = _number(data.get("end"), start + 1.0)
    if end <= start:
        end = start + 0.1
    return start, end


def _json_clips(data: dict, scene_start: float) -> list[tuple]:
    """Build timeline tuples from one scene JSON payload.

    Item start/end values are already absolute timeline seconds in the scene
    schema; missing values fall back to the scene range.
    """
    scene_end = max(scene_start + 0.1, _number(data.get("end"), scene_start + 1.0))
    clips: list[tuple] = []

    characters = data.get("character") or []
    for index, item in enumerate(characters if isinstance(characters, list) else []):
        if not isinstance(item, dict):
            continue
        raw_id = item.get("characterId", item.get("character_id"))
        if raw_id in (None, ""):
            continue
        try:
            character_id = int(raw_id)
        except (TypeError, ValueError):
            continue

        start = _number(item.get("start"), scene_start)
        duration = max(0.1, _number(item.get("end"), scene_end) - start)
        x_end = item.get("endX")
        y_end = item.get("endY")
        x_off = _number(item.get("startX"))
        y_off = _number(item.get("startY"))
        clips.append(
            (
                "scene",
                "character",
                character_id,
                start,
                duration,
                index + 1,
                str(item.get("animation") or "idle"),
                x_off,
                y_off,
                max(0.1, _number(item.get("sizeScale", item.get("size")), 1.0)),
                None if x_end in (None, "") else _number(x_end),
                None if y_end in (None, "") else _number(y_end),
                max(0.1, _number(item.get("speed"), 1.0)),
                1.0,
                None,
                "",
                bool(item.get("flip_h", False)),
                bool(item.get("flip_v", False)),
            )
        )

        dialog = str(item.get("dialog") or "").strip()
        if dialog:
            clips.append(
                (
                    "scene",
                    "text",
                    0,
                    start,
                    duration,
                    50,
                    "idle",
                    0.0,
                    720.0 * 0.32,
                    0.7,
                    None,
                    None,
                    1.0,
                    1.0,
                    None,
                    dialog,
                    False,
                    False,
                )
            )

    backgrounds = data.get("backgoundId") or []
    if not isinstance(backgrounds, list):
        backgrounds = data.get("backgroundId") or []
    for index, item in enumerate(backgrounds if isinstance(backgrounds, list) else []):
        if not isinstance(item, dict):
            continue
        raw_id = item.get("backgoundId", item.get("backgroundId"))
        if raw_id in (None, ""):
            continue
        try:
            background_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        start = _number(item.get("start"), scene_start)
        duration = max(0.1, _number(item.get("end"), scene_end) - start)
        x_end = item.get("endX")
        y_end = item.get("endY")
        x_off = _number(item.get("startX"))
        y_off = _number(item.get("startY"))
        clips.append(
            (
                "scene",
                "background",
                background_id,
                start,
                duration,
                0,
                "idle",
                x_off,
                y_off,
                max(0.1, _number(item.get("sizeScale", item.get("size")), 1.0)),
                None if x_end in (None, "") else _number(x_end),
                None if y_end in (None, "") else _number(y_end),
                max(0.1, _number(item.get("speed"), 1.0)),
                1.0,
                None,
                "",
                False,
                False,
            )
        )
    return clips


def _write_scene_to_project(scene_id: int) -> int | None:
    scene = database.get_script_scene(scene_id)
    if scene is None:
        return None
    script = database.get_script(scene["script_id"])
    if script is None or script["project_id"] is None:
        return None
    project_id = int(script["project_id"])
    data = database.script_scene_data(scene)
    start, end = _scene_start_end(data)

    rows = database.list_clips(project_id)
    kept = [
        _clip_tuple(row)
        for row in rows
        if row["kind"] == "audio" or not _row_overlaps(row, start, end)
    ]
    kept.extend(_json_clips(data, start))
    database.save_clips(project_id, kept)
    return project_id


def refresh_open_project_editor(project_id: int) -> None:
    """Reload an already-open project editor so script edits show up live."""
    try:
        from PySide6.QtWidgets import QApplication, QWidget
    except ImportError:
        return
    for top in QApplication.topLevelWidgets():
        for widget in top.findChildren(QWidget):
            if type(widget).__name__ != "ProjectEditorPage":
                continue
            if getattr(widget, "project_id", None) != project_id:
                continue
            timer = getattr(widget, "_persist_timer", None)
            if timer is not None:
                timer.stop()
            widget._persist_dirty = False
            widget.load(project_id)
            return


def sync_script_scene_to_project(scene_id: int, refresh: bool = True) -> int | None:
    """Push one saved script scene into its linked project's timeline."""
    with _guard() as acquired:
        if not acquired:
            return None
        project_id = _write_scene_to_project(scene_id)
    if project_id is not None and refresh:
        refresh_open_project_editor(project_id)
    return project_id


def sync_script_to_project(script_id: int, refresh: bool = True) -> int | None:
    """Push every scene of a script into its linked project's timeline."""
    script = database.get_script(script_id)
    if script is None or script["project_id"] is None:
        return None
    project_id = int(script["project_id"])
    with _guard() as acquired:
        if not acquired:
            return None
        for row in database.list_script_scenes(script_id):
            _write_scene_to_project(row["id"])
    if refresh:
        refresh_open_project_editor(project_id)
    return project_id


def remove_script_scene_from_project(scene_id: int, refresh: bool = True) -> int | None:
    """Remove a deleted script scene's clips from the linked project."""
    scene = database.get_script_scene(scene_id)
    if scene is None:
        return None
    script = database.get_script(scene["script_id"])
    if script is None or script["project_id"] is None:
        return None
    project_id = int(script["project_id"])
    start, end = _scene_start_end(database.script_scene_data(scene))
    with _guard() as acquired:
        if not acquired:
            return None
        rows = database.list_clips(project_id)
        kept = [
            _clip_tuple(row)
            for row in rows
            if row["kind"] == "audio" or not _row_overlaps(row, start, end)
        ]
        database.save_clips(project_id, kept)
    if refresh:
        refresh_open_project_editor(project_id)
    return project_id


def _shift_scene_items(
    data: dict, delta: float, start: float, end: float
) -> None:
    """Move absolute item times with their scene and keep them in range."""
    for key in ("character", "backgoundId", "backgroundId"):
        items = data.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_start = item.get("start")
            raw_end = item.get("end")
            if raw_start not in (None, ""):
                value = _number(raw_start, start) + delta
                value = min(max(value, start), max(start, end - 0.1))
                item["start"] = value
            if raw_end not in (None, ""):
                floor = _number(item.get("start"), start) + 0.1
                value = _number(raw_end, end) + delta
                item["end"] = min(max(value, floor), end)


def move_script_scene(
    scene_id: int, start: float, end: float, refresh: bool = False
) -> int | None:
    """Move/resize a scene range, carrying its clips to the new time."""
    project_id: int | None = None
    with _guard() as acquired:
        if not acquired:
            return None
        scene = database.get_script_scene(int(scene_id))
        if scene is None:
            return None
        data = database.script_scene_data(scene)
        old_start, old_end = _scene_start_end(data)
        new_start = max(0.0, _number(start, old_start))
        new_end = max(new_start + 0.1, _number(end, new_start + 0.1))
        _shift_scene_items(data, new_start - old_start, new_start, new_end)
        data["start"] = new_start
        data["end"] = new_end
        database.update_script_scene_data(int(scene_id), data)

        script = database.get_script(scene["script_id"])
        if script is not None and script["project_id"] is not None:
            project_id = int(script["project_id"])
            rows = database.list_clips(project_id)
            # Drop clips from both the old and the new range so a moved
            # scene cannot leave stale clips behind.
            kept = [
                _clip_tuple(row)
                for row in rows
                if row["kind"] == "audio"
                or not (
                    _row_overlaps(row, old_start, old_end)
                    or _row_overlaps(row, new_start, new_end)
                )
            ]
            kept.extend(_json_clips(data, new_start))
            database.save_clips(project_id, kept)
    if project_id is not None and refresh:
        refresh_open_project_editor(project_id)
    return project_id


# -------------------------------------------------------------- project -> DB
def _scene_from_rows(
    data: dict, rows: list, used_clip_ids: set[int] | None = None
) -> tuple[dict, list]:
    """Fill a scene JSON payload from overlapping timeline rows.

    Returns the updated payload and the rows that were consumed, so the
    caller can spot timeline clips outside every existing scene.
    """
    if used_clip_ids is None:
        used_clip_ids = set()
    result = dict(data)
    start, end = _scene_start_end(result)
    characters: list[dict] = []
    backgrounds: list[dict] = []
    texts = [
        row
        for row in rows
        if row["kind"] == "scene" and row["asset_kind"] == "text"
    ]
    used: list = []

    for row in rows:
        clip_id = int(row["id"])
        if clip_id in used_clip_ids:
            continue
        if row["kind"] != "scene" or row["asset_kind"] not in ("character", "background"):
            continue
        if not _row_overlaps(row, start, end):
            continue
        used.append(row)
        used_clip_ids.add(clip_id)
        row_start, row_end = _row_range(row)
        keys = row.keys()
        x_off = float(row["x_offset"]) if "x_offset" in keys else 0.0
        y_off = float(row["y_offset"]) if "y_offset" in keys else 0.0
        x_end_value = row["x_end"] if "x_end" in keys else None
        y_end_value = row["y_end"] if "y_end" in keys else None
        position = {
            "startX": x_off,
            "startY": y_off,
            "endX": x_off if x_end_value is None else float(x_end_value),
            "endY": y_off if y_end_value is None else float(y_end_value),
            "speed": float(row["anim_speed"]) if "anim_speed" in keys else 1.0,
            "start": row_start,
            "end": row_end,
        }
        if row["asset_kind"] == "character":
            dialog = ""
            for text_row in texts:
                text_id = int(text_row["id"])
                if text_id in used_clip_ids:
                    continue
                if not _row_overlaps(text_row, row_start, row_end):
                    continue
                dialog = str(text_row["text"] or "").strip()
                if dialog:
                    used.append(text_row)
                    used_clip_ids.add(text_id)
                    break
            characters.append(
                {
                    "characterId": int(row["asset_id"]),
                    "animation": row["animation"] if "animation" in keys else "idle",
                    **position,
                    "dialog": dialog,
                    "speed": position["speed"] if position["speed"] > 0 else 1.0,
                    "start": row_start,
                    "end": row_end,
                }
            )
        else:
            backgrounds.append(
                {
                    "backgoundId": int(row["asset_id"]),
                    **position,
                }
            )

    result["character"] = characters
    result["backgoundId"] = backgrounds
    if characters or backgrounds:
        # Follow moved/resized clips so the script's range stays useful.
        starts = [c["start"] for c in characters + backgrounds]
        ends = [c["end"] for c in characters + backgrounds]
        result["start"] = min(starts)
        result["end"] = max(max(ends), min(starts) + 0.1)
    return result, used


def sync_timeline_to_scripts(project_id: int, refresh: bool = False) -> int:
    """Refresh every script linked to a project from the project's timeline."""
    with _guard() as acquired:
        if not acquired:
            return 0
        rows = database.list_clips(project_id)
        changed = 0
        for script in database.list_scripts_for_project(project_id):
            used_clip_ids: set[int] = set()
            for row in database.list_script_scenes(script["id"]):
                data = database.script_scene_data(row)
                updated, used = _scene_from_rows(data, rows, used_clip_ids)
                used_clip_ids.update(int(item["id"]) for item in used)
                if updated != data:
                    database.update_script_scene_data(row["id"], updated)
                    changed += 1

            # Clips that no scene covers become new timeline scenes.
            uncovered = [
                row
                for row in rows
                if row["kind"] == "scene"
                and row["asset_kind"] in ("character", "background")
                and int(row["id"]) not in used_clip_ids
            ]
            uncovered.sort(key=lambda row: float(row["start"]))
            names = {row["name"] for row in database.list_script_scenes(script["id"])}
            groups: list[list] = []
            for row in uncovered:
                row_start, row_end = _row_range(row)
                if groups and row_start <= max(_row_range(r)[1] for r in groups[-1]) + 0.25:
                    groups[-1].append(row)
                else:
                    groups.append([row])
            for group in groups:
                index = 1
                while f"Timeline {index}" in names:
                    index += 1
                name = f"Timeline {index}"
                names.add(name)
                data = database._scene_default_data(name)
                data["description"] = "From project timeline"
                data["start"] = min(_row_range(row)[0] for row in group)
                data["end"] = max(_row_range(row)[1] for row in group)
                data, _ = _scene_from_rows(data, group)
                database.create_script_scene(script["id"], name, data)
                changed += 1
        return changed
