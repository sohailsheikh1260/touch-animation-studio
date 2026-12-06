"""Custom-painted timeline widget (ruler, scene overview, tracks, clips, playhead)."""

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from screens.project_details.clip import Clip
from screens.theme import MUTED


class _PlayheadOverlay(QWidget):
    """Transparent child widget drawing only the moving playhead line.

    Moving/resizing this widget repaints a ~10px vertical strip instead
    of the whole timeline surface each playback tick.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAutoFillBackground(False)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        x = self.width() // 2
        painter.setPen(QPen(QColor("#f43f5e"), 2))
        painter.drawLine(x, 0, x, self.height())
        painter.setBrush(QColor("#f43f5e"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(x - 4, 0, 8, 10, 2, 2)
        painter.end()


class TimelineWidget(QWidget):
    """Custom-painted timeline: ruler, two tracks, playhead and clip editing.

    Clips can be dragged left/right to reposition them (session-local),
    and their left/right edge can be grabbed to change the duration.
    """

    RULER_H = 22
    TRACK_H = 40
    SCENE_LANE_H = 42
    PXS = 40  # pixels per second
    EDGE_GRAB_PX = 7  # grab zone at clip edges
    SCENE_EDGE_GRAB_PX = 10  # wider grab zone for scene start/end handles
    MIN_CLIP_SEC = 0.5
    MIN_SCENE_SEC = 0.5

    # Scene blocks cycle through these colours so neighbouring scenes are
    # easy to tell apart at a glance.
    SCENE_COLORS = (
        "#0e7490",
        "#7c3aed",
        "#b45309",
        "#15803d",
        "#be123c",
        "#4338ca",
        "#a16207",
        "#0f766e",
    )

    def __init__(self, on_seek) -> None:
        super().__init__()
        self.on_seek = on_seek
        self.on_change = None  # optional callback while clips change
        self.on_selection = None  # callable(selected_uid): fires when the selected clip changes
        self.scene_clips: list[Clip] = []
        self.audio_clips: list[Clip] = []
        self.empty_tracks: set[int] = set()
        self.selected_uid: int | None = None
        self.selected_track: int | None = None  # scene track currently selected
        self.playhead = 0.0
        # Script scenes shown on a dedicated lane above the asset tracks.
        # Each item: {"id": int, "name": str, "start": float, "end": float}
        self.scene_ranges: list[dict] = []
        self.selected_scene_id: int | None = None
        # callable(scene_id, start, end): fired when a scene block is moved
        # or resized, so the project editor can persist the new range.
        self.on_scene_range_change = None
        # Collapsed mode: show only the selected timeline row instead of
        # every track (ruler + one row). Wired by the project editor.
        self.show_selected_only = False

        # Drag state
        self._drag_mode: str | None = None  # move|left|right|scene_move|scene_left|scene_right
        self._drag_clip: Clip | None = None
        self._drag_scene: dict | None = None
        self._press_x = 0.0
        self._orig_start = 0.0
        self._orig_duration = 0.0
        self._orig_scene_start = 0.0
        self._orig_scene_end = 0.0
        self._scene_left_bound = 0.0
        self._scene_right_bound = float("inf")

        # Optional callbacks (wired by the project editor):
        self.on_play_toggle = None      # callable(): Space toggles playback
        self.on_remove_selected = None  # callable(): Delete removes the clip
        self.on_drag_end = None         # callable(): flush deferred work

        # Snap targets for drag operations (times in seconds, filled on press)
        self._snap_points: list[float] = []

        # Last hover state — mouse moves only repaint when it changes
        self._hover_key: tuple | None = None

        # Playhead drawn on a tiny transparent overlay widget so playback
        # doesn't repaint the whole timeline 30+ times a second.
        self._playhead_overlay = _PlayheadOverlay(self)
        self._playhead_overlay.show()

        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(self.desired_height())
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def desired_height(self) -> int:
        """Height needed for the ruler + scene lanes + visible rows (+ tail).

        With ``show_selected_only`` only the selected asset row is shown, so
        the collapsed timeline keeps a single asset row (the scene overview
        lane stays visible because it is not an asset track).
        """
        return (
            self.RULER_H
            + self.SCENE_LANE_H * self.scene_lane_count()
            + self.TRACK_H * len(self._visible_rows())
            + 12
        )

    # --------------------------------------------------------- scene lanes
    def set_scene_ranges(self, scenes: list[dict]) -> None:
        """Replace the script scenes shown on the dedicated overview lane."""
        cleaned: list[dict] = []
        for scene in scenes:
            try:
                start = float(scene.get("start", 0.0))
                end = float(scene.get("end", start))
            except (TypeError, ValueError):
                continue
            start = max(0.0, start)
            if end <= start:
                end = start + self.MIN_SCENE_SEC
            cleaned.append(
                {
                    "id": scene.get("id"),
                    "name": str(scene.get("name") or "Scene"),
                    "start": start,
                    "end": end,
                }
            )
        cleaned.sort(key=lambda s: (s["start"], s["end"]))
        self.scene_ranges = cleaned
        if self.selected_scene_id not in {
            scene.get("id") for scene in self.scene_ranges
        }:
            self.selected_scene_id = None
        self._refresh_size()

    def _scene_lanes(self) -> list[list[dict]]:
        """Pack scene blocks into lanes; overlapping scenes get extra rows.

        Scenes normally never overlap (the editor enforces that), so this
        yields a single row. Legacy overlapping scenes are stacked instead
        of being drawn on top of each other.
        """
        lanes: list[list[dict]] = []
        lane_ends: list[float] = []
        for scene in self.scene_ranges:
            start = float(scene["start"])
            end = float(scene["end"])
            for index, lane_end in enumerate(lane_ends):
                if start >= lane_end - 1e-6:
                    lanes[index].append(scene)
                    lane_ends[index] = end
                    break
            else:
                lanes.append([scene])
                lane_ends.append(end)
        return lanes

    def scene_lane_count(self) -> int:
        return len(self._scene_lanes()) if self.scene_ranges else 0

    def _scene_area_top(self) -> float:
        return float(self.RULER_H)

    def _tracks_top(self) -> float:
        return float(self.RULER_H + self.SCENE_LANE_H * self.scene_lane_count())

    def _scene_at(self, y: float, t: float) -> dict | None:
        """Scene block under (y, t) on the scene overview lane."""
        if not self.scene_ranges:
            return None
        rel = y - self._scene_area_top()
        if rel < 0:
            return None
        lane_index = int(rel // self.SCENE_LANE_H)
        lanes = self._scene_lanes()
        if lane_index < 0 or lane_index >= len(lanes):
            return None
        for scene in lanes[lane_index]:
            if float(scene["start"]) <= t < float(scene["end"]):
                return scene
        return None

    def _collect_scene_snap_points(self, exclude: dict | None) -> list[float]:
        points = {0.0}
        for scene in self.scene_ranges:
            if scene is exclude:
                continue
            points.add(float(scene["start"]))
            points.add(float(scene["end"]))
        return sorted(points)

    def _scene_bounds(self, scene: dict) -> tuple[float, float]:
        """Free start/end limits for ``scene``.

        Neighbouring scenes may touch exactly (A ends at 6s, B can start at
        6s) but must never overlap. The block may not be moved/resized past
        the neighbouring scene's boundary.
        """
        start = float(scene["start"])
        end = float(scene["end"])
        left = 0.0
        right = float("inf")
        for other in self.scene_ranges:
            if other is scene:
                continue
            o_start = float(other["start"])
            o_end = float(other["end"])
            if o_end <= start + 1e-6:
                left = max(left, o_end)
            elif o_start >= end - 1e-6:
                right = min(right, o_start)
        return left, right

    def _all_rows(self) -> list[tuple[str, int | None]]:
        """Every timeline row as painted, in top-to-bottom order:
        [("scene", track_index), …, ("audio", None)] (audio row last,
        only when it has clips)."""
        rows = [("scene", i) for i in range(self.num_scene_tracks())]
        if self.audio_clips:
            rows.append(("audio", None))
        return rows

    def _selected_row_key(self, rows: list[tuple[str, int | None]]):
        """Which row the current selection points to (any row from ``rows``)."""
        if not rows:
            return None
        if self.selected_uid is not None:
            for clip in self.audio_clips:
                if clip.uid == self.selected_uid:
                    return ("audio", None)
            for clip in self.scene_clips:
                if clip.uid == self.selected_uid and ("scene", clip.track) in rows:
                    return ("scene", clip.track)
        if (
            self.selected_track is not None
            and ("scene", self.selected_track) in rows
        ):
            return ("scene", self.selected_track)
        return rows[0]

    def _visible_rows(self) -> list[tuple[str, int | None]]:
        """The rows currently shown (packed top-to-bottom). All rows in
        normal mode; just the selected row when ``show_selected_only``."""
        rows = self._all_rows()
        if not self.show_selected_only:
            return rows
        key = self._selected_row_key(rows)
        return [key] if key is not None else rows[:1]

    def content_width(self) -> int:
        end = max(
            [c.start + c.duration for c in self.scene_clips + self.audio_clips]
            + [float(scene["end"]) for scene in self.scene_ranges]
            + [self.playhead, 8]
        )
        # +4 s empty tail so the ruler always extends past the last clip
        return int((end + 4) * self.PXS) + 2

    def num_scene_tracks(self) -> int:
        n = 0
        if self.scene_clips:
            n = max(n, max(c.track for c in self.scene_clips) + 1)
        if getattr(self, "empty_tracks", None):
            n = max(n, max(self.empty_tracks) + 1)
        return n

    def add_clip(self, clip: Clip, track: int | None = None) -> None:
        if clip.kind == "audio":
            target = self.audio_clips
            end = max([c.start + c.duration for c in target] + [0.0])
            clip.start = end
            clip.track = -1
            target.append(clip)
        else:
            if track is None:
                # append to last scene track
                if not self.scene_clips:
                    track = 0
                else:
                    track = max(c.track for c in self.scene_clips)
            end = max([c.start + c.duration for c in self.scene_clips if c.track == track] + [0.0])
            clip.start = end
            clip.track = track
            self.scene_clips.append(clip)
        self.selected_uid = clip.uid
        self._refresh_size()
        if self.on_change:
            self.on_change()

    def delete_track(self, track_index: int) -> None:
        """Remove all clips on a scene track and reindex remaining tracks."""
        self.scene_clips = [c for c in self.scene_clips if c.track != track_index]
        self.empty_tracks.discard(track_index)
        # reindex tracks
        for c in self.scene_clips:
            if c.track > track_index:
                c.track -= 1
        new_empty = set()
        for t in self.empty_tracks:
            if t > track_index:
                new_empty.add(t - 1)
            else:
                new_empty.add(t)
        self.empty_tracks = new_empty
        self.selected_uid = None
        if self.selected_track == track_index:
            self.selected_track = None
        self._refresh_size()
        if self.on_change:
            self.on_change()

    def add_empty_track(self) -> int:
        """Create a new empty scene track row. Returns its index."""
        idx = self.num_scene_tracks()
        self.empty_tracks.add(idx)
        self._refresh_size()
        if self.on_change:
            self.on_change()
        return idx

    def assets_at(self, t: float):
        """Return (background_id, [character_ids], audio_clip) present at time t."""
        background_id = None
        character_ids = []
        audio_clip = None
        for clip in self.scene_clips:
            if clip.start <= t < clip.start + clip.duration:
                kind, asset_id = clip.data
                if kind == "background":
                    background_id = asset_id
                elif kind == "character":
                    character_ids.append(asset_id)
        for clip in self.audio_clips:
            if clip.start <= t < clip.start + clip.duration:
                audio_clip = clip
        return background_id, character_ids, audio_clip

    def total_duration(self) -> float:
        return max(
            [c.start + c.duration for c in self.scene_clips + self.audio_clips]
            + [self.playhead, 1.0]
        )

    # ------------------------------------------------------------ playhead
    def _update_playhead_overlay(self) -> None:
        """Position the overlay strip for the current playhead time."""
        rows = self._visible_rows()
        height = self._tracks_top() + self.TRACK_H * len(rows)
        px = int(self.playhead * self.PXS)
        self._playhead_overlay.setGeometry(max(0, px - 5), 0, 10, int(height))
        self._playhead_overlay.raise_()

    def set_playhead(self, t: float) -> None:
        """Time-based playhead update — cheap overlay move, no full repaint.

        This must always move the overlay (callers may already have set
        ``self.playhead`` themselves — an equality check here would leave
        the cursor frozen onscreen).
        """
        self.playhead = max(0.0, float(t))
        self._update_playhead_overlay()

    # ------------------------------------------------------------ snapping
    def _collect_snap_points(self, exclude: Clip | None) -> list[float]:
        """All edges the queried drag positions may snap to (plus zero)."""
        points = {0.0}
        for clip in self.scene_clips + self.audio_clips:
            if clip is exclude:
                continue
            points.add(clip.start)
            points.add(clip.start + clip.duration)
        return sorted(points)

    def _snap(self, t_value: float) -> float:
        """Snap ``t_value`` to a nearby clip edge (8px tolerance)."""
        threshold = 8.0 / self.PXS
        best, best_d = t_value, threshold
        for point in self._snap_points:
            d = abs(t_value - point)
            if d < best_d:
                best, best_d = point, d
        return best

    # -------------------------------------------------------- keyboard
    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        key = event.key()
        if key == Qt.Key_Space and callable(self.on_play_toggle):
            self.on_play_toggle()
            event.accept()
            return
        if key in (Qt.Key_Delete, Qt.Key_Backspace) and callable(self.on_remove_selected):
            self.on_remove_selected()
            event.accept()
            return
        if key == Qt.Key_Home:
            self.on_seek(0.0)
            event.accept()
            return
        if key == Qt.Key_End:
            self.on_seek(self.total_duration())
            event.accept()
            return
        if key in (Qt.Key_Left, Qt.Key_Right):
            step = 1.0 if (event.modifiers() & Qt.ShiftModifier) else 0.25
            t = self.playhead - step if key == Qt.Key_Left else self.playhead + step
            self.on_seek(max(0.0, t))
            event.accept()
            return
        super().keyPressEvent(event)

    def _refresh_size(self) -> None:
        # At least as wide as the visible viewport (machine/window width),
        # and wider when clips extend past it. Height follows the track count,
        # so the widget shrinks/grows as tracks are added or deleted.
        viewport = self.parentWidget()
        visible_width = viewport.width() if viewport is not None else 0
        width = max(self.content_width(), visible_width)
        height = self.desired_height()
        self.setMinimumWidth(width)
        self.setMinimumHeight(height)
        self.resize(width, height)
        self._update_playhead_overlay()
        self.update()

    def select_by_kind(self, kind: str) -> int | None:
        """Uid of the last (rightmost) clip of a kind - used by 'add' defaults."""
        target = self.audio_clips if kind == "audio" else self.scene_clips
        return target[-1].uid if target else None

    def select_track(self, track_index: int) -> None:
        """Select a scene track (only one timeline row can be selected at a time)."""
        self.selected_track = track_index
        self.update()

    def remove_selected(self) -> bool:
        """Remove the currently selected clip (if any)."""
        if self.selected_uid is None:
            return False
        for track in (self.scene_clips, self.audio_clips):
            for clip in track:
                if clip.uid == self.selected_uid:
                    track.remove(clip)
                    self.selected_uid = None
                    self._refresh_size()
                    if self.on_selection is not None:
                        self.on_selection(None)
                    return True
        return False

    # ------------------------------------------------------------ events
    def _row_at_y(self, y: float):
        """The visible (kind, index) row under y — None beyond the last row."""
        rows = self._visible_rows()
        idx = int((y - self._tracks_top()) // self.TRACK_H)
        if idx < 0 or idx >= len(rows):
            return None
        return rows[idx]

    def _clip_at(self, y: float, t: float) -> Clip | None:
        """The clip under (y, t), searching the relevant track first."""
        row = self._row_at_y(y)
        if row is None:
            return None
        kind, track_index = row
        if kind == "scene":
            for clip in self.scene_clips:
                if clip.track == track_index and clip.start <= t < clip.start + clip.duration:
                    return clip
            return None
        # audio row
        for clip in self.audio_clips:
            if clip.start <= t < clip.start + clip.duration:
                return clip
        return None

    def _edge_kind_at(self, clip: Clip, t: float) -> str | None:
        """'left' or 'right' if t is within the grab zone of a clip edge."""
        px_edge = self.EDGE_GRAB_PX / self.PXS
        if t <= clip.start + px_edge:
            return "left"
        if t >= clip.start + clip.duration - px_edge:
            return "right"
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        x, y = event.position().x(), event.position().y()
        prev_selection = self.selected_uid

        # Ruler clicks seek
        if 0 <= y <= self.RULER_H:
            self.playhead = max(0.0, x / self.PXS)
            self.selected_uid = None
            self._update_playhead_overlay()
            self.update()
            self.on_seek(self.playhead)
            self._emit_selection(prev_selection)
            return

        t = x / self.PXS
        # ---- Scene overview lane (script scenes) ----
        if y < self._tracks_top():
            scene = self._scene_at(y, t)
            self.selected_scene_id = scene.get("id") if scene is not None else None
            self.selected_uid = None
            if scene is not None:
                px_edge = self.SCENE_EDGE_GRAB_PX / self.PXS
                if t <= scene["start"] + px_edge:
                    edge = "left"
                elif t >= scene["end"] - px_edge:
                    edge = "right"
                else:
                    edge = None
                self._drag_mode = f"scene_{edge or 'move'}"
                self._drag_scene = scene
                self._press_x = x
                self._orig_scene_start = float(scene["start"])
                self._orig_scene_end = float(scene["end"])
                (
                    self._scene_left_bound,
                    self._scene_right_bound,
                ) = self._scene_bounds(scene)
                self._snap_points = self._collect_scene_snap_points(scene)
                self.setCursor(
                    Qt.SizeHorCursor if edge else Qt.ClosedHandCursor
                )
            self.update()
            self._emit_selection(prev_selection)
            return

        clip = self._clip_at(y, t)
        self.setFocus(Qt.MouseFocusReason)
        if clip is not None:
            self.selected_uid = clip.uid
            edge = self._edge_kind_at(clip, t)
            self._drag_mode = edge or "move"
            self._drag_clip = clip
            self._press_x = x
            self._orig_start = clip.start
            self._orig_duration = clip.duration
            self._snap_points = self._collect_snap_points(clip)
            self.setCursor(
                Qt.SizeHorCursor if edge else Qt.ClosedHandCursor
            )
        else:
            self.selected_uid = None
        self.update()
        self._emit_selection(prev_selection)

    def _emit_selection(self, prev: int | None) -> None:
        """Notify on_selection when the selected clip changed."""
        if self.selected_uid != prev and self.on_selection is not None:
            self.on_selection(self.selected_uid)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        x, y = event.position().x(), event.position().y()

        # ---- Dragging a scene block on the overview lane ----
        if self._drag_mode and self._drag_scene is not None:
            delta_t = (x - self._press_x) / self.PXS
            scene = self._drag_scene
            duration = self._orig_scene_end - self._orig_scene_start
            if self._drag_mode == "scene_move":
                raw = max(0.0, self._orig_scene_start + delta_t)
                new_start = max(self._snap(raw), self._scene_left_bound)
                if self._scene_right_bound != float("inf"):
                    new_start = min(
                        new_start, self._scene_right_bound - duration
                    )
                new_start = max(self._scene_left_bound, new_start)
                scene["start"] = new_start
                scene["end"] = new_start + duration
            elif self._drag_mode == "scene_left":
                raw = self._snap(self._orig_scene_start + delta_t)
                new_start = min(
                    max(raw, self._scene_left_bound),
                    self._orig_scene_end - self.MIN_SCENE_SEC,
                )
                scene["start"] = new_start
                scene["end"] = self._orig_scene_end
            else:  # scene_right
                raw = self._snap(self._orig_scene_end + delta_t)
                new_end = max(
                    raw, self._orig_scene_start + self.MIN_SCENE_SEC
                )
                if self._scene_right_bound != float("inf"):
                    new_end = min(new_end, self._scene_right_bound)
                scene["end"] = new_end
                scene["start"] = self._orig_scene_start
            self.update()
            return

        # ---- Dragging a clip in progress ----
        if self._drag_mode and self._drag_clip is not None:
            delta_t = (x - self._press_x) / self.PXS
            clip = self._drag_clip
            if self._drag_mode == "move":
                raw_start = max(0.0, self._orig_start + delta_t)
                # Snap whichever edge lands closest to a target
                snap_start = self._snap(raw_start)
                snap_end_start = min(raw_start, self._snap(raw_start + clip.duration) - clip.duration)
                candidates = [c for c in (snap_start, snap_end_start) if c >= 0.0]
                clip.start = min(candidates, key=lambda c: abs(c - raw_start)) if candidates else raw_start
            elif self._drag_mode == "left":
                end = self._orig_start + self._orig_duration
                new_start = min(max(0.0, self._snap(self._orig_start + delta_t)), end - self.MIN_CLIP_SEC)
                clip.start = new_start
                clip.duration = end - new_start
            else:  # right edge
                end = clip.start + max(
                    self.MIN_CLIP_SEC, self._orig_duration + delta_t
                )
                clip.duration = max(
                    self.MIN_CLIP_SEC, self._snap(end) - clip.start
                )
            self.update()
            if self.on_change:
                self.on_change()
            return

        # ---- Hover feedback (no drag) — repaint only when it changes ----
        if not self._drag_mode:
            t = x / self.PXS
            if y < self._tracks_top():
                scene = self._scene_at(y, t)
                if scene is not None:
                    px_edge = self.SCENE_EDGE_GRAB_PX / self.PXS
                    at_edge = (
                        t <= scene["start"] + px_edge
                        or t >= scene["end"] - px_edge
                    )
                    self.setCursor(
                        Qt.SizeHorCursor if at_edge else Qt.OpenHandCursor
                    )
                elif 0 <= y <= self.RULER_H:
                    self.setCursor(Qt.PointingHandCursor)
                else:
                    self.setCursor(Qt.ArrowCursor)
                return
            clip = self._clip_at(y, t)
            edge = self._edge_kind_at(clip, t) if clip is not None else None
            cursor_key: tuple | bool | None = (
                (clip.uid, edge) if clip is not None
                else (None if 0 <= y <= self.RULER_H else False)
            )
            if cursor_key == self._hover_key:
                return  # nothing changed — skip cursor churn & repaint
            self._hover_key = cursor_key
            if clip is not None:
                self.setCursor(Qt.SizeHorCursor if edge else Qt.OpenHandCursor)
            elif cursor_key is None:
                self.setCursor(Qt.PointingHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._drag_mode:
            scene = self._drag_scene
            self._drag_mode = None
            self._drag_scene = None
            self._press_x = 0.0
            self._snap_points = []
            self.setCursor(Qt.OpenHandCursor)
            self.update()
            if scene is not None:
                # Scene moves are persisted through their own callback so the
                # linked script and project clips stay in step. Calling the
                # generic drag-end handler here would save the stale clip
                # layout first and overwrite the move.
                if callable(self.on_scene_range_change):
                    self.on_scene_range_change(
                        scene.get("id"),
                        float(scene["start"]),
                        float(scene["end"]),
                    )
                return
            if callable(self.on_drag_end):
                # Persist the final clip positions right away (not only
                # at the end of a debounce window).
                self.on_drag_end()
            return
        self._hover_key = None
        self.update()

    def event(self, event) -> bool:
        """Show exact scene timing on hover, even on very narrow blocks."""
        if event.type() == QEvent.ToolTip:
            pos = event.pos()
            scene = self._scene_at(pos.y(), pos.x() / self.PXS)
            if scene is not None:
                start = float(scene["start"])
                end = float(scene["end"])
                QToolTip.showText(
                    event.globalPos(),
                    f"🎬 {scene['name']}\n"
                    f"Start: {start:.2f}s   End: {end:.2f}s\n"
                    f"Duration: {end - start:.2f}s",
                    self,
                )
                return True
        return super().event(event)

    # ------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        # Never paint more than the damaged rect asked for
        painter.setClipRect(event.rect())
        w = max(self.width(), self.content_width())

        # Background
        painter.fillRect(self.rect(), QColor("#111827"))

        # Ruler
        painter.fillRect(0, 0, w, self.RULER_H, QColor("#1f2937"))
        painter.setPen(QPen(QColor(MUTED)))
        painter.setFont(QFont("Segoe UI", 8))
        step = 1
        for sec in range(0, int(w / self.PXS) + 1, step):
            x = sec * self.PXS
            painter.drawLine(x, self.RULER_H - 6, x, self.RULER_H)
            painter.drawText(x + 3, 14, f"{sec}s")

        # ---- Scene overview lane (script scenes) ----
        scene_lanes = self._scene_lanes()
        for lane_index, lane in enumerate(scene_lanes):
            lane_y = self.RULER_H + lane_index * self.SCENE_LANE_H
            painter.fillRect(
                0,
                lane_y,
                w,
                self.SCENE_LANE_H,
                QColor("#0b2236" if lane_index % 2 == 0 else "#0d2a42"),
            )
            painter.setPen(QPen(QColor("#1e3a5f")))
            painter.drawLine(
                0, lane_y + self.SCENE_LANE_H, w, lane_y + self.SCENE_LANE_H
            )
            for scene in lane:
                start = float(scene["start"])
                end = float(scene["end"])
                x = int(start * self.PXS)
                cw = max(10, int((end - start) * self.PXS) - 2)
                try:
                    color_index = abs(int(scene.get("id") or 0)) % len(
                        self.SCENE_COLORS
                    )
                except (TypeError, ValueError):
                    color_index = 0
                block = QColor(self.SCENE_COLORS[color_index])
                selected = scene.get("id") == self.selected_scene_id
                if selected:
                    block = block.lighter(135)
                painter.setBrush(block)
                painter.setPen(
                    QPen(
                        QColor("#fde047") if selected else QColor("#cbd5e1"),
                        2 if selected else 1,
                    )
                )
                painter.drawRoundedRect(
                    x + 1,
                    lane_y + 6,
                    cw,
                    self.SCENE_LANE_H - 12,
                    7,
                    7,
                )
                # Visible left/right stretch handles: drag an edge to change
                # the scene's start or end without moving the whole block.
                if cw >= 22:
                    handle_h = max(8, self.SCENE_LANE_H - 22)
                    handle_y = lane_y + (self.SCENE_LANE_H - handle_h) // 2
                    handle_color = QColor("#f8fafc")
                    handle_color.setAlpha(150)
                    painter.setBrush(handle_color)
                    painter.setPen(Qt.NoPen)
                    painter.drawRoundedRect(
                        x + 4, handle_y, 3, handle_h, 1.5, 1.5
                    )
                    painter.drawRoundedRect(
                        x + cw - 7, handle_y, 3, handle_h, 1.5, 1.5
                    )
                rect = QRect(
                    x + 8,
                    lane_y + 6,
                    max(0, cw - 16),
                    self.SCENE_LANE_H - 12,
                )
                name_font = QFont("Segoe UI", 8, QFont.Bold)
                time_font = QFont("Segoe UI", 7)
                time_text = f"{start:.1f}s → {end:.1f}s · {end - start:.1f}s"
                time_w = QFontMetrics(time_font).horizontalAdvance(time_text)
                if rect.width() >= time_w + 70:
                    # Wide enough: name on the left, exact start/end on the right.
                    name_rect = QRect(
                        rect.left(),
                        rect.top(),
                        max(0, rect.width() - time_w - 8),
                        rect.height(),
                    )
                    painter.setFont(name_font)
                    painter.setPen(QColor("#f8fafc"))
                    painter.drawText(
                        name_rect,
                        Qt.AlignVCenter | Qt.AlignLeft,
                        QFontMetrics(name_font).elidedText(
                            f"🎬 {scene['name']}",
                            Qt.ElideRight,
                            name_rect.width(),
                        ),
                    )
                    painter.setFont(time_font)
                    painter.setPen(QColor("#dbeafe"))
                    painter.drawText(
                        rect, Qt.AlignVCenter | Qt.AlignRight, time_text
                    )
                else:
                    # Narrow block: keep the scene name and its range readable.
                    painter.setFont(time_font)
                    painter.setPen(QColor("#f8fafc"))
                    compact = (
                        f"🎬 {scene['name']} · {start:.1f}–{end:.1f}s"
                    )
                    painter.drawText(
                        rect,
                        Qt.AlignVCenter | Qt.AlignLeft,
                        QFontMetrics(time_font).elidedText(
                            compact, Qt.ElideRight, rect.width()
                        ),
                    )

        # Thin guides at every scene boundary so the ranges are readable
        # all the way down the asset tracks.
        guide_top = int(self._tracks_top())
        painter.setPen(QPen(QColor(56, 189, 248, 120), 1, Qt.DashLine))
        for scene in self.scene_ranges:
            for boundary in (float(scene["start"]), float(scene["end"])):
                bx = int(boundary * self.PXS)
                painter.drawLine(bx, guide_top, bx, self.height())

        # Track lanes (packed visible rows)
        visible = self._visible_rows()
        for vidx, (_kind, _idx) in enumerate(visible):
            y0 = self._tracks_top() + vidx * self.TRACK_H
            color = "#0b1220" if vidx % 2 == 0 else "#111827"
            painter.fillRect(0, y0, w, self.TRACK_H, QColor(color))

        painter.setFont(QFont("Segoe UI", 9))
        for vidx, (kind, ti) in enumerate(visible):
            lane_y = self._tracks_top() + vidx * self.TRACK_H
            color = "#0b1220" if vidx % 2 == 0 else "#111827"
            painter.setPen(QPen(QColor("#334155")))
            painter.drawLine(0, lane_y + self.TRACK_H, w, lane_y + self.TRACK_H)
            if kind == "scene":
                painter.fillRect(
                    0, lane_y, w, self.TRACK_H,
                    QColor("#1e2a44" if ti == self.selected_track else color),
                )
                for clip in self.scene_clips:
                    if clip.track != ti:
                        continue
                    x = int(clip.start * self.PXS)
                    cw = int(clip.duration * self.PXS) - 2
                    selected = clip.uid == self.selected_uid
                    block = QColor("#0891b2")
                    if selected:
                        block = block.lighter(130)
                    painter.setBrush(block)
                    painter.setPen(
                        QPen(QColor("#fde047") if selected else QColor("#e2e8f0"), 2)
                    )
                    painter.drawRoundedRect(x + 1, lane_y + 5, cw, self.TRACK_H - 12, 6, 6)
                    painter.setPen(QPen(QColor("#e2e8f0")))
                    label = f"🎞 {clip.name}"
                    max_chars = max(4, cw // 9)
                    painter.drawText(x + 8, lane_y + 5 + 16, label[:max_chars])
                    if selected:
                        painter.setPen(QPen(QColor("#fde047"), 3))
                        painter.drawLine(x + 2, lane_y + 7, x + 2, lane_y + self.TRACK_H - 8)
                        painter.drawLine(
                            x + cw - 1, lane_y + 7, x + cw - 1, lane_y + self.TRACK_H - 8
                        )
            else:
                for clip in self.audio_clips:
                    x = int(clip.start * self.PXS)
                    cw = int(clip.duration * self.PXS) - 2
                    selected = clip.uid == self.selected_uid
                    block = QColor("#7c3aed")
                    if selected:
                        block = block.lighter(130)
                    painter.setBrush(block)
                    painter.setPen(
                        QPen(QColor("#fde047") if selected else QColor("#e2e8f0"), 2)
                    )
                    painter.drawRoundedRect(x + 1, lane_y + 5, cw, self.TRACK_H - 12, 6, 6)
                    painter.setPen(QPen(QColor("#e2e8f0")))
                    label = f"🎵 {clip.name}"
                    max_chars = max(4, cw // 9)
                    painter.drawText(x + 8, lane_y + 5 + 16, label[:max_chars])
                    if selected:
                        painter.setPen(QPen(QColor("#fde047"), 3))
                        painter.drawLine(x + 2, lane_y + 7, x + 2, lane_y + self.TRACK_H - 8)
                        painter.drawLine(
                            x + cw - 1, lane_y + 7, x + cw - 1, lane_y + self.TRACK_H - 8
                        )

        # (Playhead is drawn by _PlayheadOverlay — see __init__ / set_playhead)
        painter.end()
