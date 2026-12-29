from pathlib import Path
from uuid import uuid4

import boto3
from cryptography.fernet import Fernet
import base64
import hashlib
import os

from app.config import settings


class DocumentStorage:
    def _validate_key(self, key: str) -> None:
        parts = key.split("/")
        if len(parts) != 2 or parts[0] not in {"guest-documents", "service-requests"} or not parts[1] or parts[1] in {".", ".."}:
            raise ValueError("Invalid storage key.")

    def _local_path(self, key: str) -> Path:
        self._validate_key(key)
        relative = Path(*key.split("/"))
        root = Path(settings.document_storage_path).resolve()
        target = (root / relative).resolve()
        if root not in target.parents:
            raise ValueError("Invalid storage key.")
        return target

    def save(self, content: bytes, suffix: str, namespace: str = "guest-documents") -> str:
        if namespace not in {"guest-documents", "service-requests"}:
            raise ValueError("Invalid storage namespace.")
        key = f"{namespace}/{uuid4().hex}{suffix}"
        if settings.document_storage_backend == "s3":
            client = boto3.client("s3", region_name=settings.document_s3_region or None)
            client.put_object(
                Bucket=settings.document_s3_bucket,
                Key=key,
                Body=content,
                ServerSideEncryption="AES256",
            )
        else:
            target = self._local_path(key)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            target.write_bytes(content)
            if os.name != "nt":
                os.chmod(target, 0o600)
                os.chmod(target.parent, 0o700)
                os.chmod(Path(settings.document_storage_path).resolve(), 0o700)
        return key

    def read(self, key: str) -> bytes:
        self._validate_key(key)
        if settings.document_storage_backend == "s3":
            client = boto3.client("s3", region_name=settings.document_s3_region or None)
            result = client.get_object(Bucket=settings.document_s3_bucket, Key=key)
            return result["Body"].read()
        return self._local_path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._validate_key(key)
        if settings.document_storage_backend == "s3":
            client = boto3.client("s3", region_name=settings.document_s3_region or None)
            client.delete_object(Bucket=settings.document_s3_bucket, Key=key)
        else:
            self._local_path(key).unlink(missing_ok=True)


def encrypt_document_number(value: str | None) -> str | None:
    if not value:
        return None
    key_material = settings.document_encryption_key or settings.secret_key
    key = base64.urlsafe_b64encode(hashlib.sha256(key_material.encode()).digest())
    return Fernet(key).encrypt(value.encode()).decode()
