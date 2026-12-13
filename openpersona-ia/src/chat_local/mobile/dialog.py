from ipaddress import ip_address
from time import monotonic

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSpinBox, QVBoxLayout,
)
import qrcode

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.mobile.server import private_address


def private_interfaces(interfaces):
    flags = QNetworkInterface.InterfaceFlag
    kinds = QNetworkInterface.InterfaceType
    candidates = {}
    for interface in interfaces:
        if interface.flags() & (flags.IsUp | flags.IsRunning) != (flags.IsUp | flags.IsRunning):
            continue
        kind = interface.type()
        for entry in interface.addressEntries():
            address = entry.ip().toString()
            if not private_address(address):
                continue
            if ip_address(address).is_loopback:
                rank, label = 2, "Somente neste computador"
            elif kind in (kinds.Ethernet, kinds.Wifi):
                rank, label = 0, "Wi-Fi" if kind == kinds.Wifi else "Ethernet"
            else:
                rank, label = 1, interface.humanReadableName()
            candidate = (rank, address, label)
            candidates[address] = min(candidate, candidates.get(address, candidate))
    return [(address, label) for _, address, label in sorted(candidates.values())]


def qr_image(url):
    code = qrcode.QRCode(box_size=4, border=4)
    code.add_data(url)
    code.make()
    squares = code.get_matrix()
    step = max(3, 172 // len(squares))
    image = QPixmap(len(squares) * step, len(squares) * step)
    image.fill(QColor("white"))
    painter = QPainter(image)
    try:
        for y, row in enumerate(squares):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(x * step, y * step, step, step, QColor("black"))
    finally:
        painter.end()
    return image


class MobileDialog(ThemedDialog):
    def __init__(self, parent, mobile):
        super().__init__(parent)
        self.mobile = mobile
        self.setWindowTitle("OpenPersona Mobile")
        self.resize(625, 620)
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)
        self.interface = QComboBox()
        for address, label in private_interfaces(QNetworkInterface.allInterfaces()):
            self.interface.addItem(f"{address} · {tr(label)}", address)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(8765)
        self.host = QLineEdit()
        self.path_buttons = []
        self.host.setPlaceholderText(tr("Opcional. Use o nome presente no certificado."))
        form.addRow(tr("Interface de rede privada"), self.interface)
        form.addRow(tr("Porta"), self.port)
        form.addRow(tr("Nome de acesso HTTPS"), self.host)
        self.cert = self.path_row(form, "Certificado HTTPS")
        self.key = self.path_row(form, "Chave privada HTTPS")
        self.http = QCheckBox(tr("Permitir HTTP local sem criptografia"))
        form.addRow(self.http)
        self.explanation = QLabel(tr("Use um certificado confiável no celular. Ative HTTP somente em uma rede privada de confiança."))
        self.explanation.setWordWrap(True)
        form.addRow(self.explanation)
        self.config_widgets = (self.interface, self.port, self.host, self.cert, self.key, self.http, *self.path_buttons)
        if self.mobile.configuration:
            address, port, config = self.mobile.configuration
            index = self.interface.findData(address)
            if index >= 0:
                self.interface.setCurrentIndex(index)
            self.port.setValue(port)
            self.host.setText(config.get("hostname", ""))
            self.cert.setText(config.get("cert", ""))
            self.key.setText(config.get("key", ""))
            self.http.setChecked(bool(config.get("allow_http")))

        actions = QHBoxLayout()
        self.start = self.button("Iniciar servidor", self.start_server, actions)
        self.stop = self.button("Parar servidor", self.stop_server, actions)
        root.addLayout(actions)

        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        access = QHBoxLayout()
        self.address = QLineEdit()
        self.address.setReadOnly(True)
        access.addWidget(self.address, 1)
        self.copy = self.button("Copiar endereço", self.copy_address, access)
        root.addLayout(access)
        pair = QHBoxLayout()
        self.qr = QLabel()
        pair.addWidget(self.qr)
        pair_controls = QVBoxLayout()
        self.code = QLabel()
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pair_controls.addWidget(self.code)
        self.new = self.button("Gerar código temporário", self.generate, pair_controls)
        pair.addLayout(pair_controls, 1)
        root.addLayout(pair)

        self.count = QLabel()
        root.addWidget(self.count)
        self.devices = QListWidget()
        self.devices.setAccessibleName(tr("Sessões do OpenPersona Mobile"))
        self.devices.currentItemChanged.connect(self.update_actions)
        root.addWidget(self.devices, 1)
        session = QHBoxLayout()
        self.allow = self.button("Autorizar dispositivo", lambda: self.decide(True), session)
        self.deny = self.button("Recusar dispositivo", lambda: self.decide(False), session)
        self.revoke = self.button("Desconectar dispositivo", self.disconnect_device, session)
        root.addLayout(session)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        root.addWidget(close)

        self.timer = QTimer(self)
        self.timer.setInterval(650)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def button(self, label, callback, layout):
        button = QPushButton(tr(label))
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def path_row(self, form, label):
        row = QHBoxLayout()
        edit = QLineEdit()
        edit.setAccessibleName(tr(label))
        row.addWidget(edit, 1)

        def choose():
            path, _ = QFileDialog.getOpenFileName(self, tr(label), "", "PEM (*.pem *.crt *.key);;*")
            if path:
                edit.setText(path)

        self.path_buttons.append(self.button("Selecionar arquivo", choose, row))
        form.addRow(tr(label), row)
        return edit

    def start_server(self):
        cert, key = self.cert.text().strip(), self.key.text().strip()
        if not (cert and key):
            if not self.http.isChecked() or cert or key:
                QMessageBox.information(self, self.windowTitle(), tr("Informe o certificado HTTPS e sua chave privada."))
                return
            answer = QMessageBox.question(
                self, self.windowTitle(),
                tr("HTTP não criptografa mensagens nem credenciais. Iniciar nesta rede privada de confiança?"),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            self.mobile.start(self.interface.currentData(), self.port.value(), hostname=self.host.text(),
                              cert=cert, key=key, allow_http=self.http.isChecked())
        except (OSError, ValueError):
            QMessageBox.warning(self, self.windowTitle(),
                                tr("Não foi possível iniciar. Confira o endereço, a porta e os arquivos HTTPS."))
            return
        self.generate()
        self.refresh()

    def stop_server(self):
        self.mobile.stop()
        self.mobile.pairing_code = ""
        self.refresh()

    def generate(self):
        if self.mobile.server:
            self.mobile.pairing_code = self.mobile.server.router.auth.new_code()
            self.refresh()

    def copy_address(self):
        if self.address.text():
            QApplication.clipboard().setText(self.address.text())

    def refresh(self):
        server = self.mobile.server
        for widget in self.config_widgets:
            widget.setEnabled(server is None)
        self.start.setEnabled(server is None and self.interface.count() > 0)
        self.stop.setEnabled(server is not None)
        self.copy.setEnabled(server is not None)
        self.new.setEnabled(server is not None)
        if server is None:
            self.status.setText(tr("Servidor desativado."))
            self.address.clear()
            self.qr.clear()
            self.code.clear()
            self.devices.clear()
            self.count.clear()
            self.update_actions()
            return
        router = server.router
        self.status.setText(tr("Servidor HTTPS ativo.") if router.tls else tr("Servidor HTTP ativo. Tráfego sem criptografia."))
        if self.address.text() != router.origin:
            self.address.setText(router.origin)
            self.qr.setPixmap(qr_image(router.origin))
        auth = router.auth
        with auth.lock:
            seconds = max(0, int(auth.code_expires - monotonic())) if auth.code else 0
        code = getattr(self.mobile, "pairing_code", "")
        self.code.setText(tr("Código {code} · {seconds} s").format(code=code, seconds=seconds) if code and seconds
                          else tr("Gere um código para parear outro dispositivo."))
        pending, sessions = auth.devices()
        selected = self.devices.currentItem()
        previous = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        items = []
        for device in pending:
            if not device.approved:
                items.append((("pending", device.id), tr("Aguardando autorização · {name} · {address}").format(
                    name=device.name, address=device.address)))
        for device in sessions:
            items.append((("session", device.id), tr("Sessão autorizada · {name} · {address}").format(
                name=device.name, address=device.address)))
        current = [(self.devices.item(i).data(Qt.ItemDataRole.UserRole), self.devices.item(i).text())
                   for i in range(self.devices.count())]
        if current != items:
            self.devices.clear()
            for key, text in items:
                item = QListWidgetItem(text, self.devices)
                item.setData(Qt.ItemDataRole.UserRole, key)
                if key == previous:
                    self.devices.setCurrentItem(item)
            if self.devices.count() and self.devices.currentItem() is None:
                self.devices.setCurrentRow(0)
        active = sum(monotonic() - session.active < 60 for session in sessions)
        self.count.setText(tr("Dispositivos ativos: {active} · Sessões autorizadas: {total}").format(
            active=active, total=len(sessions)))
        self.update_actions()

    def selection(self):
        item = self.devices.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else (None, None)

    def update_actions(self, *_):
        kind, _ = self.selection()
        enabled = self.mobile.server is not None
        self.allow.setEnabled(enabled and kind == "pending")
        self.deny.setEnabled(enabled and kind == "pending")
        self.revoke.setEnabled(enabled and kind == "session")

    def decide(self, allow):
        kind, identity = self.selection()
        if kind == "pending" and self.mobile.server:
            if allow and QMessageBox.question(self, self.windowTitle(), tr(
                "Autorizar acesso às conversas e aos modelos deste computador?")) != QMessageBox.StandardButton.Yes:
                return
            self.mobile.server.router.auth.approve(identity, allow)
            self.refresh()

    def disconnect_device(self):
        kind, identity = self.selection()
        if kind == "session" and self.mobile.server:
            self.mobile.server.router.auth.revoke(identity)
            self.mobile.notify()
            self.refresh()
