import json
from pathlib import Path
from subprocess import TimeoutExpired
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    data_root = tmp_path / "ai-student-data"
    monkeypatch.setattr(main, "DATA_ROOT", data_root)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_root / "uploads")
    monkeypatch.setattr(main, "JOB_DIR", data_root / "jobs")
    monkeypatch.setattr(main, "RESEARCH_DIR", data_root / "research")
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1024)
    return TestClient(main.app)




def test_tutor_session_store_rejects_malformed_message_content(tmp_path):
    path = tmp_path / "tutor_sessions.json"
    session_id = "a" * 32
    path.write_text(json.dumps({session_id: {"messages": [{"role": "system", "content": "inject"}]}}), encoding="utf-8")
    with pytest.raises(main.HTTPException) as exc:
        main._read_tutor_session_store(path, error_detail="invalid tutor store")
    assert exc.value.status_code == 500



def test_tutor_session_store_rejects_unhashable_message_role(tmp_path):
    path = tmp_path / "tutor_sessions.json"
    path.write_text(json.dumps({"d" * 32: {"messages": [{"role": [], "content": "x"}]}}), encoding="utf-8")
    with pytest.raises(main.HTTPException) as exc:
        main._read_tutor_session_store(path, error_detail="invalid tutor store")
    assert exc.value.status_code == 500


def test_tutor_session_store_rejects_oversized_history(tmp_path):
    path = tmp_path / "tutor_sessions.json"
    session_id = "b" * 32
    messages = [{"role": "user", "content": "question"} for _ in range(201)]
    path.write_text(json.dumps({session_id: {"messages": messages}}), encoding="utf-8")
    with pytest.raises(main.HTTPException):
        main._read_tutor_session_store(path, error_detail="invalid tutor store")


def test_tutor_session_store_accepts_bounded_user_assistant_history(tmp_path):
    path = tmp_path / "tutor_sessions.json"
    session_id = "c" * 32
    messages = [
        {"role": "user", "content": "Explain this source."},
        {"role": "assistant", "content": "The source says ...", "evidence_ids": ["S1"]},
    ]
    path.write_text(json.dumps({session_id: {"messages": messages}}), encoding="utf-8")
    assert main._read_tutor_session_store(path, error_detail="invalid tutor store")[session_id]["messages"] == messages



def test_atomic_json_writer_preserves_previous_file_on_size_limit(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"valid": true}', encoding="utf-8")

    with pytest.raises(main.HTTPException) as exc:
        main._write_json_atomically(path, {"payload": "x" * 100}, max_bytes=32)

    assert exc.value.status_code == 413
    assert json.loads(path.read_text(encoding="utf-8")) == {"valid": True}
    assert not path.with_name(path.name + ".tmp").exists()


def test_atomic_json_writer_replaces_file_with_valid_json(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"old": true}', encoding="utf-8")

    main._write_json_atomically(path, {"new": ["ok"]})

    assert json.loads(path.read_text(encoding="utf-8")) == {"new": ["ok"]}
    assert not path.with_name(path.name + ".tmp").exists()



def test_flashcard_review_state_rejects_non_finite_and_oversized_values(tmp_path):
    path = tmp_path / "flashcard_reviews.json"
    path.write_text(json.dumps({"card-1": {"ease_factor": float("nan")}}), encoding="utf-8")
    with pytest.raises(main.HTTPException) as exc:
        main._read_flashcard_review_state(path)
    assert exc.value.status_code == 500
    path.write_text(json.dumps({f"card-{i}": {} for i in range(101)}), encoding="utf-8")
    with pytest.raises(main.HTTPException):
        main._read_flashcard_review_state(path)


def test_quiz_attempt_history_rejects_malformed_and_oversized_records(tmp_path):
    path = tmp_path / "quiz_attempts.json"
    path.write_text(json.dumps([{"quiz_id": "quiz-1", "is_correct": "false", "selected_option_index": 0}]), encoding="utf-8")
    with pytest.raises(main.HTTPException):
        main._read_quiz_attempt_history(path)
    path.write_text(json.dumps([{"quiz_id": "quiz-1", "is_correct": True}] * 1001), encoding="utf-8")
    with pytest.raises(main.HTTPException):
        main._read_quiz_attempt_history(path)


def test_flashcard_review_rejects_corrupt_state_before_mutation(client):
    job_id = "d" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 1, "text": "Cellular differentiation controls specialized tissue development."},
    ]}), encoding="utf-8")
    card_id = client.get(f"/api/v1/videos/{job_id}/flashcards").json()["cards"][0]["card_id"]
    path = job_dir / "flashcard_reviews.json"
    path.write_text(json.dumps({card_id: {"repetitions": -1}}), encoding="utf-8")
    response = client.post(f"/api/v1/videos/{job_id}/flashcards/review", json={"card_id": card_id, "rating": 2})
    assert response.status_code == 500
    assert json.loads(path.read_text(encoding="utf-8"))[card_id]["repetitions"] == -1



def test_atomic_json_writer_handles_concurrent_replacements(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "state.json"
    payloads = [{"writer": index, "content": "x" * 2000} for index in range(16)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda payload: main._write_json_atomically(path, payload), payloads))

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved in payloads
    assert list(tmp_path.glob("state.json.*.tmp")) == []


def test_health_reports_local_mode(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: None)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["ffmpeg_available"] is False
    assert response.json()["cloud_processing"] == "disabled"


def test_rejects_unsupported_extension(client):
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.txt", b"not a video", "text/plain")},
    )
    assert response.status_code == 415


def test_rejects_empty_video(client):
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"", "video/mp4")},
    )
    assert response.status_code == 400


def test_saves_video_when_ffmpeg_is_missing(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: None)
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"sample-video-bytes", "video/mp4")},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "uploaded_ffmpeg_missing"
    assert body["cloud_processing"] is False
    assert Path(body["local_source"]).read_bytes() == b"sample-video-bytes"


def test_extracts_audio_when_ffmpeg_succeeds(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: "ffmpeg.exe")

    def fake_run(command, **kwargs):
        Path(command[-1]).write_bytes(b"RIFF-test-wav")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(main.subprocess, "run", fake_run)
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"sample-video-bytes", "video/mp4")},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "audio_extracted"
    assert Path(body["local_audio"]).read_bytes() == b"RIFF-test-wav"


def test_returns_gateway_timeout_if_ffmpeg_times_out(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: "ffmpeg.exe")

    def fake_run(command, **kwargs):
        raise TimeoutExpired(command, timeout=1800)

    monkeypatch.setattr(main.subprocess, "run", fake_run)
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"sample-video-bytes", "video/mp4")},
    )
    assert response.status_code == 504
    assert "30-minute" in response.json()["detail"]["message"]


def test_rejects_upload_over_size_limit(client):
    response = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"x" * 1025, "video/mp4")},
    )
    assert response.status_code == 413


def test_transcription_rejects_invalid_job_id(client):
    response = client.post("/api/v1/videos/not-a-valid-id/transcribe")
    assert response.status_code == 400


def test_transcription_requires_extracted_audio(client):
    response = client.post("/api/v1/videos/" + "a" * 32 + "/transcribe")
    assert response.status_code == 404


def test_transcription_requires_optional_dependency(client, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError("not installed in base environment")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "audio.wav").write_bytes(b"fake audio")
    response = client.post(f"/api/v1/videos/{job_id}/transcribe")
    assert response.status_code == 503
    assert "requirements-ml.txt" in response.json()["detail"]


def test_job_status_reports_uploaded_video(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: None)
    upload = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"sample-video-bytes", "video/mp4")},
    )
    job_id = upload.json()["job_id"]
    response = client.get(f"/api/v1/videos/{job_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "uploaded"
    assert response.json()["video_saved"] is True
    assert response.json()["audio_extracted"] is False
    assert response.json()["cloud_processing"] is False


def test_job_status_reports_extracted_audio(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: "ffmpeg.exe")

    def fake_run(command, **kwargs):
        Path(command[-1]).write_bytes(b"RIFF-test-wav")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(main.subprocess, "run", fake_run)
    upload = client.post(
        "/api/v1/videos",
        files={"file": ("lecture.mp4", b"sample-video-bytes", "video/mp4")},
    )
    job_id = upload.json()["job_id"]
    response = client.get(f"/api/v1/videos/{job_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "audio_extracted"
    assert response.json()["audio_extracted"] is True


def test_job_status_rejects_unknown_job(client):
    response = client.get("/api/v1/videos/" + "c" * 32)
    assert response.status_code == 404


def test_transcript_endpoint_returns_saved_transcript(client):
    job_id = "d" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    expected = {"job_id": job_id, "language": "en", "segments": []}
    (job_dir / "transcript.json").write_text(
        __import__("json").dumps(expected),
        encoding="utf-8",
    )
    response = client.get(f"/api/v1/videos/{job_id}/transcript")
    assert response.status_code == 200
    assert response.json() == expected


def test_transcript_endpoint_returns_404_when_missing(client):
    response = client.get("/api/v1/videos/" + "e" * 32 + "/transcript")
    assert response.status_code == 404


def test_transcribes_audio_and_persists_timestamped_segments(client, monkeypatch):
    import sys

    class FakeWhisperModel:
        def __init__(self, model_size, device, compute_type):
            assert model_size == "base"
            assert device == "cpu"
            assert compute_type == "int8"

        def transcribe(self, audio_path, beam_size, vad_filter):
            assert Path(audio_path).is_file()
            assert beam_size == 5
            assert vad_filter is True
            segments = [
                SimpleNamespace(start=0.1234, end=1.9876, text=" Hello lecture. ")
            ]
            info = SimpleNamespace(
                language="en",
                language_probability=0.98765,
                duration=2.3456,
            )
            return iter(segments), info

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    job_id = "f" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "audio.wav").write_bytes(b"fake audio")

    response = client.post(f"/api/v1/videos/{job_id}/transcribe")
    assert response.status_code == 200
    body = response.json()
    assert body["language"] == "en"
    assert body["segments"] == [
        {"start": 0.123, "end": 1.988, "text": "Hello lecture."}
    ]
    assert Path(body["local_transcript"]).is_file()

    retrieved = client.get(f"/api/v1/videos/{job_id}/transcript")
    assert retrieved.status_code == 200
    assert retrieved.json()["segments"] == body["segments"]


def test_extracts_keyframes_and_returns_local_timestamps(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: "ffmpeg.exe")
    job_id = "1" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"fake video")

    def fake_run(command, **kwargs):
        assert "-vf" in command
        assert "fps=1/30" in command
        output_pattern = Path(command[-1])
        output_pattern.parent.mkdir(parents=True, exist_ok=True)
        (output_pattern.parent / "frame_00001.jpg").write_bytes(b"jpg1")
        (output_pattern.parent / "frame_00002.jpg").write_bytes(b"jpg2")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(main.subprocess, "run", fake_run)
    response = client.post(f"/api/v1/videos/{job_id}/keyframes")
    assert response.status_code == 200
    body = response.json()
    assert body["frame_count"] == 2
    assert body["frames"][0]["timestamp_seconds"] == 0
    assert body["frames"][1]["timestamp_seconds"] == 30
    assert body["cloud_processing"] is False


def test_keyframe_extraction_validates_interval(client):
    response = client.post(
        "/api/v1/videos/" + "2" * 32 + "/keyframes?interval_seconds=1"
    )
    assert response.status_code == 400


def test_keyframe_extraction_requires_source_video(client):
    response = client.post("/api/v1/videos/" + "3" * 32 + "/keyframes")
    assert response.status_code == 404


def test_keyframe_extraction_requires_ffmpeg(client, monkeypatch):
    monkeypatch.setattr(main, "ffmpeg_path", lambda: None)
    job_id = "4" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"fake video")
    response = client.post(f"/api/v1/videos/{job_id}/keyframes")
    assert response.status_code == 503


def test_ocr_rejects_unsupported_language(client):
    response = client.post(
        "/api/v1/videos/" + "5" * 32 + "/ocr?language=deu"
    )
    assert response.status_code == 400


def test_ocr_requires_extracted_keyframes(client):
    response = client.post("/api/v1/videos/" + "6" * 32 + "/ocr")
    assert response.status_code == 404


