"""Feature checks use temporary data, generated geometry and synthetic transcripts."""

import base64
import hashlib
import io
import json
import struct
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog
from localvoice.config import AssistantConfig
from localvoice.input_bridge import FakeBridge
from localvoice.languages import local_command, named_sites
from localvoice.models import _download, install_brain, weather
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.ui.agent import manual_plan, parse_result, validate
from localvoice.ui.hologram import mesh
from localvoice.ui.lyrics import parse_lrc, progress
from localvoice.ui.main_window import MainWindow
from localvoice.ui.permission import review
from localvoice.ui.region import RegionPicker
from localvoice.ui.settings_dialog import SettingsDialog


@pytest.fixture
def win(tmp_path):
    app = QApplication.instance() or QApplication([])
    paths = AppPaths.from_root(tmp_path).ensure()
    cfg = AssistantConfig()
    cfg.messaging.enabled = False
    w = MainWindow(cfg, Storage(paths.db_path), paths)
    w.text_bridge = FakeBridge()
    yield w
    w.close()
    w.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.mark.parametrize(
    "request_text",
    [
        "पाँच मिनट का टाइमर लगाओ",
        "ஐந்து நிமிட டைமர் வை",
        "৫ মিনিট টাইমার",
        "۵ منٹ کا ٹائمر لگاؤ",
        "atur timer lima menit",
        "تایمر پنج دقیقه",
        "Поставь таймер на пять минут",
        "ఐదు నిమిషాల టైమర్ పెట్టు",
        "stelle einen Timer auf fünf Minuten",
        "règle un minuteur de cinq minutes",
        "pon un temporizador de cinco minutos",
        "iniciar temporizador de cinco minutos",
        "imposta un timer di cinque minuti",
    ],
)
def test_command_languages(request_text):
    assert local_command(request_text) == "timer 5 minutes"


def test_localized_routes(win):
    win.execute_text("Запиши Привет мир")
    assert win.storage.list_notes()[0].body == "Привет мир"
    win.execute_text("मेनू दिखाओ")
    assert win.overlay.deck.page == "Menu"
    assert local_command("agent: open Calculator then timer 5 minuti") == "agent: open Calculator then timer 5 minuti"
    assert local_command("add timer 10 minutes to my list") == "add timer 10 minutes to my list"
    assert local_command("timer 1 hour 30 minutes") == "timer 1 hour 30 minutes"
    assert local_command("buka kalkulator") == "open Calculator"
    assert local_command("नोट लिखो नमस्ते") == "note: नमस्ते"
    assert local_command("5 minutes left in the meeting") == "5 minutes left in the meeting"


def test_look_and_sites(win):
    d = SettingsDialog(win.config, win.paths, win)
    d.surface.setCurrentText("Glass")
    d.opacity.setValue(80)
    d.custom_color = "#F01625"
    d.shape.setCurrentText("Capsule")
    d.city.setText("Bengaluru")
    d.options["song_change"].setChecked(True)
    d.websites.setPlainText("calendar=https://example.org/calendar")
    d._save()
    cfg = AssistantConfig.load(win.paths.config_path)
    assert cfg.overlay.eye_color == "#F01625"
    assert cfg.overlay.song_change and cfg.overlay.city == "Bengaluru"
    assert cfg.overlay.surface == "Glass" and cfg.overlay.shape == "Capsule" and cfg.overlay.opacity == 80
    assert named_sites(cfg.overlay.websites) == {"calendar": "https://example.org/calendar"}
    assert not cfg.overlay.clipboard
    assert cfg.voice.replies == "Silent"
    assert not win.config.overlay.city


@pytest.mark.parametrize(
    "raw",
    [
        "bad=file:///tmp/bad",
        "bad=javascript:alert(1)",
        "foo=https://user@host",
        "empty",
        "=https://test.com",
    ],
)
def test_named_sites_reject_invalid_links(raw):
    with pytest.raises(ValueError):
        named_sites(raw)


def test_site_declined(win, monkeypatch):
    win.config.overlay.websites = "calendar=https://example.org/agenda"
    seen = []
    monkeypatch.setattr(win, "_confirm", lambda _, url, action: seen.append(url) or False)
    win.execute_text("open calendar")
    assert seen == ["https://example.org/agenda"]


