"use client";

import { ChangeEvent, FormEvent, useEffect, useMemo, useRef, useState } from "react";

type TimelineEvent = {
  event_id?: string;
  event_type: string;
  source_label?: string;
  timestamp_seconds: number;
  start_seconds?: number;
  end_seconds?: number;
  text: string;
};

type StructuredNoteEvidence = { evidence_id: string; timestamp_seconds: number; end_seconds: number; source_type: "transcript" | "ocr"; source_label: string; text: string; frame?: string | null };
type StructuredNoteSection = { section_id: string; title: string; start_seconds: number; end_seconds: number; evidence_count: number; evidence: StructuredNoteEvidence[] };
type StructuredNotes = { section_count: number; evidence_count: number; sections: StructuredNoteSection[]; organization_method: string; limitations: string[] };

type SearchResult = {
  result_id: string;
  source: "transcript" | "ocr";
  source_label: string;
  timestamp_seconds: number;
  end_seconds: number;
  text: string;
  frame?: string | null;
};

type AskEvidence = {
  result_id: string;
  source: "transcript" | "ocr";
  source_label: string;
  timestamp_seconds: number;
  end_seconds: number;
  text: string;
  matched_terms: string[];
  frame?: string | null;
};

type Flashcard = { card_id: string; question: string; answer: string; source_label: string; timestamp_seconds: number; evidence: string; review?: { due: boolean; due_at: string | null; interval_days: number; repetitions: number; last_rating: number | null; }; };
type QuizQuestion = { quiz_id: string; card_id: string; question: string; options: string[]; source_label: string; timestamp_seconds: number; evidence: string; };
type QuizResult = { is_correct: boolean; correct_answer: string; evidence: string; timestamp_seconds: number; };
type AIExamQuestion = { question_id: string; question: string; options: string[]; evidence_ids: string[] };
type AIExam = { session_id: string; difficulty: string; question_count: number; questions: AIExamQuestion[]; provider: string; model: string; limitation: string };
type AIExamResult = { is_correct: boolean; correct_answer: string; explanation: string; evidence: Array<{evidence_id:string;source:string;timestamp_seconds:number;text:string;frame?:string}> };
type TutorMessage = { role: "user" | "assistant"; content: string; created_at?: string; evidence_ids?: string[] };
type TutorEvidence = { evidence_id: string; source: string; source_type?: string; timestamp_seconds: number; text: string; frame?: string | null; document_id?: string; filename?: string; page_number?: number; section?: string | null };
type LibraryTutorEvidence = { evidence_id: string; job_id: string; source: string; timestamp_seconds: number; text: string; matched_terms: string[] };
type LibraryExamQuestion = { question_id: string; question: string; options: string[]; evidence_ids: string[] };
type LibraryExam = { session_id: string; difficulty: string; question_count: number; lecture_count: number; lecture_ids: string[]; questions: LibraryExamQuestion[]; model: string; limitation: string };
type LibraryExamResult = { is_correct: boolean; correct_answer: string; explanation: string; evidence: Array<{evidence_id:string;job_id:string;source:string;timestamp_seconds:number;text:string}> };
type PracticeEvidence = { evidence_id: string; job_id: string; source: string; timestamp_seconds: number; text: string; matched_terms: string[] };
type PracticeAttempt = { learner_step: string; feedback: string; submitted_at?: string };


type KnowledgeNode = { id: string; label: string; mentions: number; sources: string[]; evidence: { timestamp_seconds: number; source: string; text: string; frame?: string | null }[] };
type KnowledgeEdge = { id: string; source: string; target: string; relation: string; weight: number; evidence: { timestamp_seconds: number; source: string; text: string; frame?: string | null }[] };
type KnowledgeGraph = { nodes: KnowledgeNode[]; edges: KnowledgeEdge[]; concept_count: number; relationship_count: number; limitations: string[] };

type LearningConceptSignal = { concept_id: string; label: string; lecture_count: number; job_ids: string[]; flashcard_count: number; review_events: number; ratings: { again: number; hard: number; good: number; easy: number }; due_flashcards: number; quiz_attempts: number; incorrect_quiz_attempts: number; exam_attempts: number; incorrect_exam_attempts: number; last_reviewed_at: string | null; signal: string };
type TargetedReviewEvidence = { job_id: string; timestamp_seconds: number; source: string; text: string; frame?: string | null };
type ResearchKnowledgeGraph = {
  processed_lecture_count: number; processed_document_count: number; processed_office_document_count: number; available_office_document_count: number; concept_count: number;
  relationship_count: number; cross_source_concept_count: number;
  nodes: Array<{
    id: string; label: string; mentions: number; source_types: string[];
    job_ids: string[]; document_ids: string[]; lecture_count: number;
    research_document_count: number; office_document_count: number; office_document_ids: string[]; cross_source: boolean;
    evidence: Array<{ source_type: string; job_id?: string; document_id?: string; filename?: string; page_number?: number; section?: string | null; timestamp_seconds?: number; source_index?: number; row_index?: number; shape_index?: number; heading_level?: string | null; office_source_type?: string; format?: string; source?: string; text: string }>;
  }>;
  edges: Array<{ id: string; source: string; target: string; relation: string; weight: number }>;
  limitations: string[];
};
type ResearchSection = { section_id: string; heading: string; heading_as_found: string; page_start: number; page_end: number; text: string; character_count: number; detection_method: string };
type ResearchComparisonDocument = { document_id: string; filename: string; page_count: number; sections_detected: number; sections: Record<string, Array<{text:string;page_start:number;page_end:number;heading_as_found:string}>> };
type ResearchEvidenceCompareItem = ResearchEvidenceItem & { document_id: string; filename: string };
type ResearchEvidenceComparison = { documents: Array<{document_id:string;filename:string;page_count:number;evidence_count:number}>; categories: Record<string, ResearchEvidenceCompareItem[]>; document_count: number; evidence_count: number; limitations: string[] };
type ResearchEvidenceItem = { text: string; section: string; heading_as_found: string; page_start: number; page_end: number; page_match_method: string; method: string };
type ResearchEvidenceMatrix = { document_id: string; filename: string; matrix: Record<string, ResearchEvidenceItem[]>; evidence_count: number; method: string; cloud_processing: boolean; limitations: string[] };
type ResearchDocument = { recognized_sections?: number; document_id: string; filename: string; file_size_bytes: number; sha256: string; page_count: number; searchable_pages: number; scanned_or_empty_pages: number; extracted_characters: number; created_at: string; extraction_method: string; cloud_processing: boolean; limitations: string[] };
type ResearchPage = { page_number: number; text: string; character_count: number; text_truncated: boolean; extraction_status: string };
type ResearchDocumentContent = { metadata: ResearchDocument; pages: ResearchPage[]; sections: ResearchSection[]; cloud_processing: boolean };

type LearningAnalytics = { processed_lecture_count: number; available_lecture_count: number; summary: { flashcards: number; review_events: number; due_flashcards: number; quiz_attempts: number; incorrect_quiz_attempts: number; exam_attempts: number; incorrect_exam_attempts: number }; concepts: LearningConceptSignal[]; skipped_lectures: { job_id: string; reason: string; detail: string }[]; limitations: string[] };
type LearningDiagnostic = { concept_id: string; label: string; signal: string; confidence: string; coverage: { lecture_count: number; flashcard_count: number; job_ids: string[]; last_reviewed_at: string | null; review_rating_counts: { again: number; hard: number; good: number; easy: number } }; evidence_counts: { quiz_attempts: number; incorrect_quiz_attempts: number; ai_exam_attempts: number; incorrect_ai_exam_attempts: number; review_events: number; due_flashcards: number; positive_review_ratings: number }; interpretation: string; recommended_actions: string[] };
type LearningDiagnostics = { processed_lecture_count: number; available_lecture_count: number; diagnostic_count: number; diagnostics: LearningDiagnostic[]; cloud_processing: boolean; limitations: string[] };

type StudyPlan = {
  progress: { total_flashcards: number; due_flashcards: number; new_flashcards: number; missed_quiz_questions: number; missed_ai_exam_questions: number };
  scheduled: { due_flashcards: number; quiz_retries: number; ai_exam_retries: number; new_flashcards: number };
  unscheduled: { due_flashcards: number; quiz_retries: number; ai_exam_retries: number; new_flashcards: number };
  days: { date: string; day_number: number; capacity_minutes: number; estimated_minutes: number; tasks: { kind: string; title: string; item_count: number; estimated_minutes: number; source_ids: string[] }[] }[];
};

type LibraryStudyPlan = {
  processed_lecture_count: number;
  available_lecture_count: number;
  progress: { total_flashcards: number; due_flashcards: number; new_flashcards: number; missed_quiz_questions: number; missed_ai_exam_questions: number };
  scheduled: { due_flashcards: number; quiz_retries: number; ai_exam_retries: number; new_flashcards: number };
  unscheduled: { due_flashcards: number; quiz_retries: number; ai_exam_retries: number; new_flashcards: number };
  days: { date: string; day_number: number; capacity_minutes: number; estimated_minutes: number; tasks: { kind: string; title: string; job_id: string; item_count: number; estimated_minutes: number; source_ids: string[] }[] }[];
  skipped_lectures: { job_id: string; reason: string; detail: string }[];
  limitations: string[];
};

type JobStatus = {
  job_id: string;
  status: string;
  audio_extracted: boolean;
  transcribed: boolean;
  ocr_completed: boolean;
  keyframe_count: number;
  cloud_processing: boolean;
};

const API = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

function timecode(value: number) {
  const seconds = Math.max(0, Math.floor(value || 0));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? [h, m, s].map((n) => String(n).padStart(2, "0")).join(":") : [m, s].map((n) => String(n).padStart(2, "0")).join(":");
}

