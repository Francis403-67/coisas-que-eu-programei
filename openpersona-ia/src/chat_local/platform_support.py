"""OS-specific paths, speech preferences, and conversation shortcuts."""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths


WINDOWS_DEVICE_NAMES = {
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"),
}


def is_windows():
    return sys.platform == "win32"


def supports_desktop_tools():
    return is_windows() or sys.platform.startswith("linux")


def windows_app_icon():
    return Path(__file__).with_name("assets") / "openpersona-ia.ico"


def data_directory():
    if is_windows():
        local = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
        return (Path(local) if local else Path.home() / "AppData" / "Local") / "OPENpersona.ia"
    return Path.home() / ".local" / "share" / "chat-local"


def get_desktop_directory():
    desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if desktop and Path(desktop) != Path.home() and (is_windows() or Path(desktop).is_dir()):
        return Path(desktop)
    for name in ("Desktop", "Área de trabalho", "Area de trabalho"):
        candidate = Path.home() / name
        if candidate.is_dir():
            return candidate
    return Path(desktop) if desktop and Path(desktop) != Path.home() else Path.home() / "Desktop"


def speech_engine_order(engines):
    preferred = ("winrt", "sapi") if is_windows() else ()
    return [engine for engine in preferred if engine in engines] + [
        engine for engine in engines if engine != "mock" and engine not in preferred
    ]


def portable_filename(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", name).strip(" .")


def launch_arguments(chat_id):
    args = [] if getattr(sys, "frozen", False) else ["-m", "chat_local.app"]
    return [*args, "--chat-id", str(chat_id)]


def write_windows_shortcut(path, executable, args, *, icon=None):
    # Pass paths as data so spaces, Unicode, and quotes cannot change the script.
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:OPENPERSONA_LINK); "
        "$link.TargetPath = $env:OPENPERSONA_TARGET; "
        "$link.Arguments = $env:OPENPERSONA_ARGS; "
        "if ($env:OPENPERSONA_ICON) { $link.IconLocation = $env:OPENPERSONA_ICON }; "
        "$link.Save()"
    )
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    try:
        subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, "OPENPERSONA_LINK": str(path),
                 "OPENPERSONA_TARGET": str(executable),
                 "OPENPERSONA_ARGS": subprocess.list2cmdline(args),
                 "OPENPERSONA_ICON": f"{icon},0" if icon else ""},
            check=True, capture_output=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise OSError(str(exc)) from exc
    if not path.is_file():
        raise OSError(f"Windows Shell did not create {path}")


def windows_gui_executable():
    executable = Path(sys.executable)
    windowless = executable.with_name("pythonw.exe")
    return windowless if not getattr(sys, "frozen", False) and windowless.is_file() else executable


def write_windows_app_shortcut():
    desktop = get_desktop_directory()
    desktop.mkdir(parents=True, exist_ok=True)
    path = desktop / "OPENpersona.ia.lnk"
    args = [] if getattr(sys, "frozen", False) else ["-m", "chat_local.app"]
    write_windows_shortcut(path, windows_gui_executable(), args, icon=windows_app_icon())
    return path


def write_chat_shortcut(desktop, title, chat_id, icon_path=""):
    name = portable_filename(title) or f"OPENpersona-{chat_id}"
    executable = Path(sys.executable)
    args = launch_arguments(chat_id)
    desktop.mkdir(parents=True, exist_ok=True)
    if is_windows():
        if name.split(".", 1)[0].rstrip().upper() in WINDOWS_DEVICE_NAMES:
            name = f"OPENpersona-{name}"
        path = desktop / f"{name}.lnk"
        custom_icon = Path(icon_path)
        icon = custom_icon if custom_icon.suffix.lower() == ".ico" and custom_icon.is_file() else windows_app_icon()
        write_windows_shortcut(path, windows_gui_executable(), args, icon=icon)
        return path

    path = desktop / f"{name}.desktop"
    command = shlex.join([str(executable), *args])
    icon = f"Icon={icon_path}\n" if Path(icon_path).is_file() else ""
    label = title.replace("\n", " ").replace("\r", " ")
    path.write_text(
        "[Desktop Entry]\nType=Application\n"
        f"Name={label}\nExec={command}\n{icon}Terminal=false\nCategories=Utility;\n",
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | 0o111)
    return path
