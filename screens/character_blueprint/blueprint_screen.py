"""Character Blueprint module screen - simple CRUD (name + image) + details.

Grid of blueprint cards (thumbnail + name). "＋ Add Blueprint" opens a
slide-in drawer with a name field and an optional image. Clicking a card opens
the blueprint details screen (70% main / 30% sidebar with Skeleton, Marker and
Assembler tabs). Each blueprint is a group holding exactly one skeleton and
one marker, stored under that blueprint.
"""

from PySide6.QtCore import QEvent, QPoint, QPropertyAnimation, QEasingCurve, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

import database
from screens.character_blueprint import image_store
from screens.character_blueprint.blueprint_details import BlueprintDetailsPage
from screens.marker import image_store as marker_image_store
from screens.theme import BG, CARD_BG, MUTED, REFRESH_BUTTON_STYLE, TEXT

ICON = "📐"
NAME = "Character Blueprint"
DESC = "Blueprint group: 1 skeleton + 1 marker"
INFO = (ICON, NAME, DESC)

DRAWER_WIDTH = 340
CARD_W, CARD_H = 180, 216
GRID_COLUMNS = 3
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"

CARD_STYLE = (
    f"QFrame {{ background-color: {CARD_BG};"
    f"  border: 2px solid {CARD_BG}; border-radius: 14px; }}"
    "QFrame:hover { border-color: #38bdf8; }"
)
CARD_LABEL_STYLE = "background-color: transparent; border: none;"
PLACEHOLDER_STYLE = f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}"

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

PREVIEW_STYLE = (
    f"QLabel {{ background-color: {BG}; border: 1px dashed #334155;"
    f"  border-radius: 12px; color: {MUTED}; font-size: 13px; }}"
)

SAVE_BUTTON_STYLE = (
    "QPushButton { background-color: #16a34a; color: #e2e8f0;"
    "  border: none; border-radius: 8px; padding: 10px;"
    "  font-size: 15px; font-weight: bold; }"
    "QPushButton:hover { background-color: #22c55e; }"
)

DANGER_BUTTON_STYLE = (
    f"QPushButton {{ background-color: #7f1d1d; color: {TEXT};"
    "  border: none; border-radius: 8px; padding: 10px; font-size: 14px; }"
    "QPushButton:hover { background-color: #991b1b; }"
    "QPushButton:disabled { color: #64748b; }"
)