def test_ocr_requires_optional_python_packages(client, monkeypatch):
    import builtins

    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "pytesseract":
            raise ImportError("OCR is optional")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    job_id = "7" * 32
    frames_dir = main.JOB_DIR / job_id / "keyframes"
    frames_dir.mkdir(parents=True)
    (frames_dir / "frame_00001.jpg").write_bytes(b"fake jpg")
    response = client.post(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 503
    assert "requirements-ocr.txt" in response.json()["detail"]


def test_ocr_runs_locally_and_saves_results(client, monkeypatch):
    import sys

    class FakeImage:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeImageModule:
        @staticmethod
        def open(path):
            return FakeImage()

    class FakeTesseract:
        class pytesseract:
            class TesseractNotFoundError(Exception):
                pass

        @staticmethod
        def get_languages(config=""):
            return ["eng", "fas"]

        @staticmethod
        def image_to_string(image, lang, config):
            assert lang == "eng+fas"
            assert config == "--psm 6"
            return "AI Student lecture slide"

    monkeypatch.setitem(sys.modules, "pytesseract", FakeTesseract)
    monkeypatch.setitem(sys.modules, "PIL", SimpleNamespace(Image=FakeImageModule))
    job_id = "8" * 32
    frames_dir = main.JOB_DIR / job_id / "keyframes"
    frames_dir.mkdir(parents=True)
    (frames_dir / "frame_00001.jpg").write_bytes(b"fake jpg")
    (frames_dir / "frame_00002.jpg").write_bytes(b"fake jpg")

    response = client.post(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 200
    body = response.json()
    assert body["frame_count"] == 2
    assert body["results"][0]["timestamp_seconds"] == 0
    assert body["results"][0]["text"] == "AI Student lecture slide"
    assert Path(body["local_ocr_result"]).is_file()
    assert body["cloud_processing"] is False



def test_ocr_endpoint_returns_saved_results(client):
    job_id = "9" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    expected = {"job_id": job_id, "status": "ocr_completed", "results": []}
    (job_dir / "ocr.json").write_text(
        __import__("json").dumps(expected),
        encoding="utf-8",
    )
    response = client.get(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 200
    assert response.json() == expected


def test_ocr_endpoint_returns_404_when_missing(client):
    response = client.get("/api/v1/videos/" + "a" * 32 + "/ocr")
    assert response.status_code == 404


def test_ocr_endpoint_rejects_invalid_job_id(client):
    response = client.get("/api/v1/videos/invalid/ocr")
    assert response.status_code == 400


def test_transcription_rejects_path_like_job_id(client):
    response = client.post("/api/v1/videos/../transcribe")
    assert response.status_code in {400, 404}



def test_timeline_merges_speech_and_slide_ocr_without_merging_sources(client):
    import json

    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        json.dumps({
            "segments": [
                {"start": 12.0, "end": 14.5, "text": "The cell divides."},
                {"start": 2.0, "end": 4.0, "text": "Welcome to class."},
            ]
        }),
        encoding="utf-8",
    )
    (job_dir / "ocr.json").write_text(
        json.dumps({
            "results": [
                {"frame": "frame_00002.jpg", "timestamp_seconds": 30, "text": "Cell cycle"},
                {"frame": "frame_00001.jpg", "timestamp_seconds": 0, "text": "Lecture 1"},
            ]
        }),
        encoding="utf-8",
    )

    response = client.get(f"/api/v1/videos/{job_id}/timeline")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "timeline_ready"
    assert body["event_count"] == 4
    assert body["source_counts"] == {"speech": 2, "slide_ocr": 2}
    assert [event["timestamp_seconds"] for event in body["timeline"]] == [0, 2, 12, 30]
    assert body["timeline"][0]["source"] == "ocr"
    assert body["timeline"][1]["source"] == "transcript"
    assert body["timeline"][1]["event_type"] == "speech"
    assert "not imply" in body["alignment_note"]
    assert body["cloud_processing"] is False


def test_timeline_returns_empty_events_for_valid_unprocessed_video(client):
    job_id = "c" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")

    response = client.get(f"/api/v1/videos/{job_id}/timeline")
    assert response.status_code == 200
    assert response.json()["timeline"] == []
    assert response.json()["event_count"] == 0


def test_timeline_rejects_unknown_video_job(client):
    response = client.get("/api/v1/videos/" + "d" * 32 + "/timeline")
    assert response.status_code == 404


def test_timeline_rejects_invalid_job_id(client):
    response = client.get("/api/v1/videos/invalid/timeline")
    assert response.status_code == 400


def test_search_returns_case_insensitive_speech_and_ocr_matches(client):
    import json

    job_id = "e" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        json.dumps({"segments": [
            {"start": 15.5, "end": 18.0, "text": "The CELL membrane controls transport."},
            {"start": 3.0, "end": 4.0, "text": "Cell signaling begins here."},
            {"start": 8.0, "end": 9.0, "text": "Mitochondria produce energy."},
        ]}),
        encoding="utf-8",
    )
    (job_dir / "ocr.json").write_text(
        json.dumps({"results": [
            {"frame": "frame_00002.jpg", "timestamp_seconds": 30, "text": "CELL CYCLE"},
            {"frame": "frame_00001.jpg", "timestamp_seconds": 0, "text": "Introduction"},
        ]}),
        encoding="utf-8",
    )

    response = client.get(f"/api/v1/videos/{job_id}/search?q=cell")
    assert response.status_code == 200
    body = response.json()
    assert body["match_count"] == 3
    assert [item["timestamp_seconds"] for item in body["results"]] == [3.0, 15.5, 30.0]
    assert [item["source"] for item in body["results"]] == ["transcript", "transcript", "ocr"]
    assert body["results"][2]["frame"] == "frame_00002.jpg"
    assert body["search_mode"] == "case_insensitive_substring"
    assert body["cloud_processing"] is False


def test_search_rejects_blank_query_and_invalid_job_id(client):
    job_id = "f" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    blank = client.get(f"/api/v1/videos/{job_id}/search?q=%20%20%20")
    assert blank.status_code == 400
    invalid = client.get("/api/v1/videos/invalid/search?q=cell")
    assert invalid.status_code == 400


def test_search_requires_existing_video_and_respects_limit(client):
    job_id = "1" * 32
    missing = client.get(f"/api/v1/videos/{job_id}/search?q=cell")
    assert missing.status_code == 404

    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        __import__("json").dumps({"segments": [
            {"start": float(index), "end": float(index + 1), "text": "cell biology"}
            for index in range(5)
        ]}),
        encoding="utf-8",
    )
    response = client.get(f"/api/v1/videos/{job_id}/search?q=cell&limit=2")
    assert response.status_code == 200
    assert response.json()["match_count"] == 5
    assert len(response.json()["results"]) == 2
    assert response.json()["limit"] == 2


def test_ask_returns_ranked_timestamped_evidence_without_fabricating_answer(client):
    job_id = "a" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        __import__("json").dumps({"segments": [
            {"start": 12.0, "end": 14.0, "text": "Cell therapy uses living cells to treat disease."},
            {"start": 3.0, "end": 5.0, "text": "Cells can be modified before administration."},
        ]}), encoding="utf-8"
    )
    (job_dir / "ocr.json").write_text(
        __import__("json").dumps({"results": [
            {"frame": "frame_00004.jpg", "timestamp_seconds": 30.0, "text": "CELL THERAPY OVERVIEW"},
        ]}), encoding="utf-8"
    )

    response = client.get(f"/api/v1/videos/{job_id}/ask?question=What%20is%20cell%20therapy")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "evidence_found"
    assert body["answer"] is None
    assert body["cloud_processing"] is False
    assert body["results"][0]["timestamp_seconds"] == 12.0
    assert body["results"][0]["source"] == "transcript"
    assert "cell" in body["results"][0]["matched_terms"]


def test_ask_reports_no_evidence_and_rejects_stopword_only_question(client):
    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    missing = client.get(f"/api/v1/videos/{job_id}/ask?question=quantum%20gravity")
    assert missing.status_code == 200
    assert missing.json()["status"] == "not_found_in_processed_material"
    assert missing.json()["answer"] is None
    invalid = client.get(f"/api/v1/videos/{job_id}/ask?question=what%20is%20the")
    assert invalid.status_code == 400


def test_ask_requires_existing_video_and_valid_job_id(client):
    missing = client.get(f"/api/v1/videos/{'c' * 32}/ask?question=cell")
    assert missing.status_code == 404
    invalid = client.get("/api/v1/videos/not-valid/ask?question=cell")
    assert invalid.status_code == 400

def test_export_notes_merges_speech_and_ocr_with_timestamps(client):
    job_id = "d" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        __import__("json").dumps({"segments": [
            {"start": 8.5, "end": 10.0, "text": "The cell cycle has several phases."},
        ]}), encoding="utf-8"
    )
    (job_dir / "ocr.json").write_text(
        __import__("json").dumps({"results": [
            {"timestamp_seconds": 3, "text": "CELL CYCLE", "frame": "frame_00001.jpg"},
        ]}), encoding="utf-8"
    )

    response = client.get(f"/api/v1/videos/{job_id}/notes")
    assert response.status_code == 200
    assert "text/markdown" in response.headers["content-type"]
    assert "00:00:03 — Slide text (OCR)" in response.text
    assert "00:00:08 — Speech transcript" in response.text
    assert "The cell cycle has several phases." in response.text
    assert "frame_00001.jpg" in response.text
    assert "not an AI-generated summary" in response.text


def test_structured_notes_group_timestamped_speech_and_ocr_with_provenance(client):
    job_id = "a" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        __import__("json").dumps({"segments": [
            {"start": 4, "end": 6, "text": "Mitochondria generate cellular energy."},
            {"start": 12, "end": 15, "text": "ATP is produced during respiration."},
            {"start": 420, "end": 425, "text": "The next lecture topic begins here."},
        ]}), encoding="utf-8"
    )
    (job_dir / "ocr.json").write_text(
        __import__("json").dumps({"results": [
            {"timestamp_seconds": 2, "text": "CELLULAR RESPIRATION", "frame": "frame_1.jpg"},
        ]}), encoding="utf-8"
    )
    response = client.get(f"/api/v1/videos/{job_id}/notes/structured")
    assert response.status_code == 200
    body = response.json()
    assert body["section_count"] == 2
    assert body["evidence_count"] == 4
    assert body["organization_method"] == "timestamp_gap_heuristic"
    assert body["sections"][0]["evidence"][0]["source_type"] == "ocr"
    assert body["sections"][0]["evidence"][0]["frame"] == "frame_1.jpg"
    assert body["sections"][0]["evidence"][1]["source_type"] == "transcript"
    assert "not semantic topic boundaries" in " ".join(body["limitations"])
    assert body["cloud_processing"] is False


def test_structured_notes_reject_missing_job_empty_material_and_invalid_id(client):
    assert client.get(f"/api/v1/videos/{'b' * 32}/notes/structured").status_code == 404
    assert client.get("/api/v1/videos/not-valid/notes/structured").status_code == 400
    job_id = "c" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    assert client.get(f"/api/v1/videos/{job_id}/notes/structured").status_code == 409


def test_export_notes_rejects_missing_job_and_empty_processed_material(client):
    missing = client.get(f"/api/v1/videos/{'e' * 32}/notes")
    assert missing.status_code == 404

    job_id = "f" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    empty = client.get(f"/api/v1/videos/{job_id}/notes")
    assert empty.status_code == 409


def test_export_notes_rejects_invalid_job_id(client):
    response = client.get("/api/v1/videos/invalid/notes")
    assert response.status_code == 400

def test_local_llm_status_is_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("AI_STUDENT_LLM_PROVIDER", raising=False)
    response = client.get("/api/v1/llm/status")
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["cloud_processing"] is False


def test_study_guide_uses_local_ollama_and_keeps_source_citations(client, monkeypatch):
    import json

    job_id = "a" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        json.dumps({"segments": [
            {"start": 12, "end": 14, "text": "Stem cells can self-renew."},
        ]}), encoding="utf-8"
    )
    (job_dir / "ocr.json").write_text(
        json.dumps({"results": [
            {"timestamp_seconds": 5, "text": "STEM CELL TYPES"},
        ]}), encoding="utf-8"
    )
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({
                "response": "## Overview\\nStem cells self-renew [00:00:12 | speech]."
            }).encode("utf-8")

    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(main.urllib.request, "urlopen", fake_urlopen)
    response = client.post(f"/api/v1/videos/{job_id}/study-guide")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "generated"
    assert body["provider"] == "ollama"
    assert body["model"] == "test-model"
    assert body["cloud_processing"] is False
    assert "00:00:12 | speech" in body["study_guide_markdown"]
    assert "[00:00:05 | slide OCR]" in captured["payload"]["prompt"]
    assert captured["url"] == "http://127.0.0.1:11434/api/generate"


def test_local_ollama_rejects_non_loopback_url(client, monkeypatch):
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://example.com:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    response = client.get("/api/v1/llm/status")
    assert response.status_code == 200
    assert response.json()["available"] is False
    assert "loopback" in response.json()["message"]

    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    blocked = client.post(f"/api/v1/videos/{job_id}/study-guide")
    assert blocked.status_code == 500



def test_flashcards_create_timestamped_extractive_cards_from_transcript_and_ocr(client):
    import json

    job_id = "c" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 42.5, "end": 46, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
    ]}), encoding="utf-8")
    (job_dir / "ocr.json").write_text(json.dumps({"results": [
        {"timestamp_seconds": 60, "text": "Photosynthesis converts light energy into chemical energy in plants.", "frame": "frame_00002.jpg"},
    ]}), encoding="utf-8")

    response = client.get(f"/api/v1/videos/{job_id}/flashcards")
    assert response.status_code == 200
    body = response.json()
    assert body["generation_method"] == "extractive_cloze"
    assert body["card_count"] == 2
    assert body["cards"][0]["source"] == "transcript"
    assert body["cards"][0]["timestamp"] == "00:00:42"
    assert "_____" in body["cards"][0]["question"]
    assert body["cards"][0]["answer"] == "phosphorylation"
    assert body["cards"][1]["source"] == "ocr"
    assert body["cards"][1]["frame"] == "frame_00002.jpg"
    assert body["cloud_processing"] is False


def test_flashcards_require_processed_text_and_validate_job(client):
    assert client.get("/api/v1/videos/not-valid/flashcards").status_code == 400
    job_id = "d" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    assert client.get(f"/api/v1/videos/{job_id}/flashcards").status_code == 409


