"""Small, optional OpenGL widget and static fallback for the official mascot."""

from concurrent.futures import Future
from functools import lru_cache
from math import pi, sin
from threading import Thread
from time import monotonic

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtGui import QMatrix4x4, QPalette, QPixmap, QSurfaceFormat
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QLabel, QStackedLayout, QWidget

from chat_local.appearance import AppearanceRoot
from chat_local.i18n import tr
from chat_local.mascot_model import DURATIONS, NAME, PORTRAIT_PATH, MascotSettings, bundled_model


VERTEX_SHADER = """
attribute vec3 point, normal, color;
attribute float glow;
uniform mat4 projection, pose;
varying vec3 tint;
void main() {
    vec3 n = normalize((pose * vec4(normal, 0.0)).xyz);
    float key = max(dot(n, normalize(vec3(-0.45, 0.65, 1.0))), 0.0);
    float fill = max(dot(n, normalize(vec3(0.7, 0.25, -1.0))), 0.0);
    tint = color * mix(0.47 + key * 0.51 + fill * 0.16, 1.06, glow);
    gl_Position = projection * pose * vec4(point, 1.0);
}
"""
FRAGMENT_SHADER = """
#ifdef GL_ES
precision mediump float;
#endif
varying vec3 tint;
void main() { gl_FragColor = vec4(tint, 1.0); }
"""
DEPTH_TEST, CULL_FACE = 0x0B71, 0x0B44
SCISSOR_TEST = 0x0C11
COLOR_DEPTH_BUFFERS = 0x4100
FLOAT, TRIANGLES = 0x1406, 0x0004


@lru_cache(maxsize=1)
def prepare_model():
    result = Future()

    def prepare():
        try:
            result.set_result(bundled_model())
        except Exception as exc:
            result.set_exception(exc)

    Thread(target=prepare, daemon=True, name="Persona67").start()
    return result


def pose(state, t):
    phase = 2 * pi * t
    motion = {
        "lift": .027 * sin(phase / 2.8),
        "sway": 1.6 * sin(phase / 3.2),
        "head": 2.6 * sin(phase / 3.7),
        "turn": 0., "left": 0., "right": 0., "elbow": 0.,
        "blink": max(.09, min(1., abs(t % 4.7 - 3.8) * 13.)),
    }
    if state in DURATIONS:
        progress = min(1., t / DURATIONS[state])
        envelope = sin(pi * progress)
        if state == "blink":
            motion["blink"] = max(.08, 1. - envelope**3)
        elif state in ("wave", "greet"):
            raise_arm = min(1., envelope * 2.2)
            motion.update(right=105 * raise_arm, elbow=(18 + 20*sin(phase*2)) * raise_arm,
                          head=-8 * envelope, lift=.07 * envelope if state == "greet" else motion["lift"])
        elif state in ("celebrate", "dance"):
            motion.update(left=-110 * envelope, right=110 * envelope,
                          lift=abs(sin(phase * 1.6)) * .21 * envelope,
                          sway=(11 if state == "dance" else 4) * sin(phase * 1.4) * envelope,
                          elbow=25 * sin(phase*1.4) * envelope)
        elif state == "tilt":
            motion.update(head=14 * envelope, turn=13 * envelope)
    elif state in ("loading", "thinking"):
        motion.update(head=8 * sin(phase / 2.5), turn=14 * sin(phase / 3),
                      right=12 + 9 * sin(phase / 1.6) if state == "thinking" else 0.,
                      lift=.075 * sin(phase / 1.6))
    return motion


def pivot(matrix, x, y, z, degrees, axis):
    matrix.translate(x, y, z)
    matrix.rotate(degrees, *axis)
    matrix.translate(-x, -y, -z)


