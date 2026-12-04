"""Script module screen - simple CRUD (script name only, SQLite-backed).

- Grid page: script cards showing the name. Hovering a card shows Edit/Delete
  buttons; clicking the card opens its **Details** page.
- Details page: script name, timestamps and Edit / Delete actions. A fixed
  70/30 split shows the scene ("Since") list on the left (30%) and the work
  area on the right (70%). The work area pairs an NVIDIA NIM chat board with
  the selected scene's JSON editor. AI replies are saved straight into the
  database: new scene names are added, matching names are edited, and nothing
  is pushed into the JSON editor. Each scene stores its own JSON payload
  (name, description, start/end, character[] and backgoundId[]) and can be
  exported as an MP4.
- "＋ Add Script" opens a slide-in drawer with a single name field (the same
  drawer is reused for editing).
"""

import json

from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPropertyAnimation,
    QEasingCurve,
    Qt,
    QTimer,
)
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import database
from screens.script.nvidia_chat import SceneChatPanel, asset_catalog
from screens.script.project_sync import (
    refresh_open_project_editor,
    remove_script_scene_from_project,
    sync_script_scene_to_project,
    sync_script_to_project,
)
from screens.script.scene_video_export import (
    ExportWorker,
    SCENE_HEIGHT,
    SCENE_WIDTH,
    build_scene_clips,
)
from screens.theme import ACCENT, BG, BACK_BUTTON_STYLE, CARD_BG, MUTED, REFRESH_BUTTON_STYLE, TEXT

ICON = "📝"
NAME = "Script"
DESC = "Write and manage your scripts"
INFO = (ICON, NAME, DESC)

DRAWER_WIDTH = 340
CARD_W, CARD_H = 200, 140
GRID_COLUMNS = 3

CARD_STYLE = (
    f"QFrame {{ background-color: {CARD_BG};"
    f"  border: 2px solid {CARD_BG}; border-radius: 14px; }}"
    "QFrame:hover { border-color: #38bdf8; }"
)
CARD_LABEL_STYLE = "background-color: transparent; border: none;"
DETAIL_STYLE = f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}"

TOP_BUTTON_STYLE = (
    f"QPushButton {{ background-color: {CARD_BG}; color: {TEXT};"
    "  border: 1px solid #334155; border-radius: 8px;"
    "  padding: 8px 16px; font-size: 14px; }"
    "QPushButton:hover { background-color: #334155; }"
)

CREATE_BUTTON_STYLE = (
    "QPushButton { background-color: #0d9488; color: #e2e8f0;"
    "  border: none; border-radius: 8px;"
    "  padding: 8px 20px; font-size: 14px; font-weight: bold; }"
    "QPushButton:hover { background-color: #14b8a6; }"
)

INPUT_STYLE = (
    f"QLineEdit {{ background-color: {BG}; color: {TEXT};"
    "  border: 1px solid #334155; border-radius: 8px;"
    "  padding: 8px 12px; font-size: 14px; }"
)

SAVE_BUTTON_STYLE = (
    "QPushButton { background-color: #16a34a; color: #e2e8f0;"
    "  border: none; border-radius: 8px; padding: 10px;"
    "  font-size: 15px; font-weight: bold; }"
    "QPushButton:hover { background-color: #22c55e; }"
)

SAVE_JSON_BUTTON_STYLE = (
    "QPushButton { background-color: #16a34a; color: #e2e8f0;"
    "  border: none; border-radius: 8px; padding: 7px 16px;"
    "  font-size: 13px; font-weight: bold; }"
    "QPushButton:hover { background-color: #22c55e; }"
    "QPushButton:disabled { background-color: #334155; color: #64748b; }"
)

EXPORT_BUTTON_STYLE = (
    "QPushButton { background-color: #6d28d9; color: #e2e8f0;"
    "  border: none; border-radius: 8px; padding: 6px 14px;"
    "  font-size: 12px; font-weight: bold; }"
    "QPushButton:hover { background-color: #7c3aed; }"
    "QPushButton:disabled { background-color: #334155; color: #64748b; }"
)

PROGRESS_STYLE = (
    "QProgressBar { background-color: #0f172a; color: #e2e8f0;"
    "  border: 1px solid #334155; border-radius: 6px;"
    "  height: 16px; text-align: center; font-size: 10px; }"
    "QProgressBar::chunk { background-color: #7c3aed; border-radius: 6px; }"
)

EDIT_BUTTON_STYLE = (
    "QPushButton { background-color: #1d4ed8; color: #e2e8f0;"
    "  border: none; border-radius: 8px; padding: 10px 20px;"
    "  font-size: 14px; font-weight: bold; }"
    "QPushButton:hover { background-color: #2563eb; }"
)

DANGER_BUTTON_STYLE = (
    f"QPushButton {{ background-color: #7f1d1d; color: {TEXT};"
    "  border: none; border-radius: 8px; padding: 10px 20px; font-size: 14px; }"
    "QPushButton:hover { background-color: #991b1b; }"
    "QPushButton:disabled { color: #64748b; }"
)

EDITOR_STYLE = (
    f"QPlainTextEdit {{ background-color: {BG}; color: {TEXT};"
    "  border: 1px solid #334155; border-radius: 8px;"
    "  padding: 8px; font-size: 13px; }"
)


