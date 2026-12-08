import json
import re
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QComboBox, QLabel, QHBoxLayout, QVBoxLayout, QWidget

from chat_local.appearance import ThemedDialog
from chat_local.i18n import tr


def read_metric(device, name):
    try:
        value = int((device / name).read_text().strip())
        return value if value >= 0 else None
    except (OSError, ValueError):
        return None


HISTORY_SIZE = 31


class MetricCard(QWidget):
    def __init__(self, title, ring=False):
        super().__init__()
        self.title = title
        self.ring = ring
        self.used = self.total = self.busy = None
        self.history = ()
        self.setMinimumSize(220 if ring else 280, 235)
        self.setAccessibleName(title)

    def set_reading(self, used, total, busy, history):
        self.used, self.total, self.busy, self.history = used, total, busy, history
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#151e31"))
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        self.draw_text(p, QRectF(18, 14, self.width()-36, 30), self.title, 12, "#f2f6ff",
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if self.ring:
            self.draw_ring(p)
        else:
            self.draw_history(p)

    def draw_text(self, p, rect, text, size, color, align=Qt.AlignmentFlag.AlignCenter):
        font = p.font()
        font.setPixelSize(size)
        font.setBold(size > 18)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(rect, int(align), text)

    def draw_ring(self, p):
        center = self.width() / 2
        size = min(124, self.height() - 100)
        y = (self.height() - size) / 2
        ring = QRectF(center - size / 2, y, size, size)
        p.setPen(QPen(QColor("#36435d"), 10))
        p.drawEllipse(ring)
        ratio = None if self.used is None or not self.total else self.used / self.total
        if ratio is not None and ratio > 0:
            p.setPen(QPen(QColor("#ae9aff"), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring, 90 * 16, round(-360 * 16 * min(1, ratio)))
        value = "—" if ratio is None else f"{ratio:.0%}"
        self.draw_text(p, ring, value, 30, "#f2f6ff")
        amount = tr("Indisponível") if ratio is None else (
            f"{self.used / 1024**3:.2f} / {self.total / 1024**3:.2f} GiB"
        )
        self.draw_text(p, QRectF(0, self.height()-42, self.width(), 32), amount, 14, "#c4cde0")

    def draw_history(self, p):
        chart = QRectF(44, 79, self.width()-62, self.height()-115)
        self.draw_text(p, QRectF(18, 38, 96, 32),
                       "—" if self.busy is None else f"{self.busy}%", 25, "#76e2c2",
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for tick in (100, 50, 0):
            y = chart.bottom() - chart.height() * tick / 100
            p.setPen(QColor("#354259"))
            p.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
            self.draw_text(p, QRectF(5, y-9, 34, 18), f"{tick}%", 10, "#c4cde0")
        p.save()
        p.setClipRect(chart.adjusted(-3, -3, 3, 3))
        line = QPainterPath()
        points = []
        start = HISTORY_SIZE - len(self.history)
        for index, value in enumerate(self.history, start):
            if value is None:
                if points:
                    self.draw_series(p, line, points)
                    line, points = QPainterPath(), []
                continue
            point = QPointF(chart.left() + chart.width() * index / (HISTORY_SIZE - 1),
                            chart.bottom() - chart.height() * value / 100)
            if points:
                line.lineTo(point)
            else:
                line.moveTo(point)
            points.append(point)
        if points:
            self.draw_series(p, line, points)
        p.restore()
        label = tr("Últimos 60 segundos") if points or any(v is not None for v in self.history) else tr("Indisponível")
        self.draw_text(p, QRectF(44, chart.bottom()+5, chart.width(), 22), label, 11, "#c4cde0")

    def draw_series(self, painter, line, points):
        painter.setPen(QPen(QColor("#76e2c2"), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#76e2c2"))
        painter.drawEllipse(points[-1], 3, 3)


class GpuMonitor(ThemedDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Monitor de GPU"))
        self.resize(590, 325)
        self.history = {}
        self.readings = {}
        layout = QVBoxLayout(self)
        self.devices = QComboBox()
        self.devices.setAccessibleName(tr("Monitor de GPU"))
        self.devices.currentTextChanged.connect(self.refresh_cards)
        layout.addWidget(self.devices)
        row = QHBoxLayout()
        self.vram = MetricCard("VRAM", ring=True)
        self.activity = MetricCard(tr("Atividade da GPU"))
        row.addWidget(self.vram, 2)
        row.addWidget(self.activity, 3)
        layout.addLayout(row, 1)
        self.speed = QLabel()
        self.speed.setWordWrap(True)
        self.speed.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.speed)
        self.context = QLabel()
        self.context.setWordWrap(True)
        self.context.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.context)
        self.network = QNetworkAccessManager(self)
        self.context_reply = None
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.history.clear()
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        if self.context_reply is not None:
            self.context_reply.abort()
        super().hideEvent(event)

    def refresh(self):
        readings = {}
        for card in sorted(Path("/sys/class/drm").glob("card*")):
            if not re.fullmatch(r"card[0-9]+", card.name):
                continue
            device = card / "device"
            busy = read_metric(device, "gpu_busy_percent")
            used = read_metric(device, "mem_info_vram_used")
            total = read_metric(device, "mem_info_vram_total")
            if busy is None and (used is None or not total) and card.name not in self.history:
                continue
            readings[card.name] = used, total, min(busy, 100) if busy is not None else None
        self.history = {key: self.history.get(key, deque(maxlen=HISTORY_SIZE)) for key in readings}
        for key, (_, _, busy) in readings.items():
            self.history[key].append(busy)
        self.readings = readings
        if list(readings) != [self.devices.itemText(i) for i in range(self.devices.count())]:
            selected = self.devices.currentText()
            self.devices.clear()
            self.devices.addItems(list(readings))
            if selected in readings:
                self.devices.setCurrentText(selected)
        self.devices.setEnabled(len(readings) > 1)
        self.caption.setText(tr("Uso total da placa, incluindo outros aplicativos.") if readings
                             else tr("O driver não disponibilizou métricas da GPU."))
        self.refresh_cards()
        stats = getattr(self.parentWidget(), "latest_generation_metrics", None)
        if stats:
            model, latency, rate, counts = stats
            text = tr("{model} · Primeiro texto em {seconds} s").format(model=model, seconds=f"{latency:.2f}")
            if rate >= 0:
                text += f" · {rate:.1f} tokens/s"
        else:
            text = tr("Gere uma resposta para medir a velocidade.")
        peak = getattr(self.parentWidget(), "generation_vram_peak", None)
        if peak is not None:
            text += "\n" + tr("Pico de VRAM durante a geração: {amount} GiB").format(amount=f"{peak / 1024**3:.2f}")
        self.speed.setText(text)
        parent = self.parentWidget()
        client = getattr(parent, "ollama", None)
        if self.context_reply is None and getattr(client, "base_url", None):
            request = QNetworkRequest(QUrl(client.base_url + "/api/ps"))
            request.setTransferTimeout(1800)
            self.context_reply = self.network.get(request)
            self.context_reply.finished.connect(self.show_context)

    def show_context(self):
        reply = self.context_reply
        self.context_reply = None
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self.context.setText(tr("Contexto do Ollama indisponível."))
                return
            models = json.loads(bytes(reply.readAll()))["models"]
            if not isinstance(models, list):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            self.context.setText(tr("Contexto do Ollama indisponível."))
            return
        finally:
            reply.deleteLater()

        stats = getattr(self.parentWidget(), "latest_generation_metrics", None)
        lines = []
        for model in models:
            if not isinstance(model, dict) or not isinstance(model.get("name"), str):
                continue
            name = model["name"]
            capacity = model.get("context_length")
            if type(capacity) is int and capacity > 0:
                lines.append(tr("{model} · Contexto carregado: {capacity} tokens").format(
                    model=name, capacity=capacity,
                ))
        if not lines:
            lines.append(tr("Nenhum contexto informado pelo Ollama."))
        if stats and stats[3]:
            name, _, _, counts = stats
            prompt, generated = counts.get("prompt_tokens"), counts.get("tokens")
            if type(prompt) is int and type(generated) is int:
                lines.append(tr("{model} · Última geração: {prompt} tokens de entrada + {generated} gerados").format(
                    model=name, prompt=prompt, generated=generated,
                ))
        self.context.setText("\n".join(lines))

    def refresh_cards(self):
        key = self.devices.currentText()
        used, total, busy = self.readings.get(key, (None, None, None))
        self.vram.set_reading(used, total, busy, ())
        self.activity.set_reading(used, total, busy, tuple(self.history.get(key, ())))