def test_agent_validates_before_effects(win):
    with pytest.raises(ValueError):
        validate(
            [{"action": "todo", "value": "buy bread"}, {"action": "open", "value": "unknown"}],
            win.config.apps,
        )
    assert not win.storage.list_todos()
    with pytest.raises(ValueError):
        parse_result('[{"action":"shell","value":"something"}]', win.config.apps)
    with pytest.raises(ValueError):
        validate([{"action": "todo", "value": "step"}] * 9, win.config.apps)
    tasks = manual_plan(
        "Open Calculator then search maps then remind me to walk in 5 minutes", win.config.apps
    )
    assert [s.action for s in tasks] == ["open", "search", "remind"]
    assert tasks[0].target == "calculator" and tasks[1].target.startswith("https://www.google.com/")


def test_run_manual_agent(win):
    win.execute_text("agent: note: test plan then add tea to my list then timer 3 minutes")
    dialog = win.desktop.agent
    assert len(dialog.plan) == 3 and not win.storage.list_notes()
    dialog.start()
    for _ in range(3):
        dialog.next.stop()
        dialog.advance()
    assert not dialog.running
    assert win.storage.list_notes()[0].body == "test plan"
    assert win.storage.list_todos()[0].text == "tea"
    assert win.desktop.sessions[0].seconds == 180
    dialog.close()


def test_cancel_keeps_only_completed_steps(win):
    win.desktop.open_agent("note: first\ntodo: second")
    d = win.desktop.agent
    d.start()
    win._on_stop()
    assert not d.next.isActive()
    assert len(win.storage.list_notes()) == 1 and not win.storage.list_todos()
    assert not d.run_btn.isEnabled()


def test_ai_plan_requires_run(win):
    win.desktop.open_agent()
    d = win.desktop.agent
    d.receive(json.dumps([{"action": "timer", "value": "2 minutes"}]))
    assert d.run_btn.isEnabled() and not win.desktop.sessions
    d.prompt.setPlainText("changed")
    assert not d.run_btn.isEnabled()
    d.close()


def test_setup_selection_is_staged(win, tmp_path):
    d = SettingsDialog(win.config, win.paths, win)
    d.setup.kind = "brain"
    d.setup.ready("gemma3:4b")
    assert d.llm_model.text() == "gemma3:4b"
    assert d.llm_endpoint.text() == "http://127.0.0.1:11434/v1/chat/completions"
    d.setup.kind = "speech"
    d.setup.ready(str(tmp_path))
    assert d.stt_language.text() == "auto"
    assert not win.config.llm.endpoint and not win.config.stt.model_path
    d.reject()


def test_circle_excludes_pixels(win):
    test = QPixmap(200, 200)
    test.setDevicePixelRatio(2)
    test.fill(Qt.GlobalColor.red)
    picker = RegionPicker(test, QRect(0, 0, 100, 100))

    def event(x, y):
        return SimpleNamespace(position=lambda: QPointF(x, y), button=lambda: Qt.MouseButton.LeftButton)

    picker.mousePressEvent(event(50, 10))
    for point in [(90, 50), (50, 90), (10, 50)]:
        picker.mouseMoveEvent(event(*point))
    picker.mouseReleaseEvent(event(50, 10))
    assert picker.freehand
    img = QImage.fromData(base64.b64decode(picker.encoded().split(",")[1]))
    assert img.width() == 160 and img.height() == 160
    assert img.pixelColor(80, 80).name() == "#ff0000"
    assert img.pixelColor(2, 2).name() == "#141518"


def test_lyrics_sync_and_strip(win, tmp_path):
    file = tmp_path / "sample.lrc"
    file.write_text(
        "[offset:100]\n[00:01.10]<00:01.10>one <00:02.10>two\n[00:03.10]three", encoding="utf8"
    )
    cues = parse_lrc(file.read_text())
    assert cues[0].start == 1
    assert progress(cues[0], 2, 3) == pytest.approx(4 / 7)
    lyrics = win.overlay.deck.lyrics
    lyrics.load(file, ("track", "artist"))
    lyrics.sync(("track", "artist"), 1.5, False)
    assert lyrics.line.text == "one two"
    lyrics.toggle()
    assert lyrics.height() == 58
    lyrics.sync(("track", "artist"), 3.5, False)
    assert lyrics.line.text == "three"
    lyrics.sync(("next", "artist"), 0, True)
    assert not lyrics.isVisible() and not lyrics.timer.isActive()


