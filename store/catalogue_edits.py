"""Shared persistence helpers for dashboard catalogue writes."""

import logging
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import connection


logger = logging.getLogger(__name__)
CATALOGUE_WRITE_LOCK = 0x4453434154414C
IMAGE_FORMATS = {"JPEG": {".jpg", ".jpeg"}, "PNG": {".png"}, "WEBP": {".webp"}}
IMAGE_ACCEPT = "image/jpeg,image/png,image/webp"


def lock_catalogue():
    """Serialize catalogue writes that validate relationships across tables."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CATALOGUE_WRITE_LOCK])


def validate_image_upload(image):
    if isinstance(image, UploadedFile):
        if Path(image.name).suffix.lower() not in IMAGE_FORMATS.get(image.image.format, set()):
            raise ValidationError("Choose a JPEG, PNG or WebP file with the matching extension.")
        if image.size > 10 * 1024 * 1024:
            raise ValidationError("Choose an image smaller than 10 MB.")
    return image


def remove_unused_images(model, names):
    storage = model._meta.get_field("image").storage
    for name in names:
        try:
            if name and not model.objects.filter(image=name).exists():
                storage.delete(name)
        except OSError:
            logger.exception("Could not remove unused catalogue image")
