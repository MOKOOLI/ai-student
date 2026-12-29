"""Deterministic, local-first learning workbench endpoints.

These helpers structure learner-provided material; they do not claim model-generated
answers, language proficiency, psychometric validity, or mastery.
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pptx import Presentation
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/workbench", tags=["learning-workbench"])

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?؟])\s+")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


class SourceTextRequest(BaseModel):
    text: str = Field(min_length=40, max_length=30_000)
    title: str = Field(default="Untitled learning material", min_length=1, max_length=160)


class ProblemRequest(BaseModel):
    problem: str = Field(min_length=8, max_length=2_000)
    context: str = Field(default="", max_length=8_000)
    learner_level: str = Field(default="intermediate", pattern="^(beginner|intermediate|advanced)$")


class LanguageRequest(BaseModel):
    text: str = Field(min_length=40, max_length=12_000)
    target_language: str = Field(min_length=2, max_length=40)
    native_language: str = Field(default="", max_length=40)
    exercise_count: int = Field(default=5, ge=1, le=12)


class PresentationRequest(SourceTextRequest):
    slide_count: int = Field(default=8, ge=3, le=20)


class AudioScriptRequest(SourceTextRequest):
    max_chunks: int = Field(default=8, ge=2, le=20)


class PerformanceRequest(BaseModel):
    reviews_due: int = Field(default=0, ge=0, le=100_000)
    reviews_completed: int = Field(default=0, ge=0, le=100_000)
    quiz_attempts: int = Field(default=0, ge=0, le=100_000)
    quiz_correct: int = Field(default=0, ge=0, le=100_000)
    exam_attempts: int = Field(default=0, ge=0, le=100_000)
    exam_correct: int = Field(default=0, ge=0, le=100_000)
    study_minutes: int = Field(default=0, ge=0, le=1_000_000)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(text.strip()) if len(part.strip()) >= 12]


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


@router.post("/problem-solver")
def structure_problem(payload: ProblemRequest) -> dict[str, Any]:
    """Return a guided reasoning scaffold, never a fabricated solution."""
    level_prompts = {
        "beginner": ["Define every unfamiliar term", "Identify the known information", "Work through one small example"],
        "intermediate": ["State assumptions explicitly", "Choose a suitable method", "Check the result against the constraints"],
        "advanced": ["Compare at least two approaches", "Test edge cases and counterexamples", "Analyze limitations and alternative explanations"],
    }
    context_present = bool(payload.context.strip())
    return {
        "problem": payload.problem.strip(),
        "learner_level": payload.learner_level,
        "workflow": [
            {"step": 1, "title": "Restate", "prompt": "Rewrite the problem in one precise sentence."},
            {"step": 2, "title": "Extract", "prompt": "Separate known facts, unknowns, constraints, and units."},
            {"step": 3, "title": "Plan", "prompt": level_prompts[payload.learner_level][0]},
            {"step": 4, "title": "Solve", "prompt": level_prompts[payload.learner_level][1]},
            {"step": 5, "title": "Verify", "prompt": level_prompts[payload.learner_level][2]},
        ],
        "provided_context": payload.context.strip(),
        "context_supplied": context_present,
        "clarifying_questions": [
            "What exact result or format is expected?",
            "Which assumptions or constraints must be respected?",
            "What would count as an independently checkable answer?",
        ],
        "next_action": "Write your attempt for each step, then compare it with the original problem constraints.",
        "generation_method": "deterministic_scaffold",
        "cloud_processing": False,
        "limitation": "This endpoint structures reasoning; it does not solve the problem or verify domain-specific correctness.",
    }


@router.post("/language-coach")
def build_language_exercises(payload: LanguageRequest) -> dict[str, Any]:
    """Create retrieval exercises from supplied text without claiming translation quality."""
    sentences = _sentences(payload.text)
    exercises = []
    for index, sentence in enumerate(sentences[: payload.exercise_count]):
        tokens = _words(sentence)
        if len(tokens) < 4:
            continue
        answer = max(tokens, key=lambda token: (len(token), token.casefold()))
        masked = re.sub(re.escape(answer), "________", sentence, count=1, flags=re.IGNORECASE)
        exercises.append({
            "id": f"language-{index + 1}",
            "type": "active_recall_cloze",
            "prompt": masked,
            "answer": answer,
            "source_sentence": sentence,
            "self_check": "Explain the sentence in your own words and create a new example using the answer.",
        })
    return {
        "target_language": payload.target_language,
        "native_language": payload.native_language or None,
        "exercise_count": len(exercises),
        "exercises": exercises,
        "practice_loop": ["Attempt without looking", "Reveal and compare", "Explain the meaning aloud", "Create a new sentence", "Review again later"],
        "generation_method": "source_grounded_cloze",
        "cloud_processing": False,
        "limitation": "Cloze selection is a deterministic length-based heuristic, not grammar-aware; verify vocabulary and meaning in context.",
    }


@router.post("/presentation-outline")
def create_presentation_outline(payload: PresentationRequest) -> dict[str, Any]:
    """Turn supplied material into a source-traceable editable slide outline."""
    sentences = _sentences(payload.text)
    if not sentences:
        sentences = [payload.text.strip()]
    count = payload.slide_count
    body_slots = max(0, count - 3)
    chunk_size = max(1, (len(sentences) + body_slots - 1) // body_slots) if body_slots else 1
    groups = [sentences[i:i + chunk_size] for i in range(0, len(sentences), chunk_size)][:body_slots]
    slides = [
        {"slide": 1, "kind": "title", "title": payload.title, "key_points": [], "source_excerpt": None},
        {"slide": 2, "kind": "objectives", "title": "Learning objectives", "key_points": [
            "Define the central question", "Explain the key evidence", "Summarize implications and limitations"
        ], "source_excerpt": None},
    ]
    for index, group in enumerate(groups, start=1):
        excerpt = " ".join(group).strip()
        if excerpt:
            title = (group[0][:72].rstrip(" .:;") or f"Key idea {index}")
            slides.append({
                "slide": len(slides) + 1,
                "kind": "content",
                "title": title,
                "key_points": group[:4],
                "source_excerpt": excerpt[:1_200],
            })
    slides.append({
        "slide": len(slides) + 1,
        "kind": "conclusion",
        "title": "Take-home messages",
        "key_points": ["Summarize supported conclusions", "Separate evidence from interpretation", "List unresolved questions"],
        "source_excerpt": None,
    })
    return {
        "title": payload.title,
        "slides": slides[: payload.slide_count],
        "slide_count": min(len(slides), payload.slide_count),
        "editable": True,
        "source_traceable": True,
        "cloud_processing": False,
        "limitation": "This is an outline, not a rendered slide deck; verify claims and add citations/visuals before presenting.",
    }


@router.post("/presentation-pptx")
def export_presentation_pptx(payload: PresentationRequest) -> StreamingResponse:
    """Render the source-traceable outline as an editable, in-memory PowerPoint file."""
    outline = create_presentation_outline(payload)
    presentation = Presentation()
    for item in outline["slides"]:
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = item["title"][:180]
        body = slide.placeholders[1].text_frame
        body.clear()
        for point in item["key_points"]:
            paragraph = body.add_paragraph()
            paragraph.text = str(point)[:500]
            paragraph.level = 0
        excerpt = item.get("source_excerpt")
        if excerpt:
            paragraph = body.add_paragraph()
            paragraph.text = f"Source excerpt: {excerpt[:1200]}"
            paragraph.level = 0
        if not item["key_points"] and not excerpt:
            body.text = "Prepared locally by AI Student. Add your own speaker notes and visual material."
    buffer = BytesIO()
    presentation.save(buffer)
    buffer.seek(0)
    headers = {"Content-Disposition": 'attachment; filename="ai-student-presentation.pptx"'}
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers=headers,
    )

@router.post("/audio-script")
def create_audio_script(payload: AudioScriptRequest) -> dict[str, Any]:
    """Create a listenable, segmented narration script from supplied material."""
    sentences = _sentences(payload.text)
    if not sentences:
        sentences = [payload.text.strip()]
    chunks: list[list[str]] = [[]]
    for sentence in sentences:
        if len(" ".join(chunks[-1])) + len(sentence) > 900 and len(chunks) < payload.max_chunks:
            chunks.append([])
        chunks[-1].append(sentence)
    chunks = [chunk for chunk in chunks if chunk]
    return {
        "title": payload.title,
        "format": "tts_ready_text",
        "chunks": [
            {"index": index, "heading": f"Part {index}", "text": " ".join(chunk), "estimated_seconds_at_150_wpm": max(1, round(len(_words(" ".join(chunk))) / 2.5))}
            for index, chunk in enumerate(chunks, start=1)
        ],
        "intro": f"Welcome to {payload.title}. Listen for the main ideas, then pause and recall them.",
        "closing": "Pause the audio and summarize the three most important ideas from memory.",
        "audio_file_created": False,
        "cloud_processing": False,
        "limitation": "This endpoint prepares text for a local text-to-speech engine; it does not synthesize or store audio.",
    }


@router.post("/performance")
def summarize_performance(payload: PerformanceRequest) -> dict[str, Any]:
    """Report observed activity ratios with explicit denominators and no mastery score."""
    invalid = []
    if payload.reviews_completed > payload.reviews_due:
        invalid.append("reviews_completed cannot exceed reviews_due")
    if payload.quiz_correct > payload.quiz_attempts:
        invalid.append("quiz_correct cannot exceed quiz_attempts")
    if payload.exam_correct > payload.exam_attempts:
        invalid.append("exam_correct cannot exceed exam_attempts")
    if invalid:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=invalid)
    def ratio(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 4) if denominator else None
    return {
        "activity": {
            "study_minutes": payload.study_minutes,
            "reviews_due": payload.reviews_due,
            "reviews_completed": payload.reviews_completed,
            "review_completion_ratio": ratio(payload.reviews_completed, payload.reviews_due),
            "quiz_attempts": payload.quiz_attempts,
            "quiz_correct": payload.quiz_correct,
            "quiz_accuracy": ratio(payload.quiz_correct, payload.quiz_attempts),
            "exam_attempts": payload.exam_attempts,
            "exam_correct": payload.exam_correct,
            "exam_accuracy": ratio(payload.exam_correct, payload.exam_attempts),
        },
        "interpretation": "These are descriptive records of submitted activity only; they do not establish knowledge, retention, or causal improvement.",
        "suggested_next_steps": [
            "Complete overdue reviews if available",
            "Retry incorrect questions after a delay",
            "Explain one difficult concept without notes",
            "Compare performance across multiple sessions before drawing conclusions",
        ],
        "mastery_score": None,
        "cloud_processing": False,
    }
