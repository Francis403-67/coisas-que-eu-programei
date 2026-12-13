import json
import sqlite3
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QTextEdit, QToolButton, QWidget

from chat_local.i18n import tr
from chat_local.export import attachment_display_name


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def remove_unreferenced_images(database, directory, removed, pending):
    if not removed:
        return
    candidates = set()
    try:
        root = directory.resolve()
        for group in removed:
            for entry in json.loads(group):
                path = Path(entry)
                resolved = path.resolve()
                if resolved.is_relative_to(root) and not path.is_symlink():
                    candidates.add(resolved)
        if not candidates:
            return
        db = database.connection
        with db:
            # Block new database references until cleanup is finished.
            db.execute("BEGIN IMMEDIATE")
            protected = set(pending)
            for (group,) in db.execute("SELECT image_paths FROM messages WHERE image_paths != '[]'"):
                paths = json.loads(group)
                if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
                    return
                protected.update(paths)
            protected.update(row[0] for row in db.execute("SELECT icon_path FROM chats WHERE icon_path != ''"))
            protected.update(entry["settings"].get("icon_path", "") for entry in database.list_persona_templates())
            protected.add(database.get_appearance_settings()["background_image"])
            candidates.difference_update(Path(entry).resolve() for entry in protected if entry)
            for path in candidates:
                if path.is_file():
                    path.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError, RuntimeError, AttributeError, sqlite3.Error):
        # Leaving an orphan is safer than unlinking an asset with an unreadable reference.
        return


class MessageComposer(QTextEdit):
    image_files_added = Signal(list)
    clipboard_image_added = Signal(QImage)

    @staticmethod
    def image_files(source) -> list[str]:
        return [
            url.toLocalFile()
            for url in source.urls()
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_SUFFIXES
        ]

    def canInsertFromMimeData(self, source):
        return bool(source.hasImage() or self.image_files(source) or super().canInsertFromMimeData(source))

    def insertFromMimeData(self, source):
        paths = self.image_files(source)
        if paths:
            self.image_files_added.emit(paths)
            return
        if source.hasImage():
            image = source.imageData()
            if isinstance(image, QPixmap):
                image = image.toImage()
            if isinstance(image, QImage) and not image.isNull():
                self.clipboard_image_added.emit(image)
                return
        super().insertFromMimeData(source)

    def dragEnterEvent(self, event):
        self.accept_image_drop(event, super().dragEnterEvent)

    def dragMoveEvent(self, event):
        self.accept_image_drop(event, super().dragMoveEvent)

    def dropEvent(self, event):
        source = event.mimeData()
        if not (source.hasImage() or self.image_files(source)):
            super().dropEvent(event)
        elif self.accept_image_copy(event):
            self.insertFromMimeData(source)

    def accept_image_drop(self, event, fallback):
        source = event.mimeData()
        if source.hasImage() or self.image_files(source):
            self.accept_image_copy(event)
        else:
            fallback(event)

    @staticmethod
    def accept_image_copy(event) -> bool:
        if event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            return True
        event.ignore()
        return False


class AttachmentPreview(QScrollArea):
    remove_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(66)
        container = QWidget()
        self.items = QHBoxLayout(container)
        self.items.setContentsMargins(4, 2, 4, 2)
        self.items.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.setWidget(container)
        self.hide()

    def set_paths(self, paths: list[str]):
        while self.items.count():
            self.items.takeAt(0).widget().deleteLater()
        for path in paths:
            name = attachment_display_name(path)
            chip = QWidget()
            chip.setToolTip(name)
            layout = QHBoxLayout(chip)
            layout.setContentsMargins(2, 0, 4, 0)
            thumb = QLabel()
            reader = QImageReader(path)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(QSize(44, 44), Qt.AspectRatioMode.KeepAspectRatio))
            pixmap = QPixmap.fromImage(reader.read())
            if pixmap.isNull():
                thumb.setText(tr("Imagem"))
            else:
                thumb.setPixmap(pixmap)
            thumb.setAccessibleName(name)
            remove = QToolButton()
            remove.setText("×")
            remove.setToolTip(f"Remover {name}")
            remove.setAccessibleName(f"Remover {name}")
            remove.clicked.connect(lambda checked=False, item=path: self.remove_requested.emit(item))
            layout.addWidget(thumb)
            layout.addWidget(remove)
            self.items.addWidget(chip)
        self.setVisible(bool(paths))
