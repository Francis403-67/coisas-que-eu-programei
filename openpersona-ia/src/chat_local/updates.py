import json
import re
from importlib.metadata import PackageNotFoundError, version

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr


REPOSITORY = "Francis403-67/coisas-que-eu-programei"
PROJECT_URL = f"https://github.com/{REPOSITORY}"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
VERSION_PATTERN = r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}"
RELEASE_TAG = re.compile(rf"openpersona-v({VERSION_PATTERN})")


def version_parts(value):
    return tuple(int(part) for part in value.split("."))


def newest_release(data):
    if not isinstance(data, list):
        raise ValueError("Expected a list of releases")
    releases = []
    for release in data:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = release.get("tag_name")
        match = RELEASE_TAG.fullmatch(tag) if isinstance(tag, str) else None
        if match:
            releases.append((match[1], tag))
    return max(releases, key=lambda release: version_parts(release[0]), default=None)


class UpdateDialog(ThemedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Atualizações"))
        self.resize(470, 205)
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.release_tag = None
        try:
            self.installed = version("openpersona-ia")
        except PackageNotFoundError:
            self.installed = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Versão instalada · {version}").format(
            version=self.installed or tr("Indisponível"),
        )))
        self.status = QLabel(tr("Verifique se há uma versão oficial no GitHub."))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status, 1)
        controls = QHBoxLayout()
        self.check = QPushButton(tr("Verificar agora"))
        self.check.setProperty("primaryAction", True)
        self.check.clicked.connect(self.check_updates)
        controls.addWidget(self.check)
        self.release = QPushButton(tr("Abrir versão no GitHub"))
        self.release.clicked.connect(self.open_release)
        self.release.hide()
        controls.addWidget(self.release)
        commits = QPushButton(tr("Ver mudanças na main"))
        commits.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"{PROJECT_URL}/commits/main/openpersona-ia")))
        controls.addWidget(commits)
        layout.addLayout(controls)

    def check_updates(self):
        if self.reply is not None:
            return
        self.release.hide()
        self.check.setEnabled(False)
        self.status.setText(tr("Consultando o GitHub…"))
        request = QNetworkRequest(QUrl(RELEASES_URL))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(10000)
        self.reply = self.network.get(request)
        self.reply.finished.connect(self.show_result)

    def show_result(self):
        reply, self.reply = self.reply, None
        self.check.setEnabled(True)
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError("Request failed")
            result = newest_release(json.loads(bytes(reply.readAll())))
        except (ValueError, UnicodeError):
            self.status.setText(tr("Não foi possível consultar o GitHub. Tente novamente."))
            return
        finally:
            reply.deleteLater()

        if result is None:
            self.status.setText(tr("Ainda não há versões oficiais publicadas para o OPENpersona.ia."))
            return

        available, self.release_tag = result
        if self.installed is None or not re.fullmatch(VERSION_PATTERN, self.installed):
            label = tr("Versão publicada · {version}")
        elif version_parts(available) > version_parts(self.installed):
            label = tr("Nova versão disponível · {version}")
        else:
            label = tr("Você já tem a versão mais recente. Versão publicada · {version}")
        self.status.setText(label.format(version=available))
        self.release.show()

    def open_release(self):
        if self.release_tag:
            QDesktopServices.openUrl(QUrl(f"{PROJECT_URL}/releases/tag/{self.release_tag}"))
