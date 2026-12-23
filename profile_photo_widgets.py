"""Circular avatars and a non-destructive, source-coordinate Qt crop editor."""

from styles import themed_color
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from styles import ACCENT, ACCENT_DIM, BG_BASE, TEXT
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton

from profile_images import (
    ImageValidationError, decode_profile_image, encode_profile_png, render_profile_crop,
)
from responsive_ui import COMPACT, ResponsiveDialog, ResponsiveRow, scroll_page
from styles import CANCEL_BUTTON_STYLE, PRIMARY_BUTTON_STYLE, SECONDARY_BUTTON_STYLE


def account_initials(account):
    words = account.name.split() if account else []
    if len(words) > 1:
        return (words[0][0] + words[-1][0]).upper()
    return (words[0][:2] if words else (account.teacher_code[:2] if account else "?")).upper()


def avatar_image(data):
    if data is None:
        return None
    try:
        return decode_profile_image(data)
    except ImageValidationError:
        return None


class CircularAvatar(QLabel):
    def __init__(self, size=62, parent=None):
        super().__init__("?", parent)
        self.image = None
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: transparent; border: none;")
        self.setAccessibleName("Profile photo")

    def set_image(self, image):
        self.image = QImage(image) if image is not None and not image.isNull() else None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        side = min(self.width(), self.height()) - 3
        circle = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        clip = QPainterPath()
        clip.addEllipse(circle)
        painter.fillPath(clip, themed_color(ACCENT_DIM, "surface"))
        if self.image is not None:
            painter.save()
            painter.setClipPath(clip)
            image_side = min(self.image.width(), self.image.height())
            source = QRectF((self.image.width() - image_side) / 2,
                            (self.image.height() - image_side) / 2, image_side, image_side)
            painter.drawImage(circle, self.image, source)
            painter.restore()
        else:
            font = QFont(self.font())
            font.setPixelSize(max(12, round(side * 0.32)))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(themed_color(TEXT, "text"))
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, self.text())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(themed_color(ACCENT, "border"), 1))
        painter.drawEllipse(circle)


class PhotoCropCanvas(QWidget):
    crop_changed = Signal()
    zoom_changed = Signal(int)

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.source = QImage(image)
        self.preview = image.scaled(QSize(1600, 1600), Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
        self.center = QPointF(image.width() / 2, image.height() / 2)
        self.zoom = 1.0
        self._drag_position = None
        self.setMinimumSize(200, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName("Square photo crop")
        self.setToolTip("Drag or use arrow keys to reposition. Use the zoom slider or mouse wheel to zoom.")

    def sizeHint(self):
        return QSize(400, 360)

    def crop_rect(self):
        side = min(self.source.width(), self.source.height()) / self.zoom
        return QRectF(self.center.x() - side / 2, self.center.y() - side / 2, side, side)

    def _view_rect(self):
        side = max(1, min(self.width(), self.height()) - 24)
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def _clamp_center(self):
        half = min(self.source.width(), self.source.height()) / self.zoom / 2
        self.center = QPointF(
            max(half, min(self.center.x(), self.source.width() - half)),
            max(half, min(self.center.y(), self.source.height() - half)))

    def _changed(self):
        self._clamp_center()
        self.update()
        self.crop_changed.emit()

    def set_zoom(self, percent):
        zoom = max(1.0, min(4.0, percent / 100))
        if abs(self.zoom - zoom) < 0.001:
            return
        self.zoom = zoom
        self._changed()
        self.zoom_changed.emit(round(self.zoom * 100))

    def reset_crop(self):
        self.center = QPointF(self.source.width() / 2, self.source.height() / 2)
        self.zoom = 1.0
        self._changed()
        self.zoom_changed.emit(100)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), themed_color(BG_BASE, "surface"))
        view = self._view_rect()
        crop = self.crop_rect()
        scale = view.width() / crop.width()
        target = QRectF(view.x() - crop.x() * scale, view.y() - crop.y() * scale,
                        self.source.width() * scale, self.source.height() * scale)
        painter.drawImage(target, self.preview)
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        shade.addRect(view)
        shade.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(shade, QColor(0, 0, 0, 170))
        painter.setPen(QPen(themed_color(ACCENT, "border"), 2))
        painter.drawRect(view)
        painter.setPen(QPen(QColor(255, 255, 255, 95), 1))
        for fraction in (1 / 3, 2 / 3):
            x, y = view.x() + view.width() * fraction, view.y() + view.height() * fraction
            painter.drawLine(QPointF(x, view.top()), QPointF(x, view.bottom()))
            painter.drawLine(QPointF(view.left(), y), QPointF(view.right(), y))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_position = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.setFocus()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.position() - self._drag_position
            self._drag_position = event.position()
            ratio = self.crop_rect().width() / self._view_rect().width()
            self.center -= delta * ratio
            self._changed()
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_position = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event):
        self.set_zoom(round(self.zoom * 100) + (10 if event.angleDelta().y() > 0 else -10))
        event.accept()

    def keyPressEvent(self, event):
        directions = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                      Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if event.key() in directions:
            dx, dy = directions[event.key()]
            step = self.crop_rect().width() * 0.025
            self.center += QPointF(dx * step, dy * step)
            self._changed()
            event.accept()
        else:
            super().keyPressEvent(event)


