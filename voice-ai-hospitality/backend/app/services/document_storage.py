import base64
import hashlib
import os
import re
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet

from app.config import settings

_NAMESPACES = {"guest-documents", "service-requests"}
_STORAGE_FILENAME = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{1,10}$")
_BACKEND_DIRECTORY = Path(__file__).resolve().parents[1].parent


class InvalidStorageKey(ValueError):
    pass


class StorageObjectNotFound(FileNotFoundError):
    pass


def _validate_key(key: str) -> tuple[str, str]:
    if not isinstance(key, str) or "\\" in key or key.count("/") != 1:
        raise InvalidStorageKey("Invalid storage key.")
    namespace, filename = key.split("/", 1)
    if namespace not in _NAMESPACES or not _STORAGE_FILENAME.fullmatch(filename):
        raise InvalidStorageKey("Invalid storage key.")
    return namespace, filename


def _validate_upload(content: bytes, suffix: str, max_size_bytes: int) -> str:
    if not isinstance(content, bytes) or not content:
        raise ValueError("Document content must not be empty.")
    if len(content) > max_size_bytes:
        raise ValueError("Document exceeds the configured file-size limit.")
    if not re.fullmatch(r"\.[a-zA-Z0-9]{1,10}", suffix):
        raise ValueError("Invalid document extension.")
    return suffix.lower()


class LocalDocumentStorage:
    def __init__(self, root: str | Path | None = None, max_size_bytes: int | None = None):
        configured_root = Path(root or settings.document_storage_path)
        self.root = (configured_root if configured_root.is_absolute() else _BACKEND_DIRECTORY / configured_root).resolve()
        self.max_size_bytes = settings.max_document_size_bytes if max_size_bytes is None else max_size_bytes

    def _path(self, key: str) -> Path:
        namespace, filename = _validate_key(key)
        target = (self.root / namespace / filename).resolve()
        if self.root not in target.parents:
            raise InvalidStorageKey("Invalid storage key.")
        return target

    def save(self, content: bytes, suffix: str, namespace: str = "guest-documents") -> str:
        if namespace not in _NAMESPACES:
            raise InvalidStorageKey("Invalid storage namespace.")
        suffix = _validate_upload(content, suffix, self.max_size_bytes)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        namespace_directory = self.root / namespace
        namespace_directory.mkdir(mode=0o700, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.root, 0o700)
            os.chmod(namespace_directory, 0o700)

        for _ in range(5):
            key = f"{namespace}/{uuid4().hex}{suffix}"
            target = self._path(key)
            try:
                with target.open("xb") as document:
                    document.write(content)
                if os.name != "nt":
                    os.chmod(target, 0o600)
                return key
            except FileExistsError:
                continue
            except OSError:
                target.unlink(missing_ok=True)
                raise
        raise FileExistsError("Could not allocate a unique document storage key.")

    def read(self, key: str) -> bytes:
        target = self._path(key)
        try:
            return target.read_bytes()
        except FileNotFoundError as exc:
            raise StorageObjectNotFound("Stored document not found.") from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3DocumentStorage:
    def __init__(self, bucket: str | None = None, region: str | None = None, max_size_bytes: int | None = None):
        self.bucket = bucket or settings.document_s3_bucket
        self.region = region or settings.document_s3_region or None
        self.max_size_bytes = settings.max_document_size_bytes if max_size_bytes is None else max_size_bytes

    def _client(self):
        import boto3

        return boto3.client("s3", region_name=self.region)

    def save(self, content: bytes, suffix: str, namespace: str = "guest-documents") -> str:
        if namespace not in _NAMESPACES:
            raise InvalidStorageKey("Invalid storage namespace.")
        suffix = _validate_upload(content, suffix, self.max_size_bytes)
        key = f"{namespace}/{uuid4().hex}{suffix}"
        self._client().put_object(
            Bucket=self.bucket,
            Key=key,
            Body=content,
            ServerSideEncryption="AES256",
        )
        return key

    def read(self, key: str) -> bytes:
        _validate_key(key)
        from botocore.exceptions import ClientError

        try:
            result = self._client().get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise StorageObjectNotFound("Stored document not found.") from exc
            raise
        return result["Body"].read()

    def delete(self, key: str) -> None:
        _validate_key(key)
        self._client().delete_object(Bucket=self.bucket, Key=key)


class DocumentStorage:
    def _backend(self) -> LocalDocumentStorage | S3DocumentStorage:
        if settings.document_storage_backend == "local":
            return LocalDocumentStorage()
        if settings.document_storage_backend == "s3":
            return S3DocumentStorage()
        raise ValueError("DOCUMENT_STORAGE_BACKEND must be either local or s3.")

    def save(self, content: bytes, suffix: str, namespace: str = "guest-documents") -> str:
        return self._backend().save(content, suffix, namespace)

    def read(self, key: str) -> bytes:
        return self._backend().read(key)

    def delete(self, key: str) -> None:
        self._backend().delete(key)


def encrypt_document_number(value: str | None) -> str | None:
    if not value:
        return None
    key_material = settings.document_encryption_key or settings.secret_key
    key = base64.urlsafe_b64encode(hashlib.sha256(key_material.encode()).digest())
    return Fernet(key).encrypt(value.encode()).decode()