async function readError(response: Response) {
  try {
    const data = await response.json();
    return typeof data.detail === "string" ? data.detail : JSON.stringify(data);
  } catch {
    return response.statusText || "Request failed";
  }
}

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [videoUrl, setVideoUrl] = useState("");
  const [job, setJob] = useState<JobStatus | null>(null);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searchCount, setSearchCount] = useState<number | null>(null);
  const [askQuestion, setAskQuestion] = useState("");
  const [askEvidence, setAskEvidence] = useState<AskEvidence[]>([]);
  const [askMessage, setAskMessage] = useState("");
  const [askStatus, setAskStatus] = useState("");
  const [structuredNotes, setStructuredNotes] = useState<StructuredNotes | null>(null);
  const [studyGuide, setStudyGuide] = useState("");
  const [studyGuideModel, setStudyGuideModel] = useState("");
  const [flashcards, setFlashcards] = useState<Flashcard[]>([]);
  const [revealedCards, setRevealedCards] = useState<string[]>([]);
  const [reviewStates, setReviewStates] = useState<Record<string, Flashcard["review"]>>({});
  const [quizQuestions, setQuizQuestions] = useState<QuizQuestion[]>([]);
  const [quizSelections, setQuizSelections] = useState<Record<string, number>>({});
  const [quizResults, setQuizResults] = useState<Record<string, QuizResult>>({});
  const [aiExam, setAiExam] = useState<AIExam | null>(null);
  const [aiExamDifficulty, setAiExamDifficulty] = useState("medium");
  const [aiExamCount, setAiExamCount] = useState(5);
  const [aiExamSelections, setAiExamSelections] = useState<Record<string, number>>({});
  const [aiExamResults, setAiExamResults] = useState<Record<string, AIExamResult>>({});
  const [studyPlan, setStudyPlan] = useState<StudyPlan | null>(null);
  const [tutorQuestion, setTutorQuestion] = useState("");
  const [tutorSessionId, setTutorSessionId] = useState("");
  const [tutorMessages, setTutorMessages] = useState<TutorMessage[]>([]);
  const [tutorEvidence, setTutorEvidence] = useState<TutorEvidence[]>([]);
  const [libraryTutorQuestion, setLibraryTutorQuestion] = useState("");
  const [libraryTutorSessionId, setLibraryTutorSessionId] = useState("");
  const [libraryTutorMessages, setLibraryTutorMessages] = useState<TutorMessage[]>([]);
  const [libraryTutorEvidence, setLibraryTutorEvidence] = useState<LibraryTutorEvidence[]>([]);
  const [libraryTutorScope, setLibraryTutorScope] = useState<{processed_lecture_count:number;available_lecture_count:number;skipped_lecture_count:number} | null>(null);
  const [practiceQuestion, setPracticeQuestion] = useState("");
  const [practiceSessionId, setPracticeSessionId] = useState("");
  const [practiceActiveQuestion, setPracticeActiveQuestion] = useState("");
  const [practiceHint, setPracticeHint] = useState("");
  const [practiceEvidence, setPracticeEvidence] = useState<PracticeEvidence[]>([]);
  const [practiceStepInput, setPracticeStepInput] = useState("");
  const [practiceAttempts, setPracticeAttempts] = useState<PracticeAttempt[]>([]);
  const [practiceSolution, setPracticeSolution] = useState("");

  const [libraryExam, setLibraryExam] = useState<LibraryExam | null>(null);
  const [libraryExamDifficulty, setLibraryExamDifficulty] = useState("medium");
  const [libraryExamCount, setLibraryExamCount] = useState(5);
  const [libraryExamSelections, setLibraryExamSelections] = useState<Record<string, number>>({});
  const [libraryExamResults, setLibraryExamResults] = useState<Record<string, LibraryExamResult>>({});

  const [includeResearchInTutor, setIncludeResearchInTutor] = useState(false);
  const [knowledgeGraph, setKnowledgeGraph] = useState<KnowledgeGraph | null>(null);
  const [learningAnalytics, setLearningAnalytics] = useState<LearningAnalytics | null>(null);
  const [learningDiagnostics, setLearningDiagnostics] = useState<LearningDiagnostics | null>(null);
  const [libraryStudyPlan, setLibraryStudyPlan] = useState<LibraryStudyPlan | null>(null);
  const [targetedReviewLabel, setTargetedReviewLabel] = useState("");
  const [targetedReviewEvidence, setTargetedReviewEvidence] = useState<TargetedReviewEvidence[]>([]);
  const [researchFile, setResearchFile] = useState<File | null>(null);
  const [researchDocuments, setResearchDocuments] = useState<ResearchDocument[]>([]);
  const [researchKnowledgeGraph, setResearchKnowledgeGraph] = useState<ResearchKnowledgeGraph | null>(null);
  const [selectedResearch, setSelectedResearch] = useState<ResearchDocumentContent | null>(null);
  const [researchQuery, setResearchQuery] = useState("");
  const [researchSearch, setResearchSearch] = useState(false);
  const [researchLibraryQuery, setResearchLibraryQuery] = useState("");
  const [researchSemanticEnabled, setResearchSemanticEnabled] = useState(false);
  const [researchLibraryResults, setResearchLibraryResults] = useState<Array<{document_id:string;filename:string;format:string;source_type:"research_pdf"|"office_document";page_number:number|null;section:string|null;office_source_type:string|null;source_index:number|null;row_index:number|null;shape_index:number|null;excerpt:string;match_count_on_page:number;evidence_location:string;matched_terms:string[];score:number;match_type:string;bm25_score:number;semantic_score:number|null}>>([]);
  const [researchLibrarySearched, setResearchLibrarySearched] = useState(false);
  const [researchCompareIds, setResearchCompareIds] = useState<string[]>([]);
  const [researchComparison, setResearchComparison] = useState<ResearchComparisonDocument[]>([]);
  const [researchEvidenceComparison, setResearchEvidenceComparison] = useState<ResearchEvidenceComparison | null>(null);
  const [researchEvidenceMatrix, setResearchEvidenceMatrix] = useState<ResearchEvidenceMatrix | null>(null);
  const [busy, setBusy] = useState("");
  const [uploadProgress, setUploadProgress] = useState(0);
  const uploadRequestRef = useRef<XMLHttpRequest | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("Your files stay on this computer's local AI engine.");
  const [model, setModel] = useState("base");
  const videoRef = useRef<HTMLVideoElement>(null);

  const speechCount = useMemo(() => events.filter((e) => e.event_type === "speech").length, [events]);
  const slideCount = events.length - speechCount;

  useEffect(() => {
    let active = true;
    fetch(`${API}/api/v1/research/documents`)
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response));
        return response.json();
      })
      .then((data) => {
        if (active) setResearchDocuments(Array.isArray(data.documents) ? data.documents : []);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "Could not load the research library.");
      });
    return () => { active = false; };
  }, []);

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const next = event.target.files?.[0] || null;
    if (videoUrl) URL.revokeObjectURL(videoUrl);
    uploadRequestRef.current?.abort();
    uploadRequestRef.current = null;
    setUploadProgress(0);
    setFile(next);
    setVideoUrl(next ? URL.createObjectURL(next) : "");
    setJob(null);
    setEvents([]);
    setSearchResults([]);
    setSearchCount(null);
    setAskQuestion("");
    setAskEvidence([]);
    setFlashcards([]);
    setRevealedCards([]);
    setReviewStates({});
    setQuizQuestions([]);
    setQuizSelections({});
    setQuizResults({});
    setStudyPlan(null);
    setTutorQuestion("");
    setTutorSessionId("");
    setTutorMessages([]);
    setTutorEvidence([]);
    setKnowledgeGraph(null);
    setAskMessage("");
    setAskStatus("");
    setSearchQuery("");
    setError("");
    setNotice(next ? "Ready to process locally. Nothing is sent to a cloud service." : "Your files stay on this computer's local AI engine.");
  }

  async function searchResearchLibrary() {
    const query = researchLibraryQuery.trim();
    if (query.length < 2) return;
    setBusy("research-search");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research/search?q=${encodeURIComponent(query)}&max_results=50&mode=${researchSemanticEnabled ? "hybrid" : "bm25"}`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setResearchLibraryResults(Array.isArray(data.results) ? data.results : []);
      setResearchLibrarySearched(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not search the research library.");
    } finally {
      setBusy("");
    }
  }

  async function loadResearchLibrary() {
    setBusy("research-list");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research/documents`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setResearchDocuments(Array.isArray(data.documents) ? data.documents : []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the research library.");
    } finally {
      setBusy("");
    }
  }

  async function uploadResearchDocument() {
    if (!researchFile) return;
    setBusy("research-upload");
    setError("");
    try {
      const body = new FormData();
      body.append("file", researchFile);
      const response = await fetch(`${API}/api/v1/research/documents`, { method: "POST", body });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as ResearchDocument;
      setResearchFile(null);
      setNotice(`Indexed ${data.filename}: ${data.searchable_pages}/${data.page_count} pages contain extractable text.`);
      const listResponse = await fetch(`${API}/api/v1/research/documents`);
      if (listResponse.ok) {
        const list = await listResponse.json();
        setResearchDocuments(Array.isArray(list.documents) ? list.documents : []);
      }
      await openResearchDocument(data.document_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not index this PDF.");
    } finally {
      setBusy("");
    }
  }

  function toggleResearchCompare(documentId: string, checked: boolean) {
    setResearchCompareIds((current) => checked
      ? current.length < 10 ? [...current, documentId] : current
      : current.filter((id) => id !== documentId));
    setResearchComparison([]);
    setResearchEvidenceComparison(null);
  }

  async function compareResearchPapers() {
    if (researchCompareIds.length < 2) return;
    setBusy("research-compare");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research/compare?document_ids=${encodeURIComponent(researchCompareIds.join(","))}`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setResearchComparison(Array.isArray(data.documents) ? data.documents : []);
      setNotice("Paper sections aligned. Review each excerpt and page in its original PDF; no scientific synthesis was generated.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not compare the selected papers.");
    } finally {
      setBusy("");
    }
  }

  async function compareResearchEvidence() {
    if (researchCompareIds.length < 2) return;
    setBusy("research-evidence-compare");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research/evidence-compare?document_ids=${encodeURIComponent(researchCompareIds.join(","))}`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as ResearchEvidenceComparison;
      setResearchEvidenceComparison(data);
      setNotice(`Aligned ${data.evidence_count} extracted evidence snippets across ${data.document_count} papers. Verify each original source; no pooled scientific conclusion was generated.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not compare evidence across the selected papers.");
    } finally {
      setBusy("");
    }
  }

  async function openResearchDocument(documentId: string) {
    setBusy("research-open");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research/documents/${documentId}`);
      if (!response.ok) throw new Error(await readError(response));
      const documentData = await response.json() as ResearchDocumentContent;
      setSelectedResearch(documentData);
      setResearchQuery("");
      setResearchSearch(false);
      setResearchEvidenceMatrix(null);
      const matrixResponse = await fetch(`${API}/api/v1/research/evidence-matrix/${documentId}`);
      if (matrixResponse.ok) setResearchEvidenceMatrix(await matrixResponse.json() as ResearchEvidenceMatrix);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not open this research document.");
    } finally {
      setBusy("");
    }
  }

  const researchMatches = selectedResearch?.pages.flatMap((page) => {
    if (!researchQuery.trim() || !page.text.toLocaleLowerCase().includes(researchQuery.trim().toLocaleLowerCase())) return [];
    return [{ ...page, excerpt: page.text }];
  }) || [];

  async function upload() {
    if (!file || uploadRequestRef.current) return;
    setBusy("upload");
    setUploadProgress(0);
    setError("");
    setNotice("Uploading directly to your local AI engine. You can cancel and retry without reselecting the file.");
    try {
      const body = new FormData();
      body.append("file", file);
      const data = await new Promise<{job_id:string;status:string}>((resolve, reject) => {
        const request = new XMLHttpRequest();
        uploadRequestRef.current = request;
        request.open("POST", `${API}/api/v1/videos`);
        request.upload.onprogress = (event) => {
          if (event.lengthComputable) setUploadProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        };
        request.onload = () => {
          let payload: Record<string, unknown> = {};
          try { payload = JSON.parse(request.responseText) as Record<string, unknown>; } catch { /* handled below */ }
          if (request.status >= 200 && request.status < 300 && typeof payload.job_id === "string") {
            resolve({ job_id: payload.job_id, status: typeof payload.status === "string" ? payload.status : "uploaded" });
          } else {
            reject(new Error(typeof payload.detail === "string" ? payload.detail : request.statusText || "Upload failed."));
          }
        };
        request.onerror = () => reject(new Error("Network error while uploading. Check that the local AI engine is running, then retry."));
        request.onabort = () => reject(new Error("UPLOAD_CANCELLED"));
        request.send(body);
      });
      setUploadProgress(100);
      const statusResponse = await fetch(`${API}/api/v1/videos/${data.job_id}`);
      const status = statusResponse.ok ? await statusResponse.json() : {
        job_id: data.job_id, status: data.status, audio_extracted: false, transcribed: false,
        ocr_completed: false, keyframe_count: 0, cloud_processing: false
      };
      setJob(status);
      setNotice(data.status === "uploaded_ffmpeg_missing"
        ? "Video saved locally. FFmpeg is missing, so audio extraction could not start."
        : "Upload complete. Video and audio are being handled by your local engine.");
      await refreshTimeline(data.job_id);
    } catch (e) {
      if (e instanceof Error && e.message === "UPLOAD_CANCELLED") {
        setError("");
        setNotice("Upload cancelled. Your selected file is still available; press Retry upload when ready.");
      } else {
        setError(e instanceof Error ? e.message : "Could not upload the video. Your selected file is still available for retry.");
      }
    } finally {
      uploadRequestRef.current = null;
      setBusy("");
    }
  }

  function cancelUpload() {
    uploadRequestRef.current?.abort();
  }

  async function refreshStatus(jobId = job?.job_id) {
    if (!jobId) return;
    const response = await fetch(`${API}/api/v1/videos/${jobId}`);
    if (!response.ok) throw new Error(await readError(response));
    setJob(await response.json());
  }

  async function refreshTimeline(jobId = job?.job_id) {
    if (!jobId) return;
    const response = await fetch(`${API}/api/v1/videos/${jobId}/timeline`);
    if (response.status === 404) { setEvents([]); return; }
    if (!response.ok) throw new Error(await readError(response));
    const data = await response.json();
    setEvents(Array.isArray(data.timeline) ? data.timeline : []);
  }

  async function searchLecture(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!job || !searchQuery.trim()) return;
    setBusy("search");
    setError("");
    try {
      const params = new URLSearchParams({ q: searchQuery.trim(), limit: "100" });
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/search?${params.toString()}`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setSearchResults(Array.isArray(data.results) ? data.results : []);
      setSearchCount(typeof data.match_count === "number" ? data.match_count : 0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Lecture search failed.");
    } finally {
      setBusy("");
    }
  }

  async function exportNotes() {
    if (!job) return;
    setBusy("notes");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/notes`);
      if (!response.ok) throw new Error(await readError(response));
      const markdown = await response.blob();
      const url = URL.createObjectURL(markdown);
      const link = document.createElement("a");
      link.href = url;
      link.download = `ai-student-lecture-notes-${job.job_id.slice(0, 8)}.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setNotice("Your timestamped lecture notes are ready.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not export lecture notes.");
    } finally {
      setBusy("");
    }
  }

  async function loadStructuredNotes() {
    if (!job) return;
    setBusy("structured-notes");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/notes/structured`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setStructuredNotes(data as StructuredNotes);
      setNotice("Structured notes are ready. Sections use timestamp gaps and preserve the original evidence.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not structure lecture notes.");
    } finally {
      setBusy("");
    }
  }

  async function generateStudyGuide() {
    if (!job) return;
    setBusy("study-guide");
    setError("");
    setStudyGuide("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/study-guide`, { method: "POST" });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setStudyGuide(typeof data.study_guide_markdown === "string" ? data.study_guide_markdown : "");
      setStudyGuideModel(typeof data.model === "string" ? data.model : "local model");
      setNotice("Study guide generated on your local device. Verify its citations against the lecture.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate the study guide.");
    } finally {
      setBusy("");
    }
  }

  function downloadStudyGuide() {
    if (!studyGuide || !job) return;
    const blob = new Blob([studyGuide], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `ai-student-study-guide-${job.job_id.slice(0, 8)}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  async function generateFlashcards() {
    if (!job) return;
    setBusy("flashcards");
    setError("");
    setFlashcards([]);
    setRevealedCards([]);
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/flashcards/review`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      const cards = Array.isArray(data.all_cards) ? data.all_cards.slice(0, 40) : [];
      setFlashcards(cards);
      setReviewStates(Object.fromEntries(cards.map((card: Flashcard) => [card.card_id, card.review])));
      setNotice(data.card_count ? `${data.card_count} source-linked flashcards · ${data.due_count} due for review.` : "Not enough processed text to create flashcards yet.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate flashcards.");
    } finally {
      setBusy("");
    }
  }

  async function rateFlashcard(cardId: string, rating: number) {
    if (!job) return;
    setBusy("flashcard-review");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/flashcards/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card_id: cardId, rating }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setReviewStates((current) => ({ ...current, [cardId]: { ...data.review, due: false } }));
      setNotice(`Review saved locally. Next review: ${new Date(data.review.due_at).toLocaleString()}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save flashcard review.");
    } finally {
      setBusy("");
    }
  }

  function toggleFlashcard(cardId: string) {
    setRevealedCards((current) => current.includes(cardId)
      ? current.filter((id) => id !== cardId)
      : [...current, cardId]);
  }

  async function generateStudyPlan() {
    if (!job) return;
    setBusy("study-plan");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/study-plan?days=7&minutes_per_day=30`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setStudyPlan(data);
      setNotice("Your 7-day learning plan has been adapted to due reviews and actual quiz mistakes.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not build the study plan.");
    } finally {
      setBusy("");
    }
  }

  async function generateQuiz() {
    if (!job) return;
    setBusy("quiz");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/quiz?limit=20`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      const questions = Array.isArray(data.questions) ? data.questions : [];
      setQuizQuestions(questions);
      setQuizSelections({});
      setQuizResults({});
      setNotice(questions.length
        ? `${questions.length} source-grounded quiz questions created locally.`
        : "Not enough distinct extracted terms to build a quiz. Add more transcript or slide text.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate the lecture quiz.");
    } finally {
      setBusy("");
    }
  }

  async function submitQuizAnswer(question: QuizQuestion) {
    if (!job || quizSelections[question.quiz_id] === undefined) return;
    setBusy(`quiz-${question.quiz_id}`);
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/quiz/attempts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quiz_id: question.quiz_id, selected_option_index: quizSelections[question.quiz_id] }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setQuizResults((current) => ({ ...current, [question.quiz_id]: data }));
      setNotice(data.is_correct ? "Correct. Your answer is supported by the lecture evidence." : "Answer checked. Review the correct term and its source evidence.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not check the quiz answer.");
    } finally {
      setBusy("");
    }
  }

  async function generateAIExam() {
    if (!job) return;
    setBusy("ai-exam");
    setError("");
    setAiExam(null);
    setAiExamSelections({});
    setAiExamResults({});
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/exam`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question_count: aiExamCount, difficulty: aiExamDifficulty }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as AIExam;
      setAiExam(data);
      setNotice(`Created ${data.question_count} locally generated, source-linked exam questions.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate the AI exam. Check local Ollama.");
    } finally { setBusy(""); }
  }

  async function submitAIExamAnswer(question: AIExamQuestion) {
    if (!job || !aiExam || aiExamSelections[question.question_id] === undefined) return;
    setBusy(`ai-exam-${question.question_id}`);
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/exam/attempts`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: aiExam.session_id, question_id: question.question_id, selected_option_index: aiExamSelections[question.question_id] }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as AIExamResult;
      setAiExamResults((current) => ({ ...current, [question.question_id]: data }));
      setNotice(data.is_correct ? "Correct — supported by the lecture." : "Answer checked. Review the explanation and source moments.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not submit this exam answer.");
    } finally { setBusy(""); }
  }

  async function buildKnowledgeGraph() {
    if (!job) return;
    setBusy("knowledge-graph");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/knowledge-graph?max_concepts=60`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setKnowledgeGraph(data);
      setNotice(`Knowledge graph created: ${data.concept_count} concepts and ${data.relationship_count} co-mentions.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not build the knowledge graph.");
    } finally {
      setBusy("");
    }
  }

  async function loadTargetedReviewEvidence(label: string, jobIds: string[]) {
    setBusy("targeted-review");
    setError("");
    setTargetedReviewLabel(label);
    setTargetedReviewEvidence([]);
    try {
      const selectedJobIds = jobIds.slice(0, 20);
      const results = await Promise.allSettled(selectedJobIds.map(async (jobId) => {
        const response = await fetch(`${API}/api/v1/videos/${jobId}/knowledge-graph?max_concepts=120`);
        if (!response.ok) throw new Error(await readError(response));
        const data = await response.json() as { nodes: Array<{ label: string; evidence: Array<Omit<TargetedReviewEvidence, "job_id">> }> };
        const node = data.nodes.find((item) => item.label.trim().toLocaleLowerCase() === label.trim().toLocaleLowerCase());
        return (node?.evidence || []).map((item) => ({ ...item, job_id: jobId }));
      }));
      const evidence = results.flatMap((result) => result.status === "fulfilled" ? result.value : []);
      const failedLectures = results.filter((result) => result.status === "rejected").length;
      evidence.sort((a, b) => a.job_id.localeCompare(b.job_id) || a.timestamp_seconds - b.timestamp_seconds);
      setTargetedReviewEvidence(evidence);
      setNotice(evidence.length
        ? `Found ${evidence.length} source moments for ${label} across ${selectedJobIds.length - failedLectures} readable lectures.${failedLectures ? ` ${failedLectures} lecture(s) could not be checked.` : ""}`
        : `No exact-label source moments were found for ${label}.${failedLectures ? ` ${failedLectures} lecture(s) could not be checked.` : ""}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load source moments for targeted review.");
    } finally {
      setBusy("");
    }
  }

  async function buildResearchKnowledgeGraph() {
    setBusy("research-knowledge-graph");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/research-knowledge-graph?max_jobs=50&max_documents=50&max_concepts=120`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setResearchKnowledgeGraph(data);
      setNotice(`Cross-source graph refreshed: ${data.concept_count} concepts, ${data.cross_source_concept_count} shared across lectures and papers.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not build the cross-source research graph.");
    } finally {
      setBusy("");
    }
  }

  async function loadLearningAnalytics() {
    setBusy("learning-analytics");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/learning-analytics?max_jobs=50&max_concepts=100`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setLearningAnalytics(data);
      setNotice(`Learning analytics refreshed across ${data.processed_lecture_count} local lectures.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load learning analytics.");
    } finally {
      setBusy("");
    }
  }

  async function loadLearningDiagnostics() {
    setBusy("learning-diagnostics");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/learning-diagnostics?max_jobs=50&max_concepts=100`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setLearningDiagnostics(data);
      setNotice(`Diagnostics refreshed: ${data.diagnostic_count} concepts with recorded learning signals.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load learning diagnostics.");
    } finally {
      setBusy("");
    }
  }

  async function exportLearningReport() {
    setBusy("learning-report");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/learning-report?days=7&minutes_per_day=30&max_jobs=50&max_concepts=100`);
      if (!response.ok) throw new Error(await readError(response));
      const report = await response.blob();
      const url = URL.createObjectURL(report);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ai-student-learning-report.md";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setNotice("Your source-traceable learning report is ready.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not export the learning report.");
    } finally {
      setBusy("");
    }
  }

  async function exportStudyCalendar() {
    setBusy("study-calendar");
    setError("");
    try {
      const response = await fetch(API + "/api/v1/study-plan/calendar.ics?days=7&minutes_per_day=30&max_jobs=50");
      if (!response.ok) throw new Error(await readError(response));
      const calendar = await response.blob();
      const url = URL.createObjectURL(calendar);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ai-student-study-plan.ics";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setNotice("Your calendar-ready study plan is ready. Tasks are all-day placeholders; choose exact times in your calendar.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not export the study calendar.");
    } finally {
      setBusy("");
    }
  }

  async function loadLibraryStudyPlan() {
    setBusy("library-study-plan");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/study-plan?days=7&minutes_per_day=30&max_jobs=50`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setLibraryStudyPlan(data);
      setNotice(`Library plan built from ${data.processed_lecture_count} lectures with one shared 30-minute daily budget.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not build the library-wide study plan.");
    } finally {
      setBusy("");
    }
  }

  async function askPersonalTutor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!job || !tutorQuestion.trim()) return;
    setBusy("tutor");
    setError("");
    try {
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/tutor`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: tutorQuestion.trim(),
          session_id: tutorSessionId || undefined,
          include_research: includeResearchInTutor,
        }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setTutorSessionId(data.session_id);
      setTutorMessages(data.history || []);
      setTutorEvidence(data.evidence || []);
      setTutorQuestion("");
      setNotice(includeResearchInTutor
        ? "Personal Tutor answered locally using lecture evidence and the research library."
        : "Personal Tutor answered using local Ollama and lecture evidence.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Personal Tutor could not answer.");
    } finally {
      setBusy("");
    }
  }

  async function askLibraryTutor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!libraryTutorQuestion.trim()) return;
    setBusy("library-tutor");
    setError("");
    try {
      const response = await fetch(API + "/api/v1/library/tutor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: libraryTutorQuestion.trim(),
          session_id: libraryTutorSessionId || undefined,
          max_lectures: 50,
        }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setLibraryTutorSessionId(data.session_id);
      setLibraryTutorMessages(data.history || []);
      setLibraryTutorEvidence(data.evidence || []);
      setLibraryTutorScope({
        processed_lecture_count: data.processed_lecture_count,
        available_lecture_count: data.available_lecture_count,
        skipped_lecture_count: data.skipped_lecture_count,
      });
      setLibraryTutorQuestion("");
      setNotice("Answered locally using " + data.evidence.length + " excerpts from " + data.processed_lecture_count + " lectures.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Library Tutor could not answer.");
    } finally {
      setBusy("");
    }
  }


  async function startLibraryPractice(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!practiceQuestion.trim()) return;
    setBusy("practice-start");
    setError("");
    setPracticeSessionId("");
    setPracticeHint("");
    setPracticeEvidence([]);
    setPracticeAttempts([]);
    setPracticeSolution("");
    try {
      const response = await fetch(API + "/api/v1/library/practice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: practiceQuestion.trim(), max_lectures: 30 }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setPracticeSessionId(data.session_id);
      setPracticeActiveQuestion(data.question || practiceQuestion.trim());
      setPracticeHint(data.hint);
      setPracticeEvidence(data.evidence || []);
      setNotice("Practice started with " + (data.evidence || []).length + " source excerpts from local lectures.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start source-grounded practice.");
    } finally {
      setBusy("");
    }
  }

  async function submitLibraryPracticeStep(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!practiceSessionId || !practiceStepInput.trim()) return;
    setBusy("practice-step");
    setError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/step", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: practiceSessionId, learner_step: practiceStepInput.trim() }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setPracticeAttempts((current) => [...current, {
        learner_step: practiceStepInput.trim(),
        feedback: data.feedback,
      }]);
      setPracticeStepInput("");
      setPracticeSolution("");
      setNotice("Your intermediate step was reviewed against the selected lecture evidence.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not review this step.");
    } finally {
      setBusy("");
    }
  }

  async function revealLibraryPracticeSolution() {
    if (!practiceSessionId || practiceAttempts.length === 0) return;
    setBusy("practice-solution");
    setError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/solution", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: practiceSessionId }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setPracticeSolution(data.solution);
      setNotice("Worked explanation generated from the saved local evidence.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not reveal the worked explanation.");
    } finally {
      setBusy("");
    }
  }

  async function generateLibraryExam() {
    setBusy("library-exam");
    setError("");
    setLibraryExam(null);
    setLibraryExamSelections({});
    setLibraryExamResults({});
    try {
      const response = await fetch(API + "/api/v1/library/exam", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question_count: libraryExamCount, difficulty: libraryExamDifficulty, max_lectures: 30 }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as LibraryExam;
      setLibraryExam(data);
      setNotice("Created a cross-lecture exam using " + data.lecture_count + " local lectures.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate the library-wide exam. Check local Ollama and processed lectures.");
    } finally { setBusy(""); }
  }

  async function submitLibraryExamAnswer(question: LibraryExamQuestion) {
    if (!libraryExam || libraryExamSelections[question.question_id] === undefined) return;
    setBusy("library-exam-" + question.question_id);
    setError("");
    try {
      const response = await fetch(API + "/api/v1/library/exam/attempts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: libraryExam.session_id, question_id: question.question_id, selected_option_index: libraryExamSelections[question.question_id] }),
      });
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json() as LibraryExamResult;
      setLibraryExamResults((current) => ({ ...current, [question.question_id]: data }));
      setNotice(data.is_correct ? "Correct — supported by the selected lecture sources." : "Answer checked. Review the explanation and cited lecture moments.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not submit this library exam answer.");
    } finally { setBusy(""); }
  }

  async function askLecture(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!job || !askQuestion.trim()) return;
    setBusy("ask");
    setError("");
    setAskEvidence([]);
    try {
      const params = new URLSearchParams({ question: askQuestion.trim(), limit: "10" });
      const response = await fetch(`${API}/api/v1/videos/${job.job_id}/ask?${params.toString()}`);
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setAskEvidence(Array.isArray(data.results) ? data.results : []);
      setAskMessage(typeof data.message === "string" ? data.message : "Evidence retrieval completed.");
      setAskStatus(typeof data.status === "string" ? data.status : "");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not search the lecture for evidence.");
    } finally {
      setBusy("");
    }
  }

  async function runAction(action: "transcribe" | "keyframes" | "ocr") {
    if (!job) return;
    setBusy(action);
    setError("");
    try {
      let response: Response;
      if (action === "transcribe") {
        response = await fetch(`${API}/api/v1/videos/${job.job_id}/transcribe?model_size=${model}`, { method: "POST" });
      } else if (action === "keyframes") {
        response = await fetch(`${API}/api/v1/videos/${job.job_id}/keyframes?interval_seconds=30&max_frames=120`, { method: "POST" });
      } else {
        response = await fetch(`${API}/api/v1/videos/${job.job_id}/ocr?language=eng%2Bfas`, { method: "POST" });
      }
      if (!response.ok) throw new Error(await readError(response));
      const data = await response.json();
      setNotice(data.message || (action === "transcribe" ? "Transcript generated." : action === "keyframes" ? "Key frames extracted." : "Slide text extracted."));
      await refreshStatus();
      await refreshTimeline();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Processing failed.");
    } finally {
      setBusy("");
    }
  }

  function seek(seconds: number) {
    if (videoRef.current) {
      videoRef.current.currentTime = seconds;
      void videoRef.current.play().catch(() => undefined);
    }
  }

  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="AI Student home">
          <span className="brand-mark"><span /></span>
          <span>ai<span className="brand-accent">student</span><small>LEARNING INTELLIGENCE</small></span>
        </a>
        <nav><a className="nav-active" href="#workspace">Workspace</a><a href="/documents">Documents</a><a href="/workbench">Learning Workbench</a><a href="#how-it-works">How it works</a><span className="local-pill"><i /> LOCAL-FIRST</span></nav>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow"><span /> YOUR PERSONAL LEARNING STUDIO</div>
          <h1>Turn every lecture<br />into <em>lasting knowledge.</em></h1>
          <p>Understand the ideas behind the slides. Search what was said. Jump straight to the moment that matters.</p>
          <div className="hero-points"><span>✳ Timestamped learning</span><span>✳ Video + slide intelligence</span><span>✳ Private by design</span></div>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="orbit orbit-one" /><div className="orbit orbit-two" />
          <div className="core"><div className="core-inner">a<span>i</span></div></div>
          <div className="float-card card-a"><b>01</b><span>Understand</span></div>
          <div className="float-card card-b"><b>02</b><span>Connect</span></div>
          <div className="float-card card-c"><b>03</b><span>Remember</span></div>
        </div>
      </section>

      <section className="workspace" id="workspace">
        <div className="section-heading"><div><div className="eyebrow">LECTURE WORKSPACE</div><h2>Start with a learning source</h2></div><span className="step-label">01 / INGEST</span></div>
        <div className="workspace-grid">
          <div className="panel upload-panel">
            <div className="panel-top"><div className="panel-icon">↥</div><div><h3>Import a lecture</h3><p>Bring your learning material into one workspace.</p></div></div>
            <label className="dropzone">
              <input type="file" accept=".mp4,.mov,.mkv,.webm,.avi,.m4v,video/*" onChange={chooseFile} />
              <span className="upload-symbol">↑</span>
              <strong>{file ? file.name : "Drop your video here"}</strong>
              <span>{file ? `${(file.size / (1024 * 1024)).toFixed(1)} MB · Ready to upload` : "or click to browse · MP4, MOV, MKV, WEBM"}</span>
            </label>
            <div className="upload-footer"><span><i /> PRIVATE LOCAL PROCESSING</span><div className="upload-actions"><button className="primary-button" disabled={!file || !!busy} onClick={upload}>{busy === "upload" ? "Uploading…" : (error && file) || notice.startsWith("Upload cancelled") ? "Retry upload" : "Upload lecture"} <b>↗</b></button>{busy === "upload" && <button className="upload-cancel" type="button" onClick={cancelUpload}>Cancel</button>}</div></div>
            {busy === "upload" && <div className="upload-progress" role="status" aria-live="polite"><div className="upload-progress-label"><span>Uploading to local engine</span><strong>{uploadProgress}%</strong></div><progress max={100} value={uploadProgress} aria-label="Video upload progress" /> </div>}
          </div>
          <div className="panel privacy-panel">
            <div className="privacy-symbol">⌘</div><div className="eyebrow">YOUR DATA. YOUR DEVICE.</div><h3>Learning stays<br />personal.</h3>
            <p>AI Student is designed local-first. Your lecture is processed by the AI engine running on your own computer. No cloud upload is used.</p>
            <div className="privacy-foot"><span className="check">✓</span> Cloud processing disabled</div>
          </div>
        </div>
      </section>

      <section className="workspace research-section" id="research-library">
        <div className="section-heading"><div><div className="eyebrow">RESEARCH WORKSPACE</div><h2>Build your paper library</h2></div><span className="step-label">PDF · LOCAL INDEX</span></div>
        <div className="panel research-panel">
          <div className="timeline-head"><div><h3>Research Library</h3><p>Upload scientific PDFs, preserve page provenance, and search extracted text.</p></div><button type="button" disabled={!!busy} onClick={loadResearchLibrary}>{busy === "research-list" ? "Loading…" : "Refresh library"}</button></div>
          <div className="research-upload-row">
            <label className="research-file-picker"><span>＋</span><input type="file" accept=".pdf,application/pdf" onChange={(event) => setResearchFile(event.target.files?.[0] || null)} /><b>{researchFile ? researchFile.name : "Choose a research PDF"}</b><small>{researchFile ? `${(researchFile.size / (1024 * 1024)).toFixed(1)} MB selected` : "PDF only · maximum 50 MB by default"}</small></label>
            <button type="button" className="primary-button" disabled={!researchFile || !!busy} onClick={uploadResearchDocument}>{busy === "research-upload" ? "Indexing…" : "Upload & index PDF"} ↗</button>
          </div>
          <form className="lecture-search research-global-search" onSubmit={(event) => { event.preventDefault(); searchResearchLibrary(); }}>
            <input aria-label="Search all research and Office documents" value={researchLibraryQuery} onChange={(event) => { setResearchLibraryQuery(event.target.value); setResearchLibrarySearched(false); }} placeholder="Search across PDFs, Word and PowerPoint…" maxLength={120} />
            <button type="submit" disabled={researchLibraryQuery.trim().length < 2 || !!busy}>{busy === "research-search" ? "Searching…" : "Search library"}</button>
            <label className="research-semantic-toggle"><input type="checkbox" checked={researchSemanticEnabled} onChange={(event) => setResearchSemanticEnabled(event.target.checked)} /> Local semantic reranking (optional model)</label>
          </form>
          {researchLibrarySearched && <div className="research-global-results">
            <div className="research-list-heading"><b>LIBRARY SEARCH RESULTS</b><span>{researchLibraryResults.length} ranked evidence blocks</span></div>
            {researchLibraryResults.length ? researchLibraryResults.map((result, index) => <button type="button" className="research-global-result" key={`${result.document_id}-${result.evidence_location}-${index}`} onClick={() => result.source_type === "research_pdf" ? openResearchDocument(result.document_id) : setNotice(`Office evidence: ${result.filename} · ${result.evidence_location}. Review the excerpt and source location below.`)}>
              <b>{result.filename} · {result.format.toUpperCase()} · {result.evidence_location}</b><span>{result.excerpt}</span><small>{result.match_type === "hybrid_semantic" ? `Hybrid ${result.score.toFixed(4)} · semantic ${result.semantic_score?.toFixed(3)}` : `BM25 ${result.bm25_score?.toFixed(3) ?? result.score.toFixed(3)}`} · {result.matched_terms.join(", ")}{result.section ? ` · ${result.section}` : ""}</small>
            </button>) : <p className="search-empty">No lexical matches found. Try other terms or check that the source contains extractable text.</p>}
          </div>}
          <div className="research-library-list">
            <div className="research-list-heading"><b>LOCAL DOCUMENTS</b><span>{researchDocuments.length} indexed</span></div>
            {researchDocuments.length > 0 && <div className="research-compare-toolbar">
              <span>{researchCompareIds.length}/10 papers selected (choose at least 2)</span>
              <button type="button" disabled={researchCompareIds.length < 2 || !!busy} onClick={compareResearchPapers}>{busy === "research-compare" ? "Comparing…" : "Compare sections"}</button>
              <button type="button" disabled={researchCompareIds.length < 2 || !!busy} onClick={compareResearchEvidence}>{busy === "research-evidence-compare" ? "Aligning evidence…" : "Compare evidence matrix"}</button>
            </div>}
            {researchDocuments.length ? researchDocuments.map((document) => <div className="research-document-row" key={document.document_id}>
              <label className="research-compare-check"><input type="checkbox" checked={researchCompareIds.includes(document.document_id)} onChange={(event) => toggleResearchCompare(document.document_id, event.target.checked)} disabled={!!busy || (!researchCompareIds.includes(document.document_id) && researchCompareIds.length >= 10)} /><span>Compare</span></label>
              <button type="button" className={selectedResearch?.metadata.document_id === document.document_id ? "research-document selected" : "research-document"} onClick={() => openResearchDocument(document.document_id)} disabled={!!busy}>
                <span className="research-pdf-icon">PDF</span><span className="research-document-name"><b>{document.filename}</b><small>{document.page_count} pages · {document.searchable_pages} searchable · {document.scanned_or_empty_pages} no-text</small></span><span className="research-document-arrow">↗</span>
              </button>
            </div>) : <p className="search-empty">No PDFs indexed yet. Upload a paper to start your local research library.</p>}
            {researchComparison.length > 0 && <div className="research-comparison">
              <div className="research-list-heading"><b>SECTION-BY-SECTION ALIGNMENT</b><span>{researchComparison.length} papers</span></div>
              {researchComparison.map((paper) => <article className="research-comparison-paper" key={paper.document_id}>
                <h4>{paper.filename}</h4>
                {Object.entries(paper.sections).length ? Object.entries(paper.sections).map(([heading, excerpts]) => <section key={heading}><b>{heading}</b>{excerpts.map((excerpt, index) => <p key={index}>{excerpt.text || "No text captured."}<small>Pages {excerpt.page_start}{excerpt.page_end !== excerpt.page_start ? `–${excerpt.page_end}` : ""}</small></p>)}</section>) : <p>No supported section headings were detected.</p>}
              </article>)}
              <p className="search-footnote">This aligns detected section text only. It does not evaluate study quality, resolve conflicting findings, or establish scientific consensus.</p>
            </div>}
          </div>
          <section className="research-knowledge-graph">
            <div className="timeline-head">
              <div><h3>Cross-source Knowledge Graph</h3><p>Exact-label terms shared across lectures, research PDFs, Word and PowerPoint files.</p></div>
              <button type="button" disabled={!!busy} onClick={buildResearchKnowledgeGraph}>{busy === "research-knowledge-graph" ? "Mapping sources…" : researchKnowledgeGraph ? "Refresh graph" : "Build cross-source graph"}</button>
            </div>
            {researchKnowledgeGraph && <>
            <div className="kg-metrics">
                <span><b>{researchKnowledgeGraph.concept_count}</b> terms</span>
                <span><b>{researchKnowledgeGraph.cross_source_concept_count}</b> shared across source types</span>
                <span><b>{researchKnowledgeGraph.processed_lecture_count + researchKnowledgeGraph.processed_document_count + researchKnowledgeGraph.processed_office_document_count}</b> sources scanned</span>
              </div>
              {researchKnowledgeGraph.nodes.length > 0 ? <div className="kg-node-list">
                {researchKnowledgeGraph.nodes.filter((node) => node.cross_source || node.mentions > 1).slice(0, 40).map((node) => <article className="kg-node" key={node.id}>
                  <div><b>{node.label}</b><small>{node.source_types.join(" + ")} · {node.lecture_count} lecture(s) · {node.research_document_count} paper(s) · {node.office_document_count} Office file(s) · {node.mentions} extracted mentions</small>
                    {node.evidence.slice(0, 3).map((item, index) => <small key={index}>{item.source_type === "research_paper" ? `${item.filename || "Research PDF"} · p.${item.page_number ?? "—"}${item.section ? " · " + item.section : ""}` : item.source_type === "office_document" ? `${item.filename || "Office document"} · ${item.office_source_type === "paragraph" ? "Paragraph" : item.office_source_type === "table_row" ? "Table row" : item.office_source_type === "slide_text" ? "Slide / shape" : "Slide table row"} ${item.source_index ?? "—"}${item.row_index ? ` · row ${item.row_index}` : ""}${item.shape_index ? ` · shape ${item.shape_index}` : ""}` : `Lecture ${(item.job_id || "").slice(0, 8)} · ${timecode(item.timestamp_seconds || 0)}`}</small>)}
                  </div>
                  {node.evidence.find((item) => item.source_type === "research_paper" && item.document_id) && <button type="button" onClick={() => openResearchDocument(node.evidence.find((item) => item.source_type === "research_paper" && item.document_id)!.document_id!)}>Open paper ↗</button>}
                </article>)}
              </div> : <p className="search-empty">No extractable concepts were found. Add lecture transcripts, searchable PDFs, DOCX or PPTX files.</p>}
              <ul className="kg-limitations">{researchKnowledgeGraph.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </>}
          </section>
          {researchEvidenceComparison && <div className="research-evidence-comparison">
            <div className="research-list-heading"><b>CROSS-PAPER EVIDENCE MATRIX</b><span>{researchEvidenceComparison.evidence_count} snippets · {researchEvidenceComparison.document_count} papers</span></div>
            {Object.entries(researchEvidenceComparison.categories).map(([category, items]) => <section className="research-evidence-comparison-category" key={category}>
              <h4>{category.replaceAll("_", " ")}</h4>
              {items.map((item, index) => <article key={`${item.document_id}-${category}-${index}`}>
                <p>{item.text}</p>
                <small>{item.filename} · {item.section} · {item.page_match_method === "exact_normalized_text_match" ? "exact page" : "section range"} {item.page_start}{item.page_end !== item.page_start ? `–${item.page_end}` : ""}</small>
              </article>)}
            </section>)}
            <ul className="kg-limitations">{researchEvidenceComparison.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
          </div>}
          {selectedResearch && <section className="research-reader">
            <div className="timeline-head"><div><h3>{selectedResearch.metadata.filename}</h3><p>{selectedResearch.metadata.page_count} pages · SHA-256: {selectedResearch.metadata.sha256.slice(0, 16)}…</p></div><span className="step-label">PAGE-LEVEL EVIDENCE</span></div>
            <form className="lecture-search" onSubmit={(event) => { event.preventDefault(); setResearchSearch(true); }}>
              <input aria-label="Search within this PDF" value={researchQuery} onChange={(event) => { setResearchQuery(event.target.value); setResearchSearch(false); }} placeholder="Find a term in this paper…" maxLength={200} />
              <button type="submit" disabled={!researchQuery.trim()}>Search PDF</button>
            </form>
            {researchSearch && <p className="search-summary">{researchMatches.length} page{researchMatches.length === 1 ? "" : "s"} contain this exact text.</p>}
            {!researchSearch && researchEvidenceMatrix && <div className="research-evidence-matrix">
              <div className="research-list-heading"><b>RESEARCH EVIDENCE MATRIX</b><span>{researchEvidenceMatrix.evidence_count} extracted evidence snippets · local</span></div>
              {Object.entries(researchEvidenceMatrix.matrix).length ? <div className="research-matrix-grid">
                {Object.entries(researchEvidenceMatrix.matrix).map(([field, items]) => <article className="research-matrix-card" key={field}>
                  <h4>{field.replaceAll("_", " ")}</h4>
                  {items.map((item, index) => <div className="research-matrix-evidence" key={index}>
                    <p>{item.text}</p>
                    <small>{item.section} · {item.page_match_method === "exact_normalized_text_match" ? "exact page" : "section range"} {item.page_start}{item.page_end !== item.page_start ? `–${item.page_end}` : ""}</small>
                  </div>)}
                </article>)}
              </div> : <p className="search-empty">No sentences matched the current evidence-field keywords. This does not mean the paper lacks these details.</p>}
              <ul className="kg-limitations">{researchEvidenceMatrix.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </div>}
            {!researchSearch && selectedResearch.sections?.length > 0 && <div className="research-sections">
              <div className="research-list-heading"><b>DETECTED PAPER SECTIONS</b><span>{selectedResearch.sections.length} headings · heuristic</span></div>
              {selectedResearch.sections.map((section) => <article className="research-section-card" key={section.section_id}>
                <div><b>{section.heading}</b><span>Pages {section.page_start}{section.page_end !== section.page_start ? `–${section.page_end}` : ""}</span></div>
                {section.text ? <p>{section.text}</p> : <small>No text captured under this heading.</small>}
              </article>)}
            </div>}
            <div className="research-page-list">{(researchSearch ? researchMatches : selectedResearch.pages).map((page) => <article className="research-page" key={page.page_number}>
              <div><b>PAGE {page.page_number}</b><span>{page.extraction_status === "text_extracted" ? `${page.character_count.toLocaleString()} characters` : "No extractable text"}</span></div>
              {page.text ? <p>{page.text}</p> : <p className="research-no-text">No text was extracted from this page. It may be scanned or image-only; OCR is not yet enabled.</p>}
              {page.text_truncated && <small className="research-truncated">Text was truncated by the configured extraction limit.</small>}
            </article>)}</div>
            <ul className="kg-limitations">{selectedResearch.metadata.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
          </section>}
          <p className="search-footnote">Files are stored by the local AI engine. Extraction is text-only; OCR, semantic search, DOI metadata and automatic citation formatting are not yet included.</p>
        </div>
      </section>

      <section className="workspace results-section">
        <div className="section-heading"><div><div className="eyebrow">YOUR KNOWLEDGE TIMELINE</div><h2>Explore the lecture</h2></div><span className="step-label">02 / UNDERSTAND</span></div>
        <div className="results-grid">
          <div className="panel player-panel">
            <div className="panel-title"><div><span className="live-dot" /> VIDEO PLAYER</div><span>{file ? "LOCAL PREVIEW" : "AWAITING VIDEO"}</span></div>
            {videoUrl ? <video ref={videoRef} src={videoUrl} controls /> : <div className="video-placeholder"><div className="play-orb">▶</div><span>Your lecture preview will appear here</span></div>}
            <div className="player-caption">{file ? file.name : "Import a video to begin your session"}</div>
          </div>
          <div className="panel process-panel">
            <div className="panel-title"><div>PROCESSING STATUS</div><span className="status-tag">{job ? job.status.replaceAll("_", " ").toUpperCase() : "NOT STARTED"}</span></div>
            <div className="status-list">
              <div className={job ? "status-row done" : "status-row"}><span className="status-icon">1</span><div><b>Video imported</b><small>{job ? "Source stored by local engine" : "Waiting for upload"}</small></div><strong>{job ? "DONE" : "—"}</strong></div>
              <div className={job?.audio_extracted ? "status-row done" : "status-row"}><span className="status-icon">2</span><div><b>Audio extracted</b><small>FFmpeg · 16 kHz mono</small></div><strong>{job?.audio_extracted ? "DONE" : "PENDING"}</strong></div>
              <div className={job?.transcribed ? "status-row done" : "status-row"}><span className="status-icon">3</span><div><b>Speech transcript</b><small>Whisper · local CPU</small></div><strong>{job?.transcribed ? "DONE" : "PENDING"}</strong></div>
              <div className={job?.ocr_completed ? "status-row done" : "status-row"}><span className="status-icon">4</span><div><b>Slide text</b><small>Tesseract OCR · local</small></div><strong>{job?.ocr_completed ? "DONE" : "PENDING"}</strong></div>
            </div>
            {job && <div className="action-area">
              <label className="model-select">TRANSCRIPTION MODEL<select value={model} onChange={(e) => setModel(e.target.value)}><option value="base">Whisper Base · faster</option><option value="small">Whisper Small · more accurate</option></select></label>
              <div className="action-buttons">
                <button disabled={!!busy || !job.audio_extracted || job.transcribed} onClick={() => runAction("transcribe")}>{busy === "transcribe" ? "Transcribing…" : "Transcribe audio"}</button>
                <button disabled={!!busy || !job.audio_extracted || !job.transcribed} onClick={() => runAction("keyframes")}>{busy === "keyframes" ? "Extracting…" : "Extract key frames"}</button>
                <button disabled={!!busy || !job.keyframe_count || job.ocr_completed} onClick={() => runAction("ocr")}>{busy === "ocr" ? "Reading slides…" : "Read slide text"}</button>
              </div>
              <button className="refresh-button" disabled={!!busy} onClick={() => { void refreshStatus().then(() => refreshTimeline()).catch((e) => setError(e.message)); }}>↻ Refresh timeline</button>
              <button className="refresh-button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={exportNotes}>{busy === "notes" ? "Preparing notes…" : "↓ Export lecture notes (.md)"}</button>
              <button className="refresh-button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={loadStructuredNotes}>{busy === "structured-notes" ? "Structuring notes…" : "Organize notes into sections"}</button>
            </div>}
          </div>
        </div>
        {job && <div className="timeline-panel panel">
          <div className="timeline-head"><div><h3>Lecture moments</h3><p>Choose any moment to jump to that point in the video.</p></div><div className="timeline-counts"><span>{speechCount} <small>SPEECH</small></span><span>{slideCount} <small>SLIDES</small></span></div></div>
          {events.length ? <div className="event-list">{events.map((event, index) => <button className="event-row" key={event.event_id || index} onClick={() => seek(event.timestamp_seconds)}>
            <span className="event-time">{timecode(event.timestamp_seconds)}</span><span className={event.event_type === "speech" ? "event-type speech" : "event-type slide"}>{event.event_type === "speech" ? "SPEECH" : "SLIDE"}</span><span className="event-text">{event.text}</span><span className="event-arrow">↗</span>
          </button>)}</div> : <div className="empty-timeline"><span>⌁</span><b>Your timeline is taking shape</b><p>Transcribe the audio and extract key frames to see timestamped lecture moments here.</p></div>}
        </div>}
        {job && structuredNotes && <section className="panel search-panel structured-notes-panel">
          <div className="timeline-head">
            <div><h3>Structured lecture notes</h3><p>{structuredNotes.section_count} sections · {structuredNotes.evidence_count} source excerpts · local processing</p></div>
            <span className="step-label">SOURCE-TRACEABLE</span>
          </div>
          {structuredNotes.sections.map((section) => <article className="plan-day" key={section.section_id}>
            <div className="plan-day-head"><b>{section.title}</b><span>{timecode(section.start_seconds)}–{timecode(section.end_seconds)}</span><small>{section.evidence_count} excerpts</small></div>
            <div className="event-list">{section.evidence.map((item) => <button className="event-row" type="button" key={item.evidence_id} onClick={() => seek(item.timestamp_seconds)}>
              <span className="event-time">{timecode(item.timestamp_seconds)}</span>
              <span className={item.source_type === "transcript" ? "event-type speech" : "event-type slide"}>{item.source_type === "transcript" ? "SPEECH" : "SLIDE"}</span>
              <span className="event-text">{item.text}<small className="matched-terms">{item.source_label}{item.frame ? ` · ${item.frame}` : ""}</small></span>
              <span className="event-arrow">↗</span>
            </button>)}</div>
          </article>)}
          <ul className="kg-limitations">{structuredNotes.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </section>}
        {job && <div className="panel search-panel">
          <div className="timeline-head"><div><h3>Search this lecture</h3><p>Find words in the transcript and extracted slide text.</p></div><span className="step-label">LOCAL TEXT SEARCH</span></div>
          <form className="lecture-search" onSubmit={searchLecture}>
            <input aria-label="Search lecture text" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Search a word or phrase…" maxLength={200} />
            <button type="submit" disabled={!searchQuery.trim() || !!busy}>{busy === "search" ? "Searching…" : "Search lecture"}</button>
          </form>
          {searchCount !== null && <div className="search-summary">{searchCount} literal match{searchCount === 1 ? "" : "es"} found{searchCount > searchResults.length ? ` · showing first ${searchResults.length}` : ""}.</div>}
          {searchResults.length > 0 && <div className="event-list search-results">{searchResults.map((result) => <button className="event-row" key={result.result_id} onClick={() => seek(result.timestamp_seconds)}>
            <span className="event-time">{timecode(result.timestamp_seconds)}</span><span className={result.source === "transcript" ? "event-type speech" : "event-type slide"}>{result.source === "transcript" ? "SPEECH" : "SLIDE"}</span><span className="event-text">{result.text}</span><span className="event-arrow">↗</span>
          </button>)}</div>}
          {searchCount === 0 && <div className="search-empty">No literal matches. Try a shorter word or another spelling.</div>}
          <div className="search-footnote">Search uses case-insensitive text matching. It does not generate semantic answers or claim that slide text was spoken.</div>
        </div>}
        {job && <div className="panel ask-panel">
          <div className="timeline-head"><div><h3>Ask My Lecture</h3><p>Ask a question and retrieve the closest supporting moments from this lecture.</p></div><span className="step-label">EVIDENCE-BASED</span></div>
          <form className="lecture-search" onSubmit={askLecture}>
            <input aria-label="Ask a question about this lecture" value={askQuestion} onChange={(e) => setAskQuestion(e.target.value)} placeholder="e.g. What does the lecturer say about cell therapy?" maxLength={500} />
            <button type="submit" disabled={!askQuestion.trim() || !!busy}>{busy === "ask" ? "Finding evidence…" : "Ask lecture"}</button>
          </form>
          {askMessage && <div className={askStatus === "not_found_in_processed_material" ? "search-empty" : "search-summary"}>{askMessage}</div>}
          {askEvidence.length > 0 && <div className="event-list search-results">{askEvidence.map((item) => <button className="event-row" key={item.result_id} onClick={() => seek(item.timestamp_seconds)}>
            <span className="event-time">{timecode(item.timestamp_seconds)}</span><span className={item.source === "transcript" ? "event-type speech" : "event-type slide"}>{item.source === "transcript" ? "SPEECH" : "SLIDE"}</span><span className="event-text">{item.text}<small className="matched-terms">Matched: {item.matched_terms.join(", ")}</small></span><span className="event-arrow">↗</span>
          </button>)}</div>}
          <section className="tutor-workspace">
            <div className="timeline-head"><div><h3>Personal Tutor</h3><p>Multi-turn tutoring grounded in this lecture, using your local Ollama model.</p></div><span className="step-label">LOCAL MODEL</span></div>
            <label className="research-compare-check tutor-research-toggle">
              <input type="checkbox" checked={includeResearchInTutor} onChange={(event) => setIncludeResearchInTutor(event.target.checked)} disabled={!!busy || researchDocuments.length === 0} />
              <span>Include research library ({researchDocuments.length} indexed paper{researchDocuments.length === 1 ? "" : "s"})</span>
            </label>
            {includeResearchInTutor && <p className="search-footnote">The tutor searches extracted text from all indexed PDFs. Paper citations show filename, page and detected section; scanned pages without extracted text are not searchable.</p>}
            {tutorMessages.length > 0 && <div className="tutor-messages">{tutorMessages.map((message, index) => <article className={message.role === "user" ? "tutor-message user" : "tutor-message assistant"} key={index}><b>{message.role === "user" ? "YOU" : "TUTOR"}</b><p>{message.content}</p></article>)}</div>}
            <form className="lecture-search" onSubmit={askPersonalTutor}>
              <input aria-label="Ask the personal tutor" value={tutorQuestion} onChange={(e) => setTutorQuestion(e.target.value)} placeholder="Ask a follow-up about this lecture…" maxLength={1000} />
              <button type="submit" disabled={!tutorQuestion.trim() || !!busy}>{busy === "tutor" ? "Thinking locally…" : "Ask tutor"}</button>
            </form>
            {tutorEvidence.length > 0 && <div className="tutor-evidence"><b>SUPPORTING SOURCES</b>{tutorEvidence.map((item) => <button type="button" key={item.evidence_id} onClick={() => item.source_type === "research_paper" && item.document_id ? openResearchDocument(item.document_id) : seek(item.timestamp_seconds)}><span>{item.evidence_id} · {item.source_type === "research_paper" ? (item.filename || "Research paper") + " · Page " + (item.page_number ?? "—") + (item.section ? " · " + item.section : "") : timecode(item.timestamp_seconds) + " · " + item.source}</span><small>{item.text}</small></button>)}</div>}
            <p className="search-footnote">Requires Ollama running locally and AI_STUDENT_LLM_PROVIDER=ollama with OLLAMA_MODEL set. No cloud model is called. Answers may misinterpret transcript/OCR; verify important claims against the source.</p>
          </section>
          <section className="knowledge-graph-workspace">
            <div className="timeline-head"><div><h3>Lecture Knowledge Graph</h3><p>Extracted concepts and their co-occurrence in the same source segment.</p></div><button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={buildKnowledgeGraph}>{busy === "knowledge-graph" ? "Mapping concepts…" : knowledgeGraph ? "Refresh graph" : "Build knowledge graph"}</button></div>
            {knowledgeGraph && <>
              <div className="kg-metrics"><span><b>{knowledgeGraph.concept_count}</b> concepts</span><span><b>{knowledgeGraph.relationship_count}</b> co-mentions</span></div>
              <div className="kg-node-list">{knowledgeGraph.nodes.map((node) => <article className="kg-node" key={node.id}><div><b>{node.label}</b><small>{node.mentions} extracted mention{node.mentions === 1 ? "" : "s"} · {node.sources.join(" + ")}</small></div>{node.evidence[0] && <button type="button" onClick={() => seek(node.evidence[0].timestamp_seconds)}>{timecode(node.evidence[0].timestamp_seconds)} ↗</button>}</article>)}</div>
              {knowledgeGraph.edges.length > 0 && <div className="kg-edge-list"><b>CO-MENTION RELATIONSHIPS</b>{knowledgeGraph.edges.slice(0, 30).map((edge) => {
                const left = knowledgeGraph.nodes.find((node) => node.id === edge.source)?.label || edge.source;
                const right = knowledgeGraph.nodes.find((node) => node.id === edge.target)?.label || edge.target;
                return <button type="button" key={edge.id} onClick={() => edge.evidence[0] && seek(edge.evidence[0].timestamp_seconds)}><span>{left} <i>↔</i> {right}</span><small>{edge.weight} shared source segment{edge.weight === 1 ? "" : "s"} · {edge.evidence[0] ? timecode(edge.evidence[0].timestamp_seconds) : ""}</small></button>;
              })}</div>}
              <ul className="kg-limitations">{knowledgeGraph.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </>}
          </section>
          <div className="search-footnote">This first version retrieves keyword-matched evidence; it does not yet compose a semantic answer. If no supporting text is found, it says so rather than guessing.</div>
          <div className="study-guide-actions">
            <div><b>AI-generated study guide</b><p>Uses an optional local Ollama model. Nothing is sent to a cloud AI provider.</p></div>
            <button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={generateStudyGuide}>{busy === "study-guide" ? "Generating locally…" : "Generate study guide"}</button>
          </div>
          <div className="study-guide-actions">
            <div><b>Active recall flashcards</b><p>Build local cloze cards from transcript and slide text, with timestamps and source evidence.</p></div>
            <button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={generateFlashcards}>{busy === "flashcards" ? "Creating cards…" : "Create flashcards"}</button>
          </div>
          {flashcards.length > 0 && <div className="study-guide-output">
            <div className="study-guide-toolbar"><span>{flashcards.length} EXTRACTIVE CARDS · LOCAL ONLY</span><span>Tap a card to reveal its answer</span></div>
            <div className="event-list">{flashcards.map((card) => {
              const revealed = revealedCards.includes(card.card_id);
              const review = reviewStates[card.card_id];
              return <div className="event-row" key={card.card_id}>
                <span className="event-time">{timecode(card.timestamp_seconds)}</span>
                <button className="event-text flashcard-face" type="button" onClick={() => toggleFlashcard(card.card_id)}>{revealed ? card.answer : card.question}<small className="matched-terms">{card.source_label} · {revealed ? card.evidence : "Reveal answer"}</small></button>
                <span className="event-arrow">{revealed ? "↻" : "＋"}</span>
                {revealed && <span className="flashcard-ratings" aria-label="Rate recall">
                  {[[0, "Again"], [1, "Hard"], [2, "Good"], [3, "Easy"]].map(([rating, label]) => <button type="button" key={rating} disabled={!!busy} onClick={() => rateFlashcard(card.card_id, Number(rating))}>{label}</button>)}
                  {review?.due_at && <small>Next: {new Date(review.due_at).toLocaleDateString()}</small>}
                </span>}
              </div>;
            })}</div>
            <p>Cards are mechanically extracted, not AI-validated. Check the source moment before relying on each answer.</p>
          </div>}
          <section className="study-guide-output quiz-output ai-exam-panel">
            <div className="study-guide-toolbar"><span>AI EXAMINER · LOCAL OLLAMA</span><span>Evidence-checked questions</span></div>
            <div className="timeline-head"><div><h3>AI Examiner</h3><p>Generate a deeper exam from this lecture. Correct answers stay hidden until submission.</p></div><span className="step-label">NO CLOUD AI</span></div>
            <div className="lecture-search ai-exam-controls">
              <label>Difficulty <select aria-label="AI exam difficulty" value={aiExamDifficulty} onChange={(event) => setAiExamDifficulty(event.target.value)} disabled={!!busy}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label>
              <label>Questions <select aria-label="AI exam question count" value={aiExamCount} onChange={(event) => setAiExamCount(Number(event.target.value))} disabled={!!busy}>{[3,5,7,10].map((count) => <option key={count} value={count}>{count}</option>)}</select></label>
              <button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={generateAIExam}>{busy === "ai-exam" ? "Generating locally…" : aiExam ? "Generate another exam" : "Generate AI exam"}</button>
            </div>
            <p className="search-footnote">Requires Ollama running locally and AI_STUDENT_LLM_PROVIDER=ollama. Questions are schema- and evidence-checked, not psychometrically validated.</p>
            {aiExam && <>
              <div className="study-guide-toolbar"><span>{aiExam.question_count} QUESTIONS · {aiExam.difficulty.toUpperCase()}</span><span>Model: {aiExam.model}</span></div>
              {aiExam.questions.map((question, index) => {
                const result = aiExamResults[question.question_id];
                const selected = aiExamSelections[question.question_id];
                return <section className="quiz-question" key={question.question_id}>
                  <div className="quiz-question-heading"><span>AI QUESTION {String(index + 1).padStart(2, "0")}</span><small>{question.evidence_ids.join(" · ")}</small></div>
                  <h4>{question.question}</h4>
                  <div className="quiz-options">{question.options.map((option, optionIndex) => <button type="button" key={optionIndex} className={selected === optionIndex ? "quiz-option selected" : "quiz-option"} disabled={!!result || !!busy} aria-pressed={selected === optionIndex} onClick={() => setAiExamSelections((current) => ({ ...current, [question.question_id]: optionIndex }))}>{String.fromCharCode(65 + optionIndex)}. {option}</button>)}</div>
                  {result ? <div className={result.is_correct ? "quiz-feedback correct" : "quiz-feedback incorrect"}>
                    <b>{result.is_correct ? "Correct" : `Correct answer: ${result.correct_answer}`}</b><p>{result.explanation}</p>
                    {result.evidence.map((item) => <button type="button" key={item.evidence_id} onClick={() => seek(item.timestamp_seconds)}><small>{item.evidence_id} · {item.source} · {timecode(item.timestamp_seconds)}</small><p>{item.text}</p></button>)}
                  </div> : <button className="quiz-check-button" type="button" disabled={selected === undefined || !!busy} onClick={() => submitAIExamAnswer(question)}>{busy === `ai-exam-${question.question_id}` ? "Submitting…" : "Submit answer"}</button>}
                </section>;
              })}
              <p>{aiExam.limitation}</p>
            </>}
          </section>
          <div className="study-guide-actions">
            <div><b>Lecture quiz</b><p>Create multiple-choice questions using other extracted lecture terms as distractors. Answers are checked locally against source evidence.</p></div>
            <button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={generateQuiz}>{busy === "quiz" ? "Building quiz…" : "Create quiz"}</button>
          </div>
          {quizQuestions.length > 0 && <div className="study-guide-output quiz-output">
            <div className="study-guide-toolbar"><span>{quizQuestions.length} QUESTIONS · LOCAL ONLY</span><span>Choose an answer, then check it</span></div>
            {quizQuestions.map((question, index) => {
              const result = quizResults[question.quiz_id];
              const selected = quizSelections[question.quiz_id];
              return <section className="quiz-question" key={question.quiz_id}>
                <div className="quiz-question-heading"><span>QUESTION {String(index + 1).padStart(2, "0")}</span><small>{timecode(question.timestamp_seconds)} · {question.source_label}</small></div>
                <h4>{question.question}</h4>
                <div className="quiz-options">{question.options.map((option, optionIndex) => <button
                  type="button"
                  key={optionIndex}
                  className={selected === optionIndex ? "quiz-option selected" : "quiz-option"}
                  disabled={!!result || !!busy}
                  aria-pressed={selected === optionIndex}
                  onClick={() => setQuizSelections((current) => ({ ...current, [question.quiz_id]: optionIndex }))}
                >{String.fromCharCode(65 + optionIndex)}. {option}</button>)}</div>
                {result ? <div className={result.is_correct ? "quiz-feedback correct" : "quiz-feedback incorrect"}>
                  <b>{result.is_correct ? "Correct" : `Correct answer: ${result.correct_answer}`}</b>
                  <p>{result.evidence}</p>
                  <button type="button" onClick={() => seek(result.timestamp_seconds)}>↗ Review source moment</button>
                </div> : <button className="quiz-check-button" type="button" disabled={selected === undefined || !!busy} onClick={() => submitQuizAnswer(question)}>{busy === `quiz-${question.quiz_id}` ? "Checking…" : "Check answer"}</button>}
              </section>;
            })}
            <p>Distractors are other terms extracted from the same lecture. This is a practice aid, not a validated examination.</p>
          </div>}
          <div className="study-guide-actions">
            <div><b>Adaptive 7-day study plan</b><p>Prioritizes due flashcards, missed quiz questions, missed AI exam questions, then new material. Uses a 30-minute daily budget.</p></div>
            <button type="button" disabled={!!busy || (!job.transcribed && !job.ocr_completed)} onClick={generateStudyPlan}>{busy === "study-plan" ? "Planning…" : "Build my study plan"}</button>
          </div>
          {studyPlan && <div className="study-guide-output plan-output">
            <div className="study-guide-toolbar"><span>YOUR NEXT 7 DAYS · LOCAL ONLY</span><span>30 MINUTES / DAY</span></div>
            <div className="plan-metrics">
              <div><strong>{studyPlan.progress.due_flashcards}</strong><small>Due reviews</small></div>
              <div><strong>{studyPlan.progress.missed_quiz_questions + studyPlan.progress.missed_ai_exam_questions}</strong><small>Missed questions</small></div>
              <div><strong>{studyPlan.progress.missed_ai_exam_questions}</strong><small>AI exam errors</small></div>
              <div><strong>{studyPlan.progress.new_flashcards}</strong><small>New cards</small></div>
            </div>
            <div className="plan-days">{studyPlan.days.map((day) => <section className="plan-day" key={day.date}>
              <div className="plan-day-head"><b>DAY {day.day_number}</b><span>{new Date(`${day.date}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</span><small>{day.estimated_minutes}/{day.capacity_minutes} min</small></div>
              {day.tasks.length ? day.tasks.map((task, index) => <div className="plan-task" key={`${day.date}-${task.kind}-${index}`}>
                <span className="plan-task-dot" />
                <span>{task.title}<small>{task.item_count} items</small></span>
                <b>{task.estimated_minutes}m</b>
              </div>) : <p className="plan-rest">No tasks scheduled. Use this as a catch-up or rest day.</p>}
            </section>)}</div>
            {(studyPlan.unscheduled.due_flashcards + studyPlan.unscheduled.quiz_retries + studyPlan.unscheduled.ai_exam_retries + studyPlan.unscheduled.new_flashcards) > 0 && <p className="plan-overflow">Some tasks exceed this week's available study time. They remain unscheduled rather than being squeezed into an overloaded day.</p>}
            <p>This is a transparent heuristic plan, not a validated mastery prediction. It adapts to saved review ratings, quiz attempts, and submitted AI exam mistakes.</p>
          </div>}
          {studyGuide && <div className="study-guide-output">
            <div className="study-guide-toolbar"><span>GENERATED WITH {studyGuideModel}</span><button type="button" onClick={downloadStudyGuide}>↓ Download .md</button></div>
            <pre>{studyGuide}</pre>
            <p>AI-generated from transcript/OCR evidence. Check all citations and scientific claims against the original lecture.</p>
          </div>}
        </div>}
        <section className="panel library-exam-panel">
          <div className="timeline-head">
            <div><h3>Cross-Lecture AI Examiner</h3><p>Test connections and distinctions across multiple processed lectures. Answer keys remain hidden until each submission.</p></div>
            <span className="step-label">LOCAL · SOURCE-LINKED</span>
          </div>
          <div className="lecture-search ai-exam-controls">
            <label>Difficulty <select aria-label="Library exam difficulty" value={libraryExamDifficulty} onChange={(event) => setLibraryExamDifficulty(event.target.value)} disabled={!!busy}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label>
            <label>Questions <select aria-label="Library exam question count" value={libraryExamCount} onChange={(event) => setLibraryExamCount(Number(event.target.value))} disabled={!!busy}>{[3,5,7,10].map((count) => <option key={count} value={count}>{count}</option>)}</select></label>
            <button type="button" disabled={!!busy} onClick={generateLibraryExam}>{busy === "library-exam" ? "Building across lectures…" : libraryExam ? "Generate another exam" : "Generate cross-lecture exam"}</button>
          </div>
          <p className="search-footnote">Requires local Ollama and at least two processed lectures with transcript or slide text. The engine selects up to 30 recent lectures; questions are evidence-checked but not psychometrically validated.</p>
          {libraryExam && <>
            <div className="study-guide-toolbar"><span>{libraryExam.question_count} QUESTIONS · {libraryExam.lecture_count} LECTURES · {libraryExam.difficulty.toUpperCase()}</span><span>{libraryExam.model}</span></div>
            {libraryExam.questions.map((question, index) => {
              const result = libraryExamResults[question.question_id];
              const selected = libraryExamSelections[question.question_id];
              return <section className="quiz-question" key={question.question_id}>
                <div className="quiz-question-heading"><span>LIBRARY QUESTION {String(index + 1).padStart(2, "0")}</span><small>{question.evidence_ids.join(" · ")}</small></div>
                <h4>{question.question}</h4>
                <div className="quiz-options">{question.options.map((option, optionIndex) => <button type="button" key={optionIndex} className={selected === optionIndex ? "quiz-option selected" : "quiz-option"} disabled={!!result || !!busy} aria-pressed={selected === optionIndex} onClick={() => setLibraryExamSelections((current) => ({ ...current, [question.question_id]: optionIndex }))}>{String.fromCharCode(65 + optionIndex)}. {option}</button>)}</div>
                {result ? <div className={result.is_correct ? "quiz-feedback correct" : "quiz-feedback incorrect"}>
                  <b>{result.is_correct ? "Correct" : "Correct answer: " + result.correct_answer}</b><p>{result.explanation}</p>
                  {result.evidence.map((item) => <button type="button" key={item.evidence_id} disabled={job?.job_id !== item.job_id} onClick={() => seek(item.timestamp_seconds)}><small>{item.evidence_id} · Lecture {item.job_id.slice(0, 8)} · {item.source} · {timecode(item.timestamp_seconds)}{job?.job_id === item.job_id ? "" : " · open lecture to jump"}</small><p>{item.text}</p></button>)}
                </div> : <button className="quiz-check-button" type="button" disabled={selected === undefined || !!busy} onClick={() => submitLibraryExamAnswer(question)}>{busy === "library-exam-" + question.question_id ? "Checking…" : "Submit answer"}</button>}
              </section>;
            })}
            <p>{libraryExam.limitation}</p>
          </>}
        </section>
        <section className="panel library-tutor-panel">
          <div className="timeline-head">
            <div><h3>Library-wide Personal Tutor</h3><p>Ask one question across your recent processed lectures. Answers use local Ollama and show the exact lecture/time excerpts selected.</p></div>
            <span className="step-label">LOCAL MODEL</span>
          </div>
          <form className="lecture-search" onSubmit={askLibraryTutor}>
            <input aria-label="Ask across my lectures" value={libraryTutorQuestion} onChange={(e) => setLibraryTutorQuestion(e.target.value)} placeholder="Compare a concept across my lectures…" maxLength={1000} />
            <button type="submit" disabled={!libraryTutorQuestion.trim() || !!busy}>{busy === "library-tutor" ? "Searching locally…" : "Ask across lectures"}</button>
          </form>
          {libraryTutorScope && <p className="search-footnote">Searched {libraryTutorScope.processed_lecture_count}/{libraryTutorScope.available_lecture_count} recent lectures · {libraryTutorScope.skipped_lecture_count} unreadable source files skipped.</p>}
          {libraryTutorMessages.length > 0 && <div className="tutor-messages">{libraryTutorMessages.map((message, index) => <article className={message.role === "user" ? "tutor-message user" : "tutor-message assistant"} key={index}><b>{message.role === "user" ? "YOU" : "LIBRARY TUTOR"}</b><p>{message.content}</p></article>)}</div>}
          {libraryTutorEvidence.length > 0 && <div className="tutor-evidence"><b>LECTURE EVIDENCE · {libraryTutorEvidence.length} EXCERPTS</b>{libraryTutorEvidence.map((item) => <button type="button" key={item.evidence_id} disabled={job?.job_id !== item.job_id} onClick={() => seek(item.timestamp_seconds)}><span>{item.evidence_id} · Lecture {item.job_id.slice(0, 8)} · {timecode(item.timestamp_seconds)} · {item.source}{job?.job_id === item.job_id ? "" : " · open this lecture to jump"}</span><small>{item.text} · Matched: {item.matched_terms.join(", ")}</small></button>)}</div>}
          <p className="search-footnote">Requires Ollama running locally. Retrieval is keyword-based and may miss synonyms or related wording; verify important claims against the original lectures. No cloud model is used.</p>
        </section>

        <section className="panel practice-panel">
          <div className="timeline-head">
            <div><h3>Study Practice Studio</h3><p>Work through a problem one step at a time. The local tutor gives a starting hint, reviews your reasoning, and reveals a worked explanation only after you try.</p></div>
            <span className="step-label">SOCRATIC · SOURCE-LINKED</span>
          </div>
          <form className="lecture-search" onSubmit={startLibraryPractice}>
            <input aria-label="Practice problem" value={practiceQuestion} onChange={(event) => setPracticeQuestion(event.target.value)} placeholder="Describe a problem or concept to work through…" maxLength={1000} />
            <button type="submit" disabled={!practiceQuestion.trim() || !!busy}>{busy === "practice-start" ? "Finding evidence…" : practiceSessionId ? "Start a new practice" : "Start guided practice"}</button>
          </form>
          {practiceSessionId && <>
            <div className="practice-stage">
              <span>YOUR PROBLEM</span>
              <p>{practiceActiveQuestion}</p>
              <span>STARTING HINT</span>
              <p>{practiceHint}</p>
            </div>
            {practiceAttempts.map((attempt, index) => <article className="practice-attempt" key={index}>
              <b>YOUR STEP {index + 1}</b><p>{attempt.learner_step}</p>
              <b>LOCAL TUTOR FEEDBACK</b><p>{attempt.feedback}</p>
            </article>)}
            {!practiceSolution && <form className="practice-step-form" onSubmit={submitLibraryPracticeStep}>
              <label htmlFor="practice-step-input">Write your next intermediate step</label>
              <textarea id="practice-step-input" value={practiceStepInput} onChange={(event) => setPracticeStepInput(event.target.value)} maxLength={2000} rows={3} placeholder="Show the reasoning you would try next…" />
              <div className="practice-actions">
                <button type="submit" disabled={!practiceStepInput.trim() || !!busy || practiceAttempts.length >= 8}>{busy === "practice-step" ? "Reviewing your step…" : "Submit intermediate step"}</button>
                <button type="button" className="practice-secondary" disabled={practiceAttempts.length === 0 || !!busy} onClick={revealLibraryPracticeSolution}>{busy === "practice-solution" ? "Preparing explanation…" : "Reveal worked explanation"}</button>
              </div>
              <small>At least one attempt is required before the worked explanation becomes available. Up to eight intermediate steps per session.</small>
            </form>}
            {practiceSolution && <article className="practice-solution"><b>WORKED EXPLANATION</b><p>{practiceSolution}</p></article>}
            {practiceEvidence.length > 0 && <div className="tutor-evidence">
              <b>SOURCE EVIDENCE · {practiceEvidence.length} EXCERPTS</b>
              {practiceEvidence.map((item) => <button type="button" key={item.evidence_id} disabled={job?.job_id !== item.job_id} onClick={() => seek(item.timestamp_seconds)}>
                <span>{item.evidence_id} · Lecture {item.job_id.slice(0, 8)} · {timecode(item.timestamp_seconds)} · {item.source}{job?.job_id === item.job_id ? "" : " · open this lecture to jump"}</span>
                <small>{item.text} · Matched: {item.matched_terms.join(", ")}</small>
              </button>)}
            </div>}
          </>}
          <p className="search-footnote">Requires local Ollama and matching transcript/OCR evidence. Retrieval is keyword-based and may miss related wording. AI feedback and worked explanations are not independently validated; check them against the cited lecture moments. No cloud model is used.</p>
        </section>
        <section className="panel learner-analytics-panel">
          <div className="timeline-head">
            <div><h3>My Learning Intelligence</h3><p>Observed review and quiz signals aggregated across your local lecture library.</p></div>
            <button type="button" disabled={!!busy} onClick={loadLearningAnalytics}>{busy === "learning-analytics" ? "Analyzing…" : learningAnalytics ? "Refresh analytics" : "Analyze my learning"}</button>
            <button type="button" disabled={!!busy} onClick={loadLearningDiagnostics}>{busy === "learning-diagnostics" ? "Checking…" : learningDiagnostics ? "Refresh diagnostics" : "Run learning diagnostics"}</button>
          </div>
          {learningAnalytics ? <>
            <div className="plan-metrics analytics-metrics">
              <div><strong>{learningAnalytics.processed_lecture_count}</strong><small>Lectures analyzed</small></div>
              <div><strong>{learningAnalytics.summary.due_flashcards}</strong><small>Due reviews</small></div>
              <div><strong>{learningAnalytics.summary.incorrect_quiz_attempts + learningAnalytics.summary.incorrect_exam_attempts}</strong><small>Incorrect answers</small></div>
            </div>

            <div className="kg-metrics">
              <span><b>{learningAnalytics.summary.flashcards}</b> cards</span>
              <span><b>{learningAnalytics.summary.review_events}</b> review records</span>
              <span><b>{learningAnalytics.summary.quiz_attempts}</b> quiz attempts</span>
              <span><b>{learningAnalytics.summary.exam_attempts}</b> AI exam attempts</span>
              <span><b>{learningAnalytics.concepts.length}</b> concepts shown</span>
            </div>
            {learningAnalytics.concepts.length ? <div className="analytics-concept-list">{learningAnalytics.concepts.map((concept) => <article className="analytics-concept" key={concept.concept_id}>
              <div><b>{concept.label}</b><small>{concept.lecture_count} lecture{concept.lecture_count === 1 ? "" : "s"} · {concept.flashcard_count} cards · {concept.review_events} review records</small></div>
              <div className="analytics-signal"><strong>{concept.incorrect_quiz_attempts + concept.incorrect_exam_attempts}</strong><small>incorrect</small><strong>{concept.exam_attempts}</strong><small>AI exam</small><strong>{concept.due_flashcards}</strong><small>due</small></div>
              <span className={concept.signal === "repeated_quiz_errors" || concept.signal === "repeated_exam_errors" ? "analytics-tag attention" : "analytics-tag"}>{concept.signal.replaceAll("_", " ")}</span>
              <button type="button" disabled={!!busy} onClick={() => loadTargetedReviewEvidence(concept.label, concept.job_ids)}>{busy === "targeted-review" && targetedReviewLabel === concept.label ? "Finding sources…" : "Review source moments"}</button>
            </article>)}</div> : <p className="search-empty">No concept-level learning activity is available yet. Process lectures and complete reviews or quizzes first.</p>}
            {targetedReviewLabel && <div className="study-guide-output"><div className="study-guide-toolbar"><span>TARGETED REVIEW · {targetedReviewLabel}</span><span>{targetedReviewEvidence.length} source moments</span></div>{targetedReviewEvidence.length ? <><p className="search-footnote">Playback jumps are enabled only when the matching lecture is currently open; evidence from other lectures remains visible for context.</p><div className="event-list">{targetedReviewEvidence.map((item, index) => <button className="event-row" type="button" key={`${item.job_id}-${item.timestamp_seconds}-${index}`} disabled={job?.job_id !== item.job_id} onClick={() => seek(item.timestamp_seconds)}><span>{timecode(item.timestamp_seconds)} · {item.source} · {item.job_id.slice(0, 8)}{job?.job_id === item.job_id ? " · open lecture" : " · open matching lecture to jump"}</span><small>{item.text}</small></button>)}</div></> : <p className="search-footnote">No matching evidence was returned. The knowledge graph uses exact extracted labels and may omit concepts outside its current extraction limit.</p>}</div>}
            {learningAnalytics.skipped_lectures.length > 0 && <p className="search-footnote">{learningAnalytics.skipped_lectures.length} lecture folders were skipped because their saved learning data could not be read.</p>}
            <ul className="kg-limitations">{learningAnalytics.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
          </> : <p className="search-footnote">This analyzes local saved progress only. Select Analyze my learning to aggregate signals across lectures.</p>}
          <div className="study-guide-output">
            <div className="study-guide-toolbar"><span>LIBRARY-WIDE ADAPTIVE STUDY PLAN</span><button type="button" disabled={!!busy} onClick={loadLibraryStudyPlan}>{busy === "library-study-plan" ? "Building plan…" : libraryStudyPlan ? "Refresh 7-day plan" : "Build 7-day plan"}</button><button type="button" disabled={!!busy} onClick={exportLearningReport}>{busy === "learning-report" ? "Exporting…" : "Export learning report"}</button><button type="button" disabled={!!busy} onClick={exportStudyCalendar}>{busy === "study-calendar" ? "Preparing calendar…" : "Export calendar (.ics)"}</button></div>
            {libraryStudyPlan ? <>
              <div className="plan-metrics">
                <div><strong>{libraryStudyPlan.processed_lecture_count}/{libraryStudyPlan.available_lecture_count}</strong><small>Lectures included</small></div>
                <div><strong>{libraryStudyPlan.scheduled.due_flashcards + libraryStudyPlan.scheduled.quiz_retries + libraryStudyPlan.scheduled.ai_exam_retries + libraryStudyPlan.scheduled.new_flashcards}</strong><small>Tasks scheduled</small></div>
                <div><strong>{libraryStudyPlan.days.reduce((sum, day) => sum + day.estimated_minutes, 0)} min</strong><small>Total planned time</small></div>
              </div>
              <div className="kg-metrics">
                <span><b>{libraryStudyPlan.scheduled.due_flashcards}</b> due reviews</span>
                <span><b>{libraryStudyPlan.scheduled.quiz_retries}</b> quiz retries</span>
                <span><b>{libraryStudyPlan.scheduled.ai_exam_retries}</b> exam retries</span>
                <span><b>{libraryStudyPlan.scheduled.new_flashcards}</b> new cards</span>
              </div>
              <div className="plan-days">{libraryStudyPlan.days.map((day) => <div className="plan-day" key={day.date}>
                <div className="plan-day-head"><b>DAY {day.day_number}</b><span>{day.date}</span><small>{day.estimated_minutes}/{day.capacity_minutes} min</small></div>
                {day.tasks.length ? day.tasks.map((task, index) => <div className="plan-task" key={`${day.date}-${task.job_id}-${task.kind}-${index}`}>
                  <span className="plan-task-dot" />
                  <span>{task.title}<small>Lecture {task.job_id.slice(0, 8)} · {task.estimated_minutes} min</small></span>
                  <b>{task.item_count} items</b>
                </div>) : <p className="plan-rest">No tasks scheduled for this day.</p>}
              </div>)}</div>
              {(libraryStudyPlan.unscheduled.due_flashcards + libraryStudyPlan.unscheduled.quiz_retries + libraryStudyPlan.unscheduled.ai_exam_retries + libraryStudyPlan.unscheduled.new_flashcards) > 0 && <p className="plan-overflow">Some tasks do not fit within this 7-day time budget. Increase daily study time or extend the planning horizon when you need a larger plan.</p>}
              {libraryStudyPlan.skipped_lectures.length > 0 && <p className="search-footnote">{libraryStudyPlan.skipped_lectures.length} lecture folders were skipped because saved learning data could not be read.</p>}
              <ul className="kg-limitations">{libraryStudyPlan.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </> : <p>Build one schedule across your recent lectures. A single daily time budget is shared across all included sources.</p>}
          </div>
          {learningDiagnostics && <div className="study-guide-output">
          <div className="study-guide-toolbar"><span>LEARNING DIAGNOSTICS · {learningDiagnostics.diagnostic_count} CONCEPTS</span><span>Evidence-based · No mastery score</span></div>
          {learningDiagnostics.diagnostics.length ? <div className="analytics-concept-list">{learningDiagnostics.diagnostics.map((item) => <article className="analytics-concept" key={item.concept_id}>
            <div><b>{item.label}</b><small>{item.confidence.replaceAll("_", " ")} activity sample · {item.evidence_counts.quiz_attempts + item.evidence_counts.ai_exam_attempts} quiz/exam attempts · {item.evidence_counts.review_events} reviews</small></div>
            <span className={item.signal === "repeated_retrieval_errors" || item.signal === "mixed_signals" ? "analytics-tag attention" : "analytics-tag"}>{item.signal.replaceAll("_", " ")}</span>
            <p>{item.interpretation}</p>
            <small>{item.coverage.lecture_count} source lectures · {item.coverage.flashcard_count} linked cards · {item.coverage.review_rating_counts.good} Good / {item.coverage.review_rating_counts.easy} Easy ratings{item.coverage.last_reviewed_at ? ` · Last reviewed ${new Date(item.coverage.last_reviewed_at).toLocaleDateString()}` : " · Not reviewed yet"}</small>
            <ul>{item.recommended_actions.map((action) => <li key={action}>{action}</li>)}</ul>
            <button type="button" disabled={!!busy} onClick={() => loadTargetedReviewEvidence(item.label, item.coverage.job_ids)}>{busy === "targeted-review" && targetedReviewLabel === item.label ? "Finding source moments…" : "Open source moments"}</button>
          </article>)}</div> : <p className="search-empty">No concept-level evidence is available yet. Complete a quiz or flashcard review first.</p>}
          <ul className="kg-limitations">{learningDiagnostics.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </div>}
        </section>
        {error && <div className="error-banner" role="alert"><b>Something needs attention</b><span>{error}</span><button onClick={() => setError("")}>Dismiss</button></div>}
        {notice && <p className="notice-line"><span>ⓘ</span> {notice}</p>}
      </section>

      <section className="how-section" id="how-it-works">
        <div className="eyebrow">FROM CONTENT TO CLARITY</div><h2>One lecture. A whole new way to learn.</h2>
        <div className="feature-grid">
          <article><span>01</span><h3>Capture the context</h3><p>Bring in a lecture and preserve its original video for a connected learning experience.</p></article>
          <article><span>02</span><h3>Connect every moment</h3><p>Keep speech and slide text as distinct, timestamped sources you can inspect.</p></article>
          <article><span>03</span><h3>Learn with intention</h3><p>Return to the exact moment, review key ideas, and build understanding over time.</p></article>
        </div>
      </section>
      <footer><a className="brand footer-brand" href="#"><span className="brand-mark"><span /></span><span>ai<span className="brand-accent">student</span></span></a><span>LEARN DEEPER. REMEMBER LONGER.</span><span>LOCAL-FIRST · BUILT FOR EVERY LEARNER</span></footer>
    </main>
  );
}