class CharacterBlueprintScreen(QWidget):
    def __init__(self, go_home, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        database.init_db()
        self._editing_id: int | None = None
        self._details_id: int | None = None
        self._pending_image: str | None = None  # absolute path chosen, not saved yet
        self._clear_image = False

        # ---- Two pages: grid + details ----
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self._build_grid_page())  # index 0
        self.details_page = BlueprintDetailsPage(self.show_grid)
        self.stack.addWidget(self.details_page)  # index 1

        # ---- Slide-in drawer + overlay (children of the whole screen) ----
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

    # --------------------------------------------------------- Grid page
    def _build_grid_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(32, 24, 32, 32)
        root.setSpacing(14)

        # ---- Top bar ----
        back_btn = QPushButton("← Back to Home")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setFixedWidth(160)
        back_btn.setStyleSheet(TOP_BUTTON_STYLE)
        back_btn.clicked.connect(self.show_home)

        self.title = QLabel(f"{ICON}  Character Blueprints")
        self.title.setStyleSheet(f"color: {TEXT}; font-size: 22px; font-weight: bold;")

        self.create_btn = QPushButton("＋ Add Blueprint")
        self.create_btn.setCursor(Qt.PointingHandCursor)
        self.create_btn.setStyleSheet(CREATE_BUTTON_STYLE)
        self.create_btn.clicked.connect(lambda: self.open_drawer())

        refresh_btn = QPushButton("↻  Refresh")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setStyleSheet(REFRESH_BUTTON_STYLE)
        refresh_btn.setToolTip("Reload blueprints from the database")
        refresh_btn.clicked.connect(self.refresh)

        top_bar = QHBoxLayout()
        top_bar.addWidget(back_btn)
        top_bar.addStretch()
        top_bar.addWidget(self.title)
        top_bar.addStretch()
        top_bar.addWidget(refresh_btn)
        top_bar.addWidget(self.create_btn)
        root.addLayout(top_bar)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(self.status_label, 0, Qt.AlignLeft)

        # ---- Blueprint boxes grid (scrollable) ----
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(18)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.grid_host)

        self.empty_label = QLabel("No blueprints yet — click “＋ Add Blueprint”!")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {MUTED}; font-size: 15px;")
        root.addWidget(self.empty_label, 1)
        self.empty_label.hide()

        root.addWidget(self.scroll, 1)
        return page

    # ------------------------------------------------------- Navigation
    def show_home(self) -> None:
        window = self.window()
        if hasattr(window, "show_home"):
            window.show_home()

    def show_grid(self) -> None:
        self._details_id = None
        self.stack.setCurrentIndex(0)
        self.create_btn.show()
        self.refresh()

    def open_details(self, blueprint_id: int) -> None:
        blueprint = database.get_character_blueprint(blueprint_id)
        if blueprint is None:
            self.refresh()
            return
        self._details_id = blueprint_id
        self.details_page.show_blueprint(blueprint)
        self.stack.setCurrentIndex(1)
        self.create_btn.hide()

    # -------------------------------------------------------- Drawer UI
    def _build_drawer(self, drawer: QFrame) -> None:
        layout = QVBoxLayout(drawer)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        self.drawer_title = QLabel("Add Blueprint")
        self.drawer_title.setStyleSheet(f"color: {TEXT}; font-size: 18px; font-weight: bold;")
        close_btn = QPushButton("✕")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedSize(32, 32)
        close_btn.setStyleSheet(TOP_BUTTON_STYLE)
        close_btn.clicked.connect(self.close_drawer)
        header.addWidget(self.drawer_title)
        header.addStretch()
        header.addWidget(close_btn)
        layout.addLayout(header)

        name_hint = QLabel("Character name")
        name_hint.setStyleSheet(f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}")
        self.drawer_name = QLineEdit()
        self.drawer_name.setPlaceholderText("e.g. Hero Boy")
        self.drawer_name.setStyleSheet(INPUT_STYLE)
        self.drawer_name.returnPressed.connect(self._on_save)
        layout.addWidget(name_hint)
        layout.addWidget(self.drawer_name)

        image_hint = QLabel("Image (optional)")
        image_hint.setStyleSheet(f"color: {MUTED}; font-size: 12px; {CARD_LABEL_STYLE}")
        self.drawer_preview = QLabel("No image chosen")
        self.drawer_preview.setStyleSheet(PREVIEW_STYLE)
        self.drawer_preview.setAlignment(Qt.AlignCenter)
        self.drawer_preview.setFixedHeight(200)

        choose_btn = QPushButton("🖼  Choose Image...")
        choose_btn.setCursor(Qt.PointingHandCursor)
        choose_btn.setStyleSheet(TOP_BUTTON_STYLE)
        choose_btn.clicked.connect(self._on_choose_image)

        self.remove_image_btn = QPushButton("✕  Remove Image")
        self.remove_image_btn.setCursor(Qt.PointingHandCursor)
        self.remove_image_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.remove_image_btn.clicked.connect(self._on_remove_image)
        self.remove_image_btn.hide()

        img_row = QHBoxLayout()
        img_row.addWidget(choose_btn)
        img_row.addWidget(self.remove_image_btn)

        layout.addWidget(image_hint)
        layout.addWidget(self.drawer_preview)
        layout.addLayout(img_row)

        layout.addStretch()

        self.delete_btn = QPushButton("🗑  Delete")
        self.delete_btn.setCursor(Qt.PointingHandCursor)
        self.delete_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_btn.clicked.connect(self._on_delete)
        layout.addWidget(self.delete_btn)

        self.save_btn = QPushButton("💾  Save Blueprint")
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.setStyleSheet(SAVE_BUTTON_STYLE)
        self.save_btn.clicked.connect(self._on_save)
        layout.addWidget(self.save_btn)

    # ---------------------------------------------------- Drawer behavior
    def open_drawer(self, blueprint_id: int | None = None) -> None:
        self._editing_id = blueprint_id
        self._pending_image = None
        self._clear_image = False

        if blueprint_id is None:
            self.drawer_title.setText("Add Blueprint")
            self.drawer_name.clear()
            self._update_drawer_preview(None)
            self.remove_image_btn.hide()
            self.delete_btn.hide()
        else:
            blueprint = database.get_character_blueprint(blueprint_id)
            if blueprint is None:
                return
            self.drawer_title.setText("Edit Blueprint")
            self.drawer_name.setText(blueprint["name"])
            self._update_drawer_preview(blueprint["image_path"] or None)
            self.remove_image_btn.setVisible(bool(blueprint["image_path"]))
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

    def _update_drawer_preview(self, stored_path: str | None) -> None:
        pixmap = QPixmap()
        if self._pending_image:
            pixmap = QPixmap(self._pending_image)
        elif stored_path:
            path = image_store.absolute_path(stored_path)
            if path.is_file():
                pixmap = QPixmap(str(path))

        if not pixmap.isNull():
            scaled = pixmap.scaled(280, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.drawer_preview.setText("")
            self.drawer_preview.setPixmap(scaled)
        else:
            self.drawer_preview.setPixmap(QPixmap())
            self.drawer_preview.setText("No image chosen")

    # -------------------------------------------------------- Image picking
    def _on_choose_image(self) -> None:
        source, _ = QFileDialog.getOpenFileName(
            self, "Choose blueprint image", "", IMAGE_FILTER
        )
        if not source:
            return
        pixmap = QPixmap(source)
        if pixmap.isNull():
            QMessageBox.warning(
                self, "Invalid image", "That file could not be loaded as an image."
            )
            return
        self._pending_image = source
        self._clear_image = False
        self.remove_image_btn.setVisible(self._editing_id is not None)
        self._update_drawer_preview(None)

    def _on_remove_image(self) -> None:
        self._pending_image = None
        self._clear_image = True
        self.remove_image_btn.hide()
        self._update_drawer_preview(None)

    # ------------------------------------------------------------- Actions
    def _on_save(self) -> None:
        name = self.drawer_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter the character name.")
            return

        stored: str | None = None
        if self._pending_image:
            try:
                stored = image_store.save_image(self._pending_image)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid image", str(exc))
                return

        old_image = ""
        if self._editing_id is not None:
            old = database.get_character_blueprint(self._editing_id)
            old_image = old["image_path"] if old else ""

        # None = keep current image, "" = clear it
        image_path: str | None = None
        if stored:
            image_path = stored
        elif self._clear_image:
            image_path = ""

        try:
            if self._editing_id is None:
                blueprint = database.create_character_blueprint(name, stored or "")
                message = f"Created '{blueprint['name']}'."
            else:
                database.update_character_blueprint(self._editing_id, name, image_path)
                message = f"Saved '{name}'."
        except ValueError as exc:
            if stored:
                image_store.delete_image(stored)
            QMessageBox.warning(self, "Cannot save blueprint", str(exc))
            return

        # A replaced or cleared image file is no longer needed
        if stored and old_image and old_image != stored:
            image_store.delete_image(old_image)
        elif self._clear_image and old_image:
            image_store.delete_image(old_image)

        self.refresh()
        self.close_drawer()
        self.status_label.setText(message)

    def _on_delete(self) -> None:
        if self._editing_id is None:
            return
        self._delete_blueprint(self._editing_id, close_drawer=True)

    def _delete_blueprint(self, blueprint_id: int, close_drawer: bool = False) -> None:
        blueprint = database.get_character_blueprint(blueprint_id)
        if blueprint is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete character blueprint",
            f"Delete character blueprint '{blueprint['name']}'?\n\n"
            "This also deletes its skeletons, markers, images and cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        # Remove marker image files before the rows are cascaded away.
        for marker in database.list_markers(blueprint_id):
            marker_image_store.delete_image(marker["image_path"])

        database.delete_character_blueprint(blueprint["id"])
        image_store.delete_image(blueprint["image_path"])

        if self._details_id == blueprint_id:
            self.show_grid()
        else:
            self.refresh()
        if close_drawer:
            self.close_drawer()
        self.status_label.setText(f"Deleted '{blueprint['name']}'.")

    # ------------------------------------------------------------ Grid list
    def refresh(self) -> None:
        blueprints = database.list_character_blueprints()
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        has_items = bool(blueprints)
        self.scroll.setVisible(has_items)
        self.empty_label.setVisible(not has_items)

        for i, blueprint in enumerate(blueprints):
            card = self._make_card(blueprint)
            row, col = divmod(i, GRID_COLUMNS)
            self.grid.addWidget(card, row, col)
        self.status_label.setText(
            f"{len(blueprints)} blueprint(s) · images stored in character_blueprints/ folder"
        )

    def _make_card(self, blueprint) -> QFrame:
        card = QFrame()
        card.setCursor(Qt.PointingHandCursor)
        card.setFixedSize(CARD_W, CARD_H)
        card.setStyleSheet(CARD_STYLE)

        inner = QVBoxLayout(card)
        inner.setContentsMargins(14, 14, 14, 14)
        inner.setSpacing(8)

        image_label = QLabel()
        image_label.setStyleSheet(
            f"background-color: {BG}; border: none; border-radius: 8px;"
        )
        image_label.setAlignment(Qt.AlignCenter)
        image_label.setFixedHeight(140)

        path = image_store.absolute_path(blueprint["image_path"])
        if blueprint["image_path"] and path.is_file():
            pixmap = QPixmap(str(path)).scaled(
                150, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            image_label.setPixmap(pixmap)
        else:
            image_label.setText("No image")
            image_label.setStyleSheet(PLACEHOLDER_STYLE)

        name_label = QLabel(blueprint["name"])
        name_label.setStyleSheet(
            f"color: {TEXT}; font-size: 15px; font-weight: bold; {CARD_LABEL_STYLE}"
        )
        name_label.setAlignment(Qt.AlignHCenter)
        name_label.setWordWrap(True)

        inner.addWidget(image_label)
        inner.addWidget(name_label)

        edit_btn = QPushButton("✏️")
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setToolTip(f"Edit '{blueprint['name']}'")
        edit_btn.setStyleSheet(
            "QPushButton { background-color: transparent; color: #38bdf8; "
            "border: none; padding: 4px; font-size: 13px; }"
            "QPushButton:hover { color: #0ea5e9; }"
        )
        edit_btn.clicked.connect(
            lambda _, bid=blueprint["id"]: self.open_drawer(bid)
        )

        delete_btn = QPushButton("🗑")
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.setToolTip(f"Delete '{blueprint['name']}'")
        delete_btn.setStyleSheet(
            "QPushButton { background-color: transparent; color: #f87171; "
            "border: none; padding: 4px; font-size: 13px; }"
            "QPushButton:hover { color: #ef4444; }"
        )
        delete_btn.clicked.connect(
            lambda _checked=False, bid=blueprint["id"]: self._delete_blueprint(bid)
        )

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 8, 0, 0)
        bottom.addStretch()
        bottom.addWidget(edit_btn)
        bottom.addWidget(delete_btn)
        inner.addLayout(bottom)

        def mousePressEvent(event, bid=blueprint["id"]):  # noqa: N802 (Qt naming)
            if event.button() == Qt.LeftButton:
                self.open_details(bid)

        card.mousePressEvent = mousePressEvent
        return card
