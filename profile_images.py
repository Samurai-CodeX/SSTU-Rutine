"""Bounded Qt image decoding and metadata-free avatar encoding."""

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_EDGE = 8192
MAX_IMAGE_PIXELS = 16_000_000
AVATAR_EDGE = 512


class ImageValidationError(ValueError):
    pass


def _validate_size(width, height):
    if width < 1 or height < 1:
        raise ImageValidationError("The image has invalid dimensions.")
    if max(width, height) > MAX_IMAGE_EDGE or width * height > MAX_IMAGE_PIXELS:
        raise ImageValidationError(
            "The image is too large: use at most 8192 pixels per side and 16 million pixels total."
        )


def decode_profile_image(data: bytes) -> QImage:
    if not isinstance(data, (bytes, bytearray, memoryview)) or not data:
        raise ImageValidationError("Select a valid JPEG or PNG image.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageValidationError("The image must be 5 MB or smaller.")
    buffer = QBuffer()
    buffer.setData(QByteArray(bytes(data)))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    if bytes(reader.format()).lower() not in (b"jpeg", b"jpg", b"png"):
        raise ImageValidationError("The file must contain a JPEG or PNG image.")
    size = reader.size()
    _validate_size(size.width(), size.height())
    image = reader.read()
    if image.isNull():
        raise ImageValidationError("The image could not be decoded. Select an undamaged JPEG or PNG.")
    _validate_size(image.width(), image.height())
    return image


def load_profile_image(path: str | Path) -> QImage:
    try:
        with Path(path).open("rb") as source:
            data = source.read(MAX_IMAGE_BYTES + 1)
    except OSError as error:
        raise ImageValidationError(f"Could not read the selected image: {error}") from error
    return decode_profile_image(data)


def render_profile_crop(image: QImage, crop: QRectF | None = None) -> QImage:
    if image.isNull():
        raise ImageValidationError("Select a valid image before saving.")
    _validate_size(image.width(), image.height())
    if crop is None:
        side = min(image.width(), image.height())
        crop = QRectF((image.width() - side) / 2, (image.height() - side) / 2, side, side)
    # Fractional zoom/pan can put a mathematically exact edge a few floating-point
    # units outside the source. Accept that rounding, but never an actual outside crop.
    bounds = QRectF(image.rect()).adjusted(-0.000001, -0.000001, 0.000001, 0.000001)
    if (crop.width() <= 0 or abs(crop.width() - crop.height()) > 0.000001
            or not bounds.contains(crop)):
        raise ImageValidationError("The square crop must stay inside the image.")
    # Draw into a fresh image; never copy EXIF, comments, ICC or other source metadata.
    result = QImage(AVATAR_EDGE, AVATAR_EDGE, QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(QRectF(result.rect()), image, crop)
    painter.end()
    return result


def encode_profile_png(image: QImage, crop: QRectF | None = None) -> bytes:
    result = render_profile_crop(image, crop)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not result.save(buffer, "PNG"):
        raise ImageValidationError("The profile photo could not be encoded. Try a different image.")
    return bytes(buffer.data())


def normalize_profile_image(data: bytes) -> bytes:
    return encode_profile_png(decode_profile_image(data))
