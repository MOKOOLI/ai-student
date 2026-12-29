import hashlib
import io
import json
import stat
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture()
def backup_client(tmp_path, monkeypatch):
    data_root = tmp_path / "local-data"
    monkeypatch.setattr(main, "DATA_ROOT", data_root)
    return TestClient(main.app), data_root


def make_backup(files, *, overrides=None, archive_names=None, symlink_paths=(), archive_content_overrides=None):
    manifest_files = []
    for name, content in files.items():
        manifest_files.append({
            "path": name,
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        })
    manifest = {
        "format": "ai-student-local-backup",
        "format_version": 1,
        "created_at": "2026-12-29T00:00:00+00:00",
        "file_count": len(manifest_files),
        "total_size_bytes": sum(item["size_bytes"] for item in manifest_files),
        "files": manifest_files,
    }
    if overrides:
        manifest.update(overrides)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name in (archive_names if archive_names is not None else files):
            info = zipfile.ZipInfo(name)
            if name in symlink_paths:
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, (archive_content_overrides or {}).get(name, files.get(name, b"unlisted")))
    return output.getvalue()


def post_restore(client, archive_bytes, filename="ai-student-backup.zip"):
    return client.post(
        "/api/v1/data/restore",
        files={"file": (filename, archive_bytes, "application/zip")},
    )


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


def test_restore_round_trips_backup_into_empty_local_store(backup_client, monkeypatch, tmp_path):
    client, source_root = backup_client
    (source_root / "jobs").mkdir(parents=True)
    (source_root / "jobs" / "lesson.json").write_text('{"title":"biology"}', encoding="utf-8")
    backup = client.get("/api/v1/data/backup")
    assert backup.status_code == 200

    restored_root = tmp_path / "restored-data"
    monkeypatch.setattr(main, "DATA_ROOT", restored_root)
    response = post_restore(client, backup.content)

    assert response.status_code == 200
    assert response.json()["restored"] is True
    assert response.json()["file_count"] == 1
    assert (restored_root / "jobs" / "lesson.json").read_text(encoding="utf-8") == '{"title":"biology"}'