def test_flashcards_enforce_limit_and_reject_missing_job(client):
    assert client.get(f"/api/v1/videos/{'e' * 32}/flashcards").status_code == 404
    job_id = "1" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(__import__("json").dumps({"segments": [
        {"start": 1, "text": "Cellular differentiation controls specialized tissue development."},
        {"start": 2, "text": "Molecular signaling regulates important developmental pathways."},
    ]}), encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/flashcards?limit=1")
    assert response.status_code == 200
    assert response.json()["card_count"] == 1



def test_flashcard_review_schedules_and_persists_good_rating(client):
    job_id = "a" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(__import__("json").dumps({"segments": [
        {"start": 12, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
    ]}), encoding="utf-8")

    queue = client.get(f"/api/v1/videos/{job_id}/flashcards/review")
    assert queue.status_code == 200
    assert queue.json()["due_count"] == 1
    card_id = queue.json()["cards"][0]["card_id"]

    reviewed = client.post(
        f"/api/v1/videos/{job_id}/flashcards/review",
        json={"card_id": card_id, "rating": 2},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["rating_label"] == "good"
    assert reviewed.json()["review"]["interval_days"] == 1

    refreshed = client.get(f"/api/v1/videos/{job_id}/flashcards/review")
    assert refreshed.status_code == 200
    assert refreshed.json()["due_count"] == 0
    assert refreshed.json()["all_cards"][0]["review"]["last_rating"] == 2
    assert (job_dir / "flashcard_reviews.json").is_file()


def test_flashcard_review_rejects_unknown_card_and_invalid_rating(client):
    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(__import__("json").dumps({"segments": [
        {"start": 1, "text": "Molecular signaling regulates important developmental pathways."},
    ]}), encoding="utf-8")

    unknown = client.post(
        f"/api/v1/videos/{job_id}/flashcards/review",
        json={"card_id": "card-9999", "rating": 2},
    )
    assert unknown.status_code == 404
    card_id = client.get(f"/api/v1/videos/{job_id}/flashcards").json()["cards"][0]["card_id"]
    invalid = client.post(
        f"/api/v1/videos/{job_id}/flashcards/review",
        json={"card_id": card_id, "rating": 5},
    )
    assert invalid.status_code == 422


def test_flashcard_review_again_uses_short_retry_interval(client):
    job_id = "c" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(__import__("json").dumps({"segments": [
        {"start": 1, "text": "Cellular differentiation controls specialized tissue development."},
    ]}), encoding="utf-8")
    card_id = client.get(f"/api/v1/videos/{job_id}/flashcards").json()["cards"][0]["card_id"]
    response = client.post(
        f"/api/v1/videos/{job_id}/flashcards/review",
        json={"card_id": card_id, "rating": 0},
    )
    assert response.status_code == 200
    assert response.json()["rating_label"] == "again"
    assert response.json()["review"]["repetitions"] == 0
    assert response.json()["review"]["interval_days"] == 0


def test_lecture_quiz_is_source_grounded_and_does_not_expose_answer_key(client):
    import json

    job_id = "f" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 10, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 25, "text": "Photosynthesis converts sunlight into chemical energy in green plants."},
    ]}), encoding="utf-8")

    response = client.get(f"/api/v1/videos/{job_id}/quiz?limit=10")
    assert response.status_code == 200
    body = response.json()
    assert body["question_count"] == 2
    assert body["cloud_processing"] is False
    question = body["questions"][0]
    assert len(question["options"]) >= 2
    assert question["quiz_id"].startswith("quiz-")
    assert "correct_option_index" not in question
    assert "correct_answer" not in question
    assert question["evidence"]


def test_quiz_attempt_is_checked_and_persisted_locally(client):
    import json

    job_id = "9" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 10, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 25, "text": "Photosynthesis converts sunlight into chemical energy in green plants."},
    ]}), encoding="utf-8")

    question = client.get(f"/api/v1/videos/{job_id}/quiz").json()["questions"][0]
    card_id = question["card_id"]
    quiz_id = question["quiz_id"]
    full_question = main._build_lecture_quiz(job_id, 10)[0]
    correct_index = full_question["correct_option_index"]

    response = client.post(
        f"/api/v1/videos/{job_id}/quiz/attempts",
        json={"quiz_id": quiz_id, "selected_option_index": correct_index},
    )
    assert response.status_code == 200
    assert response.json()["is_correct"] is True
    assert response.json()["card_id"] == card_id
    assert response.json()["evidence"]
    saved = json.loads((job_dir / "quiz_attempts.json").read_text(encoding="utf-8"))
    assert len(saved) == 1
    assert saved[0]["is_correct"] is True


def test_quiz_attempt_rejects_unknown_question_and_out_of_range_choice(client):
    import json

    job_id = "8" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 10, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 25, "text": "Photosynthesis converts sunlight into chemical energy in green plants."},
    ]}), encoding="utf-8")

    unknown = client.post(
        f"/api/v1/videos/{job_id}/quiz/attempts",
        json={"quiz_id": "quiz-not-real", "selected_option_index": 0},
    )
    assert unknown.status_code == 404
    question = client.get(f"/api/v1/videos/{job_id}/quiz").json()["questions"][0]
    invalid = client.post(
        f"/api/v1/videos/{job_id}/quiz/attempts",
        json={"quiz_id": question["quiz_id"], "selected_option_index": 3},
    )
    assert invalid.status_code == 422


def test_adaptive_study_plan_prioritizes_due_reviews_and_quiz_mistakes(client):
    import json
    from datetime import datetime, timedelta, timezone

    job_id = "7" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 10, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 25, "text": "Photosynthesis converts sunlight into chemical energy in green plants."},
        {"start": 40, "text": "Ribosomes synthesize proteins by translating messenger RNA sequences."},
    ]}), encoding="utf-8")

    cards = client.get(f"/api/v1/videos/{job_id}/flashcards").json()["cards"]
    assert len(cards) >= 2
    future = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat().replace("+00:00", "Z")
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    (job_dir / "flashcard_reviews.json").write_text(json.dumps({
        cards[0]["card_id"]: {"due_at": future, "repetitions": 1},
        cards[1]["card_id"]: {"due_at": past, "repetitions": 2},
    }), encoding="utf-8")
    (job_dir / "quiz_attempts.json").write_text(json.dumps([
        {"quiz_id": "quiz-missed-1", "is_correct": False},
        {"quiz_id": "quiz-missed-1", "is_correct": False},
        {"quiz_id": "quiz-correct-1", "is_correct": True},
    ]), encoding="utf-8")
    (job_dir / "exam_sessions.json").write_text(json.dumps([{
        "session_id": "exam-session-1",
        "questions": [{"question_id": "exam-q1"}, {"question_id": "exam-q2"}],
        "attempts": [
            {"question_id": "exam-q1", "is_correct": False},
            {"question_id": "exam-q2", "is_correct": True},
        ],
    }]), encoding="utf-8")

    response = client.get(f"/api/v1/videos/{job_id}/study-plan?days=3&minutes_per_day=10")
    assert response.status_code == 200
    body = response.json()
    assert body["cloud_processing"] is False
    assert body["progress"]["total_flashcards"] == len(cards)
    assert body["progress"]["missed_quiz_questions"] == 1
    assert body["progress"]["missed_ai_exam_questions"] == 1
    assert body["scheduled"]["due_flashcards"] == 1
    assert body["scheduled"]["quiz_retries"] == 1
    assert body["scheduled"]["ai_exam_retries"] == 1
    assert body["scheduled"]["new_flashcards"] >= 1
    assert body["unscheduled"]["ai_exam_retries"] == 0
    exam_retry_tasks = [task for day in body["days"] for task in day["tasks"] if task["kind"] == "retry_exam_mistakes"]
    assert exam_retry_tasks[0]["source_ids"] == ["exam-session-1:exam-q1"]
    assert len(body["days"]) == 3
    assert all(day["estimated_minutes"] <= 10 for day in body["days"])
    first_kinds = [task["kind"] for task in body["days"][0]["tasks"]]
    assert first_kinds[0] == "review_due"


def test_adaptive_study_plan_validates_horizon_and_capacity(client):
    job_id = "6" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        '{"segments":[{"start":1,"text":"Mitochondria generate cellular energy through oxidative phosphorylation."}]}',
        encoding="utf-8",
    )
    assert client.get(f"/api/v1/videos/{job_id}/study-plan?days=0").status_code == 422
    assert client.get(f"/api/v1/videos/{job_id}/study-plan?minutes_per_day=5").status_code == 422


def test_adaptive_study_plan_rejects_corrupt_saved_progress(client):
    job_id = "5" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        '{"segments":[{"start":1,"text":"Mitochondria generate cellular energy through oxidative phosphorylation."}]}',
        encoding="utf-8",
    )
    (job_dir / "quiz_attempts.json").write_text('{"not":"a list"}', encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/study-plan")
    assert response.status_code == 500



def test_personal_tutor_answers_from_local_ollama_and_persists_session(client, monkeypatch):
    import json
    from io import BytesIO

    job_id = "4" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 18.5, "end": 22, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 35, "end": 40, "text": "Ribosomes synthesize proteins by translating messenger RNA."},
    ]}), encoding="utf-8")
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *args, **kwargs:
        type("Response", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *a: None,
            "read": lambda self: b'{"response":"The lecture says mitochondria generate cellular energy through oxidative phosphorylation."}',
        })())

    response = client.post(f"/api/v1/videos/{job_id}/tutor", json={"question": "What do mitochondria generate?"})
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "ollama"
    assert body["cloud_processing"] is False
    assert body["session_id"]
    assert body["evidence"][0]["timestamp_seconds"] == 18.5
    assert body["evidence"][0]["source"] == "speech transcript"
    assert len(body["history"]) == 2

    follow_up = client.post(f"/api/v1/videos/{job_id}/tutor", json={
        "question": "Explain oxidative phosphorylation briefly",
        "session_id": body["session_id"],
    })
    assert follow_up.status_code == 200
    assert follow_up.json()["session_id"] == body["session_id"]
    saved = json.loads((job_dir / "tutor_sessions.json").read_text(encoding="utf-8"))
    assert len(saved[body["session_id"]]["messages"]) == 4


def test_personal_tutor_requires_local_model_and_matching_evidence(client, monkeypatch):
    import json

    job_id = "3" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 5, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
    ]}), encoding="utf-8")

    disabled = client.post(f"/api/v1/videos/{job_id}/tutor", json={"question": "What do mitochondria generate?"})
    assert disabled.status_code == 503
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    missing = client.post(f"/api/v1/videos/{job_id}/tutor", json={"question": "What is quantum gravity?"})
    assert missing.status_code == 409
    assert client.post(f"/api/v1/videos/not-valid/tutor", json={"question": "Explain mitochondria"}).status_code == 400




def test_personal_tutor_can_opt_in_to_research_papers_with_page_provenance(client, monkeypatch, tmp_path):
    import json

    job_id = "5" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 12, "text": "The lecture briefly introduces mitochondria."},
    ]}), encoding="utf-8")

    research_root = tmp_path / "research"
    document_id = "a" * 32
    document_dir = research_root / document_id
    document_dir.mkdir(parents=True)
    (document_dir / "document.json").write_text(json.dumps({
        "metadata": {"document_id": document_id, "filename": "mitochondria-review.pdf"},
        "pages": [{"page_number": 7, "text": "Oxidative phosphorylation occurs in mitochondria and supports ATP synthesis."}],
        "sections": [{"heading": "Results", "page_start": 7, "page_end": 7}],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *args, **kwargs:
        type("Response", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *a: None,
            "read": lambda self: b'{"response":"The indexed paper describes oxidative phosphorylation in mitochondria."}',
        })())

    default_response = client.post(
        f"/api/v1/videos/{job_id}/tutor",
        json={"question": "Explain oxidative phosphorylation"},
    )
    assert default_response.status_code == 409

    response = client.post(
        f"/api/v1/videos/{job_id}/tutor",
        json={"question": "Explain oxidative phosphorylation", "include_research": True},
    )
    assert response.status_code == 200
    body = response.json()
    paper_evidence = [item for item in body["evidence"] if item.get("source_type") == "research_paper"]
    assert len(paper_evidence) == 1
    assert paper_evidence[0]["evidence_id"] == "R1"
    assert paper_evidence[0]["filename"] == "mitochondria-review.pdf"
    assert paper_evidence[0]["page_number"] == 7
    assert paper_evidence[0]["section"] == "Results"
    assert body["evidence_scope"]["research_included"] is True
    assert body["evidence_scope"]["research_documents_scanned"] == 1
    assert body["cloud_processing"] is False


def test_lecture_knowledge_graph_has_provenance_and_limited_edge_semantics(client):
    import json

    job_id = "2" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 12.5, "text": "Mitochondria generate cellular energy through oxidative phosphorylation."},
        {"start": 27, "text": "Ribosomes synthesize proteins by translating messenger RNA."},
        {"start": 42, "text": "Mitochondria and ribosomes are cellular structures."},
    ]}), encoding="utf-8")

    response = client.get(f"/api/v1/videos/{job_id}/knowledge-graph")
    assert response.status_code == 200
    body = response.json()
    assert body["cloud_processing"] is False
    assert body["method"] == "extractive_term_cooccurrence"
    assert body["concept_count"] > 0
    assert all(node["evidence"] and node["sources"] for node in body["nodes"])
    assert all(edge["relation"] == "co-mentioned" and edge["evidence"] for edge in body["edges"])
    assert body["relationship_count"] > 0, "shared source segments should create co-mention links"
    assert "does not establish a causal" in " ".join(body["limitations"])
    assert any(item["timestamp_seconds"] == 12.5 for node in body["nodes"] for item in node["evidence"])


def test_lecture_knowledge_graph_validates_limits_and_missing_source(client):
    job_id = "1" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(
        '{"segments":[{"start":1,"text":"Mitochondria generate cellular energy through oxidative phosphorylation."}]}',
        encoding="utf-8",
    )
    assert client.get(f"/api/v1/videos/{job_id}/knowledge-graph?max_concepts=2").status_code == 422
    assert client.get(f"/api/v1/videos/{'0' * 32}/knowledge-graph").status_code == 404


def test_learner_knowledge_graph_merges_concepts_across_lectures_with_provenance(client):
    import json

    job_ids = ["a" * 32, "b" * 32]
    lecture_text = [
        "Mitochondria generate cellular energy through oxidative phosphorylation. Ribosomes synthesize proteins by translating messenger RNA. Mitochondria and ribosomes are cellular structures.",
        "Mitochondria generate cellular energy through oxidative phosphorylation. Photosynthesis converts sunlight into chemical energy in green plants. Mitochondria support cellular energy production.",
    ]
    for job_id, text in zip(job_ids, lecture_text):
        job_dir = main.JOB_DIR / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "source.mp4").write_bytes(b"video")
        (job_dir / "transcript.json").write_text(json.dumps({
            "segments": [{"start": 10, "text": text}]
        }), encoding="utf-8")

    response = client.get("/api/v1/knowledge-graph")
    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "learner_local_library"
    assert body["cloud_processing"] is False
    assert body["processed_lecture_count"] == 2
    assert body["available_lecture_count"] == 2
    assert set(body["processed_job_ids"]) == set(job_ids)
    mitochondria = next(node for node in body["nodes"] if node["label"].casefold() == "phosphorylation")
    assert mitochondria["lecture_count"] == 2
    assert set(mitochondria["job_ids"]) == set(job_ids)
    assert all(item["job_id"] in job_ids for item in mitochondria["evidence"])
    assert all(edge["relation"] == "co-mentioned-within-lecture" for edge in body["edges"])
    assert "not evidence of causality" in " ".join(body["limitations"])


