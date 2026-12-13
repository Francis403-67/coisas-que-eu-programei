from threading import Thread
from time import monotonic

from PySide6.QtCore import QObject, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QLabel, QPlainTextEdit, QSpinBox, QVBoxLayout,
)

from chat_local.adaptive import (
    GIB, AdaptivePreferences, ModelInfo, Snapshot, model_candidates, recommend, resolve_limits,
)
from chat_local.adaptive_hardware import detect_hardware
from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr
from chat_local.ollama import OllamaError


MODE_LABELS = {"auto": "Automático", "economy": "Econômico",
               "balanced": "Equilibrado", "performance": "Desempenho"}


def parse_model_info(details):
    model_info = details.get("model_info")
    model_info = model_info if isinstance(model_info, dict) else {}
    architecture = model_info.get("general.architecture")
    context = model_info.get(f"{architecture}.context_length")
    if type(context) is not int or context <= 0:
        lengths = [value for key, value in model_info.items() if key.endswith(".context_length")
                   and type(value) is int and value > 0]
        context = lengths[0] if len(lengths) == 1 else None
    capabilities = details.get("capabilities")
    completion = "completion" in capabilities if isinstance(capabilities, list) and capabilities else None
    return ModelInfo(context, completion)


def read_snapshot(client, installed, selected, previous, refresh_hardware):
    hardware, sizes = previous.hardware, previous.sizes.copy()
    models = previous.models.copy()
    if refresh_hardware:
        try:
            hardware = detect_hardware()
        except (OSError, ValueError, RuntimeError):
            hardware = Snapshot().hardware
        try:
            sizes = {
                name: size if type(size) is int and size > 0 else None
                for name, size in client.list_model_details()
                if isinstance(name, str) and name
            }
        except (OllamaError, AttributeError):
            sizes = {name: sizes.get(name) for name in installed}
        models = {name: info for name, info in models.items() if name in sizes}
    for name in model_candidates(Snapshot(hardware, sizes, models), selected)[:3]:
        if name not in models:
            try:
                models[name] = parse_model_info(client.model_info(name))
            except (OllamaError, AttributeError):
                break
        if models[name].completion is not False:
            break
    if selected and selected not in models:
        try:
            models[selected] = parse_model_info(client.model_info(selected))
        except (OllamaError, AttributeError):
            models[selected] = ModelInfo()
    return Snapshot(hardware, sizes, models)


class ProbeSignals(QObject):
    finished = Signal(object)


def run_probe(client, installed, selected, previous, refresh_hardware, signals):
    try:
        snapshot = read_snapshot(client, installed, selected, previous, refresh_hardware)
    except Exception:
        # Unexpected driver or platform failures must leave generation usable.
        snapshot = Snapshot(sizes={name: None for name in installed})
    signals.finished.emit(snapshot)


class AdaptiveProbe(QObject):
    updated = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.snapshot = Snapshot()
        self.signals = ProbeSignals()
        self.signals.finished.connect(self.complete)
        self.busy = False
        self.last_scan = None
        self.pending = None
        self.scanning_hardware = False

    def generation_snapshot(self):
        if self.scanning_hardware:
            return Snapshot(sizes=self.snapshot.sizes, models=self.snapshot.models)
        return self.snapshot

    def refresh(self, model="", *, force=False):
        if self.busy:
            self.pending = model
            return
        stale = force or self.last_scan is None or monotonic() - self.last_scan >= 60
        if not stale and (not model or model in self.snapshot.models):
            return
        if stale:
            self.last_scan = monotonic()
        self.scanning_hardware = stale
        self.busy = True
        parent = self.parent()
        Thread(target=run_probe, args=(parent.ollama, tuple(parent.installed_models), model,
                                     self.snapshot, stale, self.signals), daemon=True).start()

    def complete(self, snapshot):
        self.snapshot = snapshot
        self.busy = False
        self.scanning_hardware = False
        self.updated.emit()
        model, self.pending = self.pending, None
        if model:
            self.refresh(model)


def format_bytes(value):
    return tr("Indisponível") if value is None else f"{value / GIB:.2f} GiB"


def details(total, available, used=None):
    if used is None and total is not None and available is not None:
        used = max(0, total - available)
    return tr("{used} em uso · {available} livres · {total} no total").format(
        used=format_bytes(used), available=format_bytes(available), total=format_bytes(total),
    )