class ScriptScreen(QWidget):
    """Script list + details page with add, edit and delete (name only)."""

    def __init__(self, show_home, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.show_home = show_home
        database.init_db()
        self._editing_id: int | None = None
        self._detail_id: int | None = None
        self._selected_scene_id: int | None = None
        self._scene_rows: dict[int, QFrame] = {}
        self._editor_baseline: str = ""
        self._editor_loading: bool = False
        self._export_worker: ExportWorker | None = None
        self._retired_workers: list[ExportWorker] = []
        self._last_user_query: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 32)
        root.setSpacing(14)

        # ---- Two pages: list and details ----
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_list_page())   # index 0
        self.pages.addWidget(self._build_details_page())  # index 1
        root.addWidget(self.pages, 1)

        # ---- Slide-in drawer + overlay ----
        self.overlay = QWidget(self)
        self.overlay.setStyleSheet("background-color: rgba(2, 6, 23, 160);")
        self.overlay.hide()
        self.overlay.installEventFilter(self)

        self.drawer = QFrame(self)
        self.drawer.setFixedWidth(DRAWER_WIDTH)
        self.drawer.setStyleSheet(
            f"QFrame {{ background-color: {CARD_BG}; border-left: 2px solid #0d9488; }}"
        )
        self._build_drawer(self.drawer)

        self._anim = QPropertyAnimation(self.drawer, b"pos", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._after_anim)

        self.refresh()

    # ------------------------------------------------------------ List page
    def _build_list_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # ---- Top bar: back + title + add ----
        back_btn = QPushButton("← Back to Home")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setFixedWidth(160)
        back_btn.setStyleSheet(TOP_BUTTON_STYLE)
        back_btn.clicked.connect(self._go_home)

        title = QLabel(f"{ICON}  Script")
        title.setStyleSheet(f"color: {TEXT}; font-size: 22px; font-weight: bold;")

        self.create_btn = QPushButton("＋ Add Script")
        self.create_btn.setCursor(Qt.PointingHandCursor)
        self.create_btn.setStyleSheet(CREATE_BUTTON_STYLE)
        self.create_btn.clicked.connect(lambda: self.open_drawer())

        refresh_btn = QPushButton("↻  Refresh")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setStyleSheet(REFRESH_BUTTON_STYLE)
        refresh_btn.setToolTip("Reload scripts from the database")
        refresh_btn.clicked.connect(self.refresh)

        top_bar = QHBoxLayout()
        top_bar.addWidget(back_btn)
        top_bar.addStretch()
        top_bar.addWidget(title)
        top_bar.addStretch()
        top_bar.addWidget(refresh_btn)
        top_bar.addWidget(self.create_btn)
        root.addLayout(top_bar)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(self.status_label, 0, Qt.AlignLeft)

        # ---- Scrollable grid of script cards ----
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(18)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.grid_host)

        self.empty_label = QLabel("No scripts yet — click “＋ Add Script”!")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {MUTED}; font-size: 15px;")
        root.addWidget(self.empty_label, 1)
        self.empty_label.hide()

        root.addWidget(self.scroll, 1)
        return page

    # --------------------------------------------------------- Details page
    def _build_details_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # ---- Top bar: back · title · edit/delete ----
        back_btn = QPushButton("← Back to Scripts")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setFixedWidth(180)
        back_btn.setStyleSheet(BACK_BUTTON_STYLE)
        back_btn.clicked.connect(self.close_details)

        self.detail_title = QLabel(f"{ICON}  Script Details")
        self.detail_title.setStyleSheet(
            f"color: {TEXT}; font-size: 22px; font-weight: bold;"
        )

        self.detail_edit_btn = QPushButton("✏️  Edit")
        self.detail_edit_btn.setCursor(Qt.PointingHandCursor)
        self.detail_edit_btn.setStyleSheet(TOP_BUTTON_STYLE)
        self.detail_edit_btn.clicked.connect(self._edit_from_details)

        self.detail_delete_btn = QPushButton("🗑  Delete")
        self.detail_delete_btn.setCursor(Qt.PointingHandCursor)
        self.detail_delete_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.detail_delete_btn.clicked.connect(self._delete_from_details)

        detail_refresh_btn = QPushButton("↻  Refresh")
        detail_refresh_btn.setCursor(Qt.PointingHandCursor)
        detail_refresh_btn.setStyleSheet(REFRESH_BUTTON_STYLE)
        detail_refresh_btn.setToolTip("Reload this script and its scenes from the database")
        detail_refresh_btn.clicked.connect(self._refresh_details)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(back_btn)
        top.addStretch()
        top.addWidget(self.detail_title)
        top.addStretch()
        top.addWidget(detail_refresh_btn)
        top.addWidget(self.detail_edit_btn)
        top.addWidget(self.detail_delete_btn)
        layout.addLayout(top)

        # ---- Script summary ----
        summary = QFrame()
        summary.setStyleSheet(
            f"QFrame {{ background-color: {CARD_BG};"
            "  border: 1px solid #334155; border-radius: 16px; }"
        )

        summary_body = QHBoxLayout(summary)
        summary_body.setContentsMargins(24, 16, 24, 16)
        summary_body.setSpacing(16)

        icon_label = QLabel(ICON)
        icon_label.setStyleSheet(f"font-size: 40px; {CARD_LABEL_STYLE}")
        icon_label.setAlignment(Qt.AlignCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)

        self.detail_name = QLabel("")
        self.detail_name.setStyleSheet(
            f"color: {TEXT}; font-size: 22px; font-weight: bold; {CARD_LABEL_STYLE}"
        )
        self.detail_name.setWordWrap(True)

        self.detail_info = QLabel("")
        self.detail_info.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        self.detail_info.setWordWrap(True)

        text_col.addWidget(self.detail_name)
        text_col.addWidget(self.detail_info)

        summary_body.addWidget(icon_label)
        summary_body.addLayout(text_col, 1)
        layout.addWidget(summary)

        # ---- Fixed 70/30 split: scenes sidebar | AI chat + JSON editor ----
        split = QHBoxLayout()
        split.setSpacing(14)
        split.addWidget(self._build_scenes_sidebar(), 30)
        split.addWidget(self._build_work_area(), 70)
        layout.addLayout(split, 1)
        return page

    # ------------------------------------- Work area (70%): chat + JSON
    def _build_work_area(self) -> QFrame:
        host = QFrame()
        host.setStyleSheet(
            f"QFrame {{ background-color: {CARD_BG}; border: none; }}"
        )
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.chat_panel = SceneChatPanel(host)
        self.chat_panel.json_ready.connect(self._on_ai_json)
        self.chat_panel.scenes_ready.connect(self._on_ai_scenes)
        self.chat_panel.user_query_submitted.connect(self._refresh_chat_context)
        layout.addWidget(self.chat_panel, 1)
        layout.addWidget(self._build_json_panel(), 1)
        return host

    # ------------------------------------------------- Scenes sidebar (30%)
    def _build_scenes_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setMinimumWidth(240)
        sidebar.setStyleSheet(
            f"QFrame {{ background-color: {CARD_BG};"
            "  border: 1px solid #334155; border-radius: 16px; }"
        )

        outer = QVBoxLayout(sidebar)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)

        self.scenes_title = QLabel("🎬 Scenes")
        self.scenes_title.setStyleSheet(
            f"color: {TEXT}; font-size: 15px; font-weight: bold;"
            " background-color: transparent; border: none;"
        )

        add_scene_btn = QPushButton("＋")
        add_scene_btn.setFixedSize(28, 28)
        add_scene_btn.setCursor(Qt.PointingHandCursor)
        add_scene_btn.setToolTip("Add scene")
        add_scene_btn.setStyleSheet(CREATE_BUTTON_STYLE)
        add_scene_btn.clicked.connect(self._on_add_scene)

        header.addWidget(self.scenes_title)
        header.addStretch()
        header.addWidget(add_scene_btn)
        outer.addLayout(header)

        hint = QLabel("Select a scene to edit its JSON.")
        hint.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.scenes_empty = QLabel("No scenes yet.\nClick ＋ to add one.")
        self.scenes_empty.setStyleSheet(f"color: {MUTED}; font-size: 13px;")
        self.scenes_empty.setAlignment(Qt.AlignCenter)

        self.scenes_scroll = QScrollArea()
        self.scenes_scroll.setWidgetResizable(True)
        self.scenes_scroll.setFrameShape(QFrame.NoFrame)
        self.scenes_host = QWidget()
        self.scenes_list = QVBoxLayout(self.scenes_host)
        self.scenes_list.setContentsMargins(0, 0, 0, 0)
        self.scenes_list.setSpacing(8)
        self.scenes_list.setAlignment(Qt.AlignTop)
        self.scenes_scroll.setWidget(self.scenes_host)

        outer.addWidget(self.scenes_empty, 1)
        outer.addWidget(self.scenes_scroll, 1)
        return sidebar

    # --------------------------------------------------- JSON editor (70%)
    def _build_json_panel(self) -> QFrame:
        panel = QFrame()
        panel.setMinimumWidth(280)
        panel.setStyleSheet(
            f"QFrame {{ background-color: {CARD_BG};"
            "  border: 1px solid #334155; border-radius: 16px; }"
        )

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)

        self.json_title = QLabel("🧩 Scene JSON")
        self.json_title.setStyleSheet(
            f"color: {TEXT}; font-size: 15px; font-weight: bold;"
            " background-color: transparent; border: none;"
        )

        self.json_save_btn = QPushButton("💾  Save JSON")
        self.json_save_btn.setCursor(Qt.PointingHandCursor)
        self.json_save_btn.setStyleSheet(SAVE_JSON_BUTTON_STYLE)
        self.json_save_btn.setEnabled(False)
        self.json_save_btn.clicked.connect(self._on_save_scene_json)

        header.addWidget(self.json_title)
        header.addStretch()
        header.addWidget(self.json_save_btn)
        outer.addLayout(header)

        self.json_editor = QPlainTextEdit()
        self.json_editor.setStyleSheet(EDITOR_STYLE)
        self.json_editor.setFont(QFont("Consolas", 10))
        self.json_editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.json_editor.setEnabled(False)
        self.json_editor.setPlaceholderText(
            "Select a scene on the left to edit its JSON here."
        )
        self.json_editor.textChanged.connect(self._on_editor_changed)
        outer.addWidget(self.json_editor, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.json_status = QLabel("")
        self.json_status.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        self.json_status.setWordWrap(True)

        self.export_btn = QPushButton("⬇ Export Video")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setToolTip(
            f"Render this JSON into an MP4 ({SCENE_WIDTH}×{SCENE_HEIGHT}, 30 FPS)"
        )
        self.export_btn.setStyleSheet(EXPORT_BUTTON_STYLE)
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._on_export_video)

        bottom.addWidget(self.json_status, 1)
        bottom.addWidget(self.export_btn)
        outer.addLayout(bottom)

        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.setFixedHeight(16)
        self.export_progress.setStyleSheet(PROGRESS_STYLE)
        self.export_progress.setVisible(False)
        outer.addWidget(self.export_progress)
        return panel

    def open_details(self, script_id: int) -> None:
        entry = database.get_script(script_id)
        if entry is None:
            self.refresh()
            return
        self._detail_id = script_id
        self._fill_details(entry)
        self.pages.setCurrentIndex(1)

    def _refresh_details(self) -> None:
        """Reload the open script and its scenes from the database."""
        if self._detail_id is None:
            return
        entry = database.get_script(self._detail_id)
        if entry is None:
            self.close_details()
            return
        self._fill_details(entry)
        self.status_label.setText("Refreshed from database.")

    def close_details(self) -> None:
        self._detail_id = None
        self._selected_scene_id = None
        self._show_no_scene()
        self.pages.setCurrentIndex(0)
        self.refresh()

    def _fill_details(self, entry) -> None:
        self.detail_title.setText(f"{ICON}  Script Details")
        self.detail_name.setText(entry["name"])
        info = f"Created {entry['created_at']}  ·  Updated {entry['updated_at']}"
        if entry["project_id"] is not None:
            project = database.get_project(entry["project_id"])
            if project is not None:
                info += f"  ·  Timeline: {project['name']}"
        self.detail_info.setText(info)
        self.refresh_scenes()

    # ------------------------------------------------------------- Scenes
    def _scene_names(self) -> list[str]:
        if self._detail_id is None:
            return []
        return [row["name"] for row in database.list_script_scenes(self._detail_id)]

    def _refresh_chat_context(self, user_query: str | None = None) -> None:
        """Keep story/edit prompts aware of current scenes and assets."""
        if user_query is not None:
            self._last_user_query = user_query
        entry = None
        if self._selected_scene_id is not None:
            entry = database.get_script_scene(self._selected_scene_id)
        scene = None
        if entry is not None:
            data = database.script_scene_data(entry)
            scene = {
                "name": data.get("name", entry["name"]),
                "start": data.get("start", 0),
                "end": data.get("end", 0),
            }
        self.chat_panel.set_context(asset_catalog(), scene, self._scene_names(), self._last_user_query)

    def refresh_scenes(self, select_first: bool = True) -> None:
        """Rebuild scene rows. AI writes skip auto-selecting the JSON editor."""
        while self.scenes_list.count():
            item = self.scenes_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._scene_rows.clear()

        if self._detail_id is None:
            entries = []
        else:
            entries = database.list_script_scenes(self._detail_id)

        has_items = bool(entries)
        self.scenes_scroll.setVisible(has_items)
        self.scenes_empty.setVisible(not has_items)
        self.scenes_title.setText(f"🎬 Scenes ({len(entries)})")

        scene_ids = {entry["id"] for entry in entries}
        if self._selected_scene_id not in scene_ids:
            self._selected_scene_id = None

        for entry in entries:
            row = self._make_scene_row(entry)
            self._scene_rows[entry["id"]] = row
            self.scenes_list.addWidget(row)

        if self._selected_scene_id is None:
            if entries and select_first:
                self._select_scene(entries[0]["id"], ask=False)
            else:
                self._show_no_scene()
        else:
            self._update_scene_row_styles()
        self._refresh_chat_context()

    def _scene_row_style(self, selected: bool) -> str:
        background = "#172554" if selected else BG
        border = "#38bdf8" if selected else "#334155"
        return (
            f"QFrame {{ background-color: {background};"
            f"  border: 1px solid {border}; border-radius: 10px; }}"
        )

    def _make_scene_row(self, entry) -> QFrame:
        scene_id = entry["id"]
        row = QFrame()
        row.setCursor(Qt.PointingHandCursor)
        row.setFixedHeight(46)
        row.setStyleSheet(self._scene_row_style(scene_id == self._selected_scene_id))
        row.setToolTip(entry["name"])

        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 6, 8, 6)
        layout.setSpacing(6)

        name_label = QLabel(entry["name"])
        name_label.setStyleSheet(
            f"color: {TEXT}; font-size: 13px; font-weight: bold;"
            " background-color: transparent; border: none;"
        )
        name_label.setWordWrap(False)

        edit_btn = QPushButton("✏️")
        edit_btn.setFixedSize(24, 24)
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setToolTip("Edit scene name")
        edit_btn.setStyleSheet(
            "QPushButton { background-color: #1d4ed8; color: #e2e8f0;"
            "  border: none; border-radius: 12px; font-size: 10px; }"
            "QPushButton:hover { background-color: #2563eb; }"
        )
        edit_btn.clicked.connect(
            lambda checked=False, sid=scene_id: self._on_edit_scene(sid)
        )

        delete_btn = QPushButton("🗑")
        delete_btn.setFixedSize(24, 24)
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.setToolTip("Delete scene")
        delete_btn.setStyleSheet(
            "QPushButton { background-color: #7f1d1d; color: #e2e8f0;"
            "  border: none; border-radius: 12px; font-size: 11px; }"
            "QPushButton:hover { background-color: #991b1b; }"
        )
        delete_btn.clicked.connect(
            lambda checked=False, sid=scene_id: self._on_delete_scene(sid)
        )

        layout.addWidget(name_label, 1)
        layout.addWidget(edit_btn)
        layout.addWidget(delete_btn)

        def mousePressEvent(event, sid=scene_id):  # noqa: N802 (Qt naming)
            if event.button() == Qt.LeftButton:
                self._select_scene(sid)

        row.mousePressEvent = mousePressEvent
        return row

    def _update_scene_row_styles(self) -> None:
        for scene_id, row in self._scene_rows.items():
            row.setStyleSheet(
                self._scene_row_style(scene_id == self._selected_scene_id)
            )

    # --------------------------------------------------- JSON editor state
    def _has_unsaved_changes(self) -> bool:
        if self._selected_scene_id is None or not self.json_editor.isEnabled():
            return False
        return self.json_editor.toPlainText() != self._editor_baseline

    def _set_json_status(self, message: str, color: str = MUTED) -> None:
        self.json_status.setText(message)
        self.json_status.setStyleSheet(f"color: {color}; font-size: 11px;")

    def _show_no_scene(self) -> None:
        self._selected_scene_id = None
        self._editor_loading = True
        self.json_editor.clear()
        self.json_editor.setEnabled(False)
        self._editor_baseline = ""
        self._editor_loading = False
        self.json_title.setText("🧩 Scene JSON")
        self.json_save_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self._set_json_status("")
        self._refresh_chat_context()

    def _load_scene_editor(self, entry) -> None:
        data = database.script_scene_data(entry)
        text = json.dumps(data, indent=2, ensure_ascii=False)
        self._editor_loading = True
        self.json_editor.setEnabled(True)
        self.json_editor.setPlainText(text)
        self._editor_baseline = text
        self._editor_loading = False
        self.json_title.setText(f"🧩 {entry['name']}")
        self.json_save_btn.setEnabled(True)
        self.export_btn.setEnabled(True)
        self._set_json_status("No unsaved changes.")
        self._refresh_chat_context()

    def _select_scene(self, scene_id: int, ask: bool = True) -> None:
        if scene_id == self._selected_scene_id:
            return
        if ask and self._has_unsaved_changes():
            answer = QMessageBox.question(
                self,
                "Unsaved JSON",
                "Discard the unsaved JSON changes for this scene?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        entry = database.get_script_scene(scene_id)
        if entry is None:
            self.refresh_scenes()
            return
        self._selected_scene_id = scene_id
        self._load_scene_editor(entry)
        self._update_scene_row_styles()

    def _on_editor_changed(self) -> None:
        if self._editor_loading or self._selected_scene_id is None:
            return
        if self._has_unsaved_changes():
            self._set_json_status("Unsaved changes — click Save JSON.", "#fbbf24")
        else:
            self._set_json_status("No unsaved changes.")

    def _on_save_scene_json(self) -> None:
        if self._selected_scene_id is None:
            return
        try:
            data = json.loads(self.json_editor.toPlainText())
        except ValueError as exc:
            self._set_json_status(f"Invalid JSON: {exc}", "#f87171")
            return
        if not isinstance(data, dict):
            self._set_json_status(
                "Scene JSON must be an object {...}.", "#f87171"
            )
            return
        try:
            database.update_script_scene_data(self._selected_scene_id, data)
        except ValueError as exc:
            self._set_json_status(str(exc), "#f87171")
            return

        updated = database.get_script_scene(self._selected_scene_id)
        if updated is not None:
            self._load_scene_editor(updated)
        if sync_script_scene_to_project(self._selected_scene_id) is not None:
            self._set_json_status("Saved JSON · project timeline synced.", "#22c55e")
        else:
            self._set_json_status("Saved JSON.", "#22c55e")

    # ---------------------------------------------------------- AI + video
    def _on_ai_json(self, data: dict) -> None:
        """Single-scene replies are saved straight into the database too."""
        if self._handle_missing_asset(data):
            return
        self._apply_ai_scenes([data])

    def _on_ai_scenes(self, scenes: list[dict]) -> None:
        """Story replies go straight to DB - no popup, no editor replacement."""
        for scene in scenes:
            if isinstance(scene, dict) and self._handle_missing_asset(scene):
                return
        self._apply_ai_scenes(scenes)

    def _handle_missing_asset(self, data: dict) -> bool:
        """Check if AI returned a missing_asset response and show dialog to add it."""
        if not isinstance(data, dict):
            return False
        if data.get("missing_asset") == "character":
            desc = data.get("description", "Unknown character")
            answer = QMessageBox.question(
                self,
                "Character not found",
                f"AI needs a character that doesn't exist yet:\n\n"
                f"\"{desc}\"\n\n"
                "Would you like to open the Character module to add it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if answer == QMessageBox.Yes:
                # Switch to Character module (index 2 in MODULES)
                window = self.window()
                if hasattr(window, "open_module"):
                    window.open_module(2)  # Character is at index 2
            return True
        elif data.get("missing_asset") == "background":
            desc = data.get("description", "Unknown background")
            answer = QMessageBox.question(
                self,
                "Background not found",
                f"AI needs a background that doesn't exist yet:\n\n"
                f"\"{desc}\"\n\n"
                "Would you like to open the Background module to add it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if answer == QMessageBox.Yes:
                window = self.window()
                if hasattr(window, "open_module"):
                    window.open_module(1)  # Background is at index 1
            return True
        return False

    def _apply_ai_scenes(self, scenes: list[dict]) -> None:
        if self._detail_id is None:
            self.chat_panel.notify("⚠️ Pehle koi Script kholo, phir AI se poocho.")
            return
        scenes = [item for item in scenes if isinstance(item, dict)]
        if not scenes:
            return

        by_name = {
            row["name"]: row
            for row in database.list_script_scenes(self._detail_id)
        }
        used_names = set(by_name)
        created: list[int] = []
        edited: list[int] = []

        try:
            for index, raw in enumerate(scenes, 1):
                data = dict(raw)
                name = str(data.get("name") or "").strip() or f"Scene {index}"
                target = by_name.get(name)
                if target is None and name in used_names:
                    # Avoid UNIQUE(script_id, name) clashes inside one reply.
                    suffix = 2
                    while f"{name} {suffix}" in used_names:
                        suffix += 1
                    name = f"{name} {suffix}"
                data["name"] = name

                if target is not None:
                    database.update_script_scene(target["id"], name, data)
                    edited.append(target["id"])
                else:
                    row = database.create_script_scene(self._detail_id, name, data)
                    created.append(row["id"])
                    by_name[name] = row
                    used_names.add(name)
        except ValueError as exc:
            self.chat_panel.notify(f"⚠️ DB me save nahi hua: {exc}")
            self.refresh_scenes(select_first=False)
            return

        # Rebuild only the sidebar. Do not select/load a new scene into the
        # JSON editor - the user wants AI output stored, not shown there.
        self.refresh_scenes(select_first=False)
        if self._selected_scene_id in edited:
            entry = database.get_script_scene(self._selected_scene_id)
            if entry is not None:
                self._load_scene_editor(entry)

        message = f"✅ {len(created)} scene DB me add hue"
        if edited:
            message += f", {len(edited)} edit hue"
        self.chat_panel.notify(message + ".")

    def _on_export_video(self) -> None:
        """Render the JSON currently in the editor into an MP4."""
        if self._selected_scene_id is None or self._export_worker is not None:
            return
        try:
            data = json.loads(self.json_editor.toPlainText())
        except ValueError as exc:
            QMessageBox.warning(
                self, "Invalid scene JSON", f"Fix the JSON before export:\n{exc}"
            )
            return
        if not isinstance(data, dict):
            QMessageBox.warning(
                self, "Invalid scene JSON", "The scene JSON must be an object {...}."
            )
            return
        try:
            clips = build_scene_clips(data)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot export scene", str(exc))
            return

        scene_name = str(data.get("name") or "scene").strip()
        safe_name = "".join(
            char if char.isalnum() or char in "-_" else "_" for char in scene_name
        ) or "scene"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export scene video",
            str(Path.home() / f"{safe_name}.mp4"),
            "MP4 video (*.mp4)",
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".mp4"):
            out_path += ".mp4"

        self._export_worker = ExportWorker(
            out_path, SCENE_WIDTH, SCENE_HEIGHT, clips, [], parent=self
        )
        self._export_worker.progress.connect(self._on_export_progress)
        self._export_worker.finished_ok.connect(self._on_export_finished)
        self._export_worker.failed.connect(self._on_export_failed)
        self.export_btn.setEnabled(False)
        self.export_progress.setValue(0)
        self.export_progress.setFormat("⬇ 0%")
        self.export_progress.setVisible(True)
        self._set_json_status("⬇ Exporting video… 0%", ACCENT)
        self._export_worker.start()

    def _on_export_progress(self, pct: int) -> None:
        pct = int(pct)
        self.export_progress.setValue(pct)
        self.export_progress.setFormat(f"⬇ {pct}%")
        self._set_json_status(f"⬇ Exporting video… {pct}%", ACCENT)

    def _on_export_finished(self, out_path: str) -> None:
        self._retire_export_worker()
        self.export_btn.setEnabled(True)
        self.export_progress.setValue(100)
        self.export_progress.setFormat("✅ 100%")
        self._set_json_status(f"✅ Video exported: {out_path}", "#22c55e")
        QTimer.singleShot(3000, self.export_progress.hide)

    def _on_export_failed(self, message: str) -> None:
        self._retire_export_worker()
        self.export_btn.setEnabled(True)
        self.export_progress.hide()
        self._set_json_status(f"❌ Export failed: {message}", "#f87171")

    def _retire_export_worker(self) -> None:
        """Keep finished workers alive until run() has fully returned."""
        worker = self._export_worker
        self._export_worker = None
        if worker is None:
            return
        self._retired_workers.append(worker)
        if len(self._retired_workers) > 5:
            self._retired_workers.pop(0)

    def stop_export(self) -> None:
        """Clean shutdown hook called by MainWindow.closeEvent."""
        worker = self._export_worker
        if worker is not None:
            worker.cancel()
        self.chat_panel.stop()

    # ------------------------------------------------------- Scene actions
    def _on_add_scene(self) -> None:
        if self._detail_id is None:
            return
        name, ok = QInputDialog.getText(self, "Add Scene", "Scene name:")
        if not ok:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter the scene name.")
            return
        try:
            entry = database.create_script_scene(self._detail_id, name)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot add scene", str(exc))
            return
        sync_script_scene_to_project(entry["id"])
        self.refresh_scenes()
        self._select_scene(entry["id"])

    def _on_edit_scene(self, scene_id: int) -> None:
        entry = database.get_script_scene(scene_id)
        if entry is None:
            self.refresh_scenes()
            return
        was_selected = scene_id == self._selected_scene_id
        name, ok = QInputDialog.getText(
            self, "Edit Scene", "Scene name:", text=entry["name"]
        )
        if not ok:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter the scene name.")
            return
        try:
            database.update_script_scene(scene_id, name)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot save scene", str(exc))
            return
        sync_script_scene_to_project(scene_id)
        self.refresh_scenes()
        if was_selected:
            updated = database.get_script_scene(scene_id)
            if updated is not None:
                if self._has_unsaved_changes():
                    self.json_title.setText(f"🧩 {updated['name']}")
                else:
                    self._load_scene_editor(updated)

    def _on_delete_scene(self, scene_id: int) -> None:
        entry = database.get_script_scene(scene_id)
        if entry is None:
            self.refresh_scenes()
            return
        answer = QMessageBox.question(
            self,
            "Delete scene",
            f"Delete scene '{entry['name']}'?\n\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        remove_script_scene_from_project(scene_id)
        if scene_id == self._selected_scene_id:
            self._selected_scene_id = None
        database.delete_script_scene(scene_id)
        self.refresh_scenes()

    def _edit_from_details(self) -> None:
        if self._detail_id is not None:
            self.open_drawer(self._detail_id)

    def _delete_from_details(self) -> None:
        if self._detail_id is not None:
            self._delete_script(self._detail_id, then_back=True)

    # ------------------------------------------------------------ Navigation
    def _go_home(self) -> None:
        if callable(self.show_home):
            self.show_home()

    # ------------------------------------------------------------ Grid list
    def refresh(self) -> None:
        entries = database.list_scripts()
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        has_items = bool(entries)
        self.scroll.setVisible(has_items)
        self.empty_label.setVisible(not has_items)

        for i, entry in enumerate(entries):
            card = self._make_card(entry)
            row, col = divmod(i, GRID_COLUMNS)
            self.grid.addWidget(card, row, col)
        self.status_label.setText(f"{len(entries)} script(s)")

    def _make_card(self, entry) -> QFrame:
        card = QFrame()
        card.setCursor(Qt.PointingHandCursor)
        card.setFixedSize(CARD_W, CARD_H)
        card.setStyleSheet(CARD_STYLE)

        inner = QVBoxLayout(card)
        inner.setContentsMargins(14, 14, 14, 14)
        inner.setSpacing(8)

        # Top bar with edit/delete buttons (shown on hover)
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        top_bar.addStretch()

        edit_btn = QPushButton("✏️")
        edit_btn.setFixedSize(24, 24)
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setToolTip("Edit script")
        edit_btn.setStyleSheet(
            "QPushButton { background-color: #1d4ed8; color: #e2e8f0;"
            "  border: none; border-radius: 12px; font-size: 11px; }"
            "QPushButton:hover { background-color: #2563eb; }"
        )
        edit_btn.hide()
        edit_btn.clicked.connect(
            lambda checked=False, sid=entry["id"]: self.open_drawer(sid)
        )

        delete_btn = QPushButton("🗑")
        delete_btn.setFixedSize(24, 24)
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.setToolTip("Delete script")
        delete_btn.setStyleSheet(
            "QPushButton { background-color: #7f1d1d; color: #e2e8f0;"
            "  border: none; border-radius: 12px; font-size: 12px; }"
            "QPushButton:hover { background-color: #991b1b; }"
        )
        delete_btn.hide()
        delete_btn.clicked.connect(
            lambda checked=False, sid=entry["id"]: self._delete_from_card(sid)
        )

        top_bar.addWidget(edit_btn)
        top_bar.addWidget(delete_btn)
        inner.addLayout(top_bar)

        name_label = QLabel(entry["name"])
        name_label.setStyleSheet(
            f"color: {TEXT}; font-size: 16px; font-weight: bold; {CARD_LABEL_STYLE}"
        )
        name_label.setAlignment(Qt.AlignCenter)
        name_label.setWordWrap(True)

        hint_label = QLabel("Click to view details")
        hint_label.setStyleSheet(DETAIL_STYLE)
        hint_label.setAlignment(Qt.AlignCenter)

        inner.addStretch()
        inner.addWidget(name_label)
        inner.addWidget(hint_label)
        inner.addStretch()

        def mousePressEvent(event, sid=entry["id"]):  # noqa: N802 (Qt naming)
            if event.button() == Qt.LeftButton:
                self.open_details(sid)

        def enterEvent(event):  # noqa: N802
            edit_btn.show()
            delete_btn.show()
            super(QFrame, card).enterEvent(event)

        def leaveEvent(event):  # noqa: N802
            edit_btn.hide()
            delete_btn.hide()
            super(QFrame, card).leaveEvent(event)

        card.mousePressEvent = mousePressEvent
        card.enterEvent = enterEvent
        card.leaveEvent = leaveEvent
        return card

    # -------------------------------------------------------- Drawer UI
    def _build_drawer(self, drawer: QFrame) -> None:
        layout = QVBoxLayout(drawer)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        self.drawer_title = QLabel("Add Script")
        self.drawer_title.setStyleSheet(
            f"color: {TEXT}; font-size: 18px; font-weight: bold;"
        )
        close_btn = QPushButton("✕")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedSize(32, 32)
        close_btn.setStyleSheet(TOP_BUTTON_STYLE)
        close_btn.clicked.connect(self.close_drawer)
        header.addWidget(self.drawer_title)
        header.addStretch()
        header.addWidget(close_btn)
        layout.addLayout(header)

        name_hint = QLabel("Script name")
        name_hint.setStyleSheet(f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}")
        self.drawer_name = QLineEdit()
        self.drawer_name.setPlaceholderText("e.g. Episode 1")
        self.drawer_name.setStyleSheet(INPUT_STYLE)
        self.drawer_name.returnPressed.connect(self._on_save)
        layout.addWidget(name_hint)
        layout.addWidget(self.drawer_name)

        project_hint = QLabel("Project timeline (optional)")
        project_hint.setStyleSheet(
            f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}"
        )
        self.drawer_project = QComboBox()
        self.drawer_project.setStyleSheet(INPUT_STYLE)
        self.drawer_project.setCursor(Qt.PointingHandCursor)
        layout.addWidget(project_hint)
        layout.addWidget(self.drawer_project)

        layout.addStretch()

        self.delete_btn = QPushButton("🗑  Delete")
        self.delete_btn.setCursor(Qt.PointingHandCursor)
        self.delete_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_btn.clicked.connect(self._on_delete)
        layout.addWidget(self.delete_btn)

        self.save_btn = QPushButton("💾  Save Script")
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.setStyleSheet(SAVE_BUTTON_STYLE)
        self.save_btn.clicked.connect(self._on_save)
        layout.addWidget(self.save_btn)

    # ---------------------------------------------------- Drawer behavior
    def _populate_drawer_projects(self, project_id=None) -> None:
        self.drawer_project.clear()
        self.drawer_project.addItem("No project", None)
        for project in database.list_projects():
            self.drawer_project.addItem(
                f"Project: {project['name']}", int(project["id"])
            )
        index = self.drawer_project.findData(project_id)
        self.drawer_project.setCurrentIndex(index if index >= 0 else 0)

    def open_drawer(self, script_id: int | None = None) -> None:
        self._editing_id = script_id

        if script_id is None:
            self.drawer_title.setText("Add Script")
            self.drawer_name.clear()
            self._populate_drawer_projects()
            self.delete_btn.hide()
        else:
            entry = database.get_script(script_id)
            if entry is None:
                self.refresh()
                return
            self.drawer_title.setText("Edit Script")
            self.drawer_name.setText(entry["name"])
            self._populate_drawer_projects(entry["project_id"])
            self.delete_btn.show()

        self.drawer_name.setFocus()

        # Slide in from the right edge
        h = self.height()
        self.overlay.setGeometry(0, 0, self.width(), h)
        self.overlay.show()
        self.overlay.raise_()
        self.drawer.setGeometry(self.width(), 0, DRAWER_WIDTH, h)
        self.drawer.show()
        self.drawer.raise_()
        self._anim.stop()
        self._anim.setStartValue(QPoint(self.width(), 0))
        self._anim.setEndValue(QPoint(self.width() - DRAWER_WIDTH, 0))
        self._anim.start()

    def close_drawer(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self.drawer.pos())
        self._anim.setEndValue(QPoint(self.width(), 0))
        self._anim.start()

    def _after_anim(self) -> None:
        """After the slide-out finishes, stop the drawer & overlay from eating clicks."""
        if self._anim.endValue().x() >= self.width():
            self.drawer.hide()
            self.overlay.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        if obj is self.overlay and event.type() == QEvent.MouseButtonPress:
            self.close_drawer()
            return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self.overlay.setGeometry(0, 0, self.width(), self.height())
        is_open = self.drawer.isVisible() and self._anim.state() != QPropertyAnimation.Running
        x = self.width() - DRAWER_WIDTH if is_open else self.width()
        self.drawer.setGeometry(x, 0, DRAWER_WIDTH, self.height())

    # ------------------------------------------------------------- Actions
    def _on_save(self) -> None:
        name = self.drawer_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter the script name.")
            return

        project_id = self.drawer_project.currentData()
        previous_project = None
        if self._editing_id is not None:
            old = database.get_script(self._editing_id)
            previous_project = old["project_id"] if old is not None else None

        try:
            if self._editing_id is None:
                entry = database.create_script(name, project_id)
                message = f"Created '{entry['name']}'."
            else:
                database.update_script(self._editing_id, name, project_id)
                message = f"Saved '{name}'."
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot save script", str(exc))
            return

        # Changing the linked project makes the script's scenes the timeline.
        if self._editing_id is not None and project_id != previous_project:
            sync_script_to_project(self._editing_id)
        self.refresh()
        # Keep the details page in sync if we edited from there
        if self._detail_id == self._editing_id and self._detail_id is not None:
            updated = database.get_script(self._detail_id)
            if updated is not None:
                self._fill_details(updated)
        self.close_drawer()
        self.status_label.setText(message)

    def _on_delete(self) -> None:
        if self._editing_id is not None:
            self._delete_script(
                self._editing_id, then_back=self._detail_id == self._editing_id
            )

    def _delete_from_card(self, script_id: int) -> None:
        self._delete_script(script_id)

    def _delete_script(self, script_id: int, then_back: bool = False) -> None:
        entry = database.get_script(script_id)
        if entry is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete script",
            f"Delete script '{entry['name']}'?\n\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        # Remove all scenes from the linked project timeline first.
        if entry["project_id"] is not None:
            try:
                for row in database.list_script_scenes(script_id):
                    remove_script_scene_from_project(row["id"], refresh=False)
                refresh_open_project_editor(entry["project_id"])
            except Exception:
                pass

        database.delete_script(script_id)
        if then_back and self._detail_id == script_id:
            self.close_details()
        else:
            self.refresh()
            if self._editing_id == script_id:
                self.close_drawer()
        self.status_label.setText(f"Deleted '{entry['name']}'.")
