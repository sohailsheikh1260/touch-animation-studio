"""NVIDIA NIM (free endpoint) chat panel that writes script scene JSON.

Talks to the OpenAI-compatible NVIDIA endpoint
``https://integrate.api.nvidia.com/v1/chat/completions``. The system prompt
contains the app's real character/background IDs, so the JSON the model
writes can be saved and exported as a video straight away.

API key priority: `config.py` -> NVIDIA_API_KEY environment variable ->
NVIDIA_API_KEY line in `.env` -> `nvidia_api_key.txt` in the project root.
A key can also be pasted into the panel itself.
"""

import json
import os
import re
import urllib.error
import urllib.request

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import config
import database
from screens.theme import BG, MUTED, TEXT

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
# Verified against the key's own /v1/models list. NVIDIA retires/changes
# models often, so the panel falls back to the next entry automatically.
DEFAULT_MODEL = os.environ.get(
    "NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b"
)
MODEL_CHOICES = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3.5-bolt-e4b",
    "mistralai/mistral-large-4-1t-a52b",
    "minimaxai/minimax-m3.1-flash",
]
KEY_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "nvidia_api_key.txt",
)
MAX_CONTEXT_MESSAGES = 12
REQUEST_TIMEOUT = 60

SCENE_SCHEMA = """{
  "name": "Scene 1",
  "description": "short description of the scene",
  "start": 0,
  "end": 5,
  "character": [
    {
      "characterId": 1, "animation": "idle",
      "startX": 0, "startY": 0, "endX": 0, "endY": 0,
      "dialog": "Hello!", "speed": 1, "start": 0, "end": 5
    }
  ],
  "backgoundId": [
    {
      "backgoundId": 1,
      "startX": 0, "startY": 0, "endX": 0, "endY": 0,
      "speed": 1, "start": 0, "end": 5
    }
  ]
}"""

BASE_SYSTEM_PROMPT = (
    "You are the scene writer inside Touch Animation Studio, a PySide6 app "
    "that turns JSON scene descriptions into animated MP4 videos. "
    "The user may describe one scene, ask for an edit, or give a whole story. "
    "Reply with ONLY JSON - no markdown fences, no explanation, no prose.\n"
    "- One scene / one edit: reply with ONE scene object {...}.\n"
    "- A story needing several scenes: reply with a JSON ARRAY of scene "
    "objects, e.g. [ {...}, {...} ]. You may also use {\"scenes\": [...]}.\n\n"
    "Scene JSON schema (keep every key, use the exact key names):\n"
    f"{SCENE_SCHEMA}\n\n"
    "IMPORTANT - ASSET SELECTION:\n"
    "1. FIRST check 'RELEVANT CHARACTERS' and 'RELEVANT BACKGROUNDS' sections - "
    "these are semantic search matches for the user's query. Use these if they match.\n"
    "2. If no relevant match, check 'ALL AVAILABLE CHARACTERS' and 'ALL AVAILABLE BACKGROUNDS'.\n"
    "3. If a suitable character/background is NOT FOUND in either list, DO NOT invent IDs. "
    "Instead, reply with a special JSON object:\n"
    "   {\"missing_asset\": \"character\", \"description\": \"expected character description\"}\n"
    "   or\n"
    "   {\"missing_asset\": \"background\", \"description\": \"expected background description\"}\n"
    "   This tells the user to add the missing asset.\n\n"
    "Rules:\n"
    "- 'backgoundId' is the required (deliberately misspelled) background key.\n"
    "- 'character' and 'backgoundId' are always arrays, even when empty.\n"
    "- Every scene in an array must have a short, unique 'name'.\n"
    "- Keep the story timeline increasing: the next scene starts at or after "
    "the previous scene's 'end'.\n"
    "- For edit requests, reuse the exact existing scene names from the "
    "context below and include only the scenes that change.\n"
    "- Use ONLY characterId / backgoundId values from the catalog below.\n"
    "- 'animation' must be one of that character's listed animations, or 'idle'.\n"
    "- start/end are seconds on the timeline; end must be greater than start.\n"
    "- startX/startY/endX/endY are stage pixel positions (1280x720 by default).\n"
    "- 'dialog' becomes an on-screen subtitle during that character's range.\n"
    "- Keep descriptions short; never invent asset IDs."
)


