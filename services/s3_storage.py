from io import BytesIO
from uuid import uuid4

from minio import Minio
from minio.error import S3Error

from config import MINIO_ACCESS_KEY, MINIO_BUCKET, MINIO_ENDPOINT, MINIO_SECRET_KEY


def _client() -> Minio:
    endpoint = MINIO_ENDPOINT.replace("http://", "").replace("https://", "")
    secure = MINIO_ENDPOINT.startswith("https://")
    return Minio(endpoint, access_key=MINIO_ACCESS_KEY, secret_key=MINIO_SECRET_KEY, secure=secure)


def ensure_bucket() -> None:
    client = _client()
    if not client.bucket_exists(MINIO_BUCKET):
        client.make_bucket(MINIO_BUCKET)


def upload_photo(user_id: int, data: bytes, content_type: str = "image/jpeg") -> str | None:
    object_name = f"profiles/{user_id}/{uuid4()}.jpg"
    try:
        ensure_bucket()
        client = _client()
        client.put_object(MINIO_BUCKET, object_name, BytesIO(data), length=len(data), content_type=content_type)
        return object_name
    except S3Error:
        return None
