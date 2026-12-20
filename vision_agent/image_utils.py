# import base64
# import io
# from pathlib import Path

# from PIL import Image, UnidentifiedImageError

# from .config import settings
# from .errors import InvalidImageError

# SUPPORTED_FORMATS: set[str] = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF"}


# def load_and_validate_image(source: str | bytes | Path) -> tuple[bytes, str]:
#     """
#     Load an image from a file path, raw bytes, or Path object.

#     Returns (raw_bytes, mime_type).
#     Raises InvalidImageError on any problem.
#     """
#     try:
#         if isinstance(source, (str, Path)):
#             path = Path(source)
#             if not path.exists():
#                 raise InvalidImageError(f"File not found: {path}")
#             raw = path.read_bytes()
#         else:
#             raw = source

#         if len(raw) > settings.max_image_size_bytes:
#             limit_mb = settings.max_image_size_bytes / (1024 * 1024)
#             raise InvalidImageError(f"Image exceeds {limit_mb:.0f} MB size limit")

#         img = Image.open(io.BytesIO(raw))
#         img.verify()  # quick format-level check

#         # Re-open after verify (verify() exhausts the handle)
#         img = Image.open(io.BytesIO(raw))

#         if img.format not in SUPPORTED_FORMATS:
#             raise InvalidImageError(f"Unsupported image format: {img.format}")

#         img = _resize_if_needed(img)
#         return _encode(img), _mime_type(img.format)

#     except InvalidImageError:
#         raise
#     except UnidentifiedImageError as exc:
#         raise InvalidImageError("File is not a valid image") from exc
#     except OSError as exc:
#         raise InvalidImageError(f"Could not read image: {exc}") from exc


# def _resize_if_needed(img: Image.Image) -> Image.Image:
#     max_dim = settings.max_image_dimension
#     w, h = img.size
#     if w <= max_dim and h <= max_dim:
#         return img
#     ratio = max_dim / max(w, h)
#     new_size = (int(w * ratio), int(h * ratio))
#     return img.resize(new_size, Image.LANCZOS)


# def _encode(img: Image.Image) -> bytes:
#     buf = io.BytesIO()
#     fmt = img.format or "JPEG"
#     if fmt == "GIF":
#         fmt = "PNG"
#     if img.mode in ("RGBA", "P") and fmt == "JPEG":
#         img = img.convert("RGB")
#     img.save(buf, format=fmt)
#     return buf.getvalue()


# def _mime_type(fmt: str | None) -> str:
#     mapping = {
#         "JPEG": "image/jpeg",
#         "PNG": "image/png",
#         "WEBP": "image/webp",
#         "GIF": "image/gif",
#         "BMP": "image/bmp",
#         "TIFF": "image/tiff",
#     }
#     return mapping.get(fmt or "JPEG", "image/jpeg")


# def to_base64(raw_bytes: bytes) -> str:
#     return base64.standard_b64encode(raw_bytes).decode("ascii")



import base64
import io
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .config import settings
from .errors import InvalidImageError


SUPPORTED_FORMATS: set[str] = {
    "JPEG",
    "PNG",
    "WEBP",
    "GIF",
    "BMP",
    "TIFF",
}


def load_and_validate_image(
    source: str | bytes | Path,
) -> tuple[bytes, str]:
    """
    Load an image from a file path, raw bytes, or Path object.

    Returns:
        (encoded_image_bytes, mime_type)

    Raises:
        InvalidImageError: If the image is missing, invalid,
        unsupported, or exceeds configured limits.
    """

    try:
        # ──────────────────────────────────────────────────────────────────────
        # 1. Load raw bytes
        # ──────────────────────────────────────────────────────────────────────

        if isinstance(source, (str, Path)):
            path = Path(source)

            if not path.exists():
                raise InvalidImageError(
                    f"File not found: {path}"
                )

            if not path.is_file():
                raise InvalidImageError(
                    f"Path is not a file: {path}"
                )

            raw = path.read_bytes()

        elif isinstance(source, bytes):
            raw = source

        else:
            raise InvalidImageError(
                "Image source must be a file path, Path, or bytes."
            )

        # ──────────────────────────────────────────────────────────────────────
        # 2. Check file size
        # ──────────────────────────────────────────────────────────────────────

        if len(raw) > settings.max_image_size_bytes:
            limit_mb = (
                settings.max_image_size_bytes
                / (1024 * 1024)
            )

            raise InvalidImageError(
                f"Image exceeds {limit_mb:.0f} MB size limit"
            )

        # ──────────────────────────────────────────────────────────────────────
        # 3. Validate image
        # ──────────────────────────────────────────────────────────────────────

        img = Image.open(io.BytesIO(raw))

        original_format = img.format

        if original_format not in SUPPORTED_FORMATS:
            raise InvalidImageError(
                f"Unsupported image format: {original_format}"
            )

        # Verify the actual file contents.
        img.verify()

        # verify() closes/exhausts the image, so reopen it.
        img = Image.open(io.BytesIO(raw))

        # ──────────────────────────────────────────────────────────────────────
        # 4. Resize if necessary
        # ──────────────────────────────────────────────────────────────────────

        img = _resize_if_needed(img)

        # ──────────────────────────────────────────────────────────────────────
        # 5. Encode into a known format
        # ──────────────────────────────────────────────────────────────────────

        encoded_bytes, output_format = _encode(img)

        mime_type = _mime_type(output_format)

        return encoded_bytes, mime_type

    except InvalidImageError:
        raise

    except UnidentifiedImageError as exc:
        raise InvalidImageError(
            "File is not a valid image"
        ) from exc

    except OSError as exc:
        raise InvalidImageError(
            f"Could not read image: {exc}"
        ) from exc


def _resize_if_needed(
    img: Image.Image,
) -> Image.Image:

    max_dim = settings.max_image_dimension

    width, height = img.size

    if width <= max_dim and height <= max_dim:
        return img

    ratio = max_dim / max(width, height)

    new_size = (
        int(width * ratio),
        int(height * ratio),
    )

    return img.resize(
        new_size,
        Image.Resampling.LANCZOS,
    )


def _encode(
    img: Image.Image,
) -> tuple[bytes, str]:
    """
    Encode the image and return both the bytes and
    the actual output format.
    """

    buf = io.BytesIO()

    output_format = img.format or "JPEG"

    # Convert GIF → PNG.
    if output_format == "GIF":
        output_format = "PNG"

    # JPEG does not support RGBA/P modes.
    if (
        output_format == "JPEG"
        and img.mode in ("RGBA", "P")
    ):
        img = img.convert("RGB")

    # BMP/TIFF/WEBP/etc. can be sent as-is if supported.
    img.save(
        buf,
        format=output_format,
    )

    return buf.getvalue(), output_format


def _mime_type(
    fmt: str | None,
) -> str:

    mapping = {
        "JPEG": "image/jpeg",
        "PNG": "image/png",
        "WEBP": "image/webp",
        "GIF": "image/gif",
        "BMP": "image/bmp",
        "TIFF": "image/tiff",
    }

    return mapping.get(
        fmt or "JPEG",
        "image/jpeg",
    )


def to_base64(
    raw_bytes: bytes,
) -> str:

    return base64.standard_b64encode(
        raw_bytes
    ).decode("ascii")