class ProfilePhotoCropDialog(ResponsiveDialog):
    scroll_body = False

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crop Profile Photo")
        self.resize(780, 620)
        self.result_png = None
        outer = QVBoxLayout(self)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll_page(body), 1)
        heading = QLabel("Choose your profile photo crop")
        heading.setWordWrap(True)
        heading.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(heading)
        hint = QLabel("Drag to reposition, then adjust the zoom. Only the square crop will be saved.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        previews = ResponsiveRow(breakpoint=COMPACT)
        self.canvas = PhotoCropCanvas(image)
        previews.addWidget(self.canvas, 1)
        preview_column = QVBoxLayout()
        preview_label = QLabel("Avatar preview")
        preview_column.addWidget(preview_label)
        self.avatar_preview = CircularAvatar(128)
        preview_column.addWidget(self.avatar_preview, 0, Qt.AlignmentFlag.AlignCenter)
        preview_column.addStretch()
        previews.addLayout(preview_column)
        layout.addLayout(previews, 1)
        controls = ResponsiveRow(breakpoint=COMPACT)
        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("Zoom"))
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(100, 400)
        self.zoom_slider.setSingleStep(10)
        self.zoom_slider.setPageStep(25)
        self.zoom_slider.setAccessibleName("Photo crop zoom")
        self.zoom_slider.setValue(100)
        zoom_row.addWidget(self.zoom_slider, 1)
        self.zoom_label = QLabel("100%")
        zoom_row.addWidget(self.zoom_label)
        controls.addLayout(zoom_row, 1)
        reset = QPushButton("Reset crop")
        reset.setStyleSheet(SECONDARY_BUTTON_STYLE)
        reset.clicked.connect(self.canvas.reset_crop)
        controls.addWidget(reset)
        layout.addLayout(controls)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #f87171;")
        self.error_label.hide()
        layout.addWidget(self.error_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save Photo")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(CANCEL_BUTTON_STYLE)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)
        self.zoom_slider.valueChanged.connect(self.canvas.set_zoom)
        self.canvas.zoom_changed.connect(self.zoom_slider.setValue)
        self.canvas.zoom_changed.connect(lambda value: self.zoom_label.setText(f"{value}%"))
        self.canvas.crop_changed.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self):
        self.avatar_preview.set_image(render_profile_crop(self.canvas.source, self.canvas.crop_rect()))

    def accept(self):
        try:
            self.result_png = encode_profile_png(self.canvas.source, self.canvas.crop_rect())
        except ImageValidationError as error:
            self.error_label.setText(str(error))
            self.error_label.show()
            return
        super().accept()