def test_restore_merges_files_when_no_destination_conflicts(backup_client):
    client, root = backup_client
    (root / "existing").mkdir(parents=True)
    (root / "existing" / "keep.txt").write_text("keep", encoding="utf-8")
    payload = make_backup({"data/imported/lesson.txt": b"new lesson"})

    response = post_restore(client, payload)

    assert response.status_code == 200
    assert (root / "existing" / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (root / "imported" / "lesson.txt").read_bytes() == b"new lesson"


def test_restore_rejects_conflicts_without_partially_importing_other_files(backup_client):
    client, root = backup_client
    (root / "conflicts").mkdir(parents=True)
    (root / "conflicts" / "same.txt").write_text("original", encoding="utf-8")
    payload = make_backup({
        "data/new/first.txt": b"first",
        "data/conflicts/same.txt": b"replacement",
    })

    response = post_restore(client, payload)

    assert response.status_code == 409
    assert (root / "conflicts" / "same.txt").read_text(encoding="utf-8") == "original"
    assert not (root / "new" / "first.txt").exists()


def test_restore_rejects_tampered_content_without_writing_files(backup_client):
    client, root = backup_client
    payload = make_backup({"data/lesson.txt": b"original"})
    payload = make_backup(
        {"data/lesson.txt": b"original"},
        archive_content_overrides={"data/lesson.txt": b"tampered"},
    )

    response = post_restore(client, payload)

    assert response.status_code == 422
    assert not (root / "lesson.txt").exists()


@pytest.mark.parametrize("unsafe_path", [
    "data/../outside.txt",
    "data//double-slash.txt",
    "data/./dot.txt",
    "data/CON.txt",
    "data/folder/trailing.",
    "data/C:drive.txt",
    "../outside.txt",
])
def test_restore_rejects_unsafe_or_nonportable_paths(backup_client, unsafe_path):
    client, _ = backup_client
    payload = make_backup({unsafe_path: b"bad"})

    response = post_restore(client, payload)

    assert response.status_code == 422


def test_restore_rejects_case_insensitive_duplicate_paths(backup_client):
    client, _ = backup_client
    payload = make_backup({
        "data/Lessons/one.txt": b"one",
        "data/lessons/ONE.txt": b"two",
    })

    response = post_restore(client, payload)

    assert response.status_code == 422


def test_restore_rejects_symlink_entries(backup_client):
    client, _ = backup_client
    payload = make_backup(
        {"data/link.txt": b"target"},
        symlink_paths={"data/link.txt"},
    )

    response = post_restore(client, payload)

    assert response.status_code == 422


def test_restore_rejects_manifest_checksum_and_count_mismatch(backup_client):
    client, _ = backup_client
    payload = make_backup(
        {"data/lesson.txt": b"lesson"},
        overrides={"file_count": 2, "total_size_bytes": 999},
    )

    response = post_restore(client, payload)

    assert response.status_code == 422


def test_restore_rejects_unlisted_archive_entries(backup_client):
    client, _ = backup_client
    payload = make_backup(
        {"data/lesson.txt": b"lesson"},
        archive_names=["data/lesson.txt", "data/extra.txt"],
    )

    response = post_restore(client, payload)

    assert response.status_code == 422


def test_restore_rejects_uploads_with_wrong_extension_or_empty_content(backup_client):
    client, _ = backup_client
    payload = make_backup({"data/lesson.txt": b"lesson"})

    assert post_restore(client, payload, "backup.txt").status_code == 415
    assert post_restore(client, b"").status_code == 422


def test_restore_rejects_oversized_upload_before_extraction(backup_client, monkeypatch):
    client, _ = backup_client
    monkeypatch.setattr(main, "MAX_BACKUP_ARCHIVE_BYTES", 20)

    response = post_restore(client, make_backup({"data/lesson.txt": b"x" * 100}))

    assert response.status_code == 413


def test_restore_rejects_oversized_expanded_data(backup_client, monkeypatch):
    client, _ = backup_client
    monkeypatch.setattr(main, "MAX_BACKUP_BYTES", 10)
    payload = make_backup({"data/lesson.txt": b"x" * 11})

    response = post_restore(client, payload)

    assert response.status_code == 413


def test_restore_rejects_corrupt_zip(backup_client):
    client, _ = backup_client

    response = post_restore(client, b"not a zip archive")

    assert response.status_code == 422


def test_restore_rolls_back_new_files_if_a_later_file_cannot_be_written(backup_client, monkeypatch):
    _, root = backup_client
    client = TestClient(main.app, raise_server_exceptions=False)
    payload = make_backup({
        "data/first/one.txt": b"one",
        "data/second/two.txt": b"two",
    })
    real_replace = main.os.replace
    calls = 0

    def fail_second_replace(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated disk failure")
        return real_replace(source, destination)

    monkeypatch.setattr(main.os, "replace", fail_second_replace)

    response = post_restore(client, payload)

    assert response.status_code == 500
    assert not (root / "first" / "one.txt").exists()
    assert not (root / "second" / "two.txt").exists()
    assert not (root / "first").exists()
    assert not (root / "second").exists()


def test_restore_accepts_empty_backup_as_a_no_op(backup_client):
    client, root = backup_client
    response = post_restore(client, make_backup({}))
    assert response.status_code == 200
    assert response.json()["file_count"] == 0
    assert root.is_dir()


def test_restore_rejects_file_as_parent_directory(backup_client):
    client, root = backup_client
    root.mkdir()
    (root / "folder").write_text("not a directory", encoding="utf-8")
    payload = make_backup({"data/folder/lesson.txt": b"lesson"})

    response = post_restore(client, payload)

    assert response.status_code == 409
    assert (root / "folder").read_text(encoding="utf-8") == "not a directory"
