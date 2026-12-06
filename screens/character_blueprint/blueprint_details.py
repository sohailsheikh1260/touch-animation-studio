"""Character Blueprint details screen.

A blueprint is one group: exactly one skeleton + one marker.

Layout: a header bar (back button + blueprint title), a tab strip with
workspace tabs - Skeleton, Marker, Assembler, Part Groups and Animation - a full-width main
area that shows exactly one tab at a time, and a footer bar with the status
message. The Skeleton tab reuses the Skeleton Master editor UI but stores its
bones in the dedicated `blueprint_skeleton_bones` table (scoped by blueprint
id). The Marker tab reuses the Mark editor UI and stores its markup boxes in
the dedicated `blueprint_marker_parts` table. The blueprint's own image is the
canvas background for both editors, so no separate skeleton/marker row exists.
"""

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import database
from screens.character_details.animation import AnimationPage
from screens.character_details.mark_character import MarkCharacterPage
from screens.character_details.skeleton import SkeletonPage
from screens.character_blueprint.assembler_source import (
    BlueprintSkeletonSource,
    BlueprintAnimationSource,
)
from screens.character_blueprint.marker_store import BlueprintMarkerStore
from screens.character_blueprint.skeleton_store import BlueprintSkeletonStore
from screens.skeleton_master.skeleton_details import SkeletonDetailsPage
from screens.theme import BG, CARD_BG, HEADER_BG, MUTED, TEXT

CARD_LABEL_STYLE = "background-color: transparent; border: none;"


TOP_BUTTON_STYLE = (
    f"QPushButton {{ background-color: {CARD_BG}; color: {TEXT};"
    "  border: 1px solid #334155; border-radius: 8px;"
    "  padding: 7px 14px; font-size: 13px; }"
    "QPushButton:hover { background-color: #334155; }"
)

# Tab strip buttons - styled like a modern tab bar (active tab highlighted)
TAB_BUTTON_STYLE = (
    f"QPushButton {{ background-color: transparent; color: {MUTED};"
    "  border: none; border-bottom: 3px solid transparent;"
    "  padding: 10px 18px; font-size: 14px; font-weight: 600; }"
    f"QPushButton:hover {{ color: {TEXT}; background-color: {CARD_BG}; }}"
    f"QPushButton:checked {{ color: {TEXT}; background-color: {CARD_BG};"
    "  border-bottom: 3px solid #14b8a6; }"
)

# The header bar holding the title + tab strip
HEADER_BAR_STYLE = (
    f"QFrame {{ background-color: {BG};"
    "  border-bottom: 1px solid #334155; }}"
)

# The footer bar holding the status message
FOOTER_BAR_STYLE = (
    f"QFrame {{ background-color: {HEADER_BG};"
    "  border-top: 1px solid #334155; }}"
)

