import { useState, useRef, useCallback, useEffect } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

const SECTIONS = [
  { id: "idd_table",   label: "Team & Change Log",             required: true },
  { id: "s1_overview", label: "1.1 Document Description",      required: true },
  { id: "s1_2",        label: "1.2 Integration Details",       required: true },
  { id: "s1_3",        label: "1.3 Use Case",                  required: false },
  { id: "s2",          label: "2. Requirements / Objectives",  required: false },
  { id: "s3",          label: "3. Field Mapping",              required: true },
  { id: "s5",          label: "5. Unit Test Cases",            required: false },
  { id: "s8_1",        label: "8.1 Non-Functional Reqs",       required: false },
];

const ACCEPTED = ".docx,.xlsx,.xls,.pptx,.txt,.md,.csv";

function generateSessionId() {
  return crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2);
}

// ─── Icons ────────────────────────────────────────────────────────────────────
const IconUpload = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="17 8 12 3 7 8"/>
    <line x1="12" y1="3" x2="12" y2="15"/>
  </svg>
);
const IconFile = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
    <polyline points="14 2 14 8 20 8"/>
  </svg>
);
const IconX = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
  </svg>
);
const IconDownload = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="7 10 12 15 17 10"/>
    <line x1="12" y1="15" x2="12" y2="3"/>
  </svg>
);
const IconCheck = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
    <polyline points="20 6 9 17 4 12"/>
  </svg>
);
const IconSpinner = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{animation:"spin 1s linear infinite"}}>
    <path d="M21 12a9 9 0 1 1-6.219-8.56"/>
  </svg>
);
const IconAlert = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
  </svg>
);

