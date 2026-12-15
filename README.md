# AI Student

**AI Student** is a local-first, multimodal learning companion for a global audience. It turns lectures, recordings, documents and research material into structured, searchable knowledge and active learning workflows.

## Product decisions

- **Brand:** ai-student
- **Market:** Global
- **Deployment:** Local-first, with optional cloud capabilities
- **Scope:** Complete product vision across 12 learning modules
- **Initial budget:** Zero. No paid API, hosting, model endpoint or subscription may be enabled without the owner's explicit approval.

## The 12 product modules

1. Video Student — lecture video, audio, slides, diagrams and formulas
2. Personal Tutor — conversational tutoring grounded in the learner's sources
3. Memory Coach — flashcards and spaced repetition
4. AI Examiner — quizzes, written questions and feedback
5. Knowledge Graph — concepts and relationships across learning sources
6. Research Assistant — paper and evidence analysis
7. Problem Solver — step-by-step problem explanations
8. Language Coach — language practice and specialist vocabulary
9. Presentation Maker — presentation outlines and slide content
10. Study Planner — study plans and exam preparation
11. Audio Learning — audio revision and learning summaries
12. Performance Analyst — progress, mastery and knowledge-gap analysis

## Repository layout

- `services/ai-engine`: Python API and local media-processing engine
- `apps/web`: planned web application
- `docs`: product, architecture, roadmap and privacy specifications

## First milestone

The first runnable milestone is a local Python API with a health endpoint and a safe video-ingestion workflow. Video processing requires FFmpeg installed on the user's computer. Speech recognition is an optional local dependency and does not call a paid cloud API.

## Run the API

Requirements: Python 3.11+ and FFmpeg available on PATH.

```bash
cd services/ai-engine
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open the local API docs at http://127.0.0.1:8000/docs.

## Zero-cost and privacy principles

- Local processing is the default.
- Cloud processing is opt-in and must be clearly disclosed.
- Never commit API keys, passwords, private recordings or personal learner data.
- Respect copyright, institutional rules and recording consent.
- AI-generated claims must be distinguishable from source material.
- Any future paid integration requires explicit owner approval.

See [Product specification](docs/PRODUCT_SPEC.md), [Architecture](docs/ARCHITECTURE.md), [Roadmap](docs/ROADMAP.md) and [Privacy](docs/PRIVACY.md).
