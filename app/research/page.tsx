"use client";

import { useCallback, useEffect, useState } from "react";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
type Meta = { document_id: string; filename: string; sha256?: string; page_count: number; searchable_pages: number; scanned_or_empty_pages: number; created_at: string; file_size_bytes: number };
type Section = { heading: string; page_start: number; page_end: number; text: string; detection_method?: string };
type ResearchDoc = { metadata: Meta; pages: { page_number: number; text: string; extraction_status: string }[]; sections: Section[]; limitations: string[] };
type Matrix = { filename: string; matrix: Record<string, { section: string; page_start: number; page_end: number; text: string }[]>; evidence_count: number; limitations: string[] };

export default function ResearchPage() {
  const [docs, setDocs] = useState<Meta[]>([]);
  const [selected, setSelected] = useState<ResearchDoc | null>(null);
  const [matrix, setMatrix] = useState<Matrix | null>(null);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<{ document_id: string; filename: string; page_number: number; excerpt: string }[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE}/api/v1/research/documents`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Could not load the research library.");
      setDocs(body.documents || []);
    } catch (e) { setError(e instanceof Error ? e.message : "AI engine is unavailable."); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function openDoc(id: string) {
    setBusy("open"); setError(""); setMatrix(null);
    try {
      const response = await fetch(`${API_BASE}/api/v1/research/documents/${encodeURIComponent(id)}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Could not open PDF.");
      setSelected(body);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not open PDF."); }
    finally { setBusy(""); }
  }

  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem("research-pdf") as HTMLInputElement | null;
    const file = input?.files?.[0];
    if (!file) return;
    setBusy("upload"); setError(""); setNotice("");
    try {
      const data = new FormData(); data.append("file", file);
      const response = await fetch(`${API_BASE}/api/v1/research/documents`, { method: "POST", body: data });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Upload failed (HTTP ${response.status}).`);
      setNotice(`Indexed ${body.filename}: ${body.page_count} pages, ${body.searchable_pages} text-searchable.`);
      form.reset(); await load(); await openDoc(body.document_id);
    } catch (e) { setError(e instanceof Error ? e.message : "PDF upload failed."); }
    finally { setBusy(""); }
  }

  async function search(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (query.trim().length < 2) return;
    setBusy("search"); setError("");
    try {
      const response = await fetch(`${API_BASE}/api/v1/research/search?q=${encodeURIComponent(query.trim())}&max_results=50`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Search failed.");
      setHits(body.results || []); setSelected(null); setMatrix(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Search failed."); }
    finally { setBusy(""); }
  }

  async function showMatrix(id: string) {
    setBusy("matrix"); setError("");
    try {
      const response = await fetch(`${API_BASE}/api/v1/research/evidence-matrix/${encodeURIComponent(id)}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Evidence extraction failed.");
      setMatrix(body);
    } catch (e) { setError(e instanceof Error ? e.message : "Evidence extraction failed."); }
    finally { setBusy(""); }
  }

  const panel: React.CSSProperties = { background: "#fff", border: "1px solid #e2e8f0", borderRadius: 18, padding: 22, marginTop: 18, boxShadow: "0 8px 30px rgba(15,23,42,.04)" };
  const button: React.CSSProperties = { background: "#0f766e", color: "#fff", border: 0, borderRadius: 10, padding: "11px 16px", fontWeight: 650, cursor: "pointer" };
  return <main style={{ minHeight: "100vh", background: "#f5f8fa", color: "#172b3a", padding: "32px max(20px, calc((100vw - 1080px)/2)) 70px", fontFamily: "inherit" }}>
    <a href="/" style={{ color: "#0f766e", textDecoration: "none", fontWeight: 700 }}>← AI Student</a>
    <header style={{ padding: "34px 0 12px" }}>
      <div style={{ color: "#0f766e", fontSize: 12, fontWeight: 800, letterSpacing: 2 }}>RESEARCH INTELLIGENCE · LOCAL-FIRST</div>
      <h1 style={{ fontSize: "clamp(32px,5vw,48px)", letterSpacing: "-1.8px", margin: "10px 0" }}>Research Library</h1>
      <p style={{ maxWidth: 720, color: "#526575", lineHeight: 1.7 }}>Index research PDFs, search exact passages with page references, inspect extracted paper sections and build a transparent evidence matrix. Files are processed locally by the AI engine.</p>
    </header>
    <section style={panel}>
      <h2 style={{ marginTop: 0 }}>Add a research paper</h2>
      <form onSubmit={upload} style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
        <input name="research-pdf" type="file" accept=".pdf,application/pdf" required style={{ flex: "1 1 280px", padding: 10, border: "1px solid #cbd5e1", borderRadius: 10 }} />
        <button style={button} disabled={!!busy}>{busy === "upload" ? "Indexing…" : "Index PDF"}</button>
      </form>
      <small style={{ color: "#64748b" }}>PDF only · up to 50 MB and 300 pages by default · scanned pages are flagged, not OCR-processed.</small>
    </section>
    <section style={panel}>
      <h2 style={{ marginTop: 0 }}>Search across papers</h2>
      <form onSubmit={search} style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
        <input value={query} onChange={e => setQuery(e.target.value)} minLength={2} maxLength={120} placeholder="Search an exact term or phrase…" style={{ flex: "1 1 260px", padding: 12, border: "1px solid #cbd5e1", borderRadius: 10 }} />
        <button style={button} disabled={query.trim().length < 2 || !!busy}>{busy === "search" ? "Searching…" : "Search papers"}</button>
      </form>
      {hits.map((hit, i) => <button key={hit.document_id + i} onClick={() => openDoc(hit.document_id)} style={{ display: "block", width: "100%", textAlign: "left", background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 12, padding: 14, marginTop: 10, cursor: "pointer", color: "inherit" }}><b>{hit.filename} · page {hit.page_number}</b><p style={{ marginBottom: 0, color: "#526575", lineHeight: 1.6 }}>{hit.excerpt}</p></button>)}
      {hits.length === 0 && query.length >= 2 && <p style={{ color: "#64748b" }}>Run a search to see matching excerpts.</p>}
    </section>
    <section style={panel}>
      <h2 style={{ marginTop: 0 }}>Your papers <span style={{ color: "#64748b", fontSize: 14, fontWeight: 500 }}>({docs.length})</span></h2>
      {docs.length === 0 ? <p style={{ color: "#64748b" }}>No research PDFs indexed yet.</p> : docs.map(doc => <div key={doc.document_id} style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 12, alignItems: "center", borderTop: "1px solid #e2e8f0", padding: "14px 0" }}>
        <div><b>{doc.filename}</b><div style={{ color: "#64748b", fontSize: 13, marginTop: 4 }}>{doc.page_count} pages · {doc.searchable_pages} searchable · {doc.scanned_or_empty_pages} scanned/empty</div></div>
        <div style={{ display: "flex", gap: 8 }}><button style={{ ...button, background: "#e6f4f1", color: "#0f766e" }} onClick={() => openDoc(doc.document_id)} disabled={!!busy}>Open</button><button style={button} onClick={() => showMatrix(doc.document_id)} disabled={!!busy}>Evidence matrix</button></div>
      </div>)}
    </section>
    {selected && <section style={panel}>
      <h2 style={{ marginTop: 0 }}>{selected.metadata.filename}</h2>
      <p style={{ color: "#64748b" }}>{selected.metadata.page_count} pages · {selected.sections.length} detected sections · SHA-256 {selected.metadata.sha256?.slice(0, 16) || "recorded"}</p>
      {selected.sections.length === 0 ? <p>No standard section headings were detected. Page text is still available below.</p> : selected.sections.map((s, i) => <article key={s.heading + i} style={{ borderTop: "1px solid #e2e8f0", padding: "14px 0" }}><b>{s.heading} · pages {s.page_start}–{s.page_end}</b><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.65, color: "#425466" }}>{s.text.slice(0, 5000)}{s.text.length > 5000 ? " …" : ""}</p></article>)}
      <h3>Page-level text</h3>
      {selected.pages.map(page => <details key={page.page_number} style={{ borderTop: "1px solid #e2e8f0", padding: "10px 0" }}><summary>Page {page.page_number} · {page.extraction_status}</summary><p style={{ whiteSpace: "pre-wrap", color: "#425466", lineHeight: 1.6 }}>{page.text || "No extractable text on this page."}</p></details>)}
    </section>}
    {matrix && <section style={panel}><h2 style={{ marginTop: 0 }}>Evidence matrix · {matrix.filename}</h2><p>{matrix.evidence_count} keyword-triggered excerpts. Each excerpt retains its page range.</p>{Object.entries(matrix.matrix).map(([category, items]) => <div key={category} style={{ marginTop: 18 }}><h3 style={{ textTransform: "capitalize" }}>{category.replaceAll("_", " ")}</h3>{items.map((item, i) => <blockquote key={i} style={{ margin: "8px 0", padding: "10px 14px", background: "#f8fafc", borderLeft: "3px solid #0f766e" }}><p>{item.text}</p><small>{item.section} · pages {item.page_start}–{item.page_end}</small></blockquote>)}</div>)}{matrix.limitations.map((item, i) => <p key={i} style={{ color: "#64748b", fontSize: 13 }}>{item}</p>)}</section>}
    {notice && <p role="status" style={{ color: "#0f766e", marginTop: 18 }}>{notice}</p>}
    {error && <p role="alert" style={{ color: "#b91c1c", background: "#fef2f2", padding: 12, borderRadius: 10, marginTop: 18 }}>{error}</p>}
    <p style={{ color: "#64748b", fontSize: 12, lineHeight: 1.6, marginTop: 24 }}>Scientific caution: section detection is heuristic; evidence categories are keyword-triggered rather than validated annotations. Literal search is not semantic search. Verify all findings against the original paper. No cloud processing is performed by these endpoints.</p>
  </main>;
}
