import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture()
def backup_client(tmp_path, monkeypatch):
    data_root = tmp_path / "local-data"
    monkeypatch.setattr(main, "DATA_ROOT", data_root)
    return TestClient(main.app), data_root


def test_backup_exports_files_and_sha256_manifest(backup_client):
    client, root = backup_client
    (root / "jobs" / "job-1").mkdir(parents=True)
    source = root / "jobs" / "job-1" / "transcript.json"
    source.write_text('{"segments":[{"text":"local learning"}]}', encoding="utf-8")
    (root / "research").mkdir()
    (root / "research" / "paper.txt").write_text("page-level evidence", encoding="utf-8")

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/zip")
    assert "no-store" in response.headers["cache-control"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "ai-student-local-backup"
        assert manifest["format_version"] == 1
        assert manifest["file_count"] == 2
        transcript = archive.read("data/jobs/job-1/transcript.json")
        assert transcript == source.read_bytes()
        entry = next(item for item in manifest["files"] if item["path"].endswith("transcript.json"))
        assert entry["size_bytes"] == len(transcript)
        assert entry["sha256"] == hashlib.sha256(transcript).hexdigest()


def test_backup_excludes_temp_cache_hidden_and_lock_files(backup_client):
    client, root = backup_client
    (root / "jobs" / "__pycache__").mkdir(parents=True)
    (root / "jobs" / "__pycache__" / "compiled.pyc").write_bytes(b"cache")
    (root / "jobs" / "state.json.tmp").write_text("partial", encoding="utf-8")
    (root / "jobs" / "state.json.lock").write_text("lock", encoding="utf-8")
    (root / "jobs" / ".private-cache").write_text("hidden", encoding="utf-8")
    (root / ".private-folder").mkdir()
    (root / ".private-folder" / "secret.txt").write_text("hidden directory content", encoding="utf-8")
    (root / "jobs" / "state.json").write_text('{"ok":true}', encoding="utf-8")

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
    assert names == {"manifest.json", "data/jobs/state.json"}


def test_backup_skips_symlinks_without_following_them(backup_client, tmp_path):
    client, root = backup_client
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("must not be exported", encoding="utf-8")
    root.mkdir()
    link = root / "outside-link.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are unavailable in this Windows environment.")
    (root / "safe.txt").write_text("safe", encoding="utf-8")

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "data/safe.txt" in archive.namelist()
        assert "data/outside-link.txt" not in archive.namelist()
        assert "must not be exported" not in archive.read("data/safe.txt").decode("utf-8")


def test_backup_rejects_file_count_over_limit(backup_client, monkeypatch):
    client, root = backup_client
    root.mkdir()
    (root / "one.json").write_text("1", encoding="utf-8")
    (root / "two.json").write_text("2", encoding="utf-8")
    monkeypatch.setattr(main, "MAX_BACKUP_FILES", 1)

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 413


def test_backup_rejects_total_size_over_limit(backup_client, monkeypatch):
    client, root = backup_client
    root.mkdir()
    (root / "large.bin").write_bytes(b"x" * 16)
    monkeypatch.setattr(main, "MAX_BACKUP_BYTES", 15)

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 413


def test_backup_of_empty_data_root_contains_valid_manifest(backup_client):
    client, _ = backup_client

    response = client.get("/api/v1/data/backup")

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["file_count"] == 0
    assert manifest["total_size_bytes"] == 0
