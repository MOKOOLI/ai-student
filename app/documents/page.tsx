"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

type DocumentMeta = {
  document_id: string;
  filename: string;
  format: string;
  file_size_bytes: number;
  block_count: number;
  extracted_characters: number;
  created_at: string;
  cloud_processing: false;
};
type DocumentBlock = {
  source_type: string;
  source_index: number;
  shape_index?: number;
  row_index?: number;
  heading_level?: string | null;
  text: string;
};
type SearchResult = {
  document_id: string;
  filename: string;
  format: string;
  source_type: string;
  source_index: number;
  row_index?: number;
  shape_index?: number;
  excerpt: string;
  match_type: string;
  matched_terms: string[];
  score: number;
};
type StoredDocument = { metadata: DocumentMeta; blocks: DocumentBlock[] };

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<DocumentMeta[]>([]);
  const [selected, setSelected] = useState<StoredDocument | null>(null);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [query, setQuery] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [ocrLanguage, setOcrLanguage] = useState("eng");
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [pdfStartPage, setPdfStartPage] = useState("1");
  const [pdfMaxPages, setPdfMaxPages] = useState("10");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadDocuments = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE}/api/v1/documents`);
      if (!response.ok) throw new Error(`Document library returned HTTP ${response.status}`);
      const body = await response.json();
      setDocuments(body.documents || []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not connect to the local AI engine.");
    }
  }, []);

  useEffect(() => { void loadDocuments(); }, [loadDocuments]);

  async function uploadDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setBusy("upload");
    setError("");
    setNotice("");
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(`${API_BASE}/api/v1/documents`, { method: "POST", body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Upload failed (HTTP ${response.status})`);
      setNotice(`Indexed ${body.filename}: ${body.block_count} text blocks and ${body.extracted_characters.toLocaleString()} characters. Processing stayed local.`);
      setFile(null);
      const picker = document.getElementById("office-document-file") as HTMLInputElement | null;
      if (picker) picker.value = "";
      await loadDocuments();
      await openDocument(body.document_id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Document upload failed.");
    } finally {
      setBusy("");
    }
  }


  async function uploadImageForOcr(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!imageFile) return;
    setBusy("ocr"); setError(""); setNotice("");
    try {
      const form = new FormData(); form.append("file", imageFile);
      const response = await fetch(`${API_BASE}/api/v1/documents/ocr?language=${encodeURIComponent(ocrLanguage.trim())}`, { method: "POST", body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `OCR failed (HTTP ${response.status})`);
      setNotice(`Indexed ${body.filename}: ${body.block_count} OCR lines. Confidence is heuristic; verify against the image.`);
      setImageFile(null);
      const picker = document.getElementById("ocr-image-file") as HTMLInputElement | null; if (picker) picker.value = "";
      await loadDocuments(); await openDocument(body.document_id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Local image OCR failed."); }
    finally { setBusy(""); }
  }


  async function uploadPdfForOcr(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pdfFile) return;
    const startPage = Number(pdfStartPage), maxPages = Number(pdfMaxPages);
    if (!Number.isInteger(startPage) || startPage < 1 || !Number.isInteger(maxPages) || maxPages < 1 || maxPages > 20) {
      setError("Choose a valid start page and a page range from 1 to 20."); return;
    }
    setBusy("pdf-ocr"); setError(""); setNotice("");
    try {
      const form = new FormData(); form.append("file", pdfFile);
      const params = new URLSearchParams({ language: ocrLanguage.trim(), start_page: String(startPage), max_pages: String(maxPages) });
      const response = await fetch(`${API_BASE}/api/v1/documents/pdf-ocr?${params.toString()}`, { method: "POST", body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `PDF OCR failed (HTTP ${response.status})`);
      setNotice(`Indexed ${body.filename}: ${body.ocr.processed_pages} pages and ${body.block_count} OCR lines. Verify extracted text against the original PDF.`);
      setPdfFile(null);
      const picker = document.getElementById("ocr-pdf-file") as HTMLInputElement | null; if (picker) picker.value = "";
      await loadDocuments(); await openDocument(body.document_id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Local PDF OCR failed."); }
    finally { setBusy(""); }
  }

  async function openDocument(id: string) {
    setBusy("read");
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/v1/documents/${encodeURIComponent(id)}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Could not open this document.");
      setSelected(body);
      setResults([]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not open this document.");
    } finally {
      setBusy("");
    }
  }

  async function searchDocuments(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim().length < 2) return;
    setBusy("search");
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/v1/documents/search?q=${encodeURIComponent(query.trim())}&max_results=50`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Search failed.");
      setResults(body.results || []);
      setSelected(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Search failed.");
    } finally {
      setBusy("");
    }
  }

  return (
    <main className="documents-page">
      <header className="documents-header">
        <a href="/" className="documents-back">← AI Student</a>
        <span className="documents-eyebrow">LOCAL-FIRST LEARNING LIBRARY</span>
        <h1>Documents &amp; lecture notes</h1>
        <p>Bring Word notes and PowerPoint lectures into one searchable study library. Source locations are preserved so you can trace each excerpt.</p>
        <span className="documents-privacy">LOCAL PROCESSING · NO CLOUD UPLOAD</span>
      </header>

      <section className="documents-panel">
        <h2>Add a learning document</h2>
        <p>Supported formats: DOCX and PPTX. Maximum upload size: 30 MB.</p>
        <form className="documents-upload" onSubmit={uploadDocument}>
          <input id="office-document-file" type="file" accept=".docx,.pptx,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation" onChange={(event) => setFile(event.target.files?.[0] || null)} />
          <button type="submit" disabled={!file || !!busy}>{busy === "upload" ? "Indexing locally…" : "Add to library"}</button>
        </form>
      </section>

      <section className="documents-panel">
        <h2>Index a scanned image with local OCR</h2>
        <p>PNG/JPEG and other supported raster images · 15 MB maximum · Tesseract must be installed locally. OCR text is uncertain; verify it against the source.</p>
        <form className="documents-upload" onSubmit={uploadImageForOcr}>
          <input id="ocr-image-file" type="file" accept="image/png,image/jpeg,image/tiff,image/bmp,.png,.jpg,.jpeg,.tif,.tiff,.bmp" onChange={(event) => setImageFile(event.target.files?.[0] || null)} />
          <input aria-label="Tesseract language code" value={ocrLanguage} onChange={(event) => setOcrLanguage(event.target.value)} maxLength={40} placeholder="eng or fas" />
          <button type="submit" disabled={!imageFile || !ocrLanguage.trim() || !!busy}>{busy === "ocr" ? "Reading image locally…" : "OCR and index image"}</button>
        </form>
      </section>

      <section className="documents-panel">
        <h2>OCR scanned PDF pages locally</h2>
        <p>Uses optional pypdfium2 and local Tesseract. Select up to 20 pages per request; OCR text is uncertain and must be checked against the original PDF.</p>
        <form className="documents-upload" onSubmit={uploadPdfForOcr}>
          <input id="ocr-pdf-file" type="file" accept="application/pdf,.pdf" onChange={(event) => setPdfFile(event.target.files?.[0] || null)} />
          <input aria-label="First PDF page" type="number" min="1" max="1000" value={pdfStartPage} onChange={(event) => setPdfStartPage(event.target.value)} />
          <input aria-label="Number of PDF pages" type="number" min="1" max="20" value={pdfMaxPages} onChange={(event) => setPdfMaxPages(event.target.value)} />
          <button type="submit" disabled={!pdfFile || !!busy || !ocrLanguage.trim()}>{busy === "pdf-ocr" ? "Rendering and reading locally…" : "OCR PDF pages"}</button>
        </form>
      </section>

      <section className="documents-panel">
        <div className="documents-section-head"><div><h2>Search all documents</h2><p>Ranked offline BM25 search with source references and matched terms.</p></div><span>{documents.length} FILES</span></div>
        <form className="documents-search" onSubmit={searchDocuments}>
          <input value={query} onChange={(event) => { setQuery(event.target.value); setHasSearched(false); setResults([]); }} minLength={2} maxLength={120} placeholder="Search a concept, phrase, or topic…" aria-label="Search documents" />
          <button type="submit" disabled={query.trim().length < 2 || !!busy}>{busy === "search" ? "Searching…" : "Search"}</button>
        </form>
        {results.length > 0 && <div className="documents-results">{results.map((item, index) => <button className="documents-result" type="button" key={`${item.document_id}-${index}`} onClick={() => openDocument(item.document_id)}>
          <span><b>{item.filename}</b><small>{item.format.toUpperCase()} · {item.source_type.replaceAll("_", " ")} · {item.format === "pptx" ? "Slide" : "Block"} {item.source_index}{item.shape_index ? ` · Shape ${item.shape_index}` : ""}{item.row_index ? ` · Row ${item.row_index}` : ""} · BM25 {item.score.toFixed(2)} · Matched: {item.matched_terms.join(", ")}</small></span>
          <p>{item.excerpt}</p>
        </button>)}</div>}
        {hasSearched && results.length === 0 && !busy && <p className="documents-muted">No matching text was found in the indexed documents.</p>}
      </section>

      <section className="documents-panel">
        <div className="documents-section-head"><div><h2>Your library</h2><p>Open a document to inspect extracted text and provenance.</p></div><button className="documents-refresh" type="button" onClick={loadDocuments} disabled={!!busy}>Refresh</button></div>
        {documents.length === 0 ? <p className="documents-muted">No Office documents indexed yet. Add a DOCX or PPTX above.</p> : <div className="documents-list">{documents.map((item) => <button className={selected?.metadata.document_id === item.document_id ? "documents-file active" : "documents-file"} type="button" key={item.document_id} onClick={() => openDocument(item.document_id)}>
          <span className="documents-file-type">{item.format.toUpperCase()}</span><span className="documents-file-name"><b>{item.filename}</b><small>{item.block_count} blocks · {item.extracted_characters.toLocaleString()} characters · {new Date(item.created_at).toLocaleDateString()}</small></span><span>Open ↗</span>
        </button>)}</div>}
      </section>

      {selected && <section className="documents-panel documents-reader">
        <div className="documents-section-head"><div><h2>{selected.metadata.filename}</h2><p>{selected.metadata.format.toUpperCase()} · {selected.blocks.length} extracted blocks</p></div><button className="documents-refresh" type="button" onClick={() => setSelected(null)}>Close</button></div>
        {selected.blocks.map((block, index) => <article className="documents-block" key={`${block.source_type}-${block.source_index}-${block.row_index || index}`}>
          <span>{block.source_type.replaceAll("_", " ")} · {selected.metadata.format.toUpperCase()} {block.source_index}{block.shape_index ? ` · Shape ${block.shape_index}` : ""}{block.row_index ? ` · Row ${block.row_index}` : ""}{block.heading_level ? ` · ${block.heading_level}` : ""}</span>
          <p>{block.text}</p>
        </article>)}
      </section>}

      {error && <p className="documents-error" role="alert">{error}</p>}
      {notice && <p className="documents-notice" role="status">{notice}</p>}
      <p className="documents-disclaimer">Office extraction covers text and table rows; raster images can be indexed with optional local Tesseract OCR. Scanned PDF pages can be rasterized and OCR-processed in bounded page batches. OCR confidence is heuristic and search is lexical BM25; verify important information against the original source.</p>
    </main>
  );
}
