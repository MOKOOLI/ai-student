"use client";

import { FormEvent, useEffect, useState } from "react";
import styles from "./workbench.module.css";

const API = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

type Mode = "problem" | "language" | "presentation" | "audio" | "performance";
type WorkbenchResult = Record<string, any>;

const modes: { id: Mode; title: string; description: string }[] = [
  { id: "problem", title: "حل مسئله", description: "مسیر استدلال پنج‌مرحله‌ای" },
  { id: "language", title: "مربی زبان", description: "تمرین بازیابی از متن خودت" },
  { id: "presentation", title: "طرح ارائه", description: "اسلایدهای قابل ویرایش و مستند" },
  { id: "audio", title: "یادگیری شنیداری", description: "متن گویندگی بخش‌بندی‌شده" },
  { id: "performance", title: "تحلیل عملکرد", description: "شاخص‌های واقعی فعالیت" },
];

async function post(path: string, payload: object): Promise<WorkbenchResult> {
  const response = await fetch(`${API}/api/v1/workbench/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail || body);
    throw new Error(detail || `درخواست با خطای ${response.status} روبه‌رو شد.`);
  }
  return body;
}

export default function WorkbenchPage() {
  const [mode, setMode] = useState<Mode>("problem");
  const [problem, setProblem] = useState("");
  const [context, setContext] = useState("");
  const [level, setLevel] = useState("intermediate");
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [targetLanguage, setTargetLanguage] = useState("English");
  const [nativeLanguage, setNativeLanguage] = useState("");
  const [exerciseCount, setExerciseCount] = useState(5);
  const [slideCount, setSlideCount] = useState(8);
  const [chunkCount, setChunkCount] = useState(8);
  const [reviewsDue, setReviewsDue] = useState(0);
  const [reviewsCompleted, setReviewsCompleted] = useState(0);
  const [quizAttempts, setQuizAttempts] = useState(0);
  const [quizCorrect, setQuizCorrect] = useState(0);
  const [examAttempts, setExamAttempts] = useState(0);
  const [examCorrect, setExamCorrect] = useState(0);
  const [studyMinutes, setStudyMinutes] = useState(0);
  const [result, setResult] = useState<WorkbenchResult | null>(null);
  const [revealed, setRevealed] = useState<number[]>([]);
  const [languageAnswers, setLanguageAnswers] = useState<Record<string, string>>({});
  const [languageChecks, setLanguageChecks] = useState<Record<string, {status: string; feedback: string}>>({});
  const [completedSteps, setCompletedSteps] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [practiceSession, setPracticeSession] = useState<WorkbenchResult | null>(null);
  const [practiceStepInput, setPracticeStepInput] = useState("");
  const [practiceBusy, setPracticeBusy] = useState("");
  const [practiceError, setPracticeError] = useState("");
  const [recentPractice, setRecentPractice] = useState<WorkbenchResult[]>([]);
  const [savedActivity, setSavedActivity] = useState<WorkbenchResult | null>(null);
  const [savedPlan, setSavedPlan] = useState<WorkbenchResult | null>(null);
  const [savedBusy, setSavedBusy] = useState(false);
  const [savedError, setSavedError] = useState("");
  const [audioVoices, setAudioVoices] = useState<Array<{id:string;name:string}>>([]);
  const [audioVoiceId, setAudioVoiceId] = useState("");
  const [audioVoiceStatus, setAudioVoiceStatus] = useState("idle");
  const [audioChunkIndex, setAudioChunkIndex] = useState(0);
  const [audioUrl, setAudioUrl] = useState("");
  const [audioBusy, setAudioBusy] = useState(false);
  const [audioError, setAudioError] = useState("");
  const [audioRevisions, setAudioRevisions] = useState<WorkbenchResult[]>([]);
  const [audioLibraryBusy, setAudioLibraryBusy] = useState(false);
  const [restoreFile, setRestoreFile] = useState<File | null>(null);
  const [restoreBusy, setRestoreBusy] = useState(false);
  const [restoreMessage, setRestoreMessage] = useState("");
  const [restoreError, setRestoreError] = useState("");

  useEffect(() => {
    if (mode !== "audio") return;
    let active = true;
    setAudioVoiceStatus("loading");
    setAudioLibraryBusy(true);
    fetch(API + "/api/v1/workbench/audio-revisions?limit=30")
      .then(async response => { const body = await response.json().catch(() => ({})); if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "کتابخانه صوتی بارگذاری نشد."); return body; })
      .then(body => { if (active) setAudioRevisions(Array.isArray(body.revisions) ? body.revisions : []); })
      .catch(cause => { if (active) setAudioError(cause instanceof Error ? cause.message : "کتابخانه صوتی در دسترس نیست."); })
      .finally(() => { if (active) setAudioLibraryBusy(false); });
    fetch(API + "/api/v1/workbench/audio-voices")
      .then(async (response) => {
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "صدای محلی در دسترس نیست.");
        return body;
      })
      .then((body) => {
        if (!active) return;
        const voices = Array.isArray(body.voices) ? body.voices : [];
        setAudioVoices(voices);
        setAudioVoiceId(voices[0]?.id || "");
        setAudioVoiceStatus(voices.length ? "ready" : "empty");
      })
      .catch((cause) => {
        if (!active) return;
        setAudioVoiceStatus("unavailable");
        setAudioError(cause instanceof Error ? cause.message : "موتور گفتار محلی در دسترس نیست.");
      });
    return () => { active = false; };
  }, [mode]);

  useEffect(() => () => {
    if (audioUrl) URL.revokeObjectURL(audioUrl);
  }, [audioUrl]);

  function switchMode(next: Mode) {
    setMode(next);
    setResult(null);
    setError("");
    setRevealed([]);
    setLanguageAnswers({});
    setLanguageChecks({});
    setCompletedSteps([]);
    setAudioUrl("");
    setAudioError("");
  }

  async function startGroundedPractice() {
    if (!problem.trim()) return;
    setPracticeBusy("start");
    setPracticeError("");
    setPracticeSession(null);
    setPracticeStepInput("");
    try {
      const response = await fetch(API + "/api/v1/library/practice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: problem.trim(), max_lectures: 30 }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "تمرین مبتنی بر منابع شروع نشد.");
      setPracticeSession(body);
      await loadRecentPractice();
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "ارتباط با موتور محلی برقرار نشد.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function loadRecentPractice() {
    setPracticeBusy("history");
    setPracticeError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/sessions?limit=10");
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "فهرست تمرین‌ها بارگذاری نشد.");
      setRecentPractice(Array.isArray(body.sessions) ? body.sessions : []);
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "فهرست تمرین‌ها در دسترس نیست.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function resumePractice(sessionId: string) {
    setPracticeBusy("resume");
    setPracticeError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/sessions/" + encodeURIComponent(sessionId));
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "بازیابی تمرین ناموفق بود.");
      setPracticeSession(body);
      setPracticeStepInput("");
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "تمرین بازیابی نشد.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function submitGroundedStep(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!practiceSession?.session_id || !practiceStepInput.trim()) return;
    setPracticeBusy("step");
    setPracticeError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/step", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: practiceSession.session_id, learner_step: practiceStepInput.trim() }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "گام شما بررسی نشد.");
      setPracticeSession((current) => current ? {
        ...current,
        stage: body.stage,
        attempts: [...(current.attempts || []), { learner_step: practiceStepInput.trim(), feedback: body.feedback, submitted_at: new Date().toISOString() }],
      } : current);
      setPracticeStepInput("");
      await loadRecentPractice();
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "بررسی گام انجام نشد.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function revealGroundedSolution() {
    if (!practiceSession?.session_id || !(practiceSession.attempts || []).length) return;
    setPracticeBusy("solution");
    setPracticeError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/solution", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: practiceSession.session_id }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "توضیح مرحله‌ای آماده نشد.");
      setPracticeSession((current) => current ? { ...current, ...body } : body);
      await loadRecentPractice();
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "توضیح مرحله‌ای آماده نشد.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function deletePracticeSession(sessionId: string) {
    setPracticeBusy("delete");
    setPracticeError("");
    try {
      const response = await fetch(API + "/api/v1/library/practice/sessions/" + encodeURIComponent(sessionId), { method: "DELETE" });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "حذف تمرین انجام نشد.");
      if (practiceSession?.session_id === sessionId) setPracticeSession(null);
      await loadRecentPractice();
    } catch (cause) {
      setPracticeError(cause instanceof Error ? cause.message : "حذف تمرین انجام نشد.");
    } finally {
      setPracticeBusy("");
    }
  }

  async function loadSavedPerformance() {
    setSavedBusy(true);
    setSavedError("");
    try {
      const [analyticsResponse, planResponse] = await Promise.all([
        fetch(API + "/api/v1/learning-analytics?max_jobs=100&max_concepts=30"),
        fetch(API + "/api/v1/study-plan?days=7&minutes_per_day=30&max_jobs=100"),
      ]);
      const [analytics, plan] = await Promise.all([
        analyticsResponse.json().catch(() => ({})),
        planResponse.json().catch(() => ({})),
      ]);
      if (!analyticsResponse.ok) throw new Error(typeof analytics.detail === "string" ? analytics.detail : "تحلیل سوابق واقعی بارگذاری نشد.");
      if (!planResponse.ok) throw new Error(typeof plan.detail === "string" ? plan.detail : "برنامه مرور واقعی بارگذاری نشد.");
      setSavedActivity(analytics);
      setSavedPlan(plan);
    } catch (cause) {
      setSavedError(cause instanceof Error ? cause.message : "سوابق محلی در دسترس نیست.");
    } finally {
      setSavedBusy(false);
    }
  }

  async function synthesizeAudioChunk() {
    const chunk = result?.chunks?.[audioChunkIndex];
    if (!chunk?.text) return;
    setAudioBusy(true);
    setAudioError("");
    try {
      const response = await fetch(API + "/api/v1/workbench/audio-wav", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: chunk.text, voice_id: audioVoiceId || null, rate: 170, volume: 1.0 }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "تولید صوت محلی ناموفق بود.");
      }
      const blob = await response.blob();
      const nextUrl = URL.createObjectURL(blob);
      setAudioUrl(nextUrl);
    } catch (cause) {
      setAudioError(cause instanceof Error ? cause.message : "تولید صوت محلی انجام نشد.");
    } finally {
      setAudioBusy(false);
    }
  }


  async function loadAudioRevisions() {
    setAudioLibraryBusy(true);
    try {
      const response = await fetch(API + "/api/v1/workbench/audio-revisions?limit=30");
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "کتابخانه صوتی بارگذاری نشد.");
      setAudioRevisions(Array.isArray(body.revisions) ? body.revisions : []);
    } catch (cause) { setAudioError(cause instanceof Error ? cause.message : "کتابخانه صوتی در دسترس نیست."); }
    finally { setAudioLibraryBusy(false); }
  }

  async function saveAudioRevision() {
    const chunk = result?.chunks?.[audioChunkIndex];
    if (!chunk?.text) return;
    setAudioBusy(true); setAudioError("");
    try {
      const saved = await post("audio-revisions", { title: (title || "مرور شنیداری") + " · بخش " + (audioChunkIndex + 1), source_title: title, chunk_index: audioChunkIndex + 1, text: chunk.text, voice_id: audioVoiceId || null, rate: 170, volume: 1.0 });
      setAudioRevisions(current => [saved, ...current.filter(item => item.revision_id !== saved.revision_id)].slice(0, 30));
    } catch (cause) { setAudioError(cause instanceof Error ? cause.message : "ذخیره صوت انجام نشد."); }
    finally { setAudioBusy(false); }
  }

  async function deleteAudioRevision(revisionId: string) {
    setAudioLibraryBusy(true); setAudioError("");
    try {
      const response = await fetch(API + "/api/v1/workbench/audio-revisions/" + encodeURIComponent(revisionId), { method: "DELETE" });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "حذف فایل صوتی انجام نشد.");
      setAudioRevisions(current => current.filter(item => item.revision_id !== revisionId));
    } catch (cause) { setAudioError(cause instanceof Error ? cause.message : "حذف فایل صوتی انجام نشد."); }
    finally { setAudioLibraryBusy(false); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    setRevealed([]);
    setLanguageAnswers({});
    setLanguageChecks({});
    setCompletedSteps([]);
    setAudioUrl("");
    setAudioChunkIndex(0);
    setAudioError("");
    try {
      let body: WorkbenchResult;
      if (mode === "problem") {
        body = await post("problem-solver", { problem, context, learner_level: level });
      } else if (mode === "language") {
        body = await post("language-coach", { text: source, target_language: targetLanguage, native_language: nativeLanguage, exercise_count: exerciseCount });
      } else if (mode === "presentation") {
        body = await post("presentation-outline", { title: title || "ارائه آموزشی", text: source, slide_count: slideCount });
      } else if (mode === "audio") {
        body = await post("audio-script", { title: title || "مرور آموزشی", text: source, max_chunks: chunkCount });
      } else {
        body = await post("performance", { reviews_due: reviewsDue, reviews_completed: reviewsCompleted, quiz_attempts: quizAttempts, quiz_correct: quizCorrect, exam_attempts: examAttempts, exam_correct: examCorrect, study_minutes: studyMinutes });
      }
      setResult(body);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ارتباط با موتور محلی برقرار نشد.");
    } finally {
      setBusy(false);
    }
  }


  async function checkLanguageAnswer(exercise: WorkbenchResult) {
    const submitted = languageAnswers[exercise.id] || "";
    if (!submitted.trim()) return;
    setLanguageChecks((current) => ({ ...current, [exercise.id]: { status: "checking", feedback: "در حال بررسی پاسخ…" } }));
    try {
      const checked = await post("language-coach/check", { expected_answer: exercise.answer, learner_answer: submitted });
      setLanguageChecks((current) => ({ ...current, [exercise.id]: { status: checked.is_correct ? "correct" : "incorrect", feedback: checked.feedback } }));
    } catch (cause) {
      setLanguageChecks((current) => ({ ...current, [exercise.id]: { status: "error", feedback: cause instanceof Error ? cause.message : "بررسی پاسخ انجام نشد." } }));
    }
  }

  async function exportPresentation() {
    setExporting(true);
    setError("");
    try {
      const response = await fetch(API + "/api/v1/workbench/presentation-pptx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title || "ارائه آموزشی", text: source, slide_count: slideCount }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "خروجی پاورپوینت ناموفق بود (" + response.status + ").");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ai-student-presentation.pptx";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "ساخت فایل پاورپوینت انجام نشد.");
    } finally {
      setExporting(false);
    }
  }


  async function restoreLocalBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (!restoreFile) return;
    if (restoreFile.size > 2 * 1024 * 1024 * 1024 + 16 * 1024 * 1024) {
      setRestoreError("حجم فایل از محدودیت ۲ گیگابایت بیشتر است.");
      return;
    }
    setRestoreBusy(true);
    setRestoreError("");
    setRestoreMessage("");
    try {
      const payload = new FormData();
      payload.append("file", restoreFile);
      const response = await fetch(API + "/api/v1/data/restore", { method: "POST", body: payload });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = typeof body.detail === "string" ? body.detail : "بازیابی نسخه پشتیبان انجام نشد.";
        throw new Error(detail);
      }
      setRestoreMessage(`${body.file_count} فایل با موفقیت بازیابی شد؛ ${Math.round((body.total_size_bytes || 0) / 1024)} کیلوبایت. هیچ فایل موجودی بازنویسی نشد.`);
      setRestoreFile(null);
      form.reset();
    } catch (cause) {
      setRestoreError(cause instanceof Error ? cause.message : "بازیابی نسخه پشتیبان انجام نشد.");
    } finally {
      setRestoreBusy(false);
    }
  }

  const sourceMode = mode === "language" || mode === "presentation" || mode === "audio";
  const numberField = (label: string, value: number, setter: (value: number) => void, max = 100000) => (
    <label className={styles.field}>{label}<input type="number" min={0} max={max} value={value} onChange={(event) => setter(Math.max(0, Math.min(max, Number(event.target.value) || 0)))} /></label>
  );

  return (
    <main className={styles.page} dir="rtl">
      <header className={styles.header}>
        <a href="/" className={styles.back}>← بازگشت به فضای یادگیری</a>
        <span className={styles.eyebrow}>AI STUDENT · LEARNING WORKBENCH</span>
        <h1>کارگاه یکپارچه یادگیری</h1>
        <p>پنج ابزار برای تمرین عمیق، بازیابی فعال، ساخت محتوای آموزشی و پایش فعالیت؛ با پردازش محلی و بدون API پولی.</p>
        <div className={styles.privacy}><span /> متن ورودی کارگاه ذخیره نمی‌شود؛ جلسه‌های تمرین فقط محلی ذخیره و قابل حذف‌اند · پردازش ابری غیرفعال</div>
        <a className={styles.backupLink} href={`${API}/api/v1/data/backup`} download aria-label="دریافت نسخه پشتیبان از داده‌های محلی">دریافت نسخه پشتیبان محلی ↓</a>
      </header>

      <section className={styles.backupPanel} aria-labelledby="backup-restore-title">
        <div>
          <h2 id="backup-restore-title">بازیابی نسخه پشتیبان محلی</h2>
          <p>فایل ZIP فقط پس از بررسی ساختار، مسیرها و checksum وارد می‌شود. فایل‌های موجود هرگز بازنویسی نمی‌شوند؛ اگر تداخل وجود داشته باشد، کل عملیات رد می‌شود.</p>
        </div>
        <form onSubmit={restoreLocalBackup} className={styles.restoreForm}>
          <label className={styles.field}>انتخاب فایل پشتیبان
            <input type="file" accept=".zip,application/zip" onChange={(event) => { setRestoreFile(event.target.files?.[0] || null); setRestoreError(""); setRestoreMessage(""); }} />
          </label>
          <button type="submit" disabled={!restoreFile || restoreBusy}>{restoreBusy ? "در حال بررسی و بازیابی امن…" : "بررسی و بازیابی بدون بازنویسی"}</button>
        </form>
        {restoreMessage && <p className={styles.success} role="status" aria-live="polite">{restoreMessage}</p>}
        {restoreError && <p className={styles.error} role="alert">{restoreError}</p>}
      </section>

      <nav className={styles.tabs} aria-label="ابزارهای کارگاه یادگیری">
        {modes.map((item) => <button key={item.id} type="button" className={mode === item.id ? styles.activeTab : ""} onClick={() => switchMode(item.id)}>
          <b>{item.title}</b><small>{item.description}</small>
        </button>)}
      </nav>

      <section className={styles.panel}>
        <form onSubmit={submit}>
          {mode === "problem" && <>
            <div className={styles.panelHead}><span>01 / REASONING</span><h2>مسئله را به مسیر حل تبدیل کن</h2><p>به‌جای تحویل پاسخ ساختگی، مسئله را به گام‌های روشن و قابل ارزیابی می‌شکند.</p></div>
            <label className={styles.field}>صورت مسئله<textarea required minLength={8} maxLength={2000} rows={4} value={problem} onChange={(e) => setProblem(e.target.value)} placeholder="مثلاً چرا سرعت یک واکنش با افزایش دما تغییر می‌کند؟" /></label>
            <label className={styles.field}>اطلاعات و محدودیت‌های مسئله<textarea maxLength={8000} rows={3} value={context} onChange={(e) => setContext(e.target.value)} placeholder="داده‌ها، فرض‌ها، واحدها یا منابع در دسترس…" /></label>
            <label className={styles.field}>سطح یادگیرنده<select value={level} onChange={(e) => setLevel(e.target.value)}><option value="beginner">مقدماتی</option><option value="intermediate">متوسط</option><option value="advanced">پیشرفته</option></select></label>
            <div className={styles.actions}>
              <button type="button" onClick={startGroundedPractice} disabled={!problem.trim() || !!practiceBusy}>{practiceBusy === "start" ? "در حال جست‌وجوی منابع محلی…" : "شروع تمرین با منابع درس‌های من"}</button>
              <button type="button" className={styles.secondaryButton} onClick={loadRecentPractice} disabled={!!practiceBusy}>{practiceBusy === "history" ? "در حال بازیابی…" : "تمرین‌های ذخیره‌شده"}</button>
            </div>
            {recentPractice.length > 0 && <div className={styles.recentPractice}>
              <b>آخرین تمرین‌های ذخیره‌شده</b>
              {recentPractice.map((item) => <div className={styles.recentPracticeRow} key={item.session_id}>
                <button type="button" onClick={() => resumePractice(item.session_id)} disabled={!!practiceBusy}>
                  <span>{item.question}</span><small>{item.attempt_count} گام · {item.stage === "solution_revealed" ? "توضیح نهایی دیده شده" : "در انتظار ادامه"}</small>
                </button>
                <button type="button" className={styles.deleteButton} aria-label="حذف تمرین ذخیره‌شده" onClick={() => deletePracticeSession(item.session_id)} disabled={!!practiceBusy}>حذف</button>
              </div>)}
            </div>}
            {practiceError && <p className={styles.error} role="alert">{practiceError}</p>}
          </>}
          {sourceMode && <>
            <div className={styles.panelHead}><span>{mode === "language" ? "02 / ACTIVE RECALL" : mode === "presentation" ? "03 / PRESENTATION" : "04 / AUDIO LEARNING"}</span><h2>{mode === "language" ? "تمرین بازیابی فعال بساز" : mode === "presentation" ? "طرح اسلایدهای قابل ویرایش بساز" : "متن آموزشی شنیداری آماده کن"}</h2><p>{mode === "language" ? "تمرین‌ها مستقیماً از متن تو استخراج می‌شوند؛ پاسخ را اول خودت بازیابی کن." : mode === "presentation" ? "هر اسلاید به گزیده‌ای از متن ورودی متصل می‌ماند تا ردیابی منبع ممکن باشد." : "متن به قطعه‌های کوتاه مناسب گویندگی تقسیم می‌شود؛ تولید فایل صوتی هنوز انجام نمی‌شود."}</p></div>
            <label className={styles.field}>عنوان محتوا<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} placeholder="عنوان درس یا موضوع" /></label>
            <label className={styles.field}>متن منبع<textarea required minLength={40} maxLength={30000} rows={8} value={source} onChange={(e) => setSource(e.target.value)} placeholder="متن درس، جزوه یا محتوایی را که می‌خواهی با آن کار کنی وارد کن…" /></label>
            {mode === "language" && <div className={styles.inlineFields}>
              <label className={styles.field}>زبان هدف<input value={targetLanguage} onChange={(e) => setTargetLanguage(e.target.value)} minLength={2} maxLength={40} required /></label>
              <label className={styles.field}>زبان مادری (اختیاری)<input value={nativeLanguage} onChange={(e) => setNativeLanguage(e.target.value)} maxLength={40} /></label>
              <label className={styles.field}>تعداد تمرین<select value={exerciseCount} onChange={(e) => setExerciseCount(Number(e.target.value))}>{[3,5,8,10,12].map(n => <option key={n} value={n}>{n}</option>)}</select></label>
            </div>}
            {mode === "presentation" && <label className={styles.field}>تعداد اسلاید<select value={slideCount} onChange={(e) => setSlideCount(Number(e.target.value))}>{[3,5,8,10,12,15,20].map(n => <option key={n} value={n}>{n}</option>)}</select></label>}
            {mode === "audio" && <label className={styles.field}>حداکثر قطعه صوتی<select value={chunkCount} onChange={(e) => setChunkCount(Number(e.target.value))}>{[2,4,6,8,12,16,20].map(n => <option key={n} value={n}>{n}</option>)}</select></label>}
          </>}
          {mode === "performance" && <>
            <div className={styles.panelHead}><span>05 / PERFORMANCE</span><h2>فعالیت واقعی یادگیری را ثبت کن</h2><p>نسبت‌ها فقط از اعداد واردشده محاسبه می‌شوند؛ امتیاز تسلط یا تشخیص روان‌سنجی ساخته نمی‌شود.</p></div>
            <div className={styles.metricsGrid}>
              {numberField("مرورهای سررسیدشده", reviewsDue, setReviewsDue)}
              {numberField("مرورهای انجام‌شده", reviewsCompleted, setReviewsCompleted)}
              {numberField("تعداد تلاش‌های آزمونک", quizAttempts, setQuizAttempts)}
              {numberField("پاسخ‌های درست آزمونک", quizCorrect, setQuizCorrect)}
              {numberField("تعداد تلاش‌های امتحان", examAttempts, setExamAttempts)}
              {numberField("پاسخ‌های درست امتحان", examCorrect, setExamCorrect)}
              {numberField("دقایق مطالعه", studyMinutes, setStudyMinutes, 1000000)}
            </div>
            <div className={styles.actions}>
              <button type="button" className={styles.secondaryButton} onClick={loadSavedPerformance} disabled={savedBusy}>{savedBusy ? "در حال خواندن سوابق…" : "بارگذاری سوابق واقعی یادگیری من"}</button>
            </div>
            {savedError && <p className={styles.error} role="alert">{savedError}</p>}
            {savedActivity && <div className={styles.savedPanel}>
              <b>فعالیت ثبت‌شده در کتابخانهٔ محلی</b>
              <p className={styles.muted}>{savedActivity.processed_lecture_count} از {savedActivity.available_lecture_count} درس پردازش‌شده</p>
              <div className={styles.metricsGrid}>
                {Object.entries(savedActivity.summary || {}).map(([key, value]) => <div className={styles.metric} key={key}><small>{key.replaceAll("_", " ")}</small><b>{typeof value === "number" ? value.toLocaleString() : "—"}</b></div>)}
              </div>
              <p className={styles.notice}>این‌ها شمارش‌های واقعی مرور و آزمون ذخیره‌شده‌اند؛ امتیاز تسلط یا پیش‌بینی نمره نیستند.</p>
              {savedActivity.concepts?.length > 0 && <div className={styles.savedConcepts}>
                <b>مفهوم‌های دارای فعالیت یا خطا</b>
                {savedActivity.concepts.slice(0, 8).map((concept: any) => <div key={concept.concept_id}><span>{concept.label}</span><small>{concept.review_events} مرور · {concept.incorrect_quiz_attempts + concept.incorrect_exam_attempts} پاسخ نادرست · {concept.signal.replaceAll("_", " ")}</small></div>)}
              </div>}
            </div>}
            {savedPlan && <div className={styles.savedPanel}>
              <b>برنامهٔ مرور هفت‌روزه</b>
              <p className={styles.muted}>{savedPlan.scheduled?.due_flashcards || 0} مرور · {savedPlan.scheduled?.quiz_retries || 0} بازآزمایی · {savedPlan.scheduled?.ai_exam_retries || 0} بازبینی امتحان · {savedPlan.unscheduled?.due_flashcards || 0} مرور انجام‌نشده در ظرفیت برنامه</p>
              <div className={styles.savedPlanDays}>{(savedPlan.days || []).map((day: any) => <div key={day.date}><b>روز {day.day_number} · {day.date}</b><small>{day.estimated_minutes}/{day.capacity_minutes} دقیقه</small>{day.tasks?.map((task: any, index: number) => <span key={index}>{task.title} · {task.item_count} مورد</span>)}</div>)}</div>
              <p className={styles.muted}>برنامه بر اساس داده‌های فعلی و ظرفیت روزانه ساخته شده؛ پیش‌بینی عملکرد نیست.</p>
            </div>}
          </>}
          <div className={styles.actions}><button type="submit" disabled={busy}>{busy ? "در حال پردازش محلی…" : "اجرا و مشاهده نتیجه"} <span>↗</span></button><span>بدون ارسال به سرویس خارجی</span></div>
        </form>
        {error && <div className={styles.error} role="alert">{error}</div>}
      </section>

      {result && <section className={styles.result} aria-live="polite">
        <div className={styles.resultHead}><div><span className={styles.eyebrow}>RESULT · LOCAL WORKBENCH</span><h2>خروجی کارگاه</h2></div><span className={styles.localTag}>LOCAL · NO CLOUD</span></div>
        {mode === "problem" && <>
          <p className={styles.notice}>{result.limitation}</p>
          <div className={styles.steps}>{result.workflow?.map((step: any) => <label key={step.step} className={styles.step}>
            <input type="checkbox" checked={completedSteps.includes(step.step)} onChange={(e) => setCompletedSteps(old => e.target.checked ? [...old, step.step] : old.filter(n => n !== step.step))} />
            <span><b>{step.step}. {step.title}</b><small>{step.prompt}</small></span>
          </label>)}</div>
          <h3>پرسش‌های روشن‌کننده</h3><ul>{result.clarifying_questions?.map((q: string) => <li key={q}>{q}</li>)}</ul>
          <p className={styles.muted}>{completedSteps.length} از ۵ گام انجام شد · {result.next_action}</p>
        </>}
        {mode === "language" && <>
          <p className={styles.notice}>{result.limitation}</p>
          <div className={styles.exerciseList}>{result.exercises?.map((exercise: any, index: number) => <article className={styles.exercise} key={exercise.id}>
            <span className={styles.eyebrow}>تمرین {index + 1} · {exercise.type}</span><p>{exercise.prompt}</p>
            <label className={styles.field}>پاسخ تو<input type="text" value={languageAnswers[exercise.id] || ""} maxLength={200} onChange={(event) => { setLanguageAnswers(current => ({ ...current, [exercise.id]: event.target.value })); setLanguageChecks(current => { const next = { ...current }; delete next[exercise.id]; return next; }); }} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); void checkLanguageAnswer(exercise); } }} /></label>
            <button type="button" className={styles.reveal} disabled={!languageAnswers[exercise.id]?.trim() || languageChecks[exercise.id]?.status === "checking"} onClick={() => void checkLanguageAnswer(exercise)}>{languageChecks[exercise.id]?.status === "checking" ? "در حال بررسی…" : "بررسی پاسخ من"}</button>
            {languageChecks[exercise.id] && <p className={languageChecks[exercise.id].status === "correct" ? styles.success : languageChecks[exercise.id].status === "checking" ? styles.muted : styles.notice} role="status">{languageChecks[exercise.id].feedback}</p>}
            <button type="button" className={styles.reveal} onClick={() => setRevealed(old => old.includes(index) ? old.filter(n => n !== index) : [...old, index])}>{revealed.includes(index) ? "پنهان‌کردن پاسخ" : "نمایش پاسخ"}</button>
            {revealed.includes(index) && <div className={styles.answer}><b>پاسخ: {exercise.answer}</b><small>متن اصلی: {exercise.source_sentence}</small><small>{exercise.self_check}</small></div>}
          </article>)}</div>
          <p className={styles.muted}>حلقه تمرین: {result.practice_loop?.join(" ← ")}</p>
        </>}
        {mode === "presentation" && <>
          <p className={styles.notice}>{result.limitation}</p>
          <div className={styles.slides}>{result.slides?.map((slide: any) => <article className={styles.slide} key={slide.slide}>
            <span>SLIDE {slide.slide} · {slide.kind}</span><h3>{slide.title}</h3>
            {slide.key_points?.length > 0 && <ul>{slide.key_points.map((point: string, i: number) => <li key={i}>{point}</li>)}</ul>}
            {slide.source_excerpt && <blockquote>{slide.source_excerpt}</blockquote>}
          </article>)}</div>
          <div className={styles.actions}><button type="button" onClick={exportPresentation} disabled={exporting}>{exporting ? "در حال ساخت فایل…" : "دریافت فایل پاورپوینت قابل ویرایش"} ↧</button><span>ساخت فایل به‌صورت محلی و بدون ذخیره دائمی</span></div>
        </>}
        {mode === "audio" && <>
          <p className={styles.notice}>هر قطعه را با صدای نصب‌شده روی همین رایانه به WAV تبدیل کن. هیچ سرویس آنلاین یا مدل ابری استفاده نمی‌شود؛ کیفیت و زبان به صدای محلی سیستم بستگی دارد.</p>
          <div className={styles.exerciseList}>{result.chunks?.map((chunk: any, index: number) => <article className={styles.exercise} key={chunk.index ?? index}>
            <span className={styles.eyebrow}>بخش {chunk.index ?? index + 1} · حدود {chunk.estimated_seconds_at_150_wpm || "—"} ثانیه</span><p>{chunk.text ?? chunk.narration ?? JSON.stringify(chunk)}</p>
          </article>)}</div>
          <div className={styles.audioControls}>
            <label className={styles.field}>قطعهٔ موردنظر<select value={audioChunkIndex} onChange={(event) => { setAudioChunkIndex(Number(event.target.value)); setAudioUrl(""); }}>
              {(result.chunks || []).map((chunk: any, index: number) => <option key={chunk.index ?? index} value={index}>بخش {chunk.index ?? index + 1}</option>)}
            </select></label>
            <label className={styles.field}>صدای نصب‌شده روی سیستم<select value={audioVoiceId} onChange={(event) => setAudioVoiceId(event.target.value)} disabled={audioVoiceStatus !== "ready"}>
              {audioVoices.map((voice) => <option key={voice.id} value={voice.id}>{voice.name}</option>)}
            </select></label>
            <button type="button" onClick={synthesizeAudioChunk} disabled={audioBusy || audioVoiceStatus !== "ready" || !result.chunks?.[audioChunkIndex]?.text}>{audioBusy ? "در حال تولید صوت محلی…" : "تولید و پخش صوت"}</button>
            <button type="button" className={styles.secondaryButton} onClick={saveAudioRevision} disabled={audioBusy || audioVoiceStatus !== "ready" || !result.chunks?.[audioChunkIndex]?.text}>{audioBusy ? "در حال ذخیره…" : "ساخت و ذخیره در کتابخانه صوتی"}</button>
            {audioVoiceStatus === "loading" && <small>در حال شناسایی صداهای نصب‌شده…</small>}
            {audioVoiceStatus === "unavailable" && <small>برای فعال‌سازی، بستهٔ اختیاری requirements-audio.txt را نصب کن.</small>}
            {audioVoiceStatus === "empty" && <small>هیچ صدای سازگار نصب‌شده‌ای پیدا نشد؛ یک صدای گفتار را در تنظیمات سیستم‌عامل نصب کن.</small>}
            {audioError && <p className={styles.error} role="alert">{audioError}</p>}
            {audioUrl && <div className={styles.audioPlayer}><audio controls src={audioUrl}>مرورگر شما پخش صوت را پشتیبانی نمی‌کند.</audio><a href={audioUrl} download={"ai-student-audio-part-" + (audioChunkIndex + 1) + ".wav"}>دانلود فایل صوتی WAV</a></div>}
            <div className={styles.savedPanel}><div className={styles.actions}><b>کتابخانه مرورهای صوتی ذخیره‌شده</b><button type="button" className={styles.secondaryButton} onClick={loadAudioRevisions} disabled={audioLibraryBusy}>{audioLibraryBusy ? "در حال بارگذاری…" : "به‌روزرسانی فهرست"}</button></div>{audioRevisions.length ? audioRevisions.map((item: any) => <div className={styles.recentPracticeRow} key={item.revision_id}><div><b>{item.title}</b><small>{item.source_title || "بدون عنوان منبع"} · بخش {item.chunk_index} · {Math.round(item.audio_bytes / 1024)} KB · {new Date(item.created_at).toLocaleString()}</small><a href={API + "/api/v1/workbench/audio-revisions/" + encodeURIComponent(item.revision_id) + "/audio"} download={item.revision_id + ".wav"}>پخش / دریافت WAV</a></div><button type="button" className={styles.deleteButton} onClick={() => deleteAudioRevision(item.revision_id)} disabled={audioLibraryBusy}>حذف</button></div>) : <p className={styles.muted}>{audioLibraryBusy ? "در حال خواندن کتابخانه…" : "هنوز فایل صوتی ذخیره‌شده‌ای وجود ندارد."}</p>}<small>ذخیره‌سازی فقط روی موتور محلی است؛ سقف ۱۰۰ فایل و ۲۵۰ مگابایت. حذف هر فایل مستقل است.</small></div>
          </div>
        </>}
        {mode === "performance" && <>
          <div className={styles.metricsGrid}>
            {Object.entries(result.activity || {}).map(([key, value]) => <div className={styles.metric} key={key}><small>{key.replaceAll("_", " ")}</small><b>{typeof value === "number" ? (value <= 1 ? `${Math.round(value * 100)}٪` : value.toLocaleString()) : "—"}</b></div>)}
          </div>
          <p className={styles.notice}>{result.interpretation || "این گزارش توصیفی است و به‌تنهایی میزان تسلط علمی را تعیین نمی‌کند."}</p>
        </>}
        <p className={styles.footerNote}>روش تولید: {result.generation_method || result.format || "deterministic_activity_summary"} · داده‌های ورودی در این endpoint ذخیره نمی‌شوند.</p>
      </section>}
      {mode === "problem" && practiceSession && <section className={styles.result} aria-live="polite">
        <div className={styles.resultHead}><div><span className={styles.eyebrow}>SOURCE-GROUNDED LOCAL TUTOR</span><h2>تمرین مرحله‌ای از کتابخانهٔ درس‌ها</h2></div><span className={styles.localTag}>OLLAMA · LOCAL</span></div>
        <p><b>مسئله:</b> {practiceSession.question}</p>
        <div className={styles.notice}><b>راهنمای آغاز:</b> {practiceSession.hint}</div>
        <div className={styles.practiceEvidence}><b>شواهدی که موتور انتخاب کرده است</b>
          {(practiceSession.evidence || []).map((item: any) => <article key={item.evidence_id}><small>{item.evidence_id} · درس {String(item.job_id).slice(0, 8)} · {Math.floor(item.timestamp_seconds || 0)} ثانیه · {item.source}</small><p>{item.text}</p><span>واژه‌های منطبق: {(item.matched_terms || []).join("، ") || "—"}</span></article>)}
        </div>
        {(practiceSession.attempts || []).map((attempt: any, index: number) => <article className={styles.practiceAttempt} key={index}><b>گام تو · {index + 1}</b><p>{attempt.learner_step}</p><b>بازخورد مربی محلی</b><p>{attempt.feedback}</p></article>)}
        {practiceSession.solution ? <div className={styles.notice}><b>توضیح مرحله‌ای:</b><p>{practiceSession.solution}</p></div> : <form onSubmit={submitGroundedStep} className={styles.practiceForm}>
          <label className={styles.field}>گام بعدی استدلالت را بنویس<textarea value={practiceStepInput} onChange={(event) => setPracticeStepInput(event.target.value)} minLength={1} maxLength={2000} rows={3} placeholder="با اتکا به شواهد بالا، گام میانی خودت را توضیح بده…" /></label>
          <div className={styles.actions}><button type="submit" disabled={!practiceStepInput.trim() || !!practiceBusy || (practiceSession.attempts || []).length >= 8}>{practiceBusy === "step" ? "در حال بررسی گام…" : "ثبت و دریافت بازخورد"}</button><button type="button" className={styles.secondaryButton} onClick={revealGroundedSolution} disabled={!(practiceSession.attempts || []).length || !!practiceBusy}>{practiceBusy === "solution" ? "در حال آماده‌سازی…" : "نمایش توضیح کامل"}</button></div>
          <small>توضیح کامل فقط پس از ثبت حداقل یک گام در دسترس است؛ حداکثر ۸ گام برای هر جلسه.</small>
        </form>}
        {practiceError && <p className={styles.error} role="alert">{practiceError}</p>}
        <div className={styles.actions}><button type="button" className={styles.secondaryButton} onClick={() => deletePracticeSession(practiceSession.session_id)} disabled={!!practiceBusy}>حذف این جلسه از حافظهٔ محلی</button></div>
        <p className={styles.footerNote}>جلسه روی دستگاه ذخیره می‌شود تا پس از بستن صفحه قابل بازیابی باشد. پاسخ‌ها فقط با شواهد بازیابی‌شده از درس‌های محلی ساخته می‌شوند؛ صحت علمی مستقل تضمین نمی‌شود.</p>
      </section>}
      <footer className={styles.footer}>AI Student · یادگیری عمیق، بازیابی فعال و پردازش محلی</footer>
    </main>
  );
}
