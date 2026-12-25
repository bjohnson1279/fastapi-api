import os
from pathlib import Path
from typing import Optional


def _normalize_key(key: str) -> str:
    return key.lstrip("/").replace("\\", "/")


class LocalDiskStorage:
    driver = "local"

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir or os.path.join(os.getcwd(), "uploads")).resolve()

    def _safe_path(self, key: str) -> Path:
        clean = _normalize_key(key)
        full = (self.base_dir / clean).resolve()
        if not full.is_relative_to(self.base_dir) or full == self.base_dir:
            raise ValueError("Invalid storage key")
        return full

    def put_object(self, key: str, body: bytes, content_type: str = "application/octet-stream") -> str:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        return str(target)

    def get_object_bytes(self, key: str) -> Optional[bytes]:
        target = self._safe_path(key)
        if not target.is_file():
            return None
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._safe_path(key)
        if target.exists():
            target.unlink()

    def get_signed_download_url(self, key: str, expires_in: int = 900) -> Optional[str]:
        return f"/uploads/{_normalize_key(key)}"

    def get_signed_upload_url(self, key: str, content_type: str, expires_in: int = 900) -> Optional[str]:
        return None


class S3Storage:
    driver = "s3"

    def __init__(self, bucket: str, prefix: str = "", client=None):
        if not bucket:
            raise ValueError("STORAGE_S3_BUCKET is required when STORAGE_DRIVER=s3")
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        if client is None:
            import boto3
            client = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
        self.client = client

    def _full_key(self, key: str) -> str:
        s3_prefix = f"s3://{self.bucket}/"
        if key.startswith(s3_prefix):
            return key[len(s3_prefix):]
        clean = _normalize_key(key)
        return f"{self.prefix}/{clean}" if self.prefix else clean

    def put_object(self, key: str, body: bytes, content_type: str = "application/octet-stream") -> str:
        full_key = self._full_key(key)
        self.client.put_object(Bucket=self.bucket, Key=full_key, Body=body, ContentType=content_type)
        return f"s3://{self.bucket}/{full_key}"

    def get_object_bytes(self, key: str) -> Optional[bytes]:
        full_key = self._full_key(key)
        try:
            res = self.client.get_object(Bucket=self.bucket, Key=full_key)
            body = res.get("Body")
            return body.read() if body is not None else None
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code in ("NoSuchKey", "404"):
                return None
            raise

    def delete_object(self, key: str) -> None:
        full_key = self._full_key(key)
        self.client.delete_object(Bucket=self.bucket, Key=full_key)

    def get_signed_download_url(self, key: str, expires_in: int = 900) -> Optional[str]:
        full_key = self._full_key(key)
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": full_key},
            ExpiresIn=expires_in,
        )

    def get_signed_upload_url(self, key: str, content_type: str, expires_in: int = 900) -> Optional[str]:
        full_key = self._full_key(key)
        return self.client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": full_key, "ContentType": content_type},
            ExpiresIn=expires_in,
        )


def is_s3_storage() -> bool:
    return os.getenv("STORAGE_DRIVER", "local").lower() == "s3"


_cached_adapter = None
_cached_driver = None


def get_storage_adapter():
    global _cached_adapter, _cached_driver
    driver = os.getenv("STORAGE_DRIVER", "local").lower()
    if _cached_adapter is not None and _cached_driver == driver:
        return _cached_adapter
    _cached_driver = driver
    if driver == "s3":
        _cached_adapter = S3Storage(
            bucket=os.getenv("STORAGE_S3_BUCKET", ""),
            prefix=os.getenv("STORAGE_S3_PREFIX", ""),
        )
    else:
        _cached_adapter = LocalDiskStorage()
    return _cached_adapter


def reset_storage_adapter_for_test():
    global _cached_adapter, _cached_driver
    _cached_adapter = None
    _cached_driver = None