def test_learner_knowledge_graph_validates_limits_and_handles_empty_library(client):
    assert client.get("/api/v1/knowledge-graph?max_jobs=0").status_code == 422
    assert client.get("/api/v1/knowledge-graph?max_concepts=2").status_code == 422
    response = client.get("/api/v1/knowledge-graph")
    assert response.status_code == 200
    assert response.json()["processed_lecture_count"] == 0
    assert response.json()["nodes"] == []
    assert response.json()["edges"] == []



def test_research_knowledge_graph_merges_lecture_and_pdf_terms_with_source_provenance(client, monkeypatch, tmp_path):
    import json

    job_id = "e" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    lecture_text = (
        "Mitochondria drive oxidative phosphorylation and phosphorylation supports ATP production. "
        "Mitochondria use oxidative phosphorylation to generate cellular energy."
    )
    (job_dir / "transcript.json").write_text(json.dumps({
        "segments": [{"start": 24, "text": lecture_text}]
    }), encoding="utf-8")

    research_root = tmp_path / "research"
    document_id = "f" * 32
    document_dir = research_root / document_id
    document_dir.mkdir(parents=True)
    (document_dir / "document.json").write_text(json.dumps({
        "metadata": {"document_id": document_id, "filename": "cell-energy-review.pdf"},
        "pages": [{
            "page_number": 9,
            "text": (
                "Oxidative phosphorylation is central to mitochondria. "
                "Phosphorylation supports mitochondrial ATP production. "
                "Mitochondria regulate phosphorylation pathways."
            ),
        }],
        "sections": [{"heading": "Results", "page_start": 9, "page_end": 9}],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)

    response = client.get("/api/v1/research-knowledge-graph")
    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "learner_lectures_and_research_library"
    assert body["processed_lecture_count"] == 1
    assert body["processed_document_count"] == 1
    assert body["cloud_processing"] is False
    shared = next(node for node in body["nodes"] if node["label"].casefold() == "phosphorylation")
    assert shared["cross_source"] is True
    assert shared["source_types"] == ["lecture", "research_paper"]
    assert shared["job_ids"] == [job_id]
    assert shared["document_ids"] == [document_id]
    assert any(item.get("page_number") == 9 and item.get("section") == "Results" for item in shared["evidence"])
    assert any(item.get("timestamp_seconds") == 24 for item in shared["evidence"])
    assert all(edge["relation"] in {
        "co-mentioned-within-lecture-segment", "co-mentioned-on-research-page"
    } for edge in body["edges"])
    assert "exact labels only" in " ".join(body["limitations"])


def test_research_knowledge_graph_validates_limits_and_handles_empty_sources(client):
    assert client.get("/api/v1/research-knowledge-graph?max_jobs=0").status_code == 422
    assert client.get("/api/v1/research-knowledge-graph?max_documents=0").status_code == 422
    assert client.get("/api/v1/research-knowledge-graph?max_concepts=2").status_code == 422
    response = client.get("/api/v1/research-knowledge-graph")
    assert response.status_code == 200
    assert response.json()["nodes"] == []
    assert response.json()["edges"] == []


def test_learner_learning_analytics_aggregates_observed_signals_without_mastery_score(client):
    import json
    from datetime import datetime, timedelta, timezone

    job_ids = ["c" * 32, "d" * 32]
    texts = [
        "Mitochondria generate cellular energy through oxidative phosphorylation. Ribosomes synthesize proteins by translating messenger RNA.",
        "Mitochondria support cellular energy production through oxidative phosphorylation. Photosynthesis converts sunlight into chemical energy in green plants.",
    ]
    for job_id, content in zip(job_ids, texts):
        folder = main.JOB_DIR / job_id
        folder.mkdir(parents=True)
        (folder / "source.mp4").write_bytes(b"video")
        (folder / "transcript.json").write_text(json.dumps({
            "segments": [{"start": 10, "text": content}]
        }), encoding="utf-8")

    cards = client.get(f"/api/v1/videos/{job_ids[0]}/flashcards").json()["cards"]
    target = next(card for card in cards if card["answer"].casefold() == "phosphorylation")
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    (main.JOB_DIR / job_ids[0] / "flashcard_reviews.json").write_text(json.dumps({
        target["card_id"]: {
            "last_rating": 0,
            "last_reviewed_at": past,
            "due_at": past,
            "repetitions": 0,
        }
    }), encoding="utf-8")
    (main.JOB_DIR / job_ids[0] / "quiz_attempts.json").write_text(json.dumps([
        {"card_id": target["card_id"], "quiz_id": "quiz-1", "is_correct": False},
        {"card_id": target["card_id"], "quiz_id": "quiz-1", "is_correct": False},
    ]), encoding="utf-8")
    (main.JOB_DIR / job_ids[0] / "exam_sessions.json").write_text(json.dumps([{
        "session_id": "exam-session",
        "evidence": {"S1": {"text": "Oxidative phosphorylation produces cellular energy."}},
        "questions": [
            {"question_id": "q1", "evidence_ids": ["S1"]},
            {"question_id": "q2", "evidence_ids": ["S1"]},
        ],
        "attempts": [
            {"question_id": "q1", "is_correct": False},
            {"question_id": "q2", "is_correct": False},
        ],
    }]), encoding="utf-8")

    response = client.get("/api/v1/learning-analytics")
    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "learner_local_library"
    assert body["cloud_processing"] is False
    assert body["processed_lecture_count"] == 2
    assert body["summary"]["review_events"] == 1
    assert body["summary"]["due_flashcards"] == 1
    assert body["summary"]["quiz_attempts"] == 2
    assert body["summary"]["incorrect_quiz_attempts"] == 2
    assert body["summary"]["exam_attempts"] == 2
    assert body["summary"]["incorrect_exam_attempts"] == 2
    concept = next(item for item in body["concepts"] if item["label"].casefold() == "phosphorylation")
    assert concept["lecture_count"] == 2
    assert concept["ratings"]["again"] == 1
    assert concept["flashcard_count"] >= 1
    assert concept["review_events"] == 1
    assert concept["exam_attempts"] == 2
    assert concept["incorrect_exam_attempts"] == 2
    assert concept["signal"] == "repeated_exam_errors"
    assert "mastery_score" not in concept
    assert any("No mastery percentage" in item for item in body["limitations"])



def test_library_exam_attempts_feed_learning_analytics_and_adaptive_review(client):
    import json

    job_ids = ["f" * 32, "9" * 32]
    for job_id, content in zip(job_ids, [
        "Mitochondria generate cellular energy through oxidative phosphorylation.",
        "Oxidative phosphorylation supports ATP production in mitochondria.",
    ]):
        folder = main.JOB_DIR / job_id
        folder.mkdir(parents=True)
        (folder / "source.mp4").write_bytes(b"video")
        (folder / "transcript.json").write_text(json.dumps({
            "segments": [{"start": 12, "text": content}]
        }), encoding="utf-8")

    cards = client.get(f"/api/v1/videos/{job_ids[0]}/flashcards").json()["cards"]
    target = next(card for card in cards if card["answer"].casefold() == "phosphorylation")
    session = {
        "session_id": "a" * 32,
        "lecture_ids": job_ids,
        "questions": [
            {"question_id": "library-q1", "evidence_ids": ["L1-S1"]},
            {"question_id": "library-q2", "evidence_ids": ["L2-S1"]},
            {"question_id": "library-q3", "evidence_ids": ["L2-S2"]},
        ],
        "evidence": {
            "L1-S1": {"job_id": job_ids[0], "text": "Oxidative phosphorylation generates ATP."},
            "L2-S1": {"job_id": job_ids[1], "text": "Oxidative phosphorylation occurs in mitochondria."},
            "L2-S2": {"job_id": job_ids[1], "text": "Photosynthesis captures light energy."},
        },
        "attempts": [
            {"question_id": "library-q1", "is_correct": False},
            {"question_id": "library-q2", "is_correct": False},
            {"question_id": "library-q3", "is_correct": False},
        ],
    }
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    (main.DATA_ROOT / "library_exam_sessions.json").write_text(
        json.dumps([session]), encoding="utf-8"
    )

    analytics = client.get("/api/v1/learning-analytics").json()
    assert analytics["summary"]["library_exam_attempts"] == 3
    assert analytics["summary"]["incorrect_library_exam_attempts"] == 3
    assert analytics["summary"]["unlinked_library_exam_attempts"] == 1
    assert analytics["summary"]["exam_attempts"] == 3
    concept = next(item for item in analytics["concepts"] if item["label"].casefold() == "phosphorylation")
    assert concept["exam_attempts"] == 2
    assert concept["incorrect_exam_attempts"] == 2
    assert "mastery_score" not in concept

    plan = client.get("/api/v1/study-plan?days=7&minutes_per_day=30").json()
    assert plan["progress"]["missed_ai_exam_questions"] >= 3
    retry_tasks = [
        task for day in plan["days"] for task in day["tasks"]
        if task["kind"] == "retry_exam_mistakes"
    ]
    assert any(
        source_id.startswith("library-exam:" + "a" * 32 + ":")
        for task in retry_tasks for source_id in task["source_ids"]
    )


def test_library_exam_session_store_rejects_oversized_or_malformed_records(client):
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    store = main.DATA_ROOT / "library_exam_sessions.json"
    store.write_text(json.dumps([{"session_id": "bad"}]), encoding="utf-8")
    response = client.get("/api/v1/learning-analytics")
    assert response.status_code == 500
    store.write_text("[]" + (" " * (5 * 1024 * 1024)), encoding="utf-8")
    response = client.get("/api/v1/learning-analytics")
    assert response.status_code == 500

def test_learner_learning_analytics_validates_limits_and_skips_empty_library(client):
    assert client.get("/api/v1/learning-analytics?max_jobs=0").status_code == 422
    assert client.get("/api/v1/learning-analytics?max_concepts=2").status_code == 422
    response = client.get("/api/v1/learning-analytics")
    assert response.status_code == 200
    assert response.json()["processed_lecture_count"] == 0
    assert response.json()["concepts"] == []



def test_research_pdf_upload_extracts_page_provenance(client, monkeypatch):
    class FakePage:
        def __init__(self, value):
            self.value = value

        def extract_text(self):
            return self.value

    class FakeReader:
        def __init__(self, stream, strict=False):
            self.is_encrypted = False
            self.pages = [FakePage("Abstract and methods"), FakePage("")]

    monkeypatch.setattr(main, "PdfReader", FakeReader)
    response = client.post(
        "/api/v1/research/documents",
        files={"file": ("paper.pdf", b"%PDF-1.7 fake-pdf-content", "application/pdf")},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "indexed"
    assert body["page_count"] == 2
    assert body["searchable_pages"] == 1
    assert body["scanned_or_empty_pages"] == 1
    assert body["cloud_processing"] is False
    document = client.get(f"/api/v1/research/documents/{body['document_id']}").json()
    assert document["pages"][0]["page_number"] == 1
    assert document["pages"][0]["text"] == "Abstract and methods"
    assert document["pages"][1]["extraction_status"] == "no_text_detected"


def test_research_pdf_rejects_non_pdf_signature(client):
    response = client.post(
        "/api/v1/research/documents",
        files={"file": ("paper.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert response.status_code == 422


def test_research_pdf_rejects_wrong_extension(client):
    response = client.post(
        "/api/v1/research/documents",
        files={"file": ("paper.docx", b"%PDF-1.7", "application/pdf")},
    )
    assert response.status_code == 415


def test_research_pdf_enforces_page_limit_and_cleans_up(client, monkeypatch):
    class FakePage:
        def extract_text(self):
            return "text"

    class FakeReader:
        def __init__(self, stream, strict=False):
            self.is_encrypted = False
            self.pages = [FakePage(), FakePage()]

    monkeypatch.setattr(main, "PdfReader", FakeReader)
    monkeypatch.setattr(main, "MAX_RESEARCH_PAGES", 1)
    response = client.post(
        "/api/v1/research/documents",
        files={"file": ("paper.pdf", b"%PDF-1.7 content", "application/pdf")},
    )
    assert response.status_code == 413
    assert not list((main.DATA_ROOT / "research").glob("*"))


def test_research_document_listing_and_invalid_ids(client):
    assert client.get("/api/v1/research/documents").json()["count"] == 0
    assert client.get("/api/v1/research/documents/not-valid").status_code == 400
    assert client.get(f"/api/v1/research/documents/{'a' * 32}").status_code == 404


def test_research_library_search_returns_page_provenance(client):
    research_dir = main.RESEARCH_DIR
    document_id = "b" * 32
    document_dir = research_dir / document_id
    document_dir.mkdir(parents=True, exist_ok=True)
    (document_dir / "document.json").write_text(json.dumps({
        "metadata": {"document_id": document_id, "filename": "cell-therapy.pdf"},
        "pages": [
            {"page_number": 1, "text": "CAR T-cell therapy showed durable response.", "character_count": 43},
            {"page_number": 2, "text": "Methods included flow cytometry and viability analysis.", "character_count": 54},
        ],
    }), encoding="utf-8")
    response = client.get("/api/v1/research/search?q=CAR%20T-cell")
    body = response.json()
    assert response.status_code == 200
    assert body["count"] == 1
    assert body["results"][0]["filename"] == "cell-therapy.pdf"
    assert body["results"][0]["page_number"] == 1
    assert body["results"][0]["evidence_location"] == "page 1"
    assert body["cloud_processing"] is False


def test_research_library_search_validates_query_and_result_limit(client):
    assert client.get("/api/v1/research/search?q=x").status_code == 422
    assert client.get("/api/v1/research/search?q=cell&max_results=101").status_code == 422
    assert client.get("/api/v1/research/search?q=missing").json()["count"] == 0



def test_research_section_detection_keeps_page_provenance():
    pages = [
        {"page_number": 1, "text": "ABSTRACT\nWe evaluated a cell therapy approach.\nINTRODUCTION\nBackground details."},
        {"page_number": 2, "text": "METHODS\nPatients were enrolled.\nRESULTS\nResponse was observed."},
    ]
    sections = main.extract_research_sections(pages)
    assert [section["heading"] for section in sections] == ["Abstract", "Introduction", "Methods", "Results"]
    assert sections[0]["page_start"] == 1
    assert sections[1]["page_end"] == 1
    assert sections[2]["page_start"] == 2
    assert "Patients were enrolled." in sections[2]["text"]
    assert sections[2]["detection_method"] == "standalone_heading_heuristic"


def test_research_section_detection_does_not_infer_missing_sections():
    sections = main.extract_research_sections([
        {"page_number": 1, "text": "A paragraph about cell therapy without formal headings."}
    ])
    assert sections == []



def test_research_evidence_matrix_extracts_keyword_evidence_with_provenance(client):
    document_id = "a" * 32
    directory = main.RESEARCH_DIR / document_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "document.json").write_text(json.dumps({
        "metadata": {"filename": "evidence-paper.pdf", "page_count": 9},
        "sections": [
            {
                "heading": "Methods", "heading_as_found": "METHODS",
                "page_start": 3, "page_end": 4,
                "text": "This was a prospective cohort study. Patients received CAR T-cell infusion. The control group received standard of care.",
            },
            {
                "heading": "Results", "heading_as_found": "RESULTS",
                "page_start": 5, "page_end": 5,
                "text": "The primary endpoint was overall response rate. Overall survival increased with a hazard ratio of 0.72.",
            },
        ],
        "pages": [],
    }), encoding="utf-8")
    response = client.get(f"/api/v1/research/evidence-matrix/{document_id}")
    body = response.json()
    assert response.status_code == 200
    assert body["filename"] == "evidence-paper.pdf"
    assert body["cloud_processing"] is False
    assert body["matrix"]["study_design"][0]["page_start"] == 3
    assert "prospective cohort" in body["matrix"]["study_design"][0]["text"]
    assert body["matrix"]["population"][0]["section"] == "Methods"
    assert "CAR T-cell infusion" in body["matrix"]["intervention"][0]["text"]
    assert body["matrix"]["comparator"][0]["page_end"] == 4
    assert body["matrix"]["outcomes"][0]["page_start"] == 5
    assert any("not validated study annotations" in item for item in body["limitations"])


def test_research_evidence_matrix_uses_exact_page_match_when_available(client):
    document_id = "e" * 32
    directory = main.RESEARCH_DIR / document_id
    directory.mkdir(parents=True, exist_ok=True)
    evidence = "The primary endpoint was overall response rate."
    (directory / "document.json").write_text(json.dumps({
        "metadata": {"filename": "page-evidence.pdf", "page_count": 4},
        "sections": [{
            "heading": "Results", "heading_as_found": "RESULTS",
            "page_start": 2, "page_end": 4,
            "text": f"An unrelated sentence. {evidence}",
        }],
        "pages": [
            {"page_number": 2, "text": "An unrelated sentence."},
            {"page_number": 3, "text": f"Results\n{evidence}"},
            {"page_number": 4, "text": "A later discussion."},
        ],
    }), encoding="utf-8")
    response = client.get(f"/api/v1/research/evidence-matrix/{document_id}")
    body = response.json()
    item = body["matrix"]["outcomes"][0]
    assert response.status_code == 200
    assert item["page_start"] == item["page_end"] == 3
    assert item["page_match_method"] == "exact_normalized_text_match"
    assert any("exact normalized text match" in value for value in body["limitations"])


def test_research_evidence_matrix_validates_document_and_reports_empty_fields(client):
    assert client.get(f"/api/v1/research/evidence-matrix/{'f' * 32}").status_code == 404
    assert client.get("/api/v1/research/evidence-matrix/not-valid").status_code == 400
    document_id = "b" * 32
    directory = main.RESEARCH_DIR / document_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "document.json").write_text(json.dumps({
        "metadata": {"filename": "plain.pdf"},
        "sections": [{"heading": "Abstract", "page_start": 1, "page_end": 1, "text": "A general statement with no recognized evidence labels."}],
        "pages": [],
    }), encoding="utf-8")
    body = client.get(f"/api/v1/research/evidence-matrix/{document_id}").json()
    assert body["matrix"] == {}
    assert body["evidence_count"] == 0
    assert any("absent field" in item for item in body["limitations"])


def test_research_evidence_compare_aligns_provenance_without_synthesis(client):
    ids = ["1" * 32, "2" * 32]
    papers = [
        {
            "filename": "trial-a.pdf",
            "metadata": {"filename": "trial-a.pdf", "page_count": 5},
            "sections": [{"heading": "Methods", "heading_as_found": "METHODS",
                          "page_start": 2, "page_end": 3,
                          "text": "This was a prospective cohort study. Patients received CAR T-cell infusion."}],
            "pages": [{"page_number": 2, "text": "This was a prospective cohort study."},
                      {"page_number": 3, "text": "Patients received CAR T-cell infusion."}],
        },
        {
            "filename": "trial-b.pdf",
            "metadata": {"filename": "trial-b.pdf", "page_count": 7},
            "sections": [{"heading": "Results", "heading_as_found": "RESULTS",
                          "page_start": 6, "page_end": 7,
                          "text": "Overall survival increased in the treated group."}],
            "pages": [{"page_number": 6, "text": "Overall survival increased in the treated group."}],
        },
    ]
    for document_id, paper in zip(ids, papers):
        directory = main.RESEARCH_DIR / document_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "document.json").write_text(json.dumps({
            "metadata": paper["metadata"], "sections": paper["sections"], "pages": paper["pages"],
        }), encoding="utf-8")

    response = client.get(f"/api/v1/research/evidence-compare?document_ids={','.join(ids)}")
    body = response.json()
    assert response.status_code == 200
    assert body["document_count"] == 2
    assert body["evidence_count"] >= 3
    assert body["categories"]["study_design"][0]["filename"] == "trial-a.pdf"
    assert body["categories"]["study_design"][0]["page_start"] == 2
    assert body["categories"]["results"][0]["document_id"] == ids[1]
    assert body["cloud_processing"] is False
    assert any("No pooled effect" in item for item in body["limitations"])


def test_research_evidence_compare_validates_selection_and_missing_documents(client):
    assert client.get("/api/v1/research/evidence-compare?document_ids=bad").status_code == 422
    assert client.get(f"/api/v1/research/evidence-compare?document_ids={'a' * 32},{'b' * 32}").status_code == 404
    assert client.get(f"/api/v1/research/evidence-compare?document_ids={'z' * 32},{'b' * 32}").status_code == 400


def test_research_compare_aligns_sections_without_claiming_synthesis(client):
    ids = ["c" * 32, "d" * 32]
    papers = [
        {"filename": "paper-a.pdf", "sections": [
            {"heading": "Methods", "heading_as_found": "METHODS", "page_start": 2, "page_end": 3, "text": "Flow cytometry was used."},
            {"heading": "Results", "heading_as_found": "RESULTS", "page_start": 4, "page_end": 4, "text": "Viability increased."},
        ]},
        {"filename": "paper-b.pdf", "sections": [
            {"heading": "Methods", "heading_as_found": "Materials and Methods", "page_start": 5, "page_end": 6, "text": "Cells were assessed by flow cytometry."},
        ]},
    ]
    for document_id, paper in zip(ids, papers):
        directory = main.RESEARCH_DIR / document_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "document.json").write_text(json.dumps({
            "metadata": {"filename": paper["filename"], "page_count": 8},
            "sections": paper["sections"],
            "pages": [],
        }), encoding="utf-8")
    response = client.get(f"/api/v1/research/compare?document_ids={','.join(ids)}")
    body = response.json()
    assert response.status_code == 200
    assert body["document_count"] == 2
    assert body["documents"][0]["sections"]["Methods"][0]["page_start"] == 2
    assert "Results" not in body["documents"][1]["sections"]
    assert "does not judge study quality" in body["limitations"][0]
    assert body["cloud_processing"] is False


def test_research_compare_requires_two_to_ten_valid_documents(client):
    assert client.get(f"/api/v1/research/compare?document_ids={'e' * 32}").status_code == 422
    assert client.get(f"/api/v1/research/compare?document_ids={'e' * 32},not-valid").status_code == 400
    assert client.get(f"/api/v1/research/compare?document_ids={'e' * 32},{'f' * 32}").status_code == 404



def test_research_knowledge_graph_includes_office_documents_with_block_provenance(client, monkeypatch, tmp_path):
    import json

    document_id = "a" * 32
    office_root = tmp_path / "documents"
    office_root.mkdir()
    (office_root / f"{document_id}.json").write_text(json.dumps({
        "metadata": {"document_id": document_id, "filename": "cell-therapy-review.docx", "format": "docx"},
        "blocks": [
            {
                "source_type": "paragraph",
                "source_index": 4,
                "heading_level": "Heading 2",
                "text": "Mitochondria regulate phosphorylation and phosphorylation supports ATP production.",
            },
            {
                "source_type": "table_row",
                "source_index": 2,
                "row_index": 3,
                "text": "Phosphorylation | mitochondrial ATP",
            },
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)

    response = client.get("/api/v1/research-knowledge-graph")
    assert response.status_code == 200
    body = response.json()
    assert body["processed_office_document_count"] == 1
    assert body["available_office_document_count"] == 1
    node = next(item for item in body["nodes"] if item["label"].casefold() == "phosphorylation")
    assert "office_document" in node["source_types"]
    assert node["office_document_count"] == 1
    assert node["research_document_count"] == 0
    assert node["document_ids"] == [document_id]
    assert any(
        item["filename"] == "cell-therapy-review.docx"
        and item["office_source_type"] == "paragraph"
        and item["source_index"] == 4
        and item["heading_level"] == "Heading 2"
        for item in node["evidence"]
    )
    assert any(
        item.get("office_source_type") == "table_row" and item.get("row_index") == 3
        for item in node["evidence"]
    )
    assert any(edge["relation"] == "co-mentioned-in-office-paragraph" for edge in body["edges"])
    assert any(edge["relation"] == "co-mentioned-in-office-table-row" for edge in body["edges"])
    assert body["cloud_processing"] is False


def test_research_knowledge_graph_skips_malformed_office_documents(client, monkeypatch, tmp_path):
    import json

    office_root = tmp_path / "documents"
    office_root.mkdir()
    (office_root / "broken.json").write_text("{not-json", encoding="utf-8")
    (office_root / "wrong-shape.json").write_text(json.dumps({"metadata": [], "blocks": {}}), encoding="utf-8")
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)
    response = client.get("/api/v1/research-knowledge-graph")
    assert response.status_code == 200
    assert response.json()["processed_office_document_count"] == 0
    assert response.json()["nodes"] == []


def test_research_knowledge_graph_preserves_pptx_slide_and_shape_provenance(client, monkeypatch, tmp_path):
    import json

    document_id = "b" * 32
    office_root = tmp_path / "documents"
    office_root.mkdir()
    (office_root / f"{document_id}.json").write_text(json.dumps({
        "metadata": {"document_id": document_id, "filename": "cell-therapy-slides.pptx", "format": "pptx"},
        "blocks": [
            {
                "source_type": "slide_text",
                "source_index": 6,
                "shape_index": 3,
                "text": "Hematopoietic transplantation requires cryopreservation.",
            },
            {
                "source_type": "slide_table_row",
                "source_index": 6,
                "shape_index": 5,
                "row_index": 2,
                "text": "Cryopreservation | viability | recovery",
            },
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)

    response = client.get("/api/v1/research-knowledge-graph")
    assert response.status_code == 200
    body = response.json()
    node = next(item for item in body["nodes"] if item["label"].casefold() == "cryopreservation")
    assert node["office_document_count"] == 1
    assert any(
        item["office_source_type"] == "slide_text"
        and item["source_index"] == 6
        and item["shape_index"] == 3
        for item in node["evidence"]
    )
    assert any(
        item["office_source_type"] == "slide_table_row"
        and item["source_index"] == 6
        and item["shape_index"] == 5
        and item["row_index"] == 2
        for item in node["evidence"]
    )
    relations = {edge["relation"] for edge in body["edges"]}
    assert "co-mentioned-in-office-slide-shape" in relations
    assert "co-mentioned-in-office-slide-table-row" in relations


def test_research_library_search_ranks_pdf_and_office_evidence_with_provenance(client, monkeypatch, tmp_path):
    import json

    research_root = tmp_path / "research"
    office_root = tmp_path / "documents"
    research_root.mkdir()
    office_root.mkdir()
    pdf_id = "1" * 32
    pdf_dir = research_root / pdf_id
    pdf_dir.mkdir()
    (pdf_dir / "document.json").write_text(json.dumps({
        "metadata": {"document_id": pdf_id, "filename": "mitochondria-review.pdf"},
        "sections": [{"heading": "Results", "page_start": 2, "page_end": 2}],
        "pages": [
            {"page_number": 1, "text": "A brief background about cell therapy."},
            {"page_number": 2, "text": "Mitochondrial oxidative phosphorylation supports cellular ATP production."},
        ],
    }), encoding="utf-8")
    docx_id = "2" * 32
    (office_root / f"{docx_id}.json").write_text(json.dumps({
        "metadata": {"document_id": docx_id, "filename": "mitochondria-notes.docx", "format": "docx"},
        "blocks": [{
            "source_type": "paragraph", "source_index": 5,
            "heading_level": "Heading 2",
            "text": "Mitochondrial pathways regulate cellular energy.",
        }],
    }), encoding="utf-8")
    pptx_id = "3" * 32
    (office_root / f"{pptx_id}.json").write_text(json.dumps({
        "metadata": {"document_id": pptx_id, "filename": "cell-metabolism.pptx", "format": "pptx"},
        "blocks": [{
            "source_type": "slide_text", "source_index": 7, "shape_index": 2,
            "text": "Oxidative phosphorylation produces ATP.",
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)

    response = client.get("/api/v1/research/search?q=mitochondrial%20oxidative%20phosphorylation&max_results=10")
    assert response.status_code == 200
    body = response.json()
    assert body["method"] == "local_bm25_hybrid_library_search"
    assert body["cloud_processing"] is False
    assert body["corpus_units"] == 4
    assert {item["source_type"] for item in body["results"]} == {"research_pdf", "office_document"}
    pdf_result = next(item for item in body["results"] if item["source_type"] == "research_pdf")
    assert pdf_result["filename"] == "mitochondria-review.pdf"
    assert pdf_result["page_number"] == 2
    assert pdf_result["section"] == "Results"
    assert pdf_result["evidence_location"] == "page 2"
    office_results = [item for item in body["results"] if item["source_type"] == "office_document"]
    assert any(item["evidence_location"] == "paragraph 5" for item in office_results)
    assert any(item["evidence_location"] == "slide 7, shape 2" for item in office_results)
    assert all(item["score"] > 0 and item["matched_terms"] for item in body["results"])
    assert "not semantic" in body["limitations"][0]


def test_research_library_search_handles_empty_and_malformed_office_sources(client, monkeypatch, tmp_path):
    research_root = tmp_path / "research"
    office_root = tmp_path / "documents"
    research_root.mkdir()
    office_root.mkdir()
    (office_root / "bad.json").write_text("{broken", encoding="utf-8")
    (office_root / "wrong-shape.json").write_text(json.dumps({"metadata": [], "blocks": {}}), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)
    response = client.get("/api/v1/research/search?q=cell")
    assert response.status_code == 200
    assert response.json()["count"] == 0
    assert response.json()["corpus_units"] == 0
    assert response.json()["cloud_processing"] is False


def test_research_library_hybrid_mode_can_retrieve_semantically_related_nonmatching_terms(client, monkeypatch, tmp_path):
    research_root = tmp_path / "research"
    office_root = tmp_path / "documents"
    research_root.mkdir()
    office_root.mkdir()
    for document_id, filename, text in [
        ("a" * 32, "heart-failure.pdf", "Cardiac pump dysfunction reduces ventricular output."),
        ("b" * 32, "kidney-study.pdf", "Renal filtration regulates electrolyte balance."),
    ]:
        folder = research_root / document_id
        folder.mkdir()
        (folder / "document.json").write_text(json.dumps({
            "metadata": {"document_id": document_id, "filename": filename},
            "pages": [{"page_number": 4, "text": text}],
            "sections": [{"heading": "Results", "page_start": 4, "page_end": 4}],
        }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)
    monkeypatch.setattr(main, "_semantic_search_scores", lambda query, corpus: ([0.91, 0.18], None))
    response = client.get("/api/v1/research/search?q=heart%20failure&mode=hybrid&max_results=10")
    assert response.status_code == 200
    body = response.json()
    assert body["semantic_enabled"] is True
    assert body["retrieval_mode"] == "hybrid_bm25_semantic_rrf"
    assert body["results"][0]["filename"] == "heart-failure.pdf"
    assert body["results"][0]["match_type"] == "hybrid_semantic"
    assert body["results"][0]["semantic_score"] == 0.91
    assert body["results"][0]["page_number"] == 4
    assert body["cloud_processing"] is False


def test_research_library_hybrid_mode_falls_back_to_bm25_when_local_model_unavailable(client, monkeypatch, tmp_path):
    research_root = tmp_path / "research"
    office_root = tmp_path / "documents"
    research_root.mkdir()
    office_root.mkdir()
    folder = research_root / ("c" * 32)
    folder.mkdir()
    (folder / "document.json").write_text(json.dumps({
        "metadata": {"document_id": "c" * 32, "filename": "cell-study.pdf"},
        "pages": [{"page_number": 2, "text": "Stem cell differentiation supports tissue repair."}],
        "sections": [],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setattr(main, "DOCUMENTS_DIR", office_root)
    monkeypatch.setattr(main, "_semantic_search_scores", lambda query, corpus: (None, "optional_fastembed_dependency_missing"))
    response = client.get("/api/v1/research/search?q=stem%20cell&mode=hybrid")
    assert response.status_code == 200
    body = response.json()
    assert body["semantic_enabled"] is False
    assert body["retrieval_mode"] == "bm25"
    assert body["semantic_fallback_reason"] == "optional_fastembed_dependency_missing"
    assert body["results"][0]["filename"] == "cell-study.pdf"
    assert body["results"][0]["match_type"] == "bm25_lexical"


def _exam_job(client):
    job_id = "e" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({
        "segments": [
            {"start": 1.0, "text": "CAR T cells are engineered to recognize a target antigen."},
            {"start": 8.0, "text": "The treatment can produce durable responses in selected patients."},
        ]
    }), encoding="utf-8")
    return job_id


def _fake_ollama(monkeypatch, response_text):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"response": response_text}).encode("utf-8")

    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())


def test_ai_exam_generates_questions_without_exposing_answer_key(client, monkeypatch):
    job_id = _exam_job(client)
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "What do CAR T cells recognize?",
        "options": ["A target antigen", "A random tissue", "Glucose", "Oxygen"],
        "correct_option_index": 0,
        "explanation": "The transcript says they are engineered to recognize a target antigen.",
        "evidence_ids": ["S1"],
    }]}))
    response = client.post(f"/api/v1/videos/{job_id}/exam", json={"question_count": 1, "difficulty": "easy"})
    assert response.status_code == 200
    body = response.json()
    assert body["question_count"] == 1
    assert body["cloud_processing"] is False
    assert "correct_option_index" not in body["questions"][0]
    assert "explanation" not in body["questions"][0]
    assert body["questions"][0]["evidence_ids"] == ["S1"]


def test_ai_exam_rejects_unknown_evidence_ids(client, monkeypatch):
    job_id = _exam_job(client)
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "Question?",
        "options": ["A", "B", "C", "D"],
        "correct_option_index": 0,
        "explanation": "Unsupported.",
        "evidence_ids": ["NOT-A-SOURCE"],
    }]}))
    response = client.post(f"/api/v1/videos/{job_id}/exam", json={"question_count": 1})
    assert response.status_code == 502


def test_ai_exam_attempt_returns_answer_and_evidence_only_after_submission(client, monkeypatch):
    job_id = _exam_job(client)
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "What do CAR T cells recognize?",
        "options": ["A target antigen", "A random tissue", "Glucose", "Oxygen"],
        "correct_option_index": 0,
        "explanation": "They are engineered to recognize a target antigen.",
        "evidence_ids": ["S1"],
    }]}))
    exam = client.post(f"/api/v1/videos/{job_id}/exam", json={"question_count": 1}).json()
    question = exam["questions"][0]
    result = client.post(f"/api/v1/videos/{job_id}/exam/attempts", json={
        "session_id": exam["session_id"],
        "question_id": question["question_id"],
        "selected_option_index": 0,
    })
    assert result.status_code == 200
    body = result.json()
    assert body["is_correct"] is True
    assert body["correct_answer"] == "A target antigen"
    assert body["evidence"][0]["evidence_id"] == "S1"
    assert body["cloud_processing"] is False
    duplicate = client.post(f"/api/v1/videos/{job_id}/exam/attempts", json={
        "session_id": exam["session_id"],
        "question_id": question["question_id"],
        "selected_option_index": 0,
    })
    assert duplicate.status_code == 409


