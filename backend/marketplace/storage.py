import io
import logging
import re
import uuid

from django.conf import settings
from django.http import Http404, StreamingHttpResponse
from django.views.decorators.http import require_GET
from minio import Minio
from minio.error import MinioException, S3Error
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import APIException, ValidationError
from urllib3 import PoolManager, Retry, Timeout
from urllib3.exceptions import HTTPError

logger = logging.getLogger(__name__)
MEDIA_PREFIX = "/api/media/"
KEY_PATTERN = r"(?:avatar|cover)/[1-9]\d*/[a-f0-9]{32}\.jpg"
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
HTTP = PoolManager(timeout=Timeout(connect=2, read=8), retries=Retry(total=1, backoff_factor=0.2))


class StorageUnavailable(APIException):
    status_code = 503
    default_detail = "Image storage is temporarily unavailable. Try again shortly."


def client():
    return Minio(
        settings.MINIO_ENDPOINT, settings.MINIO_ROOT_USER, settings.MINIO_ROOT_PASSWORD,
        secure=False, http_client=HTTP,
    )


def normalize_image(upload):
    if not upload or upload.size > MAX_BYTES:
        raise ValidationError({"image": "Choose a JPEG, PNG or WebP image under 5 MB."})
    try:
        with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > MAX_PIXELS:
                raise ValidationError({"image": "Choose an image under 16 megapixels."})
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600))
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=86, optimize=True)
            size = output.tell()
            output.seek(0)
            return output, size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError({"image": "Choose a valid JPEG, PNG or WebP image."}) from None


def upload_image(user, kind, upload):
    output, size = normalize_image(upload)
    key = f"{kind}/{user.pk}/{uuid.uuid4().hex}.jpg"
    try:
        store = client()
        if not store.bucket_exists(settings.MINIO_BUCKET):
            try:
                store.make_bucket(settings.MINIO_BUCKET)
            except S3Error as exc:
                if exc.code != "BucketAlreadyOwnedByYou":
                    raise
        store.put_object(settings.MINIO_BUCKET, key, output, size, content_type="image/jpeg")
    except (MinioException, HTTPError, OSError):
        logger.exception("Failed to store image.")
        raise StorageUnavailable() from None
    return MEDIA_PREFIX + key


@require_GET
def media(request, key):
    if not re.fullmatch(KEY_PATTERN, key):
        raise Http404
    try:
        item = client().get_object(settings.MINIO_BUCKET, key)
    except S3Error as exc:
        if exc.code in {"NoSuchKey", "NoSuchBucket"}:
            raise Http404 from None
        logger.warning("Object store read failed: %s", exc.code)
        return StreamingHttpResponse((), status=503)
    except (MinioException, HTTPError, OSError):
        return StreamingHttpResponse((), status=503)

    def chunks():
        try:
            yield from item.stream(64 * 1024)
        finally:
            item.close()
            item.release_conn()

    response = StreamingHttpResponse(chunks(), content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