# ===========================================================================
# Assembler tab
# ===========================================================================
class BlueprintAssemblerTab(QWidget):
    """The character-details Skeleton tab, bound to this blueprint.

    It reuses `SkeletonPage` with a blueprint data source: bones come from
    `blueprint_skeleton_bones`, body-part crops come from the blueprint marker
    boxes, and attached images are stored in
    `blueprint_skeleton_bone_images`.

    The body-part mappings (part dropdowns, locks, visibility) are dynamically
    loaded from the database via `BlueprintSkeletonSource`, just like the Marker
    tab fetches its data from `blueprint_marker_parts`.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blueprint = None
        self._source = BlueprintSkeletonSource()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.skeleton_page = SkeletonPage(source=self._source)
        layout.addWidget(self.skeleton_page)

    def set_blueprint(self, blueprint) -> None:
        if blueprint is not None and hasattr(blueprint, "keys"):
            self._blueprint = dict(blueprint)
        else:
            self._blueprint = blueprint
        self.refresh()

    def refresh(self) -> None:
        """Refresh the Assembler tab data from the database.

        Reloads skeleton bones, body-part crops, and attached images from the
        blueprint tables, ensuring the UI reflects any database changes
        (same pattern as the Marker tab refresh).
        """
        if self._blueprint is None:
            return
        # Force re-load from database to get latest data
        self._source.reload(self._blueprint)
        self.skeleton_page.set_character(self._blueprint)


# ===========================================================================
# Skeleton tab
# ===========================================================================
class BlueprintSkeletonTab(QWidget):
    """The Skeleton Master editor, bound to this blueprint's own bones.

    There is no skeleton list / skeleton CRUD here: a blueprint owns exactly
    one skeleton, and its bones live in `blueprint_skeleton_bones`.
    """

    def __init__(self, go_back, set_status, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._set_status = set_status or (lambda message: None)
        self._blueprint_id: int | None = None
        self._store = BlueprintSkeletonStore()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.details = SkeletonDetailsPage(
            go_back, set_status=set_status, store=self._store
        )
        layout.addWidget(self.details)

    def set_blueprint(self, blueprint_id: int, name: str = "") -> None:
        self._blueprint_id = blueprint_id
        self._store.set_blueprint(blueprint_id, name)
        self.refresh()

    def refresh(self) -> None:
        if self._blueprint_id is None:
            return
        self.details.show_skeleton(
            {"id": self._blueprint_id, "name": self._store._display_name}
        )


# ===========================================================================
# Marker tab
# ===========================================================================
class BlueprintMarkerTab(QWidget):
    """The Mark editor, bound to this blueprint's own marker.

    There is no marker list / marker CRUD here: a blueprint owns exactly one
    marker, and its markup boxes live in `blueprint_marker_parts`.
    """

    def __init__(self, set_status, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._set_status = set_status or (lambda message: None)
        self._blueprint_id: int | None = None
        self._store = BlueprintMarkerStore()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.mark_page = MarkCharacterPage(
            set_status=self._set_status, store=self._store
        )
        layout.addWidget(self.mark_page)

    def set_blueprint(self, blueprint_id: int) -> None:
        self._blueprint_id = blueprint_id
        self.refresh()

    def refresh(self) -> None:
        if self._blueprint_id is None:
            return
        blueprint = database.get_character_blueprint(self._blueprint_id)
        if blueprint is not None:
            self.mark_page.show_owner(blueprint)


# ===========================================================================
# Animation tab
# ===========================================================================
class BlueprintPartGroupsTab(QWidget):
    """Manage dynamic part-variant groups (mouth/eyes/hands/custom) for animation."""

    DEFAULT_GROUPS = ["Mouth", "Eyes", "Left Hand", "Right Hand"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blueprint = None
        self._all_parts: list[str] = []
        self._loading = False
        self._current_group: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("Part Groups (Animation Variants)")
        title.setStyleSheet(f"color: {TEXT}; font-size: 18px; font-weight: bold;")
        root.addWidget(title)

        hint = QLabel(
            "Simple flow: 1) Auto Detect Groups dabao  2) Group select karo  3) Right side me parts tick/untick karo (auto-save)  4) Animation tab kholo. "
            "Tip: Agar groups nahi dikh rahe, pehle Marker tab me parts create karo."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(hint)

        body = QHBoxLayout()
        body.setSpacing(12)

        # Left: groups
        left = QVBoxLayout()
        left_lbl = QLabel("1. Groups")
        left_lbl.setStyleSheet(f"color: {TEXT}; font-size: 13px; font-weight: bold;")
        left.addWidget(left_lbl)

        self.groups_list = QListWidget()
        self.groups_list.itemSelectionChanged.connect(self._on_group_selected)
        left.addWidget(self.groups_list, 1)

        add_row = QHBoxLayout()
        self.new_group_edit = QComboBox()
        self.new_group_edit.setEditable(True)
        self.new_group_edit.addItems(self.DEFAULT_GROUPS)
        self.new_group_edit.setCurrentText("")
        self.new_group_edit.setPlaceholderText("New/custom group name")
        add_row.addWidget(self.new_group_edit, 1)
        self.add_group_btn = QPushButton("Add")
        self.add_group_btn.clicked.connect(self._add_group)
        add_row.addWidget(self.add_group_btn)
        left.addLayout(add_row)

        self.auto_btn = QPushButton("Auto Detect Groups")
        self.auto_btn.setToolTip("Marker part names se Mouth/Eyes/Hands groups auto bana dega")
        self.auto_btn.clicked.connect(self._auto_detect_groups)
        left.addWidget(self.auto_btn)

        self.delete_group_btn = QPushButton("Delete Selected Group")
        self.delete_group_btn.clicked.connect(self._delete_group)
        left.addWidget(self.delete_group_btn)
        body.addLayout(left, 1)

        # Right: parts for selected group
        right = QVBoxLayout()
        self.parts_title = QLabel("2. Parts in selected group")
        self.parts_title.setStyleSheet(f"color: {TEXT}; font-size: 13px; font-weight: bold;")
        right.addWidget(self.parts_title)

        self.parts_hint = QLabel("Group select karo, phir is group ke parts tick/untick karo (auto-save).")
        self.parts_hint.setWordWrap(True)
        self.parts_hint.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        right.addWidget(self.parts_hint)

        self.reload_btn = QPushButton("Reload Marker Parts / Groups")
        self.reload_btn.clicked.connect(self.refresh)
        right.addWidget(self.reload_btn)

        self.parts_list = QListWidget()
        self.parts_list.itemChanged.connect(self._on_part_toggled)
        right.addWidget(self.parts_list, 1)

        btn_row = QHBoxLayout()
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.clicked.connect(lambda: self._set_all_parts(True))
        btn_row.addWidget(self.select_all_btn)
        self.clear_all_btn = QPushButton("Clear")
        self.clear_all_btn.clicked.connect(lambda: self._set_all_parts(False))
        btn_row.addWidget(self.clear_all_btn)
        btn_row.addStretch()
        self.save_group_btn = QPushButton("Save Group")
        self.save_group_btn.clicked.connect(self._save_group)
        btn_row.addWidget(self.save_group_btn)
        right.addLayout(btn_row)
        body.addLayout(right, 2)

        root.addLayout(body, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(self.status)

    def set_blueprint(self, blueprint) -> None:
        self._blueprint = dict(blueprint) if blueprint and hasattr(blueprint, "keys") else blueprint
        self.refresh()

    def _bp_id(self) -> int | None:
        if not self._blueprint or not self._blueprint.get("id"):
            return None
        return int(self._blueprint["id"])

    def refresh(self) -> None:
        bp_id = self._bp_id()
        current_group = self._current_group_name() or self._current_group
        self._loading = True
        try:
            self.groups_list.clear()
            self.parts_list.clear()
            if bp_id is None:
                self.status.setText("No blueprint loaded.")
                return

            # load parts
            self._all_parts = []
            try:
                for row in database.list_blueprint_marker_parts(bp_id):
                    name = str(row["part_name"] or "").strip()
                    if name and name not in self._all_parts:
                        self._all_parts.append(name)
            except Exception:
                self._all_parts = []

            # load groups
            try:
                group_names = database.list_blueprint_part_group_names(bp_id)
            except Exception:
                group_names = []

            # Auto-create sensible groups on first use so it's not confusing.
            if not group_names and self._all_parts:
                created = self._auto_detect_groups_internal(save=True)
                if created:
                    try:
                        group_names = database.list_blueprint_part_group_names(bp_id)
                    except Exception:
                        group_names = list(created.keys())

            counts = self._group_counts(bp_id)
            for g in group_names:
                label = f"{g} ({counts.get(g, 0)})"
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, g)
                self.groups_list.addItem(item)

                # restore selection
            target = current_group
            if target:
                item = self._find_group_item(target)
                if item:
                    self.groups_list.setCurrentItem(item)
            if not self.groups_list.currentItem() and self.groups_list.count() > 0:
                self.groups_list.setCurrentRow(0)

            if not self.groups_list.currentItem():
                self._current_group = ""
                self._rebuild_parts_list(set())
                self.parts_title.setText("2. Parts in selected group")
                if not self._all_parts:
                    self.parts_hint.setText("Pehle Marker tab me parts banao, phir yahan groups auto ban jayenge.")
                else:
                    self.parts_hint.setText("No groups detected. Group name likho aur Add dabao, phir parts tick karo.")
            else:
                self._current_group = self._current_group_name()
                self._load_group_parts(self._current_group)

            self.status.setText(f"Parts found: {len(self._all_parts)} | Groups: {len(group_names)}. Tick/untick auto-save hota hai. Animation tab kholo.")
        finally:
            self._loading = False

    def _group_counts(self, bp_id: int) -> dict[str, int]:
        counts: dict[str, int] = {}
        try:
            rows = database.list_blueprint_part_groups(bp_id)
            for r in rows:
                g = str(r["group_name"] or "").strip()
                if g:
                    counts[g] = counts.get(g, 0) + 1
        except Exception:
            pass
        return counts

    def _current_group_name(self) -> str:
        item = self.groups_list.currentItem()
        if not item:
            return ""
        data = item.data(Qt.UserRole)
        if data:
            return str(data).strip()
        txt = item.text().strip()
        # fallback for "Name (n)"
        if txt.endswith(")") and " (" in txt:
            txt = txt.rsplit(" (", 1)[0]
        return txt

    def _rebuild_parts_list(self, selected: set[str]) -> None:
        self.parts_list.blockSignals(True)
        self.parts_list.clear()
        for name in self._all_parts:
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            item.setCheckState(Qt.Checked if name in selected else Qt.Unchecked)
            self.parts_list.addItem(item)
        self.parts_list.blockSignals(False)

    def _load_group_parts(self, group: str) -> None:
        bp_id = self._bp_id()
        if bp_id is None or not group:
            self._rebuild_parts_list(set())
            return
        selected = set()
        try:
            rows = database.list_blueprint_part_groups(bp_id)
            for r in rows:
                if str(r["group_name"] or "") == group:
                    selected.add(str(r["part_name"] or ""))
        except Exception:
            selected = set()
        self.parts_title.setText(f"2. Parts in group: {group}")
        self.parts_hint.setText(f"'{group}' ke liye parts tick karo, phir Save Group dabao.")
        self._rebuild_parts_list(selected)
        self.status.setText(f"Selected group: {group} ({len(selected)} parts saved).")

    def _on_group_selected(self) -> None:
        if self._loading:
            return
        # Auto-save previous group so changes don't get lost.
        prev = self._current_group
        if prev and self._bp_id() is not None:
            self._save_group_internal(prev, quiet=True)
        group = self._current_group_name()
        self._current_group = group
        if not group:
            self._rebuild_parts_list(set())
            self.parts_title.setText("2. Parts in selected group")
            return
        self._load_group_parts(group)

    def _on_part_toggled(self, _item) -> None:
        # Auto-save for ease of use.
        if self._loading:
            return
        group = self._current_group_name()
        if not group:
            return
        ok = self._save_group_internal(group, quiet=True)
        n = len(self._collect_checked_parts())
        if ok:
            self.status.setText(f"Saved '{group}' automatically ({n} parts selected).")
        else:
            self.status.setText(f"Group '{group}': {n} part(s) selected (save failed).")

    def _set_all_parts(self, checked: bool) -> None:
        self._loading = True
        try:
            for i in range(self.parts_list.count()):
                it = self.parts_list.item(i)
                it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        finally:
            self._loading = False
        group = self._current_group_name()
        if group:
            n = len(self._collect_checked_parts())
            self.status.setText(f"Group '{group}': {n} part(s) selected (press Save Group).")

    def _find_group_item(self, name: str):
        for i in range(self.groups_list.count()):
            it = self.groups_list.item(i)
            if str(it.data(Qt.UserRole) or "").strip() == name:
                return it
        return None

    def _add_group(self) -> None:
        name = self.new_group_edit.currentText().strip()
        if not name:
            self.status.setText("Group name likho (e.g. Mouth).")
            return
        item = self._find_group_item(name)
        if item is None:
            item = QListWidgetItem(f"{name} (0)")
            item.setData(Qt.UserRole, name)
            self.groups_list.addItem(item)
        self.groups_list.setCurrentItem(item)
        self.new_group_edit.setCurrentText("")
        self.status.setText(f"Group '{name}' ready. Parts tick/untick karo (auto-save).")

    def _collect_checked_parts(self) -> list[str]:
        chosen = []
        for i in range(self.parts_list.count()):
            it = self.parts_list.item(i)
            if it.checkState() == Qt.Checked:
                chosen.append(it.text())
        return chosen

    def _save_group_internal(self, group: str, quiet: bool = False) -> bool:
        bp_id = self._bp_id()
        if bp_id is None or not group:
            return False
        chosen = self._collect_checked_parts()
        try:
            database.replace_blueprint_part_group(bp_id, group, chosen)
        except Exception as e:
            if not quiet:
                self.status.setText(f"Save failed: {e}")
            return False
        if not quiet:
            self.status.setText(f"Saved '{group}' ({len(chosen)} parts). Animation tab me dropdown update ho jayega.")
        return True

    def _save_group(self) -> None:
        group = self._current_group_name()
        if not group:
            self.status.setText("Pehle group select/add karo.")
            return
        self._save_group_internal(group, quiet=False)

    def _delete_group(self) -> None:
        bp_id = self._bp_id()
        group = self._current_group_name()
        if bp_id is None or not group:
            return
        try:
            database.delete_blueprint_part_group(bp_id, group)
        except Exception as e:
            self.status.setText(f"Delete failed: {e}")
            return
        self._current_group = ""
        self.status.setText(f"Deleted group '{group}'.")
        self.refresh()

    def _suggest_groups(self) -> dict[str, list[str]]:
        parts = list(self._all_parts)
        groups: dict[str, list[str]] = {}

        mouth = [p for p in parts if p.lower().startswith("lip_") or "mouth" in p.lower()]
        if mouth:
            groups["Mouth"] = mouth
        eyes = [p for p in parts if "eye" in p.lower()]
        if eyes:
            groups["Eyes"] = eyes
        lhand = [p for p in parts if p.lower().startswith("hand_left_") and "upper" not in p.lower() and "lower" not in p.lower()]
        if lhand:
            groups["Left Hand"] = lhand
        rhand = [p for p in parts if p.lower().startswith("hand_right_") and "upper" not in p.lower() and "lower" not in p.lower()]
        if rhand:
            groups["Right Hand"] = rhand
        return groups

    def _auto_detect_groups_internal(self, save: bool) -> dict[str, list[str]]:
        bp_id = self._bp_id()
        groups = self._suggest_groups()
        if not groups:
            return {}
        if save and bp_id is not None:
            for g, plist in groups.items():
                database.replace_blueprint_part_group(bp_id, g, plist)
        return groups

    def _auto_detect_groups(self) -> None:
        bp_id = self._bp_id()
        if bp_id is None:
            return
        # Save current edits before auto-detect replaces groups.
        current = self._current_group_name()
        if current:
            self._save_group_internal(current, quiet=True)

        try:
            groups = self._auto_detect_groups_internal(save=True)
        except Exception as e:
            self.status.setText(f"Auto-detect save failed: {e}")
            return

        if not groups:
            self.status.setText("Auto-detect ko matching parts nahi mile. Manual group add karo aur parts tick karo.")
            return

        self._current_group = next(iter(groups.keys()))
        self.refresh()
        items = self.groups_list.findItems(self._current_group, Qt.MatchExactly)
        if items:
            self.groups_list.setCurrentItem(items[0])
        self.status.setText("Auto groups ready: " + ", ".join(f"{k} ({len(v)})" for k, v in groups.items()) + ". Ab Animation tab kholo.")


class BlueprintAnimationJsonTab(QWidget):
    """View/copy/export/import blueprint IK animation JSON."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blueprint = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        title = QLabel("Animation JSON")
        title.setStyleSheet(f"color: {TEXT}; font-size: 16px; font-weight: 700;")
        root.addWidget(title)

        hint = QLabel(
            "Blueprint ki saved IK animations ka JSON yahan dikhega. "
            "Aap copy/export kar sakte ho, ya isi format ka JSON import karke animations add kar sakte ho."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(hint)

        controls = QHBoxLayout()
        controls.setSpacing(8)

        controls.addWidget(QLabel("Animation:"))
        self.anim_combo = QComboBox()
        self.anim_combo.setMinimumWidth(260)
        self.anim_combo.currentIndexChanged.connect(self._on_anim_changed)
        controls.addWidget(self.anim_combo, 1)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        controls.addWidget(self.refresh_btn)

        self.copy_btn = QPushButton("Copy JSON")
        self.copy_btn.clicked.connect(self._copy_json)
        controls.addWidget(self.copy_btn)

        self.export_btn = QPushButton("Export JSON")
        self.export_btn.clicked.connect(self._export_json)
        controls.addWidget(self.export_btn)

        self.import_btn = QPushButton("Import JSON")
        self.import_btn.clicked.connect(self._import_json)
        controls.addWidget(self.import_btn)
        root.addLayout(controls)

        self.json_edit = QTextEdit()
        self.json_edit.setPlaceholderText("Animation JSON yahan show hoga...")
        self.json_edit.setStyleSheet(
            f"QTextEdit {{ background-color: {BG}; color: {TEXT}; border: 1px solid #334155; "
            "border-radius: 8px; padding: 8px; font-family: Consolas, monospace; font-size: 12px; }}"
        )
        root.addWidget(self.json_edit, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(self.status)

    def _bp_id(self) -> int | None:
        if isinstance(self._blueprint, dict):
            v = self._blueprint.get("id")
            return int(v) if v is not None else None
        return None

    def set_blueprint(self, blueprint) -> None:
        self._blueprint = dict(blueprint) if blueprint is not None and hasattr(blueprint, "keys") else blueprint
        self.refresh()

    def refresh(self) -> None:
        bp_id = self._bp_id()
        self.anim_combo.blockSignals(True)
        self.anim_combo.clear()
        self.anim_combo.addItem("All animations (blueprint)", None)
        if bp_id is None:
            self.anim_combo.blockSignals(False)
            self.json_edit.setPlainText("")
            self.status.setText("No blueprint selected.")
            return
        try:
            rows = database.list_blueprint_ik_animations(bp_id)
        except Exception as e:
            rows = []
            self.status.setText(f"Failed to load animations: {e}")
        for row in rows:
            try:
                name = row["name"]
                anim_id = row["id"]
                anim_type = (row["anim_type"] or "Custom")
            except Exception:
                continue
            self.anim_combo.addItem(f"{name} ({anim_type}) [id:{anim_id}]", int(anim_id))
        self.anim_combo.blockSignals(False)
        self._on_anim_changed()

    def _selected_anim_id(self) -> int | None:
        data = self.anim_combo.currentData()
        try:
            return int(data) if data is not None else None
        except Exception:
            return None

    def _build_payload(self, anim_id: int | None) -> dict:
        bp_id = self._bp_id()
        bp_name = ""
        if isinstance(self._blueprint, dict):
            bp_name = str(self._blueprint.get("name") or "")
        if bp_id is None:
            return {"blueprint": None, "animations": []}

        def _row_to_dict(row) -> dict:
            raw_payload = row["payload"] if "payload" in row.keys() else "{}"
            try:
                payload = json.loads(raw_payload) if isinstance(raw_payload, str) else (raw_payload or {})
            except Exception:
                payload = {}
            def _get(key, default=None):
                try:
                    val = row[key]
                except Exception:
                    return default
                return default if val is None else val
            return {
                "id": int(_get("id", 0) or 0),
                "name": str(_get("name", "My Animation") or "My Animation"),
                "anim_type": str(_get("anim_type", "Custom") or "Custom"),
                "duration": float(_get("duration", 2.0) or 2.0),
                "fps": float(_get("fps", 30.0) or 30.0),
                "loop": bool(int(_get("loop", 1) or 0)),
                "speed": float(_get("speed", 1.0) or 1.0),
                "payload": payload,
                "created_at": _get("created_at"),
                "updated_at": _get("updated_at"),
            }

        if anim_id is None:
            rows = database.list_blueprint_ik_animations(bp_id)
            anims = [_row_to_dict(r) for r in rows]
            return {
                "type": "blueprint_animation_json",
                "version": 1,
                "blueprint": {"id": bp_id, "name": bp_name},
                "animations": anims,
            }

        row = database.get_blueprint_ik_animation(anim_id)
        if row is None:
            return {
                "type": "blueprint_animation_json",
                "version": 1,
                "blueprint": {"id": bp_id, "name": bp_name},
                "animations": [],
            }
        return {
            "type": "blueprint_animation_json",
            "version": 1,
            "blueprint": {"id": bp_id, "name": bp_name},
            "animation": _row_to_dict(row),
        }

    def _on_anim_changed(self, _index: int = 0) -> None:
        bp_id = self._bp_id()
        if bp_id is None:
            self.json_edit.setPlainText("")
            return
        payload = self._build_payload(self._selected_anim_id())
        self.json_edit.setPlainText(json.dumps(payload, indent=2, ensure_ascii=False))
        count = len(payload.get("animations", [])) if "animations" in payload else (1 if payload.get("animation") else 0)
        self.status.setText(f"Loaded JSON for {count} animation(s).")

    def _copy_json(self) -> None:
        text = self.json_edit.toPlainText().strip()
        if not text:
            self.status.setText("No JSON to copy.")
            return
        QApplication.clipboard().setText(text)
        self.status.setText("Animation JSON copied to clipboard.")

    def _export_json(self) -> None:
        bp_id = self._bp_id()
        if bp_id is None:
            return
        payload = self._build_payload(self._selected_anim_id())
        default_name = "blueprint_animations.json"
        if isinstance(self._blueprint, dict):
            name = str(self._blueprint.get("name") or "blueprint").strip() or "blueprint"
            if payload.get("animation"):
                anim_name = str(payload["animation"].get("name") or "animation").strip() or "animation"
                default_name = f"{name}_{anim_name}_animation.json"
            else:
                default_name = f"{name}_animations.json"
        path, _ = QFileDialog.getSaveFileName(self, "Export Animation JSON", default_name, "JSON files (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            QMessageBox.warning(self, "Export failed", str(e))
            return
        self.status.setText(f"Exported JSON: {path}")

    def _import_json(self) -> None:
        bp_id = self._bp_id()
        if bp_id is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import Animation JSON", "", "JSON files (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as e:
            QMessageBox.warning(self, "Import failed", f"Invalid JSON file:\n{e}")
            return

        anims = []
        if isinstance(data, dict) and isinstance(data.get("animations"), list):
            anims = [a for a in data["animations"] if isinstance(a, dict)]
        elif isinstance(data, dict) and isinstance(data.get("animation"), dict):
            anims = [data["animation"]]
        elif isinstance(data, list):
            anims = [a for a in data if isinstance(a, dict)]
        elif isinstance(data, dict) and ("keyframes" in data or "payload" in data or "name" in data):
            # Single animation object (raw)
            anims = [data]
        else:
            QMessageBox.warning(self, "Import failed", "JSON format samajh nahi aaya. Expected blueprint animation JSON.")
            return

        imported = 0
        for item in anims:
            try:
                name = str(item.get("name") or "Imported Animation")
                anim_type = str(item.get("anim_type") or item.get("type") or "Custom")
                duration = float(item.get("duration") or 2.0)
                fps = float(item.get("fps") or 30.0)
                loop = bool(item.get("loop", True))
                speed = float(item.get("speed") or 1.0)
                payload = item.get("payload")
                if payload is None and isinstance(item.get("keyframes"), list):
                    payload = {"version": 1, "speed": speed, "keyframes": item.get("keyframes")}
                if payload is None:
                    payload = {}
                database.create_blueprint_ik_animation(
                    bp_id, name=name, anim_type=anim_type, duration=duration, fps=fps, loop=loop, speed=speed, payload=payload
                )
                imported += 1
            except Exception:
                continue

        self.refresh()
        self.status.setText(f"Imported {imported} animation(s) from {Path(path).name}.")


class BlueprintAnimationTab(QWidget):
    """The Animation tab, bound to this blueprint's skeleton data.

    Reuses `AnimationPage` from the character details screen but with a
    blueprint data source (`BlueprintAnimationSource`) so the same IK engine,
    keyframe editor, and animation library UI works for blueprints.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blueprint = None
        self._source = BlueprintAnimationSource()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.animation_page = AnimationPage()
        layout.addWidget(self.animation_page)

    def set_blueprint(self, blueprint) -> None:
        if blueprint is not None and hasattr(blueprint, "keys"):
            self._blueprint = dict(blueprint)
        else:
            self._blueprint = blueprint
        self.refresh()

    def refresh(self, preserve_editor: bool = True) -> None:
        if self._blueprint is None:
            return
        # Load blueprint skeleton data via the blueprint source, then apply it
        # directly to the AnimationPage's internal state since AnimationPage.set_character()
        # calls load_character_skeleton_data() which expects character table data,
        # not blueprint table data.
        data = self._source.load(self._blueprint)
        ap = self.animation_page
        prev_bp_id = (ap._character or {}).get("id") if isinstance(getattr(ap, "_character", None), dict) else None
        new_bp_id = self._blueprint.get("id")
        keep_editor = bool(preserve_editor and prev_bp_id == new_bp_id and ap._bones)

        ap._character = dict(self._blueprint)  # provides id/name for save/list
        ap._subject_label = "blueprint"
        ap._anim_list = __import__("database").list_blueprint_ik_animations
        ap._anim_get = __import__("database").get_blueprint_ik_animation
        ap._anim_create = __import__("database").create_blueprint_ik_animation
        ap._anim_update = __import__("database").update_blueprint_ik_animation
        ap._anim_delete = __import__("database").delete_blueprint_ik_animation

        ap._bones = data["bones"]
        ap._bone_map = data["bone_map"]
        ap._part_crops = data["part_crops"]
        ap._bone_images = data["bone_images"]
        # Animation tab locks are independent; do NOT import skeleton/blueprint locks.
        ap._locked_bones = set()
        ap._part_layers = data.get("part_layers", {})
        ap._part_locks = {}
        ap._part_visible = data.get("part_visible", {})

        if not keep_editor:
            # Reset pose/playback state so stale character pose doesn't "stick".
            ap._reset_drag_state()
            ap._deltas.clear()
            ap._target_deltas.clear()
            ap._manual_deltas = {}
            ap._eff = {}
            ap._eff_target = {}
            ap._root_offset = (0.0, 0.0)
            ap._root_offset_target = (0.0, 0.0)
            ap._stop_playback(ease=False)
            ap._playing_meta = None
            ap._playing_id = None
            ap._kf = []
            ap._editing_id = None
            ap._reset_create_form()
            ap._refresh_kf_list()
        else:
            ap._stop_playback(ease=False)

        ap._build_model()
        ap._rebuild_variant_groups()
        ap._rebuild_variant_ui()
        # Seed IK targets from rest pose so dragging works immediately.

        ap._refresh_chain_list()
        ap._refresh_animation_list()
        ap._needs_frames = True
        ap._update_timer_running()
        ap._refresh_preview()


# ===========================================================================
# Details page (70% main + 30% sidebar)
# ===========================================================================
class BlueprintDetailsPage(QWidget):
    def __init__(self, go_back, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._go_back = go_back
        self._blueprint = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # =====================================================================
        # Header bar: back button + title on the left
        # =====================================================================
        header = QFrame()
        header.setStyleSheet(HEADER_BAR_STYLE)
        header.setFixedHeight(58)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 8, 16, 8)
        header_layout.setSpacing(14)

        back_btn = QPushButton("← Back")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setStyleSheet(TOP_BUTTON_STYLE)
        back_btn.clicked.connect(self._go_back)
        header_layout.addWidget(back_btn)

        self.header_name = QLabel("Blueprint")
        self.header_name.setWordWrap(False)
        self.header_name.setStyleSheet(
            f"color: {TEXT}; font-size: 19px; font-weight: bold;"
        )
        header_layout.addWidget(self.header_name)

        header_layout.addStretch(1)

        root.addWidget(header, 0)

        # =====================================================================
        # Tab strip: 4 workspace tabs
        # =====================================================================
        tab_bar = QFrame()
        tab_bar.setStyleSheet(
            f"QFrame {{ background-color: {BG};"
            "  border-bottom: 1px solid #334155; }}"
        )
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(12, 0, 12, 0)
        tab_layout.setSpacing(4)

        self.tab_buttons: list[QPushButton] = []
        for i, label in enumerate(
            ("Skeleton", "Marker", "Assembler", "Part Groups", "Animation", "Animation JSON")
        ):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(42)
            btn.setStyleSheet(TAB_BUTTON_STYLE)
            btn.clicked.connect(lambda _=False, idx=i: self._select_tab(idx))
            self.tab_buttons.append(btn)
            tab_layout.addWidget(btn)

        tab_layout.addStretch(1)

        root.addWidget(tab_bar, 0)

        # Store reference to the tab layout for _select_tab access
        self._top_bar_layout = tab_layout

        # =====================================================================
        # Main area (100%) - the four workspace pages
        # =====================================================================
        self.pages = QStackedWidget()
        self.skeleton_tab = BlueprintSkeletonTab(self._go_back, self._set_status)
        self.marker_tab = BlueprintMarkerTab(self._set_status)
        self.assembler_tab = BlueprintAssemblerTab()
        self.part_groups_tab = BlueprintPartGroupsTab()
        self.animation_tab = BlueprintAnimationTab()
        self.animation_json_tab = BlueprintAnimationJsonTab()
        self.pages.addWidget(self.skeleton_tab)
        self.pages.addWidget(self.marker_tab)
        self.pages.addWidget(self.assembler_tab)
        self.pages.addWidget(self.part_groups_tab)
        self.pages.addWidget(self.animation_tab)
        self.pages.addWidget(self.animation_json_tab)
        root.addWidget(self.pages, 1)

        # =====================================================================
        # Footer bar: status message
        # =====================================================================
        footer = QFrame()
        footer.setStyleSheet(FOOTER_BAR_STYLE)
        footer.setFixedHeight(30)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 4, 16, 4)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(False)
        self.status_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        footer_layout.addWidget(self.status_label)
        footer_layout.addStretch(1)

        root.addWidget(footer, 0)

        self._select_tab(0)

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message or "")

    def _select_tab(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        # Update button check state from the tab strip layout
        tab_layout = self._top_bar_layout
        for i in range(min(tab_layout.count(), len(self.tab_buttons))):
            btn = tab_layout.itemAt(i).widget()
            if btn and hasattr(btn, 'setChecked'):
                btn.setChecked(i == index)
        if index == 0:
            self.skeleton_tab.refresh()
        elif index == 1:
            self.marker_tab.refresh()
        elif index == 2:
            self.assembler_tab.refresh()
        elif index == 3:
            self.part_groups_tab.refresh()
        elif index == 4:
            self.animation_tab.refresh()
        else:
            self.animation_json_tab.refresh()

    def show_blueprint(self, blueprint) -> None:
        self._blueprint = blueprint
        self.header_name.setText(blueprint["name"] or "Blueprint")

        self.skeleton_tab.set_blueprint(blueprint["id"], blueprint["name"])
        self.marker_tab.set_blueprint(blueprint["id"])
        self.assembler_tab.set_blueprint(blueprint)
        self.part_groups_tab.set_blueprint(blueprint)
        self.animation_tab.set_blueprint(blueprint)
        self.animation_json_tab.set_blueprint(blueprint)
        self._select_tab(0)
        self._set_status(
            f"Blueprint '{blueprint['name']}' — skeletons and markers are saved "
            "under this blueprint."
        )
