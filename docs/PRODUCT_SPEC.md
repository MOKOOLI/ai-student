# AI Student — Product Specification

**Status:** Baseline approved  
**Brand:** ai-student  
**Audience:** Global  
**Deployment model:** Local-first + optional cloud  
**Budget constraint:** Zero initial budget; paid services require explicit approval.

## 1. Product promise

AI Student helps a learner understand, organize, remember and apply knowledge from educational and research content. It should not merely summarize: it should connect explanations to their original sources, identify uncertainty and support active recall.

## 2. Target users

- University and school learners
- Researchers and postgraduate students
- Medical, life-science and other specialist learners
- Independent learners and professional educators

The initial product is broadly useful across disciplines. Domain-specific workflows can be added without making the core product exclusive to one field.

## 3. Twelve modules

| Module | Core responsibility |
|---|---|
| Video Student | Understand recorded lectures and visual teaching material |
| Personal Tutor | Answer questions using the learner's selected sources |
| Memory Coach | Generate flashcards and spaced-repetition sessions |
| AI Examiner | Create quizzes and evaluate answers with explanations |
| Knowledge Graph | Link concepts, definitions and sources |
| Research Assistant | Extract research question, methods, results and limitations |
| Problem Solver | Explain problem-solving steps and assumptions |
| Language Coach | Practice language and domain vocabulary |
| Presentation Maker | Build structured presentation content |
| Study Planner | Plan study sessions and milestones |
| Audio Learning | Prepare spoken revision material |
| Performance Analyst | Track progress and highlight gaps |

## 4. Core product principles

1. **Source-grounded:** answers should cite the uploaded source, page, paragraph or timestamp when possible.
2. **Multimodal:** text, audio, video, slides, images and documents should work together.
3. **Local-first:** private content stays on the learner's device by default.
4. **User-controlled cloud:** no cloud upload without a clear user action and disclosure.
5. **Honest uncertainty:** distinguish extracted facts, model interpretations and unverified claims.
6. **Accessible global UX:** internationalization-ready interface, keyboard access and readable layouts.
7. **Modular:** each learning module can evolve independently while sharing a common knowledge layer.

## 5. First usable release (Milestone 1)

- Local API starts on the user's machine.
- Health endpoint reports runtime readiness.
- User can submit a supported video file to a local processing endpoint.
- API validates file type and size, stores it in a temporary local workspace and extracts audio using FFmpeg.
- Processing status and generated local artifact paths are returned.
- No file is sent to a remote service.
- Speech-to-text integration is optional and is not enabled until its local model dependency is installed.

## 6. Subsequent releases

- Milestone 2: local transcription with timestamps and key-frame extraction.
- Milestone 3: OCR and visual understanding of slides and diagrams.
- Milestone 4: lecture notes and source-grounded question answering.
- Milestone 5: tutor, examiner, flashcards and spaced repetition.
- Milestone 6: PDF, DOCX, PPTX and research workflows.
- Milestone 7: remaining modules, live-class capture and optional cloud collaboration.

## 7. Non-goals for the first release

- No paid hosted model.
- No automatic recording of live classes.
- No claim that all 12 modules are already implemented.
- No public upload of user recordings.
- No automatic deployment to a paid hosting provider.

## 8. Success criteria

A milestone is complete only when its acceptance checks pass, the behavior is documented and the repository contains the working implementation. A design or roadmap item alone is not considered implemented.
