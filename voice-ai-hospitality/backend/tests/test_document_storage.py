from uuid import uuid4

import boto3
import pytest

from app.config import settings
from app.services.document_storage import (
    DocumentStorage,
    InvalidStorageKey,
    LocalDocumentStorage,
    StorageObjectNotFound,
)


def test_local_storage_saves_unique_files_and_reads_them(tmp_path):
    storage = LocalDocumentStorage(tmp_path / "documents", max_size_bytes=32)
    first = storage.save(b"first file", ".pdf")
    second = storage.save(b"second file", ".pdf")

    assert first != second
    assert first.startswith("guest-documents/")
    assert storage.read(first) == b"first file"
    assert storage.read(second) == b"second file"


def test_local_storage_deletes_files_and_allows_idempotent_delete(tmp_path):
    storage = LocalDocumentStorage(tmp_path / "documents", max_size_bytes=32)
    key = storage.save(b"file content", ".pdf")

    storage.delete(key)
    storage.delete(key)

    with pytest.raises(StorageObjectNotFound):
        storage.read(key)


@pytest.mark.parametrize(
    "key",
    [
        "../outside.pdf",
        "guest-documents/../outside.pdf",
        "guest-documents\\..\\outside.pdf",
        "C:\\private\\document.pdf",
        "/etc/passwd",
        "guest-documents/not-a-generated-key.pdf",
    ],
)
def test_local_storage_rejects_invalid_or_traversing_keys(tmp_path, key):
    storage = LocalDocumentStorage(tmp_path / "documents", max_size_bytes=32)

    with pytest.raises(InvalidStorageKey):
        storage.read(key)


def test_local_storage_reports_missing_files(tmp_path):
    storage = LocalDocumentStorage(tmp_path / "documents", max_size_bytes=32)
    missing_key = f"guest-documents/{uuid4().hex}.pdf"

    with pytest.raises(StorageObjectNotFound):
        storage.read(missing_key)


def test_local_storage_enforces_file_size_limit(tmp_path):
    storage = LocalDocumentStorage(tmp_path / "documents", max_size_bytes=4)

    with pytest.raises(ValueError, match="file-size limit"):
        storage.save(b"12345", ".pdf")


def test_local_backend_does_not_initialize_aws_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "document_storage_backend", "local")
    monkeypatch.setattr(settings, "document_storage_path", str(tmp_path / "documents"))
    monkeypatch.setattr(settings, "max_document_size_bytes", 32)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Local storage must not initialize an AWS client.")

    monkeypatch.setattr(boto3, "client", fail_if_called)
    storage = DocumentStorage()
    key = storage.save(b"local file", ".pdf")

    assert storage.read(key) == b"local file"
    storage.delete(key)
