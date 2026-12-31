"""Mini player for the inspector: plays video and audio, with seek, volume,
speed and full screen. Shows a poster (first frame / cover art) until played."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget,
)

from media_manager.ui.icons import icon


def _fmt(ms: int) -> str:
    s = max(0, ms // 1000)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class VideoSurface(QWidget):
    """Paints video frames from a QVideoSink (or a still poster), letterboxed."""

    double_clicked = Signal()
    clicked = Signal()

    def __init__(self, parent=None, background="transparent"):
        super().__init__(parent)
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self._image: Optional[QImage] = None
        self._poster: Optional[QImage] = None
        self._background = QColor(background) if background != "transparent" else None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(120)

    def set_poster(self, image: Optional[QImage]):
        self._poster = image
        self._image = None
        self.update()

    def _on_frame(self, frame: QVideoFrame):
        if frame.isValid():
            self._image = frame.toImage()
            self.update()

    def clear_frame(self):
        self._image = None
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        if self._background:
            painter.fillRect(self.rect(), self._background)
        image = self._image if self._image is not None else self._poster
        if image is None or image.isNull():
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        if image is self._poster and (size.width() > image.width() or size.height() > image.height()):
            size = image.size()  # don't blow small cover art up
        x = (self.width() - size.width()) / 2
        y = (self.height() - size.height()) / 2
        painter.drawImage(QRectF(x, y, size.width(), size.height()), image)

    def mouseDoubleClickEvent(self, _event):
        self.double_clicked.emit()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class FullScreenVideo(VideoSurface):
    closed = Signal()

    def __init__(self):
        super().__init__(background="black")
        self.setWindowTitle("Media Manager")
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)


class MiniPlayer(QWidget):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(settings.get("player/volume") / 100)
        self.audio.setMuted(settings.get("player/muted"))

        self.surface = VideoSurface(self)
        self.surface.clicked.connect(self.toggle_play)
        self.surface.double_clicked.connect(self.toggle_fullscreen)
        self.player.setVideoSink(self.surface.sink)
        self._fullscreen: Optional[FullScreenVideo] = None
        self._has_video = False
        self._seeking = False
        self._path: Optional[Path] = None

        self.play_button = self._tool("play.fill", "Play (Space)", self.toggle_play)
        self.time_label = QLabel("0:00")
        self.time_label.setObjectName("TimeLabel")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._end_seek)
        self.slider.sliderMoved.connect(lambda v: self.time_label.setText(_fmt(v)))
        self.duration_label = QLabel("0:00")
        self.duration_label.setObjectName("TimeLabel")
        self.mute_button = self._tool("speaker.wave.2.fill", "Mute", self.toggle_mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(settings.get("player/volume"))
        self.volume.setFixedWidth(60)
        self.volume.valueChanged.connect(self._set_volume)
        self.speed_button = QToolButton()
        self.speed_button.setText("1×")
        self.speed_button.setToolTip("Playback speed")
        self.speed_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.speed_button.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")
        speed_menu = QMenu(self.speed_button)
        for rate in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            speed_menu.addAction(f"{rate:g}×", lambda r=rate: self._set_rate(r))
        self.speed_button.setMenu(speed_menu)
        self.fullscreen_button = self._tool("arrow.up.left.and.arrow.down.right",
                                            "Full Screen (double-click video)",
                                            self.toggle_fullscreen)

        controls = QWidget()
        controls.setObjectName("PlayerControls")
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for w in (self.play_button, self.time_label, self.slider, self.duration_label,
                  self.speed_button, self.mute_button, self.volume, self.fullscreen_button):
            row.addWidget(w)
        row.setStretchFactor(self.slider, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.surface, 1)
        layout.addWidget(controls)

        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.errorOccurred.connect(lambda _e, msg: self.time_label.setText("Can't play"))
        self._update_mute_icon()

    def _tool(self, icon_name, tip, slot):
        button = QToolButton()
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    # ---------------- loading ----------------

    def load(self, path: Path, poster: Optional[QImage], has_video: bool):
        self.unload()
        self._path = path
        self._has_video = has_video
        self.surface.set_poster(poster)
        self.fullscreen_button.setVisible(has_video)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.setPlaybackRate(1.0)
        self.speed_button.setText("1×")
        if self.settings.get("inspector/autoplay"):
            self.player.play()

    def unload(self):
        """Stop and release the current file (needed before saving or trashing it)."""
        if self._fullscreen:
            self._fullscreen.close()
        self.player.stop()
        self.player.setSource(QUrl())
        self._path = None
        self.surface.clear_frame()
        self.slider.setRange(0, 0)
        self.time_label.setText("0:00")
        self.duration_label.setText("0:00")

    @property
    def current_path(self) -> Optional[Path]:
        return self._path

    # ---------------- controls ----------------

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def toggle_mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.settings.set("player/muted", self.audio.isMuted())
        self._update_mute_icon()

    def _set_volume(self, value):
        self.audio.setVolume(value / 100)
        self.settings.set("player/volume", value)
        if value and self.audio.isMuted():
            self.toggle_mute()

    def _update_mute_icon(self):
        self.mute_button.setIcon(icon("speaker.slash.fill" if self.audio.isMuted()
                                      else "speaker.wave.2.fill"))

    def _set_rate(self, rate):
        self.player.setPlaybackRate(rate)
        self.speed_button.setText(f"{rate:g}×")

    def _end_seek(self):
        self._seeking = False
        self.player.setPosition(self.slider.value())

    def _on_position(self, ms):
        if not self._seeking:
            self.slider.setValue(ms)
            self.time_label.setText(_fmt(ms))

    def _on_duration(self, ms):
        self.slider.setRange(0, ms)
        self.duration_label.setText(_fmt(ms))

    def _on_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(icon("pause.fill" if playing else "play.fill"))
        self.play_button.setToolTip("Pause (Space)" if playing else "Play (Space)")

    def toggle_fullscreen(self):
        if not self._has_video:
            return
        if self._fullscreen:
            self._fullscreen.close()
            return
        self._fullscreen = FullScreenVideo()
        self._fullscreen.clicked.connect(self.toggle_play)
        self._fullscreen.double_clicked.connect(self.toggle_fullscreen)
        self._fullscreen.closed.connect(self._exit_fullscreen)
        QShortcut(QKeySequence(Qt.Key.Key_Space), self._fullscreen, self.toggle_play)
        self.player.setVideoSink(self._fullscreen.sink)
        self._fullscreen.showFullScreen()
        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.player.play()

    def _exit_fullscreen(self):
        self.player.setVideoSink(self.surface.sink)
        self._fullscreen = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.toggle_play()
        else:
            super().keyPressEvent(event)