def test_ai_exam_requires_local_model_and_valid_difficulty(client, monkeypatch):
    job_id = _exam_job(client)
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "none")
    assert client.post(f"/api/v1/videos/{job_id}/exam", json={"question_count": 1}).status_code == 503
    assert client.post(f"/api/v1/videos/{job_id}/exam", json={"question_count": 1, "difficulty": "expert"}).status_code == 422



def test_learning_diagnostics_returns_empty_without_inventing_concepts(client):
    response = client.get("/api/v1/learning-diagnostics")
    assert response.status_code == 200
    body = response.json()
    assert body["diagnostic_count"] == 0
    assert body["diagnostics"] == []
    assert body["cloud_processing"] is False
    assert any("No mastery score" in item for item in body["limitations"])


def test_learning_diagnostics_marks_sparse_activity_as_insufficient(client, monkeypatch):
    job_id = "a" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    monkeypatch.setattr(main, "generate_extractive_flashcards", lambda *args, **kwargs: {
        "cards": [{"card_id": "card-1", "answer": "Mitochondria", "timestamp_seconds": 12}],
    })

    response = client.get("/api/v1/learning-diagnostics")
    assert response.status_code == 200
    item = response.json()["diagnostics"][0]
    assert item["signal"] == "insufficient_evidence"
    assert item["confidence"] == "sparse"
    assert item["evidence_counts"]["quiz_attempts"] == 0
    assert item["evidence_counts"]["review_events"] == 0
    assert item["coverage"]["lecture_count"] == 1
    assert item["coverage"]["flashcard_count"] == 1
    assert item["coverage"]["job_ids"] == [job_id]
    assert item["coverage"]["last_reviewed_at"] is None


