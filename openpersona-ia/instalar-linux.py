#!/usr/bin/env python3
"""Install OPENpersona.ia for the current Linux user."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


TITLE = "Instalar OPENpersona.ia"
SOURCE = Path(__file__).resolve().parent
APP_ICON = Path("packaging/openpersona-ia.png")


def data_home():
    configured = Path(os.environ.get("XDG_DATA_HOME", ""))
    return configured if configured.is_absolute() else Path.home() / ".local" / "share"


def desktop_command(path):
    # Desktop Entry values have two levels of escaping, followed by field codes.
    quoted = "".join("\\" + c if c in '\\"$`' else c for c in str(path))
    return '"' + quoted.replace("\\", "\\\\").replace("%", "%%") + '"'


def write_app_shortcut(destination, launcher, icon):
    entry = destination / "applications" / "openpersona-ia.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    icon_value = str(icon).translate(str.maketrans({"\\": r"\\", "\n": r"\n", "\r": r"\r", "\t": r"\t"}))
    staged_entry = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=entry.parent, delete=False) as file:
            staged_entry = Path(file.name)
            file.write(
                "[Desktop Entry]\nType=Application\nName=OPENpersona.ia\n"
                f"Exec={desktop_command(launcher)}\nIcon={icon_value}\n"
                "Terminal=false\nCategories=Utility;\n"
            )
        staged_entry.chmod(0o644)
        staged_entry.replace(entry)
    finally:
        if staged_entry is not None:
            staged_entry.unlink(missing_ok=True)
    return entry


def install(source, destination, log):
    versions = destination / "openpersona-ia" / "instalacoes"
    versions.mkdir(parents=True, exist_ok=True)
    environment = Path(tempfile.mkdtemp(prefix="app-", dir=versions))
    launcher = environment / "bin" / "openpersona-ia"
    try:
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True, stdout=log, stderr=subprocess.STDOUT)
        subprocess.run(
            [str(environment / "bin" / "python"), "-m", "pip", "install", "--disable-pip-version-check", str(source)],
            check=True, stdout=log, stderr=subprocess.STDOUT,
        )
        if not launcher.is_file():
            raise OSError("O ambiente não gerou o iniciador do aplicativo.")
        icon = environment / APP_ICON.name
        shutil.copyfile(source / APP_ICON, icon)
        write_app_shortcut(destination, launcher, icon)
    except BaseException:
        shutil.rmtree(environment, ignore_errors=True)
        raise
    return launcher


class InstallerDialogs:
    def __init__(self, backend):
        self.backend = backend

    def confirm(self, message, action, dismiss):
        if self.backend == "kdialog":
            options = ["--yes-label", action, "--no-label", dismiss, "--yesno", message]
        else:
            options = ["--question", "--ok-label", action, "--cancel-label", dismiss, "--text", message]
        return subprocess.run([self.backend, "--title", TITLE, *options]).returncode == 0

    def error(self, message, details=""):
        if self.backend == "kdialog":
            options = ["--detailederror", message, details] if details else ["--error", message]
        else:
            options = ["--error", "--text", message + ("\n\n" + details if details else ""), "--no-markup"]
        subprocess.run([self.backend, "--title", TITLE, *options], check=False)

    def progress(self):
        message = "Preparando o ambiente Python e instalando o aplicativo. Isso pode levar alguns minutos."
        if self.backend == "zenity":
            dialog = subprocess.Popen(
                [self.backend, "--title", TITLE, "--progress", "--pulsate", "--auto-close",
                 "--no-cancel", "--text", message],
                stdin=subprocess.PIPE,
            )

            def close():
                dialog.communicate(b"100\n")
            return close

        if not shutil.which("gdbus"):
            return lambda: None
        result = subprocess.run(
            [self.backend, "--title", TITLE, "--progressbar", message, "0"],
            capture_output=True, text=True, check=False,
        )
        address = result.stdout.strip().split()
        if result.returncode or len(address) != 2:
            return lambda: None

        def close():
            subprocess.run(
                ["gdbus", "call", "--session", "--dest", address[0], "--object-path", address[1],
                 "--method", "org.kde.kdialog.ProgressDialog.close"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )
        return close


def main():
    if sys.platform != "linux":
        print("Este instalador é para Linux.", file=sys.stderr)
        return 1
    preferred = ("zenity", "kdialog")
    if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        preferred = tuple(reversed(preferred))
    backend = next((name for name in preferred if shutil.which(name)), None)
    if backend is None:
        print("Instale Zenity ou KDialog para abrir o instalador gráfico.", file=sys.stderr)
        return 1
    gui = InstallerDialogs(backend)
    if sys.version_info < (3, 10) or not (SOURCE / "pyproject.toml").is_file():
        gui.error("Use Python 3.10 ou mais recente e mantenha o instalador na pasta extraída do OPENpersona.ia.")
        return 1
    destination = data_home()
    if not gui.confirm(
        "Instalar o OPENpersona.ia para sua conta e adicionar um atalho ao menu de aplicativos?\n\n"
        "A instalação usa a internet para baixar dependências. O Ollama é instalado separadamente.",
        "Instalar", "Cancelar",
    ):
        return 0
    close_progress = gui.progress()
    failure = ""
    with tempfile.TemporaryFile(mode="w+b") as log:
        try:
            launcher = install(SOURCE, destination, log)
        except (OSError, subprocess.CalledProcessError) as exc:
            log.seek(max(0, log.seek(0, os.SEEK_END) - 2500))
            failure = f"{exc}\n{log.read().decode('utf-8', errors='replace')}"
        finally:
            close_progress()
    if failure:
        gui.error("A instalação falhou. Verifique a conexão, o espaço em disco e o suporte a venv do Python.", failure)
        return 1
    if gui.confirm("Instalação concluída. Abrir o OPENpersona.ia agora?", "Abrir", "Fechar"):
        subprocess.Popen([str(launcher)], start_new_session=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
