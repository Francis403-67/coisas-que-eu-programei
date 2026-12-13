from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from chat_local import adaptive_dialog, adaptive_hardware, app as app_module
from chat_local.adaptive import (
    GIB, AdaptivePreferences, GraphicsAdapter, Hardware, ModelInfo, Snapshot,
    memory_budget, model_candidates, recommend, resolve_limits,
)
from chat_local.backup import create_backup, import_backup
from chat_local.database import Database
from chat_local.ollama import OllamaClient, OllamaError


def test_automatic_selects_modes_and_respects_model_context_and_custom_limits():
    strong = Hardware(ram_total=32 * GIB, ram_available=24 * GIB)
    small_gpu = GraphicsAdapter("GPU", total=4 * GIB, used=3 * GIB)
    medium = Hardware(ram_total=12 * GIB, ram_available=7 * GIB, gpus=(small_gpu,))
    preferences = AdaptivePreferences(True)
    models = {"local": ModelInfo(context=32768, completion=True)}
    assert recommend(preferences, Snapshot(strong, {"local": 2 * GIB}, models), "local").mode == "performance"
    assert recommend(preferences, Snapshot(medium, {"local": 2 * GIB}, models), "local").mode == "balanced"
    models["local"] = ModelInfo(context=2048, completion=True)
    result = recommend(AdaptivePreferences(True, "performance", 8192, 4096),
                       Snapshot(strong, {"local": 2 * GIB}, models), "local")
    assert (result.context, result.reply) == (2048, 512)


def test_cpu_only_and_integrated_graphics_do_not_double_count_shared_memory():
    base = Hardware(ram_total=8 * GIB, ram_available=5 * GIB)
    integrated = Hardware(ram_total=8 * GIB, ram_available=5 * GIB,
                          gpus=(GraphicsAdapter("Intel", total=0),))
    assert memory_budget(base) == memory_budget(integrated)
    result = recommend(AdaptivePreferences(True), Snapshot(integrated, {"local": GIB}), "local")
    assert result.mode in ("economy", "balanced")
    assert result.context <= 4096


def test_automatic_prefers_model_that_fits_dedicated_vram_on_low_core_cpu():
    hardware = Hardware(cores=2, ram_total=12 * GIB, ram_available=7 * GIB,
                        gpus=(GraphicsAdapter("GPU", total=8 * GIB, used=GIB),))
    snapshot = Snapshot(hardware, {"larger": 6 * GIB, "smaller": 2 * GIB})
    assert model_candidates(snapshot) == ["smaller", "larger"]
    assert recommend(AdaptivePreferences(True), snapshot, "smaller").context == 4096
    cpu_only = Snapshot(Hardware(cores=2, ram_total=24 * GIB, ram_available=20 * GIB), snapshot.sizes)
    assert model_candidates(cpu_only) == ["smaller", "larger"]


def test_insufficient_memory_recommends_smaller_completion_model():
    available = Hardware(ram_total=8 * GIB, ram_available=400 * 1024**2)
    snapshot = Snapshot(available, {"large": 4 * GIB, "embeddings": 100, "small": GIB},
                        {"embeddings": ModelInfo(completion=False)})
    result = recommend(AdaptivePreferences(True, "performance"), snapshot, "large")
    assert result.low_memory and result.context == 512
    assert model_candidates(snapshot) == ["small", "large"]


def test_probe_failure_keeps_installed_models_and_uses_conservative_limits(monkeypatch):
    def unavailable(*args):
        raise OSError

    monkeypatch.setattr(adaptive_hardware, "linux_memory", unavailable)
    monkeypatch.setattr(adaptive_hardware, "linux_gpus", unavailable)
    monkeypatch.setattr(adaptive_hardware.sys, "platform", "linux")
    hardware = adaptive_hardware.detect_hardware()
    assert hardware.ram_available is None and hardware.gpus == ()

    def no_ollama(*args):
        raise OllamaError

    monkeypatch.setattr(adaptive_dialog, "detect_hardware", unavailable)
    client = SimpleNamespace(list_model_details=no_ollama, model_info=no_ollama)
    snapshot = adaptive_dialog.read_snapshot(client, ("local",), "local", Snapshot(), True)
    assert snapshot.hardware == Hardware()
    assert snapshot.sizes == {"local": None}
    assert recommend(AdaptivePreferences(True), snapshot, "local").context == 1024


def test_model_metadata_prefers_the_text_architecture_over_vision_context():
    info = adaptive_dialog.parse_model_info({"capabilities": ["completion", "vision"], "model_info": {
        "general.architecture": "text",
        "text.context_length": 4096,
        "vision.context_length": 128,
    }})
    assert info == ModelInfo(4096, True)
    assert adaptive_dialog.parse_model_info({"capabilities": ["embedding"]}).completion is False


def test_preferences_persist_and_are_restored_from_backups(tmp_path):
    source_path = tmp_path / "source.sqlite"
    source = Database(source_path)
    settings = AdaptivePreferences(True, "balanced", 3072, 384)
    source.save_adaptive_preferences(settings)
    source.close()
    source = Database(source_path)
    target = Database(tmp_path / "target.sqlite")
    try:
        assert source.get_adaptive_preferences() == settings
        backup = create_backup(source)
        import_backup(target, backup, tmp_path / "assets")
        assert target.get_adaptive_preferences() == settings
        del backup["preferences"]["adaptive"]
        import_backup(target, backup, tmp_path / "assets")
        assert target.get_adaptive_preferences() == settings
    finally:
        source.close()
        target.close()


def test_light_mode_and_model_profile_keep_old_precedence_and_cap_adaptive():
    snapshot = Snapshot(Hardware(ram_total=32 * GIB, ram_available=25 * GIB), {"local": 2 * GIB})
    light = (True, 1024, 192)
    profile = (2048, 256)
    assert resolve_limits(AdaptivePreferences(), snapshot, "local", light, profile) == profile
    assert resolve_limits(AdaptivePreferences(), snapshot, "local", light, None) == (1024, 192)
    assert resolve_limits(AdaptivePreferences(True), snapshot, "local", light, profile) == (1024, 192)
    assert resolve_limits(AdaptivePreferences(), snapshot, "local", (False, 1024, 192), None) is None


@pytest.mark.skipif(not app_module.supports_desktop_tools(), reason="Adaptive desktop platforms")
def test_dialog_applies_preferences_only_when_idle_and_updates_chat_limits(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_module, "data_directory", lambda: tmp_path)
    monkeypatch.setattr(OllamaClient, "list_models", lambda _: ["local"])
    monkeypatch.setattr(adaptive_dialog.AdaptiveProbe, "refresh", lambda *args, **kwargs: None)
    window = app_module.MainWindow()
    try:
        window.adaptive_probe.snapshot = Snapshot(
            Hardware(ram_total=32 * GIB, ram_available=24 * GIB), {"local": 2 * GIB},
        )
        dialog = adaptive_dialog.AdaptiveDialog(window)
        dialog.enabled.setChecked(True)
        dialog.context.setValue(2048)
        dialog.reply.setValue(128)
        window.worker_thread = object()
        dialog.apply()
        assert not window.database.get_adaptive_preferences().enabled
        window.worker_thread = None
        dialog.apply()
        assert window.generation_limits("local") == (2048, 128)
        dialog.set_preferences(AdaptivePreferences())
        dialog.reject()
        assert window.database.get_adaptive_preferences().enabled
    finally:
        window.worker_thread = None
        window.close()
        window.deleteLater()
        app.processEvents()