class AdaptiveDialog(ThemedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("OpenPersona Adaptive")
        self.resize(645, 430)
        self.probe = parent.adaptive_probe
        self.initial_model = parent.model_combo.currentText()

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.system = self.add_label(form, "Sistema operacional")
        self.cpu = self.add_label(form, "Processador")
        self.ram = self.add_label(form, "Memória RAM")
        self.gpu = QPlainTextEdit()
        self.gpu.setAccessibleName(tr("Placas de vídeo e VRAM"))
        self.gpu.setReadOnly(True)
        self.gpu.setFixedHeight(84)
        form.addRow(tr("Placas de vídeo e VRAM"), self.gpu)
        self.model = QComboBox()
        self.model.setAccessibleName(tr("Modelos instalados"))
        form.addRow(tr("Modelos instalados"), self.model)
        self.recommended_model = self.add_label(form, "Modelo recomendado")
        self.enabled = QCheckBox(tr("Ativar OpenPersona Adaptive"))
        form.addRow(self.enabled)
        self.mode = QComboBox()
        self.mode.setAccessibleName(tr("Modo de desempenho"))
        for mode, label in MODE_LABELS.items():
            self.mode.addItem(tr(label), mode)
        form.addRow(tr("Modo de desempenho"), self.mode)
        self.context = self.add_limit(form, "Contexto (tokens)", 16384, 512)
        self.reply = self.add_limit(form, "Resposta máxima (tokens)", 4096, 32)
        self.limits = self.add_label(form, "Configurações recomendadas")
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        apply = buttons.button(QDialogButtonBox.StandardButton.Apply)
        apply.setText(tr("Aplicar"))
        apply.setProperty("primaryAction", True)
        apply.clicked.connect(self.apply)
        cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText(tr("Cancelar"))
        buttons.rejected.connect(self.reject)
        defaults = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        defaults.setText(tr("Restaurar padrões"))
        defaults.clicked.connect(lambda: self.set_preferences(AdaptivePreferences()))
        layout.addWidget(buttons)

        self.set_preferences(parent.database.get_adaptive_preferences())
        self.probe.updated.connect(self.refresh_display)
        self.model.activated.connect(self.change_model)
        self.mode.currentIndexChanged.connect(self.update_limits)
        self.context.valueChanged.connect(self.update_limits)
        self.reply.valueChanged.connect(self.update_limits)
        self.probe.refresh(self.initial_model, force=True)
        self.refresh_display()
        self.enabled.setFocus()

    def add_label(self, form, title):
        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(tr(title), label)
        return label

    def add_limit(self, form, title, maximum, step):
        box = QSpinBox()
        box.setAccessibleName(tr(title))
        box.setRange(0, maximum)
        box.setSingleStep(step)
        box.setSpecialValueText(tr("Recomendado"))
        box.editingFinished.connect(lambda: box.setValue(max(step, box.value())) if box.value() else None)
        form.addRow(tr(title), box)
        return box

    def set_preferences(self, preferences):
        self.enabled.setChecked(preferences.enabled)
        self.mode.setCurrentIndex(self.mode.findData(preferences.mode))
        self.context.setValue(preferences.context)
        self.reply.setValue(preferences.reply)
        self.update_limits()

    def preferences(self):
        return AdaptivePreferences(
            self.enabled.isChecked(), self.mode.currentData(),
            max(512, self.context.value()) if self.context.value() else 0,
            max(32, self.reply.value()) if self.reply.value() else 0,
        )

    def change_model(self):
        self.probe.refresh(self.model.currentText())
        self.update_limits()

    def refresh_display(self):
        snapshot = self.probe.snapshot
        hardware = snapshot.hardware
        unknown = tr("Indisponível")
        self.system.setText(hardware.os_name or unknown)
        self.cpu.setText(tr("{cpu} · {cores} núcleos · {threads} processadores lógicos").format(
            cpu=hardware.cpu or unknown, cores=hardware.cores or unknown, threads=hardware.threads or unknown,
        ))
        self.ram.setText(details(hardware.ram_total, hardware.ram_available))
        self.gpu.setPlainText("\n\n".join(
            f"{gpu.name or unknown}\n{details(gpu.total, gpu.available, gpu.used)}" for gpu in hardware.gpus
        ) or unknown)
        current = self.model.currentText() or self.initial_model
        installed = sorted(snapshot.sizes or dict.fromkeys(self.parent().installed_models), key=str.casefold)
        with QSignalBlocker(self.model):
            self.model.clear()
            self.model.addItems(installed)
            if current in installed:
                self.model.setCurrentText(current)
        self.update_limits()

    def update_limits(self):
        snapshot = self.probe.snapshot
        model = self.model.currentText() or self.initial_model
        suggested = next(iter(model_candidates(snapshot, model)), "")
        self.recommended_model.setText(suggested or tr("Indisponível"))
        preview_model = model or suggested
        preferences = self.preferences()
        chosen = recommend(preferences, snapshot, preview_model)
        if preview_model and snapshot.models.get(preview_model, ModelInfo()).completion is not False:
            context, reply = resolve_limits(
                AdaptivePreferences(True, preferences.mode, preferences.context, preferences.reply),
                snapshot, preview_model, self.parent().database.get_light_mode(),
                self.parent().model_profile(preview_model),
            )
            self.limits.setText(tr("{mode} · contexto {context} tokens · resposta {reply} tokens").format(
                mode=tr(MODE_LABELS[chosen.mode]), context=context, reply=reply,
            ))
        else:
            self.limits.setText(tr("Indisponível"))
        if self.probe.busy:
            self.status.setText(tr("Detectando hardware e modelos…"))
        elif chosen.low_memory:
            self.status.setText(tr("Pouca memória livre para este modelo. O Adaptive usará limites mínimos."))
        else:
            self.status.setText(tr("O modo leve e o perfil do modelo limitam as recomendações quando configurados."))

    def apply(self):
        parent = self.parent()
        chess = parent.chess_dialog
        if parent.worker_thread is not None or (chess and (chess.waiting or chess.reviewing)):
            self.status.setText(tr("Aguarde a geração terminar antes de aplicar o Adaptive."))
            return
        preferences = self.preferences()
        parent.database.save_adaptive_preferences(preferences)
        self.accept()