class MascotGL(QOpenGLWidget):
    failed = Signal()
    activated = Signal()

    def __init__(self, mesh, parent=None):
        super().__init__(parent)
        self.mesh = mesh
        self.program = None
        self.buffer = None
        self.gl = None
        self.ready = False
        self.yaw = -14.
        self.pitch = 3.
        self.zoom = 1.
        self.motion = pose("idle", 0.)
        self.pointer = None
        self.dragged = False
        surface = QSurfaceFormat()
        surface.setVersion(2, 1)
        surface.setDepthBufferSize(24)
        surface.setAlphaBufferSize(8)
        surface.setSamples(4)
        surface.setSwapInterval(1)
        self.setFormat(surface)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.NoPartialUpdate)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def initializeGL(self):
        try:
            self.context().aboutToBeDestroyed.connect(self.release)
            self.gl = self.context().functions()
            self.gl.glEnable(DEPTH_TEST)
            self.gl.glEnable(CULL_FACE)
            self.program = program = QOpenGLShaderProgram()
            if not (program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, VERTEX_SHADER)
                    and program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT_SHADER)
                    and program.link()):
                raise RuntimeError("OpenGL shaders")
            self.buffer = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            if not self.buffer.create() or not self.buffer.bind():
                raise RuntimeError("OpenGL buffer")
            self.buffer.allocate(self.mesh.vertices, len(self.mesh.vertices))
            if self.buffer.size() != len(self.mesh.vertices):
                raise RuntimeError("OpenGL upload")
            self.buffer.release()
            self.ready = True
        except (AttributeError, RuntimeError, TypeError):
            self.release()
            self.failed.emit()

    def paintGL(self):
        if not self.ready:
            return
        try:
            self.draw()
        except (AttributeError, RuntimeError, TypeError):
            self.release()
            self.failed.emit()

    def backdrop_color(self):
        parent = self.parentWidget()
        while parent is not None:
            backdrop = parent if isinstance(parent, AppearanceRoot) else getattr(parent, "background_layer", None)
            if isinstance(backdrop, AppearanceRoot):
                return backdrop.background_color or backdrop.palette().color(QPalette.ColorRole.Window)
            parent = parent.parentWidget()
        return self.palette().color(QPalette.ColorRole.Window)

    def draw(self):
        # Clear the whole widget every frame. A transparent or clipped clear can
        # leave stale pixels when the desktop compositor reuses the surface.
        color = self.backdrop_color()
        self.gl.glDisable(SCISSOR_TEST)
        self.gl.glColorMask(True, True, True, True)
        self.gl.glDepthMask(True)
        self.gl.glClearColor(color.redF(), color.greenF(), color.blueF(), 1.)
        self.gl.glClear(COLOR_DEPTH_BUFFERS)
        projection = QMatrix4x4()
        aspect = max(.1, self.width() / max(1, self.height()))
        extent = 2.20 / self.zoom * max(1., 1.05 / aspect)
        projection.ortho(-extent * aspect, extent * aspect, -extent, extent, -25., 25.)
        motion = self.motion
        projection.translate(0., motion["lift"] - .025, 0.)
        world = QMatrix4x4()
        world.rotate(self.pitch, 1., 0., 0.)
        world.rotate(self.yaw, 0., 1., 0.)
        world.rotate(motion["sway"], 0., 0., 1.)
        world.translate(0., -1.97, 0.)
        program = self.program
        if not program.bind() or not self.buffer.bind():
            raise RuntimeError("OpenGL draw")
        fields = (("point", 0, 3), ("normal", 12, 3), ("color", 24, 3), ("glow", 36, 1))
        for name, offset, size in fields:
            program.enableAttributeArray(name)
            program.setAttributeBuffer(name, FLOAT, offset, size, 40)
        program.setUniformValue("projection", projection)
        for group, start, count in self.mesh.draws:
            matrix = QMatrix4x4(world)
            if group in ("head", "eyes"):
                pivot(matrix, 0., 2.53, 0., motion["head"], (0., 0., 1.))
                pivot(matrix, 0., 2.53, 0., motion["turn"], (0., 1., 0.))
                if group == "eyes":
                    matrix.translate(0., 3.17, 0.)
                    matrix.scale(1., motion["blink"], 1.)
                    matrix.translate(0., -3.17, 0.)
            if group[1:] in ("_arm", "_forearm"):
                side = 1 if group[0] == "D" else -1
                angle = motion["right" if side == 1 else "left"]
                pivot(matrix, side * .74, 2.25, 0., angle, (0., 0., 1.))
                if group.endswith("forearm"):
                    pivot(matrix, side * 1.02, 1.91, 0., motion["elbow"] * side, (0., 0., 1.))
            program.setUniformValue("pose", matrix)
            self.gl.glDrawArrays(TRIANGLES, start, count)
        for name, _, _ in fields:
            program.disableAttributeArray(name)
        self.buffer.release()
        program.release()

    def release(self):
        self.ready = False
        if self.program is None and self.buffer is None:
            return
        context = self.context()
        if context and context.isValid():
            self.makeCurrent()
            if self.buffer is not None:
                self.buffer.destroy()
            if self.program is not None:
                self.program.removeAllShaders()
            self.buffer = self.program = None
            self.doneCurrent()
        else:
            self.buffer = self.program = None
        self.gl = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.pointer = event.position().toPoint()
            self.dragged = False

    def mouseMoveEvent(self, event):
        if self.pointer is None:
            return
        point = event.position().toPoint()
        delta = point - self.pointer
        if self.dragged or delta.manhattanLength() >= 4:
            self.dragged = True
            self.pointer = point
            self.orbit(delta.x(), delta.y())

    def mouseReleaseEvent(self, event):
        if self.pointer is not None and event.button() == Qt.MouseButton.LeftButton:
            self.pointer = None
            if not self.dragged:
                self.activated.emit()

    def orbit(self, dx, dy):
        self.yaw = (self.yaw + dx * .8) % 360.
        self.pitch = min(65., max(-65., self.pitch + dy * .65))
        self.update()

    def adjust_zoom(self, delta):
        self.zoom = min(1.75, max(.65, self.zoom * delta))
        self.update()

    def wheelEvent(self, event):
        self.adjust_zoom(1.12 ** (event.angleDelta().y() / 120))
        event.accept()