def test_learning_diagnostics_exposes_mixed_signals_without_averaging(client, monkeypatch):
    job_id = "b" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    monkeypatch.setattr(main, "generate_extractive_flashcards", lambda *args, **kwargs: {
        "cards": [{"card_id": "card-1", "answer": "Mitochondria", "timestamp_seconds": 12}],
    })
    (job_dir / "flashcard_reviews.json").write_text(json.dumps({
        "card-1": {
            "last_rating": 2,
            "last_reviewed_at": "2026-12-20T12:00:00Z",
            "due_at": "2099-01-01T00:00:00Z",
        },
    }), encoding="utf-8")
    (job_dir / "quiz_attempts.json").write_text(json.dumps([
        {"quiz_id": "quiz-1", "card_id": "card-1", "is_correct": False},
    ]), encoding="utf-8")

    response = client.get("/api/v1/learning-diagnostics")
    assert response.status_code == 200
    item = response.json()["diagnostics"][0]
    assert item["signal"] == "mixed_signals"
    assert item["evidence_counts"]["incorrect_quiz_attempts"] == 1
    assert item["evidence_counts"]["positive_review_ratings"] == 1
    assert item["coverage"]["review_rating_counts"]["good"] == 1
    assert item["coverage"]["last_reviewed_at"] == "2026-12-20T12:00:00Z"
    assert item["coverage"]["lecture_count"] == 1
    assert "do not establish why" in item["interpretation"]


def test_learning_diagnostics_validates_limits(client):
    assert client.get("/api/v1/learning-diagnostics?max_jobs=0").status_code == 422
    assert client.get("/api/v1/learning-diagnostics?max_concepts=2").status_code == 422


def test_library_study_plan_enforces_one_shared_daily_capacity(client, monkeypatch):
    job_ids = ["c" * 32, "d" * 32]
    for job_id in job_ids:
        job_dir = main.JOB_DIR / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "source.mp4").write_bytes(b"video")

    def fake_plan(job_id, days, minutes_per_day):
        return {
            "progress": {
                "total_flashcards": 3,
                "due_flashcards": 2,
                "new_flashcards": 1,
                "missed_quiz_questions": 1,
                "missed_ai_exam_questions": 1,
            },
            "days": [{
                "tasks": [
                    {"kind": "review_due", "source_ids": ["due-1", "due-2"]},
                    {"kind": "retry_mistakes", "source_ids": ["quiz-1"]},
                    {"kind": "retry_exam_mistakes", "source_ids": ["exam-1"]},
                    {"kind": "learn_new", "source_ids": ["new-1"]},
                ],
            }],
        }

    monkeypatch.setattr(main, "get_adaptive_study_plan", fake_plan)
    response = client.get("/api/v1/study-plan?days=2&minutes_per_day=10")
    assert response.status_code == 200
    body = response.json()
    assert body["processed_lecture_count"] == 2
    assert body["progress"]["due_flashcards"] == 4
    assert body["scheduled"]["due_flashcards"] == 4
    assert body["scheduled"]["quiz_retries"] == 2
    assert body["scheduled"]["ai_exam_retries"] == 0
    assert body["unscheduled"]["ai_exam_retries"] == 2
    assert all(day["estimated_minutes"] <= 10 for day in body["days"])
    assert all(task["job_id"] in job_ids for day in body["days"] for task in day["tasks"])
    assert body["cloud_processing"] is False


def test_library_study_plan_reports_unreadable_lecture_without_dropping_library(client, monkeypatch):
    readable_id = "e" * 32
    unreadable_id = "f" * 32
    for job_id in [readable_id, unreadable_id]:
        job_dir = main.JOB_DIR / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "source.mp4").write_bytes(b"video")

    def fake_plan(job_id, days, minutes_per_day):
        if job_id == unreadable_id:
            raise main.HTTPException(status_code=500, detail="Saved learning progress is invalid.")
        return {
            "progress": {
                "total_flashcards": 1,
                "due_flashcards": 0,
                "new_flashcards": 1,
                "missed_quiz_questions": 0,
                "missed_ai_exam_questions": 0,
            },
            "days": [{"tasks": [{"kind": "learn_new", "source_ids": ["new-1"]}]}],
        }

    monkeypatch.setattr(main, "get_adaptive_study_plan", fake_plan)
    response = client.get("/api/v1/study-plan?days=1&minutes_per_day=10")
    assert response.status_code == 200
    body = response.json()
    assert body["processed_lecture_count"] == 1
    assert body["available_lecture_count"] == 2
    assert body["skipped_lectures"][0]["job_id"] == unreadable_id
    assert body["scheduled"]["new_flashcards"] == 1


