# AI Student — Implementation Roadmap

The product vision includes all 12 modules. Delivery is incremental; a module is not considered complete until implemented and tested.

## Milestone 1 — Local foundation
- [x] Product baseline and architecture documented
- [x] Python API scaffold
- [x] Health endpoint
- [x] Local video upload validation
- [x] FFmpeg audio extraction
- [x] API test suite authored and passing on GitHub Actions (Windows)
- [ ] First end-to-end local run confirmed on the user's Windows laptop

## Milestone 2 — Video intelligence
- [x] Local job-status endpoint
- [x] Local transcript retrieval endpoint
- [x] Local speech-to-text endpoint with timestamps (real local model run pending)
- [x] Local FFmpeg key-frame extraction endpoint (real video run pending)
- [x] Optional local Tesseract OCR endpoint for English/Persian (real OCR run pending)
- [ ] Unified transcript + visual timeline

## Milestone 3 — Learning workspace
- [ ] Structured lecture notes
- [ ] Export to Markdown
- [ ] Ask My Lecture with timestamp references
- [ ] Search across a learner's sources

## Milestone 4 — Active learning
- [ ] Personal Tutor
- [ ] AI Examiner
- [ ] Flashcards
- [ ] Spaced repetition and Memory Coach

## Milestone 5 — Research and documents
- [ ] PDF, DOCX and PPTX ingestion
- [ ] Research Assistant
- [ ] Citation and evidence tracking
- [ ] Knowledge Graph

## Milestone 6 — Complete learning suite
- [ ] Problem Solver
- [ ] Language Coach
- [ ] Presentation Maker
- [ ] Study Planner
- [ ] Audio Learning
- [ ] Performance Analyst

## Milestone 7 — Live and global collaboration
- [ ] Consent-based live capture
- [ ] Multilingual interface
- [ ] Accessibility and localization review
- [ ] Optional cloud sync and collaboration (only after approval)
- [ ] Deployment and operational security review

## Release rule

Do not mark an item complete based only on a plan or generated UI. Require code, tests or a documented manual verification.