class MascotView(QWidget):
    activated = Signal()
    render_failed = Signal()

    def __init__(self, parent=None, *, render_3d=True, model_source=prepare_model):
        super().__init__(parent)
        self.settings = MascotSettings()
        self.presentation_size = None
        self.state = "idle"
        self.started = monotonic()
        self.deadline = None
        self.running_time = 0.
        self.render_3d = render_3d
        self.model_source = model_source
        self.viewer = None
        self.unavailable = False
        self.top = None
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.image = QLabel(NAME)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.portrait = QPixmap(str(PORTRAIT_PATH))
        self.stack.addWidget(self.image)
        self.setToolTip(tr("Clique para abrir o menu. Arraste para girar e role para aproximar em 3D."))
        self.setAccessibleName(NAME)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.probe = QTimer(self)
        self.probe.setSingleShot(True)
        self.probe.timeout.connect(self.verify_context)
        self.apply(self.settings)

    def apply(self, settings, *, size=None):
        self.settings = settings
        if settings.view == "2d" and self.viewer is not None:
            self.release_graphics()
        side = size or settings.size
        self.setFixedSize(side, side)
        if not self.portrait.isNull():
            self.image.setPixmap(self.portrait.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                                      Qt.TransformationMode.SmoothTransformation))
        self.timer.setInterval(34 if settings.fps == 30 else 67)
        self.sync()

    def apply_visibility(self, settings):
        if not settings.visible:
            self.hide()
            self.release_graphics()
        self.apply(settings, size=self.presentation_size)
        if settings.visible:
            self.show()

    def wants_3d(self):
        return (self.render_3d and self.settings.view == "3d" and not self.unavailable
                and QApplication.platformName() not in ("offscreen", "minimal"))

    def sync(self):
        if not self.isVisible() or self.window().isMinimized():
            if self.timer.isActive():
                self.running_time += monotonic() - self.started
            self.timer.stop()
            return
        if not self.wants_3d():
            self.stack.setCurrentWidget(self.image)
            self.timer.stop()
            return
        if self.viewer is None:
            self.start_viewer()
        if self.viewer is not None:
            self.stack.setCurrentWidget(self.viewer)
            if not self.viewer.ready and not self.probe.isActive():
                self.probe.start(400)
        keep_updating = not self.unavailable and (self.viewer is None or self.settings.animated)
        if keep_updating:
            if not self.timer.isActive():
                self.started = monotonic()
                self.timer.start()
        else:
            self.timer.stop()
        if self.viewer is not None and not self.settings.animated:
            self.viewer.motion = pose("idle", 0.)
            self.viewer.update()

    def start_viewer(self):
        result = self.model_source()
        if not result.done():
            return
        try:
            mesh = result.result()
        except (ValueError, OSError):
            self.fallback()
            return
        self.viewer = MascotGL(mesh, self)
        self.viewer.activated.connect(self.activated)
        self.viewer.failed.connect(self.fallback, Qt.ConnectionType.QueuedConnection)
        self.stack.addWidget(self.viewer)
        self.probe.start(400)

    def verify_context(self):
        if self.viewer and self.isVisible() and self.wants_3d() and not self.viewer.ready:
            self.fallback()

    def advance(self):
        if self.viewer is None:
            self.sync()
            return
        now = monotonic()
        elapsed = self.running_time + now - self.started
        if self.deadline is not None and now >= self.deadline:
            self.set_state("idle")
            elapsed = 0.
        self.viewer.motion = pose(self.state, elapsed)
        self.viewer.update()

    def set_state(self, state):
        self.state = state
        self.running_time = 0.
        self.started = monotonic()
        self.deadline = self.started + DURATIONS[state] if state in DURATIONS else None

    def fallback(self):
        self.unavailable = True
        self.setToolTip(tr("Visualização 3D indisponível. Imagem estática em uso."))
        self.stack.setCurrentWidget(self.image)
        self.release_graphics()
        self.sync()
        self.render_failed.emit()

    def release_graphics(self):
        self.probe.stop()
        self.timer.stop()
        if self.viewer is not None:
            viewer, self.viewer = self.viewer, None
            viewer.release()
            self.stack.removeWidget(viewer)
            viewer.hide()
            viewer.deleteLater()

    def showEvent(self, event):
        super().showEvent(event)
        top = self.window()
        if top is not self.top:
            if self.top is not None:
                self.top.removeEventFilter(self)
            self.top = top
            top.installEventFilter(self)
        self.sync()

    def hideEvent(self, event):
        self.sync()
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.top and event.type() == QEvent.Type.WindowStateChange:
            self.sync()
        return super().eventFilter(watched, event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Space):
            self.activated.emit()
        elif self.viewer is not None and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.viewer.orbit(-20 if key == Qt.Key.Key_Left else 20, 0)
        else:
            super().keyPressEvent(event)