def test_library_study_plan_validates_limits(client):
    assert client.get("/api/v1/study-plan?days=0").status_code == 422
    assert client.get("/api/v1/study-plan?minutes_per_day=5").status_code == 422
    assert client.get("/api/v1/study-plan?max_jobs=0").status_code == 422


def test_learning_report_exports_markdown_with_source_traceability(client, monkeypatch):
    monkeypatch.setattr(main, "get_learner_learning_analytics", lambda **kwargs: {
        "processed_lecture_count": 1,
        "available_lecture_count": 1,
        "summary": {
            "flashcards": 2,
            "due_flashcards": 1,
            "quiz_attempts": 2,
            "incorrect_quiz_attempts": 1,
            "exam_attempts": 1,
            "incorrect_exam_attempts": 0,
        },
        "limitations": ["Activity is not mastery."],
    })
    monkeypatch.setattr(main, "get_learning_diagnostics", lambda **kwargs: {
        "diagnostics": [{
            "label": "Cell | cycle",
            "signal": "repeated_retrieval_errors",
            "confidence": "limited",
            "coverage": {
                "lecture_count": 1,
                "flashcard_count": 2,
                "job_ids": ["a" * 32],
            },
            "evidence_counts": {
                "incorrect_quiz_attempts": 1,
                "incorrect_ai_exam_attempts": 0,
                "due_flashcards": 1,
            },
            "interpretation": "Observed difficulty.",
            "recommended_actions": ["Review source"],
        }],
        "limitations": ["No mastery score."],
    })
    monkeypatch.setattr(main, "get_library_adaptive_study_plan", lambda **kwargs: {
        "horizon_days": 7,
        "minutes_per_day": 30,
        "processed_lecture_count": 1,
        "available_lecture_count": 1,
        "scheduled": {"due_flashcards": 1, "quiz_retries": 1, "ai_exam_retries": 0, "new_flashcards": 0},
        "days": [{
            "day_number": 1,
            "date": "2026-12-22",
            "estimated_minutes": 6,
            "capacity_minutes": 30,
            "tasks": [{
                "title": "Review due flashcards",
                "item_count": 1,
                "estimated_minutes": 2,
                "job_id": "a" * 32,
                "source_ids": ["card-1"],
            }],
        }],
        "skipped_lectures": [],
        "limitations": ["Time estimates are heuristic."],
    })

    response = client.get("/api/v1/learning-report")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'attachment; filename="ai-student-learning-report.md"' in response.headers["content-disposition"]
    report = response.text
    assert "# AI Student — Learning Report" in report
    assert "Cell \\| cycle" in report
    assert "Source lecture IDs" in report
    assert "card-1" in report
    assert "No mastery score." in report
    assert report.count("\n") > 10


def test_learning_report_validates_export_limits(client):
    assert client.get("/api/v1/learning-report?days=0").status_code == 422
    assert client.get("/api/v1/learning-report?max_concepts=1").status_code == 422



def test_library_study_calendar_exports_all_day_events_with_source_provenance(client, monkeypatch):
    monkeypatch.setattr(main, "get_library_adaptive_study_plan", lambda **kwargs: {
        "processed_lecture_count": 2,
        "days": [{
            "date": "2026-12-23",
            "tasks": [{
                "title": "Review due cards, part 1",
                "estimated_minutes": 8,
                "job_id": "a" * 32,
                "source_ids": ["card-1", "quiz-2"],
            }],
        }, {
            "date": "2026-12-24",
            "tasks": [{
                "title": "Revisit CAR; T mistakes",
                "estimated_minutes": 5,
                "job_id": "b" * 32,
                "source_ids": ["exam-session:question-3"],
            }],
        }],
    })
    response = client.get("/api/v1/study-plan/calendar.ics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert 'attachment; filename="ai-student-study-plan.ics"' in response.headers["content-disposition"]
    calendar = response.text
    assert calendar.startswith("BEGIN:VCALENDAR\r\n")
    assert calendar.count("BEGIN:VEVENT") == 2
    assert "DTSTART;VALUE=DATE:20261223" in calendar
    assert "DTEND;VALUE=DATE:20261224" in calendar
    assert "SUMMARY:Review due cards\\, part 1" in calendar
    assert "CAR\\; T mistakes" in calendar
    unfolded = calendar.replace("\\r\\n ", "")
    assert "Lecture ID: " + "a" * 32 in unfolded
    assert "card-1\\, quiz-2" in unfolded
    assert "All-day placeholder" in calendar
    assert "X-AI-STUDENT-EVENT-COUNT:2" in calendar
    assert calendar.endswith("END:VCALENDAR\r\n")


def test_library_study_calendar_handles_empty_plan_and_validates_limits(client, monkeypatch):
    monkeypatch.setattr(main, "get_library_adaptive_study_plan", lambda **kwargs: {
        "processed_lecture_count": 0,
        "days": [{"date": "2026-12-23", "tasks": []}],
    })
    response = client.get("/api/v1/study-plan/calendar.ics")
    assert response.status_code == 200
    assert "BEGIN:VEVENT" not in response.text
    assert "X-AI-STUDENT-EVENT-COUNT:0" in response.text
    assert client.get("/api/v1/study-plan/calendar.ics?days=0").status_code == 422
    assert client.get("/api/v1/study-plan/calendar.ics?minutes_per_day=5").status_code == 422
    assert client.get("/api/v1/study-plan/calendar.ics?max_jobs=0").status_code == 422




def test_library_practice_stages_hints_feedback_and_solution_after_attempt(client, monkeypatch):
    job_ids = ["7" * 32, "8" * 32]
    for job_id, timestamp, content in [
        (job_ids[0], 14.0, "CAR T cells are engineered to recognize a target antigen."),
        (job_ids[1], 28.0, "Target recognition can activate the engineered T cell response."),
    ]:
        folder = main.JOB_DIR / job_id
        folder.mkdir(parents=True)
        (folder / "source.mp4").write_bytes(b"video")
        (folder / "transcript.json").write_text(json.dumps({
            "segments": [{"start": timestamp, "text": content}]
        }), encoding="utf-8")

    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    responses = iter(["Start by identifying the target.", "Your step identifies the target; next connect recognition to activation.", "The source-supported sequence is recognition followed by activation."])
    class FakeResponse:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return json.dumps({"response": next(responses)}).encode("utf-8")
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())

    start = client.post("/api/v1/library/practice", json={
        "question": "Explain CAR T target recognition",
        "max_lectures": 10,
    })
    assert start.status_code == 200
    body = start.json()
    assert body["stage"] == "awaiting_step"
    assert "final answer" not in body["hint"].casefold()
    assert {item["job_id"] for item in body["evidence"]} == set(job_ids)
    assert body["cloud_processing"] is False

    premature = client.post("/api/v1/library/practice/solution", json={"session_id": body["session_id"]})
    assert premature.status_code == 409

    step = client.post("/api/v1/library/practice/step", json={
        "session_id": body["session_id"],
        "learner_step": "The engineered cell recognizes its target antigen.",
    })
    assert step.status_code == 200
    assert step.json()["step_count"] == 1
    assert step.json()["can_reveal_solution"] is True

    solution = client.post("/api/v1/library/practice/solution", json={"session_id": body["session_id"]})
    assert solution.status_code == 200
    assert solution.json()["stage"] == "solution_revealed"
    assert "recognition followed by activation" in solution.json()["solution"]
    assert solution.json()["evidence"][0]["evidence_id"].startswith("P")

    # A revealed solution is a terminal state: no more learner steps or repeated
    # solution-generation calls should be accepted for the same session.
    late_step = client.post("/api/v1/library/practice/step", json={
        "session_id": body["session_id"],
        "learner_step": "A late step after the solution.",
    })
    assert late_step.status_code == 409
    repeated_solution = client.post("/api/v1/library/practice/solution", json={
        "session_id": body["session_id"],
    })
    assert repeated_solution.status_code == 409


def test_library_practice_rejects_malformed_saved_state(client, monkeypatch):
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    store = main.DATA_ROOT / "library_practice_sessions.json"
    store.write_text(json.dumps({
        "z" * 32: {
            "session_id": "y" * 32,
            "stage": "unknown",
            "question": "A question",
            "hint": "A hint",
            "evidence": [],
            "attempts": [],
        }
    }), encoding="utf-8")
    response = client.post("/api/v1/library/practice/step", json={
        "session_id": "z" * 32,
        "learner_step": "A step",
    })
    assert response.status_code == 500
    assert response.json()["detail"] == "Saved practice sessions are invalid."


def test_library_practice_enforces_eight_step_limit_before_model_call(client, monkeypatch):
    session_id = "a" * 32
    session = {
        "session_id": session_id,
        "stage": "awaiting_step",
        "question": "Explain the mechanism",
        "hint": "Start with the first mechanism.",
        "evidence": [{"evidence_id": "P1", "job_id": "b" * 32, "source": "transcript",
                      "timestamp_seconds": 1.0, "text": "Source evidence."}],
        "attempts": [
            {"learner_step": f"Step {index}", "feedback": "Continue.", "submitted_at": "2026-12-29T00:00:00Z"}
            for index in range(8)
        ],
    }
    main._write_library_practice_sessions({session_id: session})
    monkeypatch.setattr(main, "_run_practice_prompt", lambda prompt: pytest.fail("Model must not run after step limit."))
    response = client.post("/api/v1/library/practice/step", json={
        "session_id": session_id,
        "learner_step": "A ninth step",
    })
    assert response.status_code == 409
    assert "eight-step limit" in response.json()["detail"]


def test_library_practice_store_writer_is_atomic_and_size_bounded(monkeypatch):
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    store = main.DATA_ROOT / "library_practice_sessions.json"
    store.write_text('{"existing": true}', encoding="utf-8")
    with pytest.raises(main.HTTPException) as error:
        main._write_library_practice_sessions({"x" * 32: {"payload": "x" * (5 * 1024 * 1024)}})
    assert error.value.status_code == 413
    assert store.read_text(encoding="utf-8") == '{"existing": true}'
    assert not store.with_name(store.name + ".tmp").exists()


def test_library_practice_requires_source_evidence_and_valid_session(client, monkeypatch):
    folder = main.JOB_DIR / ("6" * 32)
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(b"video")
    (folder / "transcript.json").write_text(json.dumps({
        "segments": [{"start": 2, "text": "Mitochondria support cellular respiration."}],
    }), encoding="utf-8")
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "none")
    missing = client.post("/api/v1/library/practice", json={"question": "What is photosynthesis?"})
    assert missing.status_code == 409
    assert client.post("/api/v1/library/practice", json={"question": "the and is"}).status_code == 400
    assert client.post("/api/v1/library/practice/step", json={
        "session_id": "x" * 32, "learner_step": "A step"
    }).status_code == 404
    assert client.post("/api/v1/library/practice/solution", json={
        "session_id": "x" * 32
    }).status_code == 404


def test_library_tutor_retrieves_across_lectures_and_preserves_source_ids(client, monkeypatch):
    first_id = "1" * 32
    second_id = "2" * 32
    for job_id, timestamp, text in [
        (first_id, 12.5, "CAR T cells recognize a target antigen."),
        (second_id, 38.0, "CAR T treatment can produce durable responses in selected patients."),
    ]:
        folder = main.JOB_DIR / job_id
        folder.mkdir(parents=True)
        (folder / "source.mp4").write_bytes(b"video")
        (folder / "transcript.json").write_text(json.dumps({
            "segments": [{"start": timestamp, "text": text}],
        }), encoding="utf-8")
    _fake_ollama(monkeypatch, "The lectures describe target recognition and clinical response.")
    response = client.post("/api/v1/library/tutor", json={
        "question": "Explain CAR T treatment",
        "max_lectures": 10,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["cloud_processing"] is False
    assert body["processed_lecture_count"] == 2
    assert body["answer"].startswith("The lectures")
    assert {item["job_id"] for item in body["evidence"]} == {first_id, second_id}
    assert all(item["evidence_id"].startswith("L") for item in body["evidence"])
    assert all(item["timestamp_seconds"] in {12.5, 38.0} for item in body["evidence"])
    assert "keyword-retrieved" in body["limitation"]


def test_library_tutor_refuses_to_answer_without_matching_evidence(client, monkeypatch):
    folder = main.JOB_DIR / ("3" * 32)
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(b"video")
    (folder / "transcript.json").write_text(json.dumps({
        "segments": [{"start": 2, "text": "A lecture about mitochondria and cellular respiration."}],
    }), encoding="utf-8")
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "none")
    response = client.post("/api/v1/library/tutor", json={"question": "What is photosynthesis?"})
    assert response.status_code == 409
    assert "No answer was generated" in response.json()["detail"]


def test_library_tutor_validates_query_and_lecture_limit(client):
    assert client.post("/api/v1/library/tutor", json={"question": "the and is"}).status_code == 400
    assert client.post("/api/v1/library/tutor", json={"question": "cell", "max_lectures": 0}).status_code == 422
    assert client.post("/api/v1/library/tutor", json={"question": "cell", "max_lectures": 101}).status_code == 422



def _library_exam_job(job_id, first_text, second_text):
    folder = main.JOB_DIR / job_id
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(b"video")
    (folder / "transcript.json").write_text(json.dumps({
        "segments": [
            {"start": 3.0, "text": first_text},
            {"start": 9.0, "text": second_text},
        ],
    }), encoding="utf-8")
    return job_id


def test_library_exam_spans_multiple_lectures_and_hides_answer_key(client, monkeypatch):
    first_id = "a" * 32
    second_id = "b" * 32
    _library_exam_job(first_id, "CAR T cells recognize a target antigen.", "Engineered cells can attack selected target cells.")
    _library_exam_job(second_id, "Hematopoietic stem cells support blood cell regeneration.", "Transplantation can restore hematopoiesis after conditioning.")
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "Which source-supported distinction separates these therapies?",
        "options": ["Targeted immune recognition", "Blood cell regeneration", "Photosynthesis", "Neural conduction"],
        "correct_option_index": 0,
        "explanation": "The cited lecture describes CAR T target recognition.",
        "evidence_ids": ["L1-S1", "L2-S1"],
    }]}))
    response = client.post("/api/v1/library/exam", json={"question_count": 1, "difficulty": "medium", "max_lectures": 10})
    assert response.status_code == 200
    body = response.json()
    assert body["lecture_count"] == 2
    assert set(body["lecture_ids"]) == {first_id, second_id}
    assert body["cloud_processing"] is False
    question = body["questions"][0]
    assert "correct_option_index" not in question
    assert "explanation" not in question
    assert question["evidence_ids"] == ["L1-S1", "L2-S1"]

    result = client.post("/api/v1/library/exam/attempts", json={
        "session_id": body["session_id"],
        "question_id": question["question_id"],
        "selected_option_index": 0,
    })
    assert result.status_code == 200
    graded = result.json()
    assert graded["is_correct"] is True
    assert len(graded["evidence"]) == 2
    assert {item["job_id"] for item in graded["evidence"]} == {first_id, second_id}
    duplicate = client.post("/api/v1/library/exam/attempts", json={
        "session_id": body["session_id"],
        "question_id": question["question_id"],
        "selected_option_index": 0,
    })
    assert duplicate.status_code == 409


