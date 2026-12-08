import runpy
import subprocess
from pathlib import Path

import pytest

from chat_local.updates import newest_release


def test_release_selection_ignores_other_projects_and_previews():
    releases = [
        {"tag_name": "openpersona-v0.2.0"},
        {"tag_name": "openpersona-v0.9.0"},
        {"tag_name": "openpersona-v0.10.0"},
        {"tag_name": "openpersona-v1.0.0", "prerelease": True},
        {"tag_name": "openpersona-v2.0.0", "draft": True},
        {"tag_name": "openpersona-v3.0.0-beta"},
        {"tag_name": "autoflow-v4.0.0"},
    ]
    assert newest_release(releases) == ("0.10.0", "openpersona-v0.10.0")
    assert newest_release([]) is None
    with pytest.raises(ValueError):
        newest_release({"message": "API rate limit exceeded"})


def test_failed_install_keeps_previous_shortcut_and_cleans_new_environment(tmp_path, monkeypatch):
    installer = runpy.run_path(str(Path(__file__).resolve().parents[1] / "instalar-linux.py"))
    entry = tmp_path / "applications" / "openpersona-ia.desktop"
    entry.parent.mkdir()
    entry.write_text("Atalho anterior", encoding="utf-8")

    def fail(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(subprocess, "run", fail)
    with (tmp_path / "install.log").open("wb") as log, pytest.raises(subprocess.CalledProcessError):
        installer["install"](tmp_path, tmp_path, log)
    assert entry.read_text(encoding="utf-8") == "Atalho anterior"
    assert list((tmp_path / "openpersona-ia" / "instalacoes").iterdir()) == []


def test_linux_install_copies_logo_and_assigns_it_to_shortcut(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[1]
    installer = runpy.run_path(str(source / "instalar-linux.py"))
    destination = tmp_path / "Área de aplicativos"

    def install_package(command, **kwargs):
        bin_dir = Path(command[0]).parent
        if "pip" in command:
            bin_dir.mkdir()
            (bin_dir / "openpersona-ia").touch()

    monkeypatch.setattr(subprocess, "run", install_package)
    with (tmp_path / "install.log").open("wb") as log:
        launcher = installer["install"](source, destination, log)

    icon = launcher.parent.parent / "openpersona-ia.png"
    entry = destination / "applications" / "openpersona-ia.desktop"
    assert icon.read_bytes() == (source / installer["APP_ICON"]).read_bytes()
    assert f"Icon={icon}" in entry.read_text(encoding="utf-8").splitlines()