def test_mesh_obj_and_stl(tmp_path):
    assert len(mesh()[1]) == 20
    obj = tmp_path / "triangle.obj"
    obj.write_text("v 0 0 0\nv 0 1 0\nv 1 0 0\nf -3 -2 -1\n", encoding="utf8")
    assert mesh(obj)[1] == [(0, 1, 2)]
    obj.write_text("v 0 0 0\nf 1 2 3\n", encoding="utf8")
    with pytest.raises(ValueError):
        mesh(obj)
    stl = tmp_path / "tri.stl"
    stl.write_bytes(b"\0" * 80 + struct.pack("<I12fH", 1, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0))
    assert mesh(stl)[1] == [(0, 1, 2)]


def test_weather_widget(win, monkeypatch):
    from localvoice import models

    def fake(url):
        if "geocoding" in url:
            return {"results": [{"latitude": 5, "longitude": 20}]}
        return {"current": {"temperature_2m": 15.7, "weather_code": 0}}

    monkeypatch.setattr(models, "read_json", fake)
    assert weather("Demo") == "16° Clear"
    deck = win.overlay.deck
    deck.config.widgets = ["Weather"]
    deck.weather = weather("Demo")
    deck.show_page("Widgets")
    assert "16° Clear" in deck.widgets[0][1].text()


def test_download_resume_and_verification(tmp_path, monkeypatch):
    from localvoice import models

    dest = tmp_path / "model.bin"
    final = b"abc123"
    part = tmp_path / "model.bin.part"
    part.write_bytes(b"abc")

    def get(req, timeout):
        assert req.headers["Range"] == "bytes=3-"
        stream = io.BytesIO(b"123")
        stream.status = 206
        stream.headers = {"Content-Range": "bytes 3-5/6"}
        stream.geturl = lambda: "https://example.org/file"
        return stream

    monkeypatch.setattr(models.urllib.request, "urlopen", get)
    _download(
        "https://example.org/file",
        dest,
        len(final),
        hashlib.sha256(final).hexdigest(),
        lambda _: None,
        threading.Event(),
    )
    assert dest.read_bytes() == final and not part.exists()
    part.write_bytes(b"abc")
    with pytest.raises(ValueError, match="verification"):
        _download(
            "https://example.org/file", dest, len(final), "incorrect", lambda _: None, threading.Event()
        )
    assert not part.exists() and dest.read_bytes() == final


def test_ollama_pull(monkeypatch):
    from localvoice import models

    def pull(req, timeout):
        assert req.full_url == "http://127.0.0.1:11434/api/pull"
        assert json.loads(req.data)["model"] == "qwen2.5:3b"
        return io.BytesIO(b'{"total":100,"completed":50}\n{"status":"success"}\n')

    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *a: SimpleNamespace(open=pull))
    seen = []
    assert install_brain("qwen2.5:3b", seen.append, threading.Event()) == "qwen2.5:3b"
    assert "50%" in seen[0]


def test_optional_permission_prompt_dismissal(win):
    assert review({"hook_event_name": "Other"}) == 0
    QTimer.singleShot(20, lambda: QApplication.activeModalWidget().reject())
    assert review({"hook_event_name": "PermissionRequest", "tool_name": "Demo", "tool_input": {}}) == 0


def test_shelf_copy_transform(win, tmp_path, monkeypatch):
    source = tmp_path / "sample.png"
    dest = tmp_path / "small.png"
    raster = QImage(40, 20, QImage.Format.Format_RGB32)
    raster.fill(Qt.GlobalColor.green)
    assert raster.save(str(source))
    win.overlay.deck.add_item(source)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(dest), ""))
    win.execute_text("make it smaller")
    assert QImage(str(dest)).width() == 20 and QImage(str(source)).width() == 40
    assert win.overlay.deck.shelf[0] == dest


def test_closing_during_startup_cancels_delayed_work(win, monkeypatch):
    from localvoice.ui.qt_utils import WeakShot

    callbacks = [
        WeakShot(win, method) for method in ("_check_reminders", "_scan_messages", "_start_recording")
    ]
    win.close()
    win.config.messaging.enabled = True

    def no_storage_access():
        raise AssertionError("Delayed callbacks must ignore closed resources")

    monkeypatch.setattr(win.storage, "due_reminders", no_storage_access)
    for callback in callbacks:
        callback()
    assert not win.recorder.active