def _from_env_file() -> str:
    """Optional NVIDIA_API_KEY line in the project's `.env` file."""
    env_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        ".env",
    )
    try:
        with open(env_path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("NVIDIA_API_KEY"):
                    value = line.split("=", 1)[1].strip().strip("'\"")
                    if value:
                        return value
    except Exception:
        pass
    return ""


def load_api_key() -> str:
    try:
        config_key = (config.NVIDIA_API_KEY or "").strip()
    except Exception:
        config_key = ""
    for key in (
        config_key,
        os.environ.get("NVIDIA_API_KEY", "").strip(),
        _from_env_file(),
    ):
        if key:
            return key
    try:
        if os.path.isfile(KEY_FILE):
            with open(KEY_FILE, encoding="utf-8") as handle:
                key = handle.read().strip()
            if key:
                return key
    except Exception:
        pass
    return ""


def save_api_key(key: str) -> None:
    with open(KEY_FILE, "w", encoding="utf-8") as handle:
        handle.write(key.strip())


def asset_catalog() -> dict:
    """Character/background IDs (and animation names) the model may use."""
    characters = []
    for row in database.list_characters():
        animations: list[str] = []
        try:
            animations.extend(
                item["name"]
                for item in database.list_character_ik_animations(row["id"])
            )
        except Exception:
            pass
        try:
            animations.extend(
                item["name"]
                for item in database.list_character_animations(row["id"])
            )
        except Exception:
            pass
        characters.append(
            {
                "id": row["id"],
                "name": row["name"],
                "animations": sorted(set(animations)),
            }
        )
    backgrounds = [
        {"id": row["id"], "name": row["name"]}
        for row in database.list_backgrounds()
    ]
    return {"characters": characters, "backgrounds": backgrounds}


def find_relevant_assets(user_query: str) -> dict:
    """Search for characters and backgrounds relevant to the user's query using simple text search."""
    if not user_query:
        return {"characters": [], "backgrounds": []}
    
    query_lower = user_query.lower()
    char_hits = []
    bg_hits = []
    
    # Simple text search in database
    for char in database.list_characters():
        searchable = " ".join([
            char["name"] or "",
            char["description"] or "",
            char["tags"] or "",
            char["category"] or "",
            char["gender"] or "",
            char["character_type"] or "",
        ]).lower()
        
        if any(word in searchable for word in query_lower.split() if len(word) > 2):
            char_hits.append({
                "id": char["id"],
                "name": char["name"],
                "description": char["description"] or "",
                "tags": char["tags"] or "",
                "category": char["category"] or "",
                "gender": char["gender"] or "",
                "character_type": char["character_type"] or "",
                "image_path": char["image_path"] or "",
                "similarity": 0.8,
            })
    
    for bg in database.list_backgrounds():
        searchable = " ".join([
            bg["name"] or "",
            bg["description"] or "",
            bg["tags"] or "",
            bg["category"] or "",
        ]).lower()
        
        if any(word in searchable for word in query_lower.split() if len(word) > 2):
            bg_hits.append({
                "id": bg["id"],
                "name": bg["name"],
                "description": bg["description"] or "",
                "tags": bg["tags"] or "",
                "category": bg["category"] or "",
                "image_path": bg["image_path"] or "",
                "similarity": 0.8,
            })
    
    return {
        "characters": char_hits[:5],
        "backgrounds": bg_hits[:5],
    }


def build_system_prompt(
    catalog: dict | None = None,
    scene: dict | None = None,
    scene_names: list[str] | None = None,
    user_query: str | None = None,
) -> str:
    parts = [BASE_SYSTEM_PROMPT]
    
    # If user provided a query, find relevant assets and prioritize them
    relevant_assets = None
    if user_query:
        relevant_assets = find_relevant_assets(user_query)
        if relevant_assets["characters"]:
            parts.append(
                "RELEVANT CHARACTERS (semantic search matches for your query):\n"
                + json.dumps(relevant_assets["characters"], ensure_ascii=False)
            )
        if relevant_assets["backgrounds"]:
            parts.append(
                "RELEVANT BACKGROUNDS (semantic search matches for your query):\n"
                + json.dumps(relevant_assets["backgrounds"], ensure_ascii=False)
            )
    
    if catalog is not None:
        parts.append(
            "ALL AVAILABLE CHARACTERS (use characterId from here):\n"
            + json.dumps(catalog.get("characters", []), ensure_ascii=False)
        )
        parts.append(
            "ALL AVAILABLE BACKGROUNDS (use backgoundId from here):\n"
            + json.dumps(catalog.get("backgrounds", []), ensure_ascii=False)
        )
    if scene_names:
        parts.append(
            "Existing scene names (use these exactly when editing): "
            + json.dumps(scene_names, ensure_ascii=False)
        )
    if scene is not None:
        parts.append("Scene being edited: " + json.dumps(scene, ensure_ascii=False))
    return "\n\n".join(parts)


def extract_json(text: str) -> dict | list | None:
    """Find the first JSON object/array in a reply (fences/prose allowed)."""
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char not in "{[":
            continue
        try:
            value, _ = decoder.raw_decode(cleaned[index:])
        except ValueError:
            continue
        if isinstance(value, (dict, list)):
            return value
    return None


def scene_list_from(data) -> list[dict] | None:
    """Normalize a single-scene object or a multi-scene reply into a list."""
    if isinstance(data, list):
        scenes = data
    elif isinstance(data, dict) and isinstance(data.get("scenes"), list):
        scenes = data["scenes"]
    else:
        return None
    if not scenes or not all(isinstance(item, dict) for item in scenes):
        return None
    return scenes


def _request_extras(model: str) -> dict:
    """Model-specific switches that keep the final answer out of reasoning."""
    lowered = model.lower()
    extras: dict = {}
    # `clear_thinking` is rejected by NVIDIA's GLM endpoint; reasoning_effort
    # is accepted by the MiniMax/Mistral endpoints and prevents empty answers.
    if "minimax" in lowered or "mistral" in lowered:
        extras["reasoning_effort"] = "low"
    return extras


def _short_error(message) -> str:
    return " ".join(str(message).split())[:180]


def _is_model_failure(message) -> bool:
    """True when the error is about the model itself, not the key/quota."""
    text = str(message).lower()
    if "http 410" in text:  # NVIDIA has retired the model (EOL).
        return True
    if "http 404" in text and ("model" in text or "not found" in text):
        return True
    if "http 400" in text and (
        "model" in text or "unsupported parameter" in text
    ):
        return True
    if "unexpected response" in text:
        return True
    return False


class NvidiaChatWorker(QThread):
    """Off-UI-thread request to NVIDIA's free OpenAI-compatible endpoint."""

    replied = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        api_key: str,
        model: str,
        messages: list[dict],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("nvidia-chat-worker")
        self._api_key = api_key
        self._model = model
        self._messages = messages

    def run(self) -> None:  # noqa: D102 (thread entry point)
        try:
            self.replied.emit(self._request())
        except Exception as exc:  # noqa: BLE001 (report any failure in-chat)
            self.failed.emit(str(exc))

    def _request(self) -> str:
        payload = {
            "model": self._model,
            "messages": self._messages,
            "temperature": 0.2,
            "max_tokens": 4096,
            "stream": False,
        }
        payload.update(_request_extras(self._model))
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            NVIDIA_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 (touch-animation studio)",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            except Exception:
                detail = ""
            raise RuntimeError(f"HTTP {exc.code}: {detail[:300]}") from exc
        try:
            return (result["choices"][0]["message"]["content"] or "").strip()
        except Exception as exc:  # unexpected response shape
            raise RuntimeError(f"Unexpected response: {str(result)[:300]}") from exc


class SceneChatPanel(QWidget):
    """Chat board: describe a scene -> JSON object -> JSON editor."""

    json_ready = Signal(object)
    scenes_ready = Signal(list)
    busy_changed = Signal(bool)
    user_query_submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(260)
        self.setStyleSheet(
            f"QWidget {{ background-color: {BG}; border: 1px solid #334155;"
            "  border-radius: 16px; }"
        )

        self._history: list[dict] = []
        self._worker: NvidiaChatWorker | None = None
        self._system_prompt = build_system_prompt()
        self._api_key_override = ""
        self._retry_models: list[str] = []
        self._retry_messages: list[dict] = []
        self._failed_models: set[str] = set()
        self._last_error = ""
        self._current_model = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title = QLabel("🤖  AI Scene Writer")
        title.setStyleSheet(
            f"color: {TEXT}; font-size: 15px; font-weight: bold;"
            " background-color: transparent; border: none;"
        )
        layout.addWidget(title)

        hint = QLabel(
            "NVIDIA NIM · story → multiple scenes, ya ek scene/edit.\n"
            "Retired/empty-reply models are skipped automatically."
        )
        hint.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # API key row
        key_row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("NVIDIA API key (nvapi-…)")
        self.key_edit.setStyleSheet(
            f"QLineEdit {{ background-color: #0f172a; color: {TEXT};"
            "  border: 1px solid #334155; border-radius: 6px;"
            "  padding: 4px 6px; font-size: 11px; }"
        )
        key_save = QPushButton("💾")
        key_save.setFixedSize(28, 24)
        key_save.setCursor(Qt.PointingHandCursor)
        key_save.setToolTip("Save NVIDIA API key")
        key_save.setStyleSheet(
            f"QPushButton {{ background-color: #334155; color: {TEXT};"
            "  border: none; border-radius: 6px; }"
        )
        key_save.clicked.connect(lambda: self._save_key(self.key_edit.text()))
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(key_save)
        layout.addLayout(key_row)

        if load_api_key():
            self.key_edit.setPlaceholderText("🔑 Key loaded — paste to replace")

        # Model row
        model_row = QHBoxLayout()
        model_label = QLabel("Model")
        model_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(MODEL_CHOICES)
        self.model_combo.setCurrentText(DEFAULT_MODEL)
        self.model_combo.setStyleSheet(
            f"QComboBox {{ background-color: #0f172a; color: {TEXT};"
            "  border: 1px solid #334155; border-radius: 6px;"
            "  padding: 2px 4px; font-size: 11px; }"
        )
        model_row.addWidget(model_label)
        model_row.addWidget(self.model_combo, 1)
        layout.addLayout(model_row)

        # Conversation log
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.log.setStyleSheet(
            f"QPlainTextEdit {{ background-color: #0f172a; color: {TEXT};"
            "  border: 1px solid #334155; border-radius: 8px;"
            "  padding: 6px; font-size: 12px; }"
        )
        self.log.setPlaceholderText(
            "💬 Poori story likho (AI multiple scenes banayega), ya ek scene "
            "describe karo.\n\n"
            "Free key: https://build.nvidia.com/settings/api-keys"
        )
        layout.addWidget(self.log, 1)

        # Input row
        input_row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Story likho ya scene describe karo…")
        self.input.setStyleSheet(
            f"QLineEdit {{ background-color: #0f172a; color: {TEXT};"
            "  border: 1px solid #334155; border-radius: 6px;"
            "  padding: 5px 8px; font-size: 12px; }"
        )
        self.input.returnPressed.connect(self._on_send)
        self.send_btn = QPushButton("➤")
        self.send_btn.setFixedSize(30, 26)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setToolTip("Generate scene JSON")
        self.send_btn.setStyleSheet(
            "QPushButton { background-color: #1d4ed8; color: #e2e8f0;"
            "  border: none; border-radius: 6px; }"
            "QPushButton:disabled { background-color: #334155; color: #64748b; }"
        )
        self.send_btn.clicked.connect(self._on_send)
        self.clear_btn = QPushButton("🧹")
        self.clear_btn.setFixedSize(30, 26)
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.setToolTip("Clear conversation")
        self.clear_btn.setStyleSheet(
            "QPushButton { background-color: #334155; color: #e2e8f0;"
            "  border: none; border-radius: 6px; }"
        )
        self.clear_btn.clicked.connect(self._clear_chat)
        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(self.clear_btn)
        layout.addLayout(input_row)

    def notify(self, text: str) -> None:
        """Public way for the screen to report a saved scene in the chat log."""
        self._append(text)

    # ------------------------------------------------------------ context
    def set_context(
        self,
        catalog: dict | None = None,
        scene: dict | None = None,
        scene_names: list[str] | None = None,
        user_query: str | None = None,
    ) -> None:
        """Refresh the asset catalog / current scenes used in the prompt."""
        self._last_user_query = user_query
        self._system_prompt = build_system_prompt(catalog, scene, scene_names, user_query)

    # ------------------------------------------------------------ actions
    def _current_api_key(self) -> str:
        """A key pasted in this panel wins over config/env/file values."""
        return self._api_key_override or load_api_key()

    def _on_send(self) -> None:
        text = self.input.text().strip()
        if not text or self._worker is not None:
            return
        api_key = self._current_api_key()
        if not api_key:
            self._append("⚠️ Paste your free NVIDIA API key above first.")
            self._append("Get one at https://build.nvidia.com/settings/api-keys")
            return

        # Emit user query for semantic search context update
        self.user_query_submitted.emit(text)

        self._append("🧑 " + text)
        self.input.clear()
        self._history.append({"role": "user", "content": text})

        selected = self.model_combo.currentText().strip() or DEFAULT_MODEL
        self._retry_models = [selected] + [
            model for model in MODEL_CHOICES if model != selected
        ]
        self._retry_messages = [{"role": "system", "content": self._system_prompt}] + [
            {"role": item["role"], "content": item["content"]}
            for item in self._history[-MAX_CONTEXT_MESSAGES:]
        ]
        self._failed_models = set()
        self._last_error = ""
        self.send_btn.setEnabled(False)
        self.busy_changed.emit(True)
        self._start_next_worker(api_key)

    def _start_next_worker(self, api_key: str, note: str = "") -> None:
        """Try the selected model, then other free models if it is unusable."""
        while self._retry_models:
            model = self._retry_models.pop(0)
            if model in self._failed_models:
                continue
            if note:
                self._append("⚠️ " + note)
                self._append(f"↻ Trying {model}…")
                note = ""
            self._current_model = model
            worker = NvidiaChatWorker(
                api_key, model, list(self._retry_messages), self
            )
            worker.replied.connect(lambda text, m=model: self._on_reply(text, m))
            worker.failed.connect(
                lambda message, m=model: self._on_failed(message, m)
            )
            self._worker = worker
            worker.start()
            return

        self._finish_request()
        self._append(
            "⚠️ No working NVIDIA model left. Last error: "
            + (_short_error(self._last_error) or "unknown")
        )

    def _on_reply(self, text: str, model: str) -> None:
        self._release_worker()
        text = (text or "").strip()
        if not text:
            self._failed_models.add(model)
            self._last_error = f"{model}: empty reply"
            self._append(f"⚠️ {model} returned an empty reply.")
            self._start_next_worker(self._current_api_key(), "empty reply")
            return

        data = extract_json(text)
        scenes = scene_list_from(data)
        if data is None or (scenes is None and not isinstance(data, dict)):
            self._failed_models.add(model)
            self._last_error = f"{model}: no usable JSON in reply"
            shown = text if len(text) <= 800 else text[:800] + "…"
            self._append("🤖 " + shown)
            self._append(f"⚠️ {model} did not return usable scene JSON.")
            self._start_next_worker(self._current_api_key(), "no usable JSON")
            return

        self._history.append({"role": "assistant", "content": text})
        self._append("🤖 " + text)
        # Remember the model that actually worked for the next message.
        self.model_combo.setCurrentText(model)
        self._finish_request()
        if scenes is not None:
            self.scenes_ready.emit(scenes)
            self._append(f"✅ {len(scenes)} scenes DB me save ho gaye.")
        else:
            self.json_ready.emit(data)
            self._append("✅ Scene DB me save ho gaya.")

    def _on_failed(self, message: str, model: str) -> None:
        self._release_worker()
        self._last_error = message
        if _is_model_failure(message):
            self._failed_models.add(model)
            self._append(f"⚠️ {model} unavailable: {_short_error(message)}")
            self._start_next_worker(self._current_api_key(), f"{model} unavailable")
            return
        self._append(f"⚠️ NVIDIA error: {_short_error(message)}")
        self._finish_request()

    def _release_worker(self) -> None:
        worker = self._worker
        if worker is None:
            return
        self._worker = None
        try:
            worker.replied.disconnect()
            worker.failed.disconnect()
        except Exception:
            pass
        worker.deleteLater()

    def _finish_request(self) -> None:
        self._release_worker()
        self._retry_models = []
        self._retry_messages = []
        self._last_error = ""
        self.send_btn.setEnabled(True)
        self.busy_changed.emit(False)

    def _clear_chat(self) -> None:
        self._history.clear()
        self.log.clear()
        self._append("💬 Conversation cleared. Describe your scene…")

    def stop(self) -> None:
        """Best-effort cleanup when the app closes."""
        if self._worker is not None:
            self._worker.requestInterruption()

    # --------------------------------------------------------------- key
    def _save_key(self, key: str) -> None:
        key = key.strip()
        if not key:
            self._append("⚠️ Key is empty — nothing saved.")
            return
        try:
            save_api_key(key)
        except Exception as exc:  # noqa: BLE001
            self._append(f"⚠️ Could not save key: {exc}")
            return
        self._api_key_override = key
        self.key_edit.clear()
        self.key_edit.setPlaceholderText("🔑 Key loaded — paste to replace")
        self._append("🔑 NVIDIA API key saved.")

    def _append(self, text: str) -> None:
        self.log.appendPlainText(text)
        scroll = self.log.verticalScrollBar()
        scroll.setValue(scroll.maximum())
