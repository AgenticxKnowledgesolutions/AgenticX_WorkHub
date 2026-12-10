"""Make large photos smaller before they are stored (Render free hosting, 10 Dec 2026: storage is 1 GB).

A phone photo of an ID card is often 3-6 MB; resized to at most IMAGE_MAX_SIDE pixels it stays sharp
and is usually 300-800 KB. PDFs and other files are never changed. If anything goes wrong, the
original file is kept as it is.
"""
import io
import logging
import os

from django.conf import settings
from django.core.files.base import ContentFile

log = logging.getLogger('apps.documents')
SHRINK_ABOVE = 1024 * 1024   # only files over 1 MB are touched


def shrink_image(upload):
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in ('.jpg', '.jpeg', '.png') or upload.size <= SHRINK_ABOVE:
        return upload
    try:
        from PIL import Image, ImageOps
        upload.seek(0)
        img = Image.open(upload)
        img = ImageOps.exif_transpose(img)          # keep photos the right way up
        img.thumbnail((settings.IMAGE_MAX_SIDE, settings.IMAGE_MAX_SIDE))
        out = io.BytesIO()
        if ext == '.png':
            img.save(out, format='PNG', optimize=True)
        else:
            img.convert('RGB').save(out, format='JPEG', quality=82, optimize=True)
        if out.tell() >= upload.size:
            upload.seek(0)
            return upload
        small = ContentFile(out.getvalue(), name=upload.name)
        return small
    except Exception as exc:   # never block an upload because of resizing
        log.warning('Could not resize %s: %s', upload.name, exc)
        upload.seek(0)
        return upload
