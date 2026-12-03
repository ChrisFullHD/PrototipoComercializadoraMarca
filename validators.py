import re
import warnings
from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError

# Validaciones código de barras

def _has_valid_check_digit(code):
    if len(code) not in {8, 12, 13, 14}:
        return False

    weighted_sum = sum(
        int(digit) * (3 if position % 2 == 0 else 1)
        for position, digit in enumerate(reversed(code[:-1]))
    )
    expected_digit = (10 - weighted_sum % 10) % 10
    return expected_digit == int(code[-1])


def _upce_to_upca(code):
    if len(code) != 8 or code[0] not in {"0", "1"}:
        return None

    number_system = code[0]
    payload = code[1:7]
    check_digit = code[7]
    last_payload_digit = payload[5]

    if last_payload_digit in {"0", "1", "2"}:
        expanded = (
            number_system
            + payload[:2]
            + last_payload_digit
            + "0000"
            + payload[2:5]
            + check_digit
        )
    elif last_payload_digit == "3":
        expanded = (
            number_system + payload[:3] + "00000" + payload[3:5] + check_digit
        )
    elif last_payload_digit == "4":
        expanded = (
            number_system + payload[:4] + "00000" + payload[4] + check_digit
        )
    else:
        expanded = (
            number_system
            + payload[:5]
            + "0000"
            + last_payload_digit
            + check_digit
        )

    return expanded if _has_valid_check_digit(expanded) else None


def barcode_lookup_values(value):
    code = (value or "").strip()
    if not re.fullmatch(r"[0-9]+", code):
        raise ValueError("El código debe contener solo dígitos.")

    values = [code]
    is_valid = _has_valid_check_digit(code)

    if len(code) == 8:
        upca = _upce_to_upca(code)
        if upca:
            values.append(upca)
            is_valid = True

    if not is_valid:
        raise ValueError(
            "El código debe ser un GTIN válido (EAN-8, UPC-A, EAN-13, UPC-E o GTIN-14)."
        )

    return values

# Validaciones de imagen

MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_IMAGE_DIMENSION = 2000

_IMAGE_FORMATS = {
    ".jpg": ("JPEG", "image/jpeg"),
    ".jpeg": ("JPEG", "image/jpeg"),
    ".webp": ("WEBP", "image/webp"),
    ".png": ("PNG", "image/png"),
}


def validar_imagen_cargada(uploaded_file):
    if not uploaded_file or getattr(uploaded_file, "_committed", False):
        return

    extension = Path(uploaded_file.name).suffix.lower()
    expected_format = _IMAGE_FORMATS.get(extension)
    if expected_format is None:
        raise ValidationError("La imagen debe ser JPG, JPEG, WEBP o PNG.")

    try:
        uploaded_file.seek(0)
        with warnings.catch_warnings():
            # Pillow marca imágenes con una cantidad de píxeles peligrosa
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(uploaded_file) as image:
                if image.format != expected_format[0]:
                    raise ValidationError(
                        "El formato real de la imagen no coincide con su extensión."
                    )
                image.verify()
    except ValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ) as error:
        raise ValidationError("El archivo no contiene una imagen válida.") from error
    finally:
        uploaded_file.seek(0)


def normalizar_imagen_cargada(uploaded_file):
    if not uploaded_file or getattr(uploaded_file, "_committed", False):
        return uploaded_file

    validar_imagen_cargada(uploaded_file)
    image_format, content_type = _IMAGE_FORMATS[
        Path(uploaded_file.name).suffix.lower()
    ]

    uploaded_file.seek(0)
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(uploaded_file) as source:
            needs_adjustment = (
                uploaded_file.size > MAX_IMAGE_SIZE
                or max(source.size) > MAX_IMAGE_DIMENSION
            )
            if not needs_adjustment:
                uploaded_file.seek(0)
                return uploaded_file

            image = ImageOps.exif_transpose(source)
            image.load()
            image = image.copy()

    image.thumbnail(
        (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
        Image.Resampling.LANCZOS,
    )
    if image_format == "JPEG" and image.mode not in {"L", "RGB"}:
        image = image.convert("RGB")

    quality = 85
    while True:
        output = BytesIO()
        save_options = {"optimize": True}
        if image_format in {"JPEG", "WEBP"}:
            save_options["quality"] = quality
        image.save(output, format=image_format, **save_options)

        if output.tell() <= MAX_IMAGE_SIZE:
            break

        # Reduce calidad en formatos con pérdida antes de seguir reduciendo la dimension de imagen
        if image_format in {"JPEG", "WEBP"} and quality > 45:
            quality -= 10
            continue

        reduced_size = (max(1, int(image.width * 0.85)), max(1, int(image.height * 0.85)))
        if reduced_size == image.size:
            raise ValidationError(
                "No fue posible ajustar la imagen al tamaño máximo permitido."
            )
        image = image.resize(reduced_size, Image.Resampling.LANCZOS)
        quality = 85

    return SimpleUploadedFile(
        uploaded_file.name,
        output.getvalue(),
        content_type=content_type,
    )