export default function App() {
  const [phase, setPhase] = useState(1); // 1=upload, 2=config, 3=generating, 4=done
  const [sessionId]      = useState(() => generateSessionId());
  const [files, setFiles]         = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadResults, setUploadResults] = useState([]);
  const [uploading, setUploading] = useState(false);

  const [integrationName, setIntegrationName] = useState("");
  const [targetSystem, setTargetSystem]       = useState("");
  const [enabledSections, setEnabledSections] = useState(
    () => new Set(SECTIONS.filter(s => s.required).map(s => s.id))
  );

  const [progress, setProgress]   = useState(0);
  const [statusLog, setStatusLog] = useState([]);
  const [docResult, setDocResult] = useState(null);
  const [genError, setGenError]   = useState(null);

  const fileInputRef = useRef();
  const logEndRef    = useRef();

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [statusLog]);

  // ── File handling ──────────────────────────────────────────────────────────
  const addFiles = (incoming) => {
    const newFiles = Array.from(incoming).filter(
      f => !files.some(ex => ex.name === f.name && ex.size === f.size)
    );
    setFiles(prev => [...prev, ...newFiles]);
  };

  const onDrop = useCallback((e) => {
    e.preventDefault(); setIsDragging(false);
    addFiles(e.dataTransfer.files);
  }, [files]);

  const removeFile = (idx) => setFiles(prev => prev.filter((_, i) => i !== idx));

  const getFileExt = (name) => name.split(".").pop().toLowerCase();
  const extColor = (ext) => {
    const m = { docx:"#4A90E2", xlsx:"#27AE60", pptx:"#E74C3C", txt:"#95A5A6", csv:"#F39C12", pptx:"#E67E22", md:"#9B59B6" };
    return m[ext] || "#636E72";
  };

  // ── Upload ─────────────────────────────────────────────────────────────────
  const handleUpload = async () => {
    if (!files.length) return;
    setUploading(true);
    const fd = new FormData();
    fd.append("session_id", sessionId);
    files.forEach(f => fd.append("files", f));
    try {
      const res = await fetch(`${API_URL}/upload`, { method: "POST", body: fd });
      const data = await res.json();
      setUploadResults(data.results || []);
      setPhase(2);
    } catch (e) {
      alert("Upload failed: " + e.message);
    } finally {
      setUploading(false);
    }
  };

  // ── Generate ───────────────────────────────────────────────────────────────
  const handleGenerate = async () => {
    if (!integrationName.trim() || !targetSystem.trim()) {
      alert("Please fill in Integration Name and Target System.");
      return;
    }
    setPhase(3);
    setProgress(0);
    setStatusLog([]);
    setDocResult(null);
    setGenError(null);

    const body = {
      session_id: sessionId,
      integration_name: integrationName,
      target_system: targetSystem,
      enabled_sections: Array.from(enabledSections),
    };

    try {
      const res = await fetch(`${API_URL}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop();

        let evtName = null;
        for (const line of lines) {
          if (line.startsWith("event:")) { evtName = line.slice(6).trim(); }
          if (line.startsWith("data:")) {
            try {
              const d = JSON.parse(line.slice(5).trim());
              if (evtName === "progress") {
                setProgress(d.pct || 0);
                setStatusLog(prev => [...prev, { type: "progress", label: d.label, pct: d.pct }]);
              } else if (evtName === "section_done") {
                setStatusLog(prev => [...prev, { type: "done", section: d.section }]);
              } else if (evtName === "section_error") {
                setStatusLog(prev => [...prev, { type: "error", section: d.section, msg: d.error }]);
              } else if (evtName === "complete") {
                setProgress(100);
                setDocResult({ b64: d.doc_b64, filename: d.filename });
                setStatusLog(prev => [...prev, { type: "complete", label: "Document ready!" }]);
                setPhase(4);
              } else if (evtName === "error") {
                setGenError(d.message);
                setStatusLog(prev => [...prev, { type: "error", msg: d.message }]);
              }
            } catch {}
            evtName = null;
          }
        }
      }
    } catch (e) {
      setGenError(e.message);
    }
  };

  // ── Download ───────────────────────────────────────────────────────────────
  const handleDownload = () => {
    if (!docResult) return;
    const bytes = Uint8Array.from(atob(docResult.b64), c => c.charCodeAt(0));
    const blob  = new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
    const url   = URL.createObjectURL(blob);
    const a     = document.createElement("a");
    a.href = url; a.download = docResult.filename; a.click();
    URL.revokeObjectURL(url);
  };

  // ── Reset ──────────────────────────────────────────────────────────────────
  const handleReset = () => {
    setFiles([]); setUploadResults([]); setIntegrationName(""); setTargetSystem("");
    setEnabledSections(new Set(SECTIONS.filter(s => s.required).map(s => s.id)));
    setProgress(0); setStatusLog([]); setDocResult(null); setGenError(null);
    setPhase(1);
  };

  // ─────────────────────────────────────────────────────────────────────────
  return (
    <>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

        *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

        :root {
          --bg:        #09090f;
          --surface:   #111118;
          --border:    #1e1e2e;
          --border2:   #2a2a3e;
          --accent:    #6ee7b7;
          --accent2:   #34d399;
          --blue:      #60a5fa;
          --red:       #f87171;
          --yellow:    #fbbf24;
          --muted:     #4b5563;
          --text:      #e2e8f0;
          --text-dim:  #94a3b8;
          --mono:      'JetBrains Mono', monospace;
          --sans:      'Syne', sans-serif;
        }

        body {
          background: var(--bg);
          color: var(--text);
          font-family: var(--sans);
          min-height: 100vh;
          overflow-x: hidden;
        }

        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes fadeUp { from { opacity:0; transform:translateY(12px); } to { opacity:1; transform:translateY(0); } }
        @keyframes pulse-glow { 0%,100% { box-shadow: 0 0 0 0 rgba(110,231,183,0); } 50% { box-shadow: 0 0 20px 4px rgba(110,231,183,0.15); } }
        @keyframes dash { to { stroke-dashoffset: 0; } }

        .app {
          max-width: 860px;
          margin: 0 auto;
          padding: 48px 24px 96px;
        }

        /* ── Header ── */
        .header {
          margin-bottom: 56px;
          animation: fadeUp 0.6s ease both;
        }
        .header-eyebrow {
          display: inline-flex;
          align-items: center;
          gap: 8px;
          font-family: var(--mono);
          font-size: 11px;
          letter-spacing: 0.12em;
          text-transform: uppercase;
          color: var(--accent);
          background: rgba(110,231,183,0.08);
          border: 1px solid rgba(110,231,183,0.2);
          padding: 5px 12px;
          border-radius: 4px;
          margin-bottom: 20px;
        }
        .header-eyebrow::before {
          content: '';
          width: 6px; height: 6px;
          border-radius: 50%;
          background: var(--accent);
          animation: pulse-glow 2s ease infinite;
        }
        .header h1 {
          font-size: clamp(32px, 5vw, 48px);
          font-weight: 800;
          line-height: 1.1;
          letter-spacing: -0.03em;
          color: #fff;
        }
        .header h1 span { color: var(--accent); }
        .header-sub {
          margin-top: 12px;
          color: var(--text-dim);
          font-size: 16px;
          font-weight: 400;
          max-width: 520px;
          line-height: 1.6;
        }

        /* ── Stepper ── */
        .stepper {
          display: flex;
          align-items: center;
          gap: 0;
          margin-bottom: 40px;
          animation: fadeUp 0.6s 0.1s ease both;
        }
        .step {
          display: flex;
          align-items: center;
          gap: 10px;
          font-size: 13px;
          font-weight: 600;
          color: var(--muted);
          transition: color 0.3s;
        }
        .step.active { color: var(--accent); }
        .step.done   { color: var(--text-dim); }
        .step-num {
          width: 28px; height: 28px;
          border-radius: 50%;
          border: 1.5px solid currentColor;
          display: flex; align-items: center; justify-content: center;
          font-family: var(--mono);
          font-size: 12px;
          flex-shrink: 0;
          transition: all 0.3s;
        }
        .step.active .step-num {
          background: var(--accent);
          border-color: var(--accent);
          color: #09090f;
        }
        .step.done .step-num {
          background: rgba(110,231,183,0.15);
          border-color: rgba(110,231,183,0.3);
          color: var(--accent);
        }
        .step-sep {
          flex: 1;
          height: 1px;
          background: var(--border2);
          margin: 0 12px;
          max-width: 60px;
        }

        /* ── Card ── */
        .card {
          background: var(--surface);
          border: 1px solid var(--border);
          border-radius: 12px;
          padding: 32px;
          animation: fadeUp 0.5s 0.15s ease both;
        }
        .card + .card { margin-top: 20px; }
        .card-title {
          font-size: 13px;
          font-weight: 700;
          letter-spacing: 0.08em;
          text-transform: uppercase;
          color: var(--text-dim);
          margin-bottom: 20px;
        }

        /* ── Drop Zone ── */
        .dropzone {
          border: 1.5px dashed var(--border2);
          border-radius: 10px;
          padding: 40px 24px;
          text-align: center;
          cursor: pointer;
          transition: all 0.2s ease;
          background: rgba(255,255,255,0.01);
        }
        .dropzone:hover, .dropzone.drag-over {
          border-color: var(--accent);
          background: rgba(110,231,183,0.04);
        }
        .dropzone-icon {
          color: var(--muted);
          margin-bottom: 12px;
          display: flex; justify-content: center;
          transition: color 0.2s;
        }
        .dropzone:hover .dropzone-icon, .dropzone.drag-over .dropzone-icon { color: var(--accent); }
        .dropzone-text { font-size: 15px; color: var(--text-dim); }
        .dropzone-text strong { color: var(--accent); cursor: pointer; }
        .dropzone-hint { font-family: var(--mono); font-size: 11px; color: var(--muted); margin-top: 8px; }

        /* ── File list ── */
        .file-list { margin-top: 20px; display: flex; flex-direction: column; gap: 8px; }
        .file-item {
          display: flex; align-items: center; gap: 12px;
          background: rgba(255,255,255,0.03);
          border: 1px solid var(--border);
          border-radius: 8px;
          padding: 10px 14px;
          animation: fadeUp 0.3s ease;
        }
        .file-ext {
          font-family: var(--mono);
          font-size: 10px;
          font-weight: 500;
          padding: 3px 7px;
          border-radius: 4px;
          background: rgba(255,255,255,0.06);
          text-transform: uppercase;
          letter-spacing: 0.05em;
          flex-shrink: 0;
        }
        .file-name { font-size: 13px; color: var(--text); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .file-size { font-family: var(--mono); font-size: 11px; color: var(--muted); flex-shrink: 0; }
        .file-remove {
          background: none; border: none; cursor: pointer;
          color: var(--muted); padding: 4px; border-radius: 4px;
          display: flex; align-items: center;
          transition: color 0.15s;
        }
        .file-remove:hover { color: var(--red); }

        /* ── Upload results ── */
        .result-badge {
          display: inline-flex; align-items: center; gap: 5px;
          font-family: var(--mono); font-size: 11px; padding: 3px 8px;
          border-radius: 4px;
        }
        .result-badge.ok  { background: rgba(52,211,153,0.12); color: var(--accent2); }
        .result-badge.err { background: rgba(248,113,113,0.12); color: var(--red); }

        /* ── Form ── */
        .field { margin-bottom: 20px; }
        .field label {
          display: block;
          font-size: 12px;
          font-weight: 600;
          letter-spacing: 0.06em;
          text-transform: uppercase;
          color: var(--text-dim);
          margin-bottom: 8px;
        }
        .field input, .field select {
          width: 100%;
          background: rgba(255,255,255,0.04);
          border: 1px solid var(--border2);
          border-radius: 8px;
          color: var(--text);
          font-family: var(--sans);
          font-size: 15px;
          padding: 12px 16px;
          outline: none;
          transition: border-color 0.2s;
        }
        .field input:focus, .field select:focus { border-color: var(--accent); }
        .field input::placeholder { color: var(--muted); }
        .field select option { background: #1a1a2e; }

        /* ── Section toggles ── */
        .sections-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
        @media (max-width: 540px) { .sections-grid { grid-template-columns: 1fr; } }
        .section-toggle {
          display: flex; align-items: center; gap: 10px;
          background: rgba(255,255,255,0.02);
          border: 1px solid var(--border);
          border-radius: 8px;
          padding: 10px 14px;
          cursor: pointer;
          transition: all 0.15s;
          user-select: none;
        }
        .section-toggle:hover { border-color: var(--border2); }
        .section-toggle.active { border-color: rgba(110,231,183,0.3); background: rgba(110,231,183,0.05); }
        .section-toggle.required { opacity: 0.7; cursor: not-allowed; }
        .toggle-box {
          width: 18px; height: 18px;
          border: 1.5px solid var(--border2);
          border-radius: 4px;
          display: flex; align-items: center; justify-content: center;
          flex-shrink: 0;
          transition: all 0.15s;
        }
        .section-toggle.active .toggle-box {
          background: var(--accent);
          border-color: var(--accent);
          color: #09090f;
        }
        .section-toggle.required .toggle-box {
          background: rgba(110,231,183,0.2);
          border-color: rgba(110,231,183,0.4);
          color: var(--accent);
        }
        .toggle-label { font-size: 13px; color: var(--text-dim); flex: 1; line-height: 1.3; }
        .toggle-req {
          font-family: var(--mono); font-size: 10px; color: var(--accent);
          background: rgba(110,231,183,0.1); padding: 2px 6px; border-radius: 3px; flex-shrink: 0;
        }

        /* ── Progress ── */
        .progress-bar-wrap {
          height: 4px;
          background: var(--border);
          border-radius: 99px;
          overflow: hidden;
          margin-bottom: 24px;
        }
        .progress-bar-fill {
          height: 100%;
          background: linear-gradient(90deg, var(--accent), var(--blue));
          border-radius: 99px;
          transition: width 0.4s ease;
          box-shadow: 0 0 12px rgba(110,231,183,0.4);
        }
        .progress-pct {
          font-family: var(--mono);
          font-size: 32px;
          font-weight: 500;
          color: var(--accent);
          margin-bottom: 4px;
        }
        .progress-label { font-size: 14px; color: var(--text-dim); }

        /* ── Log ── */
        .log-feed {
          background: rgba(0,0,0,0.3);
          border: 1px solid var(--border);
          border-radius: 8px;
          padding: 16px;
          height: 240px;
          overflow-y: auto;
          font-family: var(--mono);
          font-size: 12px;
        }
        .log-entry {
          display: flex; align-items: flex-start; gap: 8px;
          padding: 4px 0;
          animation: fadeUp 0.2s ease;
          line-height: 1.4;
        }
        .log-entry.progress .log-icon { color: var(--blue); }
        .log-entry.done    .log-icon { color: var(--accent); }
        .log-entry.error   .log-icon { color: var(--red); }
        .log-entry.complete .log-icon { color: var(--accent); }
        .log-icon { flex-shrink: 0; margin-top: 1px; }
        .log-text { color: var(--text-dim); }
        .log-text .pct { color: var(--text-dim); opacity: 0.6; margin-left: 6px; }

        /* ── Buttons ── */
        .btn {
          display: inline-flex; align-items: center; justify-content: center; gap: 8px;
          font-family: var(--sans);
          font-size: 14px;
          font-weight: 700;
          letter-spacing: 0.04em;
          border: none;
          border-radius: 8px;
          padding: 13px 24px;
          cursor: pointer;
          transition: all 0.15s;
        }
        .btn:disabled { opacity: 0.4; cursor: not-allowed; }
        .btn-primary {
          background: var(--accent);
          color: #09090f;
        }
        .btn-primary:hover:not(:disabled) {
          background: var(--accent2);
          transform: translateY(-1px);
          box-shadow: 0 8px 24px rgba(110,231,183,0.25);
        }
        .btn-outline {
          background: transparent;
          color: var(--text);
          border: 1px solid var(--border2);
        }
        .btn-outline:hover:not(:disabled) {
          border-color: var(--text-dim);
          background: rgba(255,255,255,0.04);
        }
        .btn-download {
          background: linear-gradient(135deg, #1a1a2e, #16213e);
          color: var(--accent);
          border: 1px solid rgba(110,231,183,0.3);
          font-size: 16px;
          padding: 16px 32px;
        }
        .btn-download:hover:not(:disabled) {
          background: rgba(110,231,183,0.1);
          border-color: var(--accent);
          box-shadow: 0 0 24px rgba(110,231,183,0.2);
          transform: translateY(-1px);
        }
        .btn-row { display: flex; gap: 12px; align-items: center; margin-top: 28px; }

        /* ── Success ── */
        .success-banner {
          text-align: center;
          padding: 40px 24px;
        }
        .success-icon {
          width: 64px; height: 64px;
          border-radius: 50%;
          background: rgba(110,231,183,0.1);
          border: 1.5px solid rgba(110,231,183,0.3);
          display: flex; align-items: center; justify-content: center;
          margin: 0 auto 20px;
          font-size: 28px;
        }
        .success-title { font-size: 22px; font-weight: 700; color: #fff; margin-bottom: 8px; }
        .success-sub { color: var(--text-dim); font-size: 15px; margin-bottom: 32px; }
        .success-meta {
          display: inline-flex; align-items: center; gap: 8px;
          font-family: var(--mono); font-size: 12px;
          color: var(--accent); background: rgba(110,231,183,0.08);
          border: 1px solid rgba(110,231,183,0.15); border-radius: 6px;
          padding: 8px 16px; margin-bottom: 28px;
        }

        /* ── Summary chips ── */
        .chip-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 28px; }
        .chip {
          font-family: var(--mono); font-size: 11px;
          padding: 4px 10px; border-radius: 4px;
          background: rgba(255,255,255,0.05);
          color: var(--text-dim);
          border: 1px solid var(--border);
        }
        .chip strong { color: var(--text); }

        /* ── Divider ── */
        .divider { border: none; border-top: 1px solid var(--border); margin: 24px 0; }

        /* ── Scrollbar ── */
        .log-feed::-webkit-scrollbar { width: 4px; }
        .log-feed::-webkit-scrollbar-track { background: transparent; }
        .log-feed::-webkit-scrollbar-thumb { background: var(--border2); border-radius: 4px; }

        /* ── Grid line background ── */
        body::before {
          content: '';
          position: fixed; inset: 0;
          background-image:
            linear-gradient(rgba(255,255,255,0.015) 1px, transparent 1px),
            linear-gradient(90deg, rgba(255,255,255,0.015) 1px, transparent 1px);
          background-size: 48px 48px;
          pointer-events: none;
          z-index: 0;
        }
        .app { position: relative; z-index: 1; }
      `}</style>

      <div className="app">
        {/* ── Header ── */}
        <header className="header">
          <div className="header-eyebrow">KPMG · IDD Agentic RAG</div>
          <h1>Integration<br /><span>Design Documents</span><br />on Autopilot</h1>
          <p className="header-sub">Upload your documents, configure the integration</p>
        </header>

        {/* ── Stepper ── */}
        <nav className="stepper">
          {[
            { n: 1, label: "Upload" },
            { n: 2, label: "Configure" },
            { n: 3, label: "Generate" },
            { n: 4, label: "Download" },
          ].map((s, i, arr) => (
            <>
              <div key={s.n} className={`step ${phase === s.n ? "active" : phase > s.n ? "done" : ""}`}>
                <div className="step-num">{phase > s.n ? <IconCheck /> : s.n}</div>
                <span>{s.label}</span>
              </div>
              {i < arr.length - 1 && <div key={`sep-${i}`} className="step-sep" />}
            </>
          ))}
        </nav>

        {/* ══════════════════════════════════════════════════════════════
            PHASE 1 — UPLOAD
        ══════════════════════════════════════════════════════════════ */}
        {phase === 1 && (
          <div className="card">
            <div className="card-title">Source Documents</div>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept={ACCEPTED}
              style={{ display: "none" }}
              onChange={e => { addFiles(e.target.files); e.target.value = ""; }}
            />

            <div
              className={`dropzone ${isDragging ? "drag-over" : ""}`}
              onClick={() => fileInputRef.current.click()}
              onDragEnter={e => { e.preventDefault(); setIsDragging(true); }}
              onDragOver={e => { e.preventDefault(); setIsDragging(true); }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={onDrop}
            >
              <div className="dropzone-icon"><IconUpload /></div>
              <p className="dropzone-text"><strong>Click to browse</strong> or drag & drop files here</p>
              <p className="dropzone-hint">.docx · .xlsx · .pptx · .txt · .csv · .md</p>
            </div>

            {files.length > 0 && (
              <div className="file-list">
                {files.map((f, i) => (
                  <div key={i} className="file-item">
                    <span className="file-ext" style={{ color: extColor(getFileExt(f.name)) }}>
                      {getFileExt(f.name)}
                    </span>
                    <span className="file-name">{f.name}</span>
                    <span className="file-size">{(f.size / 1024).toFixed(0)} KB</span>
                    <button className="file-remove" onClick={() => removeFile(i)}><IconX /></button>
                  </div>
                ))}
              </div>
            )}

            <div className="btn-row">
              <button
                className="btn btn-primary"
                onClick={handleUpload}
                disabled={files.length === 0 || uploading}
              >
                {uploading ? <><IconSpinner /> Embedding…</> : <>Embed Files →</>}
              </button>
              {files.length > 0 && (
                <span style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--muted)" }}>
                  {files.length} file{files.length !== 1 ? "s" : ""} selected
                </span>
              )}
            </div>
          </div>
        )}

        {/* ══════════════════════════════════════════════════════════════
            PHASE 2 — CONFIG
        ══════════════════════════════════════════════════════════════ */}
        {phase === 2 && (
          <>
            {/* Upload summary */}
            {uploadResults.length > 0 && (
              <div className="card" style={{ marginBottom: 20 }}>
                <div className="card-title">Ingestion Results</div>
                <div className="file-list">
                  {uploadResults.map((r, i) => (
                    <div key={i} className="file-item">
                      <IconFile />
                      <span className="file-name">{r.filename}</span>
                      {r.status === "ok"
                        ? <span className="result-badge ok"><IconCheck /> {r.chunks} chunks</span>
                        : <span className="result-badge err"><IconAlert /> {r.error}</span>
                      }
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="card">
              <div className="card-title">Integration Details</div>

              <div className="field">
                <label>Integration Name</label>
                <input
                  type="text"
                  placeholder="e.g. HI-HR-2041 — Employee Demographic to Avature"
                  value={integrationName}
                  onChange={e => setIntegrationName(e.target.value)}
                />
              </div>

              <div className="field">
                <label>Target System</label>
                <input
                  type="text"
                  placeholder="e.g. Avature, Workday, SAP, Salesforce"
                  value={targetSystem}
                  onChange={e => setTargetSystem(e.target.value)}
                />
              </div>

              <hr className="divider" />
              <div className="card-title">IDD Sections</div>

              <div className="sections-grid">
                {SECTIONS.map(s => {
                  const isOn = enabledSections.has(s.id);
                  return (
                    <div
                      key={s.id}
                      className={`section-toggle ${isOn ? "active" : ""} ${s.required ? "required" : ""}`}
                      onClick={() => {
                        if (s.required) return;
                        setEnabledSections(prev => {
                          const n = new Set(prev);
                          if (n.has(s.id)) n.delete(s.id); else n.add(s.id);
                          return n;
                        });
                      }}
                    >
                      <div className="toggle-box">{isOn && <IconCheck />}</div>
                      <span className="toggle-label">{s.label}</span>
                      {s.required && <span className="toggle-req">REQ</span>}
                    </div>
                  );
                })}
              </div>

              <div className="btn-row">
                <button
                  className="btn btn-primary"
                  onClick={handleGenerate}
                  disabled={!integrationName.trim() || !targetSystem.trim()}
                >
                  🤖 Generate IDD →
                </button>
                <button className="btn btn-outline" onClick={() => setPhase(1)}>
                  ← Back
                </button>
              </div>
            </div>
          </>
        )}

        {/* ══════════════════════════════════════════════════════════════
            PHASE 3 — GENERATING
        ══════════════════════════════════════════════════════════════ */}
        {phase === 3 && (
          <div className="card">
            <div className="card-title">Generating IDD</div>

            <div style={{ marginBottom: 8 }}>
              <div className="progress-pct">{progress}%</div>
              <div className="progress-label">
                {statusLog.length > 0 ? statusLog[statusLog.length - 1].label || "Processing…" : "Starting…"}
              </div>
            </div>

            <div className="progress-bar-wrap" style={{ margin: "20px 0" }}>
              <div className="progress-bar-fill" style={{ width: `${progress}%` }} />
            </div>

            <div className="log-feed">
              {statusLog.map((e, i) => (
                <div key={i} className={`log-entry ${e.type}`}>
                  <span className="log-icon">
                    {e.type === "done"     && <IconCheck />}
                    {e.type === "progress" && <IconSpinner />}
                    {e.type === "error"    && <IconAlert />}
                    {e.type === "complete" && "✦"}
                  </span>
                  <span className="log-text">
                    {e.type === "done"     && `✓ ${SECTIONS.find(s => s.id === e.section)?.label || e.section}`}
                    {e.type === "progress" && e.label}
                    {e.type === "error"    && `✗ ${e.section || ""} — ${e.msg}`}
                    {e.type === "complete" && e.label}
                    {e.pct && <span className="pct">{e.pct}%</span>}
                  </span>
                </div>
              ))}
              <div ref={logEndRef} />
            </div>

            {genError && (
              <div style={{ marginTop: 16, padding: "12px 16px", background: "rgba(248,113,113,0.08)", border: "1px solid rgba(248,113,113,0.2)", borderRadius: 8, color: "var(--red)", fontSize: 13 }}>
                {genError}
              </div>
            )}
          </div>
        )}

        {/* ══════════════════════════════════════════════════════════════
            PHASE 4 — DONE
        ══════════════════════════════════════════════════════════════ */}
        {phase === 4 && docResult && (
          <div className="card">
            <div className="success-banner">
              <div className="success-icon">✦</div>
              <h2 className="success-title">IDD Generated</h2>
              <p className="success-sub">Your Integration Design Document is ready to download.</p>

              <div className="chip-row" style={{ justifyContent: "center" }}>
                <div className="chip"><strong>Integration:</strong> {integrationName}</div>
                <div className="chip"><strong>Target:</strong> {targetSystem}</div>
                <div className="chip"><strong>Sections:</strong> {enabledSections.size}</div>
                <div className="chip"><strong>Docs:</strong> {files.length}</div>
              </div>

              <div className="success-meta">
                <IconFile /> {docResult.filename}
              </div>

              <div>
                <button className="btn btn-download" onClick={handleDownload}>
                  <IconDownload /> Download IDD
                </button>
              </div>
            </div>

            <hr className="divider" />

            <div className="card-title">Generation Log</div>
            <div className="log-feed" style={{ height: 160 }}>
              {statusLog.map((e, i) => (
                <div key={i} className={`log-entry ${e.type}`}>
                  <span className="log-icon">
                    {e.type === "done"     && <IconCheck />}
                    {e.type === "progress" && "›"}
                    {e.type === "error"    && <IconAlert />}
                    {e.type === "complete" && "✦"}
                  </span>
                  <span className="log-text">
                    {e.type === "done"     && `✓ ${SECTIONS.find(s => s.id === e.section)?.label || e.section}`}
                    {e.type === "progress" && e.label}
                    {e.type === "error"    && `✗ ${e.section || ""} — ${e.msg}`}
                    {e.type === "complete" && e.label}
                  </span>
                </div>
              ))}
            </div>

            <div className="btn-row">
              <button className="btn btn-outline" onClick={handleReset}>
                ← Start Over
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