def test_library_exam_requires_two_evidence_bearing_lectures(client, monkeypatch):
    _library_exam_job("c" * 32, "A lecture explains stem cells.", "Stem cells can self-renew.")
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "none")
    response = client.post("/api/v1/library/exam", json={"question_count": 1})
    assert response.status_code == 409
    assert "At least two processed lectures" in response.json()["detail"]


def test_library_exam_rejects_questions_that_only_cover_one_lecture(client, monkeypatch):
    _library_exam_job("f" * 32, "CAR T cells recognize a target antigen.", "Engineered cells can attack selected target cells.")
    _library_exam_job("1" * 32, "Stem cells support regeneration.", "Transplantation can restore hematopoiesis.")
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "What is one fact from the lecture?",
        "options": ["A", "B", "C", "D"],
        "correct_option_index": 0,
        "explanation": "The excerpt supports this.",
        "evidence_ids": ["L1-S1"],
    }]}))
    response = client.post("/api/v1/library/exam", json={"question_count": 1})
    assert response.status_code == 502
    assert "library exam validation" in response.json()["detail"]


def test_library_exam_rejects_unknown_evidence_and_invalid_limits(client, monkeypatch):
    _library_exam_job("d" * 32, "CAR T cells recognize a target antigen.", "Engineered cells can attack selected target cells.")
    _library_exam_job("e" * 32, "Stem cells support regeneration.", "Transplantation can restore hematopoiesis.")
    _fake_ollama(monkeypatch, json.dumps({"questions": [{
        "question": "Unsupported question?",
        "options": ["A", "B", "C", "D"],
        "correct_option_index": 0,
        "explanation": "No valid citation.",
        "evidence_ids": ["NOT-REAL"],
    }]}))
    assert client.post("/api/v1/library/exam", json={"question_count": 1}).status_code == 502
    assert client.post("/api/v1/library/exam", json={"question_count": 1, "max_lectures": 1}).status_code == 422
    assert client.post("/api/v1/library/exam", json={"question_count": 11}).status_code == 422


def test_research_document_loader_rejects_oversized_saved_json(client, tmp_path, monkeypatch):
    document_id = "f" * 32
    directory = main.RESEARCH_DIR / document_id
    directory.mkdir(parents=True)
    path = directory / "document.json"
    path.write_text(json.dumps({"metadata": {"document_id": document_id}, "pages": []}) + (" " * 64), encoding="utf-8")
    monkeypatch.setattr(main, "MAX_STORED_RESEARCH_BYTES", 32)
    response = client.get(f"/api/v1/research/documents/{document_id}")
    assert response.status_code == 500


def test_research_document_loader_rejects_invalid_page_shapes(client):
    document_id = "e" * 32
    directory = main.RESEARCH_DIR / document_id
    directory.mkdir(parents=True)
    (directory / "document.json").write_text(json.dumps({
        "metadata": {"document_id": document_id},
        "pages": [{"page_number": 1, "text": ["not", "text"]}],
        "sections": [],
    }), encoding="utf-8")
    response = client.get(f"/api/v1/research/documents/{document_id}")
    assert response.status_code == 500


def test_research_library_search_skips_corrupt_pdf_documents(client, tmp_path, monkeypatch):
    research_root = tmp_path / "research"
    research_root.mkdir()
    bad = research_root / ("a" * 32)
    bad.mkdir()
    (bad / "document.json").write_text("{broken", encoding="utf-8")
    valid_id = "b" * 32
    valid = research_root / valid_id
    valid.mkdir()
    (valid / "document.json").write_text(json.dumps({
        "metadata": {"document_id": valid_id, "filename": "valid.pdf"},
        "pages": [{"page_number": 1, "text": "Mitochondrial respiration and oxidative phosphorylation."}],
        "sections": [],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "RESEARCH_DIR", research_root)
    monkeypatch.setattr(main, "DOCUMENTS_DIR", tmp_path / "empty-office")
    response = client.get("/api/v1/research/search?q=mitochondrial")
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["filename"] == "valid.pdf"


def test_transcript_endpoint_rejects_malformed_saved_json(client):
    job_id = "2" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "transcript.json").write_text("{broken", encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/transcript")
    assert response.status_code == 500


def test_transcript_endpoint_rejects_oversized_saved_json(client, monkeypatch):
    job_id = "3" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "transcript.json").write_text(json.dumps({"segments": []}) + (" " * 128), encoding="utf-8")
    monkeypatch.setattr(main, "MAX_STORED_VIDEO_ARTIFACT_BYTES", 16, raising=False)
    response = client.get(f"/api/v1/videos/{job_id}/transcript")
    assert response.status_code == 500


def test_ocr_endpoint_rejects_malformed_saved_json(client):
    job_id = "4" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "ocr.json").write_text("not-json", encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 500


def test_ocr_endpoint_rejects_non_object_saved_json(client):
    job_id = "5" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "ocr.json").write_text(json.dumps(["unexpected", "list"]), encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 500


def test_bounded_json_reader_rejects_file_that_grows_after_stat(tmp_path):
    from fastapi import HTTPException

    path = tmp_path / "artifact.json"
    path.write_text(json.dumps({"ok": True}), encoding="utf-8")
    with pytest.raises(HTTPException):
        main._read_bounded_json_file(path, max_bytes=1)


def test_transcript_endpoint_rejects_invalid_segment_shape(client):
    job_id = "6" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "transcript.json").write_text(json.dumps({
        "job_id": job_id,
        "segments": [{"start": 0, "end": "later", "text": "unsafe"}],
    }), encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/transcript")
    assert response.status_code == 500


def test_ocr_endpoint_rejects_non_finite_timestamps(client):
    job_id = "7" * 32
    job_dir = main.JOB_DIR / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "ocr.json").write_text(json.dumps({
        "job_id": job_id,
        "results": [{"frame": "frame_1.jpg", "timestamp_seconds": float("nan"), "text": "unsafe"}],
    }), encoding="utf-8")
    response = client.get(f"/api/v1/videos/{job_id}/ocr")
    assert response.status_code == 500


def test_keyframe_manifest_reader_rejects_path_traversal(tmp_path):
    from fastapi import HTTPException

    path = tmp_path / "keyframes.json"
    path.write_text(json.dumps({
        "interval_seconds": 30,
        "frames": [{"file": "../secret.txt", "timestamp_seconds": 0}],
    }), encoding="utf-8")
    with pytest.raises(HTTPException):
        main._read_bounded_json_file(path, artifact_type="keyframes")


def test_library_practice_evidence_skips_corrupt_video_artifacts(tmp_path, monkeypatch):
    job_root = tmp_path / "jobs"
    job_id = "8" * 32
    job_dir = job_root / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text("{broken", encoding="utf-8")
    (job_dir / "ocr.json").write_text(json.dumps({
        "results": [{
            "frame": "frame_1.jpg",
            "timestamp_seconds": 1.5,
            "text": "Mitochondrial respiration and ATP production.",
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "JOB_DIR", job_root)
    evidence, selected, skipped = main._collect_library_practice_evidence("mitochondrial respiration", 5)
    assert selected == 1
    assert skipped == 1
    assert len(evidence) == 1
    assert evidence[0]["source"] == "slide OCR"


def test_library_practice_evidence_caps_aggregate_records(tmp_path, monkeypatch):
    job_root = tmp_path / "jobs"
    job_id = "9" * 32
    job_dir = job_root / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    (job_dir / "transcript.json").write_text(json.dumps({
        "segments": [
            {"start": index, "end": index + 0.5, "text": "Mitochondrial respiration evidence."}
            for index in range(2_050)
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(main, "JOB_DIR", job_root)
    evidence, selected, skipped = main._collect_library_practice_evidence("mitochondrial respiration", 5)
    assert selected == 1
    assert skipped == 0
    assert len(evidence) == 16
    assert len({item["timestamp_seconds"] for item in evidence}) == 16


def test_library_practice_sessions_can_be_listed_resumed_and_deleted(client):
    session_id = "a" * 32
    session = {
        "session_id": session_id,
        "stage": "awaiting_step",
        "question": "Explain the source-supported mechanism.",
        "hint": "Begin with the first observed step.",
        "evidence": [{
            "evidence_id": "P1",
            "job_id": "b" * 32,
            "source": "speech transcript",
            "timestamp_seconds": 12.5,
            "text": "A bounded source excerpt.",
            "matched_terms": ["mechanism"],
        }],
        "attempts": [{
            "learner_step": "The first intermediate step.",
            "feedback": "This is supported by the cited excerpt.",
            "submitted_at": "2026-12-29T00:00:00Z",
        }],
        "created_at": "2026-12-28T00:00:00Z",
        "updated_at": "2026-12-29T00:00:00Z",
    }
    main._write_library_practice_sessions({session_id: session})

    listing = client.get("/api/v1/library/practice/sessions?limit=5")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert listing.json()["sessions"][0]["attempt_count"] == 1
    assert "hint" not in listing.json()["sessions"][0]

    resumed = client.get(f"/api/v1/library/practice/sessions/{session_id}")
    assert resumed.status_code == 200
    assert resumed.json()["hint"] == session["hint"]
    assert resumed.json()["attempts"] == session["attempts"]
    assert resumed.json()["cloud_processing"] is False

    deleted = client.delete(f"/api/v1/library/practice/sessions/{session_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/library/practice/sessions/{session_id}").status_code == 404
    assert client.get("/api/v1/library/practice/sessions").json()["count"] == 0


def test_library_practice_session_recovery_rejects_invalid_ids(client):
    assert client.get("/api/v1/library/practice/sessions/not-an-id").status_code == 400
    assert client.delete("/api/v1/library/practice/sessions/not-an-id").status_code == 400


def test_library_practice_session_recovery_rejects_oversized_saved_evidence(client):
    session_id = "c" * 32
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    (main.DATA_ROOT / "library_practice_sessions.json").write_text(json.dumps({
        session_id: {
            "session_id": session_id,
            "stage": "awaiting_step",
            "question": "Explain this.",
            "hint": "Start here.",
            "evidence": [{
                "evidence_id": "P1",
                "job_id": "d" * 32,
                "source": "transcript",
                "timestamp_seconds": 0,
                "text": "x" * 1801,
                "matched_terms": [],
            }],
            "attempts": [],
        },
    }), encoding="utf-8")
    response = client.get("/api/v1/library/practice/sessions")
    assert response.status_code == 500
    assert response.json()["detail"] == "Saved practice sessions are invalid."


def test_library_practice_store_uses_unique_temporary_files(client, monkeypatch):
    main.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    session_id = "e" * 32
    session = {
        "session_id": session_id,
        "stage": "awaiting_step",
        "question": "Explain a mechanism.",
        "hint": "Start with evidence.",
        "evidence": [{
            "evidence_id": "P1",
            "job_id": "f" * 32,
            "source": "transcript",
            "timestamp_seconds": 1,
            "text": "Evidence excerpt.",
            "matched_terms": [],
        }],
        "attempts": [],
    }
    main._write_library_practice_sessions({session_id: session})
    store = main.DATA_ROOT / "library_practice_sessions.json"
    assert json.loads(store.read_text(encoding="utf-8"))[session_id]["question"] == session["question"]
    assert list(main.DATA_ROOT.glob("library_practice_sessions.json.*.tmp")) == []


def test_library_practice_caps_persisted_matched_terms(client, monkeypatch):
    job_id = "9" * 32
    folder = main.JOB_DIR / job_id
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(b"video")
    terms = [f"concept{index}" for index in range(30)]
    (folder / "transcript.json").write_text(json.dumps({
        "segments": [{"start": 4, "text": " ".join(terms) + " appear in this lecture excerpt."}],
    }), encoding="utf-8")
    monkeypatch.setenv("AI_STUDENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    _fake_ollama(monkeypatch, "Start by selecting one supported concept.")
    response = client.post("/api/v1/library/practice", json={
        "question": "Explain " + " ".join(terms),
        "max_lectures": 1,
    })
    assert response.status_code == 200
    body = response.json()
    assert len(body["evidence"][0]["matched_terms"]) == 20
    restored = client.get(f"/api/v1/library/practice/sessions/{body['session_id']}")
    assert restored.status_code == 200
