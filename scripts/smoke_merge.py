import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import database
database.DB_PATH = Path(tempfile.mkdtemp()) / "merge.db"
database.init_db()
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)
from screens.project.project_screen import ProjectScreen
screen = ProjectScreen(lambda: None)
project = database.create_project("Merge")
screen.show_details(project["id"])
editor = screen.editor
bg = database.create_background("Sky")
editor._on_add_asset_to_timeline("background", bg["id"])
clip = editor._selected_scene_clip() or editor.timeline.scene_clips[0]
editor.timeline.selected_uid = clip.uid
editor._sync_character_tools(clip)
clip.x_offset = 10.0
clip.y_offset = 20.0
clip.zoom_start = 1.25
editor.left_sidebar.tools_tab._on_merge_clicked()
assert clip.x_end == 10.0, clip.x_end
assert clip.y_end == 20.0, clip.y_end
assert abs(clip.zoom_end - 1.25) < 1e-9, clip.zoom_end
print("ALL OK")