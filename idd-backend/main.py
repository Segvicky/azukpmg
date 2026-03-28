"""
IDD Agentic RAG Backend  —  v2.0
─────────────────────────────────────────────────────────────────────────────
Architecture:
  • Azure OpenAI text-embedding-3-large  → embeddings
  • Azure OpenAI GPT-4o                  → generation
  • PostgreSQL + pgvector                → vector store
  • FastAPI                              → REST API
  • python-docx                          → Word document generation

Key changes from v1.0:
  • Section 3 Mapping: Direct structured extraction from uploaded .docx/.xlsx
    instead of RAG synthesis — captures ALL rows, not a truncated sample.
  • Section 3.1 Lookup Tables: Detects and renders ethnicity, status, person
    type, and role mapping sub-tables extracted directly from source docs.
  • Section 2 Requirements: TOP_K raised to 20, max_tokens to 6000, prompt
    expanded to cover all 7 required categories (A/B/D/E/F/G/H), minimum
    row target lifted to 20+, and explicit instruction to return every
    requirement found in the context without truncation.
  • Upload endpoint: runs parallel structured-extraction pass alongside
    chunking; stores extracted tables in _session_structured_data cache
    so the /generate endpoint can use them directly.
  • generate_section() skips LLM for s3 when structured data is available.

Flow:
  1. Ingest: documents → chunked → embedded → stored in pgvector
              ALSO: documents → structured table extraction → in-memory cache
  2. Retrieve: per-section query → top-k semantic search
  3. Generate: retrieved chunks + system prompt → GPT-4o structured output
               (s3: use structured cache first, fall back to RAG)
  4. Build: structured JSON → python-docx formatted Word document
  5. Stream: SSE progress events → React frontend
"""

import asyncio
import base64
import io
import json
import logging
import os
import re
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator

import asyncpg
import openai
from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

# ── Document parsers ─────────────────────────────────────────────────────────
import docx as python_docx
import openpyxl
import pptx

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("idd-agent")

# ═══════════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════════

AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "https://<your-resource>.openai.azure.com/")
AZURE_OPENAI_API_KEY  = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_API_VERSION     = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01")
EMBED_DEPLOYMENT      = os.getenv("AZURE_EMBED_DEPLOYMENT", "text-embedding-3-large")
CHAT_DEPLOYMENT       = os.getenv("AZURE_CHAT_DEPLOYMENT", "gpt-4o")
EMBED_DIMENSIONS      = 3072  # text-embedding-3-large

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:password@localhost:5432/idd_rag"
)

CHUNK_SIZE    = 800
CHUNK_OVERLAP = 150
TOP_K         = 8    # default; overridden per-section below
TOP_K_LARGE   = 20   # for sections that need broader context (s2, s3 fallback)

# ═══════════════════════════════════════════════════════════════════════════
# AZURE OPENAI CLIENT
# ═══════════════════════════════════════════════════════════════════════════

az_client = openai.AzureOpenAI(
    azure_endpoint=AZURE_OPENAI_ENDPOINT,
    api_key=AZURE_OPENAI_API_KEY,
    api_version=AZURE_API_VERSION,
)

# ═══════════════════════════════════════════════════════════════════════════
# IN-MEMORY STRUCTURED DATA CACHE
# {session_id: {"s3_rows": [...], "s3_lookups": {...}, "s2_rows": [...]}}
# ═══════════════════════════════════════════════════════════════════════════

_session_structured: dict[str, dict] = {}

# ═══════════════════════════════════════════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════════════════════════════════════════

_pool: asyncpg.Pool | None = None


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(DATABASE_URL, min_size=2, max_size=10)
    return _pool


async def init_db():
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                session_id  TEXT NOT NULL,
                filename    TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                content     TEXT NOT NULL,
                embedding   vector(3072),
                metadata    JSONB DEFAULT '{}'::jsonb,
                created_at  TIMESTAMPTZ DEFAULT now()
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS document_chunks_session_idx
            ON document_chunks (session_id)
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx
            ON document_chunks USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
        """)
    log.info("Database initialised")

# ═══════════════════════════════════════════════════════════════════════════
# DOCUMENT PARSING
# ═══════════════════════════════════════════════════════════════════════════

def parse_docx(data: bytes) -> str:
    doc = python_docx.Document(io.BytesIO(data))
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text.strip())
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
            if row_text:
                parts.append(row_text)
    return "\n".join(parts)


def parse_xlsx(data: bytes) -> str:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    parts = []
    for sheet in wb.worksheets:
        parts.append(f"=== Sheet: {sheet.title} ===")
        for row in sheet.iter_rows(values_only=True):
            row_text = " | ".join(str(v) for v in row if v is not None)
            if row_text.strip():
                parts.append(row_text)
    return "\n".join(parts)


def parse_pptx(data: bytes) -> str:
    prs = pptx.Presentation(io.BytesIO(data))
    parts = []
    for i, slide in enumerate(prs.slides):
        parts.append(f"=== Slide {i+1} ===")
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                parts.append(shape.text.strip())
    return "\n".join(parts)


def parse_txt(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def parse_document(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    parsers = {
        ".docx": parse_docx,
        ".xlsx": parse_xlsx,
        ".xls":  parse_xlsx,
        ".pptx": parse_pptx,
        ".txt":  parse_txt,
        ".md":   parse_txt,
        ".csv":  parse_txt,
    }
    parser = parsers.get(ext)
    if not parser:
        raise ValueError(f"Unsupported file type: {ext}")
    return parser(data)

# ═══════════════════════════════════════════════════════════════════════════
# STRUCTURED TABLE EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════
# These functions parse field mapping tables and lookup tables directly from
# uploaded .docx/.xlsx files, bypassing the RAG chunking pipeline for
# structured tabular data that would otherwise be fragmented and truncated.

# Column name keywords used to identify a field-mapping table
_FM_HEADER_KEYWORDS = {
    "source column", "sourcecolumn", "source column name",
    "oracle field", "oracle cloud field", "oracle cloud field name",
    "data type", "datatype",
    "transformation", "transform",
}

# Column name keywords used to identify known lookup sub-tables
_LOOKUP_TABLE_SIGNATURES = {
    "ethnicity": {"oracle ethnicity", "avature code", "code"},
    "user_status": {"assignment status", "avature user status"},
    "person_type": {"assignment status", "avature person type"},
    "role_group":  {"avature role", "avature group", "department name"},
}

# Requirement type header keywords
_REQ_HEADER_KEYWORDS = {
    "requirement type", "requirements type", "type",
    "description", "req type",
}


def _headers_match(headers: list[str], keywords: set) -> int:
    """Return number of header cells that fuzzy-match any keyword."""
    count = 0
    for h in headers:
        h_lower = h.lower().strip()
        if any(kw in h_lower for kw in keywords):
            count += 1
    return count


def _table_to_rows(table) -> tuple[list[str], list[list[str]]]:
    """Return (headers, data_rows) from a python-docx table."""
    if not table.rows:
        return [], []
    headers = [c.text.strip().replace("\n", " ") for c in table.rows[0].cells]
    data = []
    for row in table.rows[1:]:
        vals = [c.text.strip().replace("\n", " ") for c in row.cells]
        if any(v for v in vals):
            data.append(vals)
    return headers, data


def extract_structured_from_docx(data: bytes) -> dict:
    """
    Scan all tables in a .docx file and extract:
    - field_mapping_rows  (list of dicts, 14 columns)
    - lookup_tables       (dict keyed by lookup name)
    - requirements_rows   (list of dicts with num/type/description)
    Returns a dict; empty if nothing detected.
    """
    result: dict = {}
    try:
        doc = python_docx.Document(io.BytesIO(data))
    except Exception as e:
        log.warning(f"extract_structured_from_docx failed: {e}")
        return result

    for table in doc.tables:
        headers, rows = _table_to_rows(table)
        if not headers:
            continue
        h_lower = [h.lower() for h in headers]

        # ── Field Mapping Table (Section 3) ──────────────────────────────
        fm_score = _headers_match(h_lower, _FM_HEADER_KEYWORDS)
        if fm_score >= 2 and len(headers) >= 6:
            fm_rows = []
            # Map column indices by keyword
            def col(kws):
                for i, h in enumerate(h_lower):
                    if any(kw in h for kw in kws):
                        return i
                return None

            idx_linetype   = col({"line type"})
            idx_rectype    = col({"record type"})
            idx_posstart   = col({"position start", "pos start"})
            idx_posend     = col({"position end", "pos end"})
            idx_srctable   = col({"source table"})
            idx_srccol     = col({"source column"})
            idx_datatype   = col({"data type"})
            idx_maxlen     = col({"max length", "max len"})
            idx_required   = col({"required"})
            idx_orafield   = col({"oracle cloud field name", "oracle field name", "oracle field"})
            idx_oradesc    = col({"oracle cloud field description", "oracle field description", "oracle description"})
            idx_sample     = col({"sample data", "sample"})
            idx_transform  = col({"transformation", "transform"})
            idx_comments   = col({"comments", "comment"})

            def _get(row_vals, idx, default=""):
                if idx is not None and idx < len(row_vals):
                    return row_vals[idx] or default
                return default

            for r in rows:
                fm_rows.append({
                    "lineType":                  _get(r, idx_linetype, "Detail"),
                    "recordType":                _get(r, idx_rectype, "N/A"),
                    "positionStart":             _get(r, idx_posstart, "N/A"),
                    "positionEnd":               _get(r, idx_posend, "N/A"),
                    "sourceTable":               _get(r, idx_srctable, "N/A"),
                    "sourceColumnName":          _get(r, idx_srccol),
                    "dataType":                  _get(r, idx_datatype),
                    "maxLength":                 _get(r, idx_maxlen),
                    "required":                  _get(r, idx_required, "Yes"),
                    "oracleCloudFieldName":      _get(r, idx_orafield),
                    "oracleCloudFieldDescription": _get(r, idx_oradesc),
                    "sampleData":                _get(r, idx_sample),
                    "transformationRules":       _get(r, idx_transform),
                    "comments":                  _get(r, idx_comments),
                })

            if fm_rows:
                # Keep longest extraction if multiple candidates
                existing = result.get("field_mapping_rows", [])
                if len(fm_rows) > len(existing):
                    result["field_mapping_rows"] = fm_rows
            continue

        # ── Lookup Tables (Section 3.1) ───────────────────────────────────
        for lookup_key, sig_keywords in _LOOKUP_TABLE_SIGNATURES.items():
            sig_score = _headers_match(h_lower, sig_keywords)
            if sig_score >= 2:
                lookup_data = []
                for r in rows:
                    entry = {}
                    for i, h in enumerate(headers):
                        if i < len(r):
                            entry[h] = r[i]
                    if entry:
                        lookup_data.append(entry)
                if lookup_data:
                    lookups = result.setdefault("lookup_tables", {})
                    # Don't overwrite longer existing extraction
                    if lookup_key not in lookups or len(lookup_data) > len(lookups[lookup_key]["rows"]):
                        lookups[lookup_key] = {
                            "headers": headers,
                            "rows": lookup_data,
                        }
                break

        # ── Requirements Table (Section 2) ────────────────────────────────
        req_score = _headers_match(h_lower, _REQ_HEADER_KEYWORDS)
        # Must also have a description column and look like a requirements table
        has_desc = any("description" in h for h in h_lower)
        has_type = any("type" in h or "requirement" in h for h in h_lower)
        if req_score >= 2 and has_desc and has_type and len(headers) >= 2:
            req_rows = []
            def rcol(kws):
                for i, h in enumerate(h_lower):
                    if any(kw in h for kw in kws):
                        return i
                return None
            idx_num  = rcol({"#", "num", "no.", "number"})
            idx_type = rcol({"requirement type", "type"})
            idx_desc = rcol({"description"})

            def _rget(row_vals, idx, default=""):
                if idx is not None and idx < len(row_vals):
                    return row_vals[idx] or default
                return default

            for ri, r in enumerate(rows):
                num  = _rget(r, idx_num,  str(ri + 1))
                rtyp = _rget(r, idx_type, "")
                desc = _rget(r, idx_desc, "")
                if desc:  # skip blank rows
                    req_rows.append({"num": num, "type": rtyp, "description": desc})

            if req_rows:
                existing_req = result.get("requirements_rows", [])
                if len(req_rows) > len(existing_req):
                    result["requirements_rows"] = req_rows

    return result


def extract_structured_from_xlsx(data: bytes) -> dict:
    """
    Scan all sheets of an .xlsx for field mapping and requirements tables.
    Uses the same column-keyword detection logic as the docx extractor.
    """
    result: dict = {}
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as e:
        log.warning(f"extract_structured_from_xlsx failed: {e}")
        return result

    for ws in wb.worksheets:
        all_rows = list(ws.iter_rows(values_only=True))
        if len(all_rows) < 2:
            continue
        headers_raw = [str(v).strip() if v is not None else "" for v in all_rows[0]]
        h_lower = [h.lower() for h in headers_raw]

        def col(kws):
            for i, h in enumerate(h_lower):
                if any(kw in h for kw in kws):
                    return i
            return None

        def _get_x(row_vals, idx, default=""):
            if idx is not None and idx < len(row_vals):
                v = row_vals[idx]
                return str(v).strip() if v is not None else default
            return default

        # ── Field Mapping ─────────────────────────────────────────────────
        fm_score = _headers_match(h_lower, _FM_HEADER_KEYWORDS)
        if fm_score >= 2 and len(headers_raw) >= 6:
            idx_linetype  = col({"line type"})
            idx_rectype   = col({"record type"})
            idx_posstart  = col({"position start", "pos start"})
            idx_posend    = col({"position end", "pos end"})
            idx_srctable  = col({"source table"})
            idx_srccol    = col({"source column"})
            idx_datatype  = col({"data type"})
            idx_maxlen    = col({"max length", "max len"})
            idx_required  = col({"required"})
            idx_orafield  = col({"oracle cloud field name", "oracle field name", "oracle field"})
            idx_oradesc   = col({"oracle cloud field description", "oracle description"})
            idx_sample    = col({"sample data", "sample"})
            idx_transform = col({"transformation", "transform"})
            idx_comments  = col({"comments", "comment"})

            fm_rows = []
            for raw_row in all_rows[1:]:
                r = [str(v).strip() if v is not None else "" for v in raw_row]
                if not any(r):
                    continue
                fm_rows.append({
                    "lineType":                    _get_x(r, idx_linetype, "Detail"),
                    "recordType":                  _get_x(r, idx_rectype, "N/A"),
                    "positionStart":               _get_x(r, idx_posstart, "N/A"),
                    "positionEnd":                 _get_x(r, idx_posend, "N/A"),
                    "sourceTable":                 _get_x(r, idx_srctable, "N/A"),
                    "sourceColumnName":            _get_x(r, idx_srccol),
                    "dataType":                    _get_x(r, idx_datatype),
                    "maxLength":                   _get_x(r, idx_maxlen),
                    "required":                    _get_x(r, idx_required, "Yes"),
                    "oracleCloudFieldName":        _get_x(r, idx_orafield),
                    "oracleCloudFieldDescription": _get_x(r, idx_oradesc),
                    "sampleData":                  _get_x(r, idx_sample),
                    "transformationRules":         _get_x(r, idx_transform),
                    "comments":                    _get_x(r, idx_comments),
                })
            if fm_rows:
                existing = result.get("field_mapping_rows", [])
                if len(fm_rows) > len(existing):
                    result["field_mapping_rows"] = fm_rows

        # ── Requirements ──────────────────────────────────────────────────
        req_score = _headers_match(h_lower, _REQ_HEADER_KEYWORDS)
        has_desc = any("description" in h for h in h_lower)
        has_type = any("type" in h or "requirement" in h for h in h_lower)
        if req_score >= 2 and has_desc and has_type:
            idx_num  = col({"#", "num", "no.", "number"})
            idx_type = col({"requirement type", "type"})
            idx_desc = col({"description"})
            req_rows = []
            for ri, raw_row in enumerate(all_rows[1:]):
                r = [str(v).strip() if v is not None else "" for v in raw_row]
                if not any(r):
                    continue
                desc = _get_x(r, idx_desc, "")
                if desc:
                    req_rows.append({
                        "num":  _get_x(r, idx_num, str(ri + 1)),
                        "type": _get_x(r, idx_type, ""),
                        "description": desc,
                    })
            if req_rows:
                existing_req = result.get("requirements_rows", [])
                if len(req_rows) > len(existing_req):
                    result["requirements_rows"] = req_rows

    return result


def extract_structured_from_file(filename: str, data: bytes) -> dict:
    """Route to the appropriate structured extractor based on file type."""
    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        return extract_structured_from_docx(data)
    if ext in (".xlsx", ".xls"):
        return extract_structured_from_xlsx(data)
    return {}


def merge_structured(existing: dict, new: dict) -> dict:
    """Merge new structured extraction into existing, keeping longest tables."""
    merged = dict(existing)
    # Field mapping: keep longest
    if "field_mapping_rows" in new:
        if len(new["field_mapping_rows"]) > len(merged.get("field_mapping_rows", [])):
            merged["field_mapping_rows"] = new["field_mapping_rows"]
    # Lookups: merge per-key
    if "lookup_tables" in new:
        existing_lookups = merged.setdefault("lookup_tables", {})
        for k, v in new["lookup_tables"].items():
            if k not in existing_lookups or len(v["rows"]) > len(existing_lookups[k]["rows"]):
                existing_lookups[k] = v
    # Requirements: keep longest
    if "requirements_rows" in new:
        if len(new["requirements_rows"]) > len(merged.get("requirements_rows", [])):
            merged["requirements_rows"] = new["requirements_rows"]
    return merged

# ═══════════════════════════════════════════════════════════════════════════
# CHUNKING
# ═══════════════════════════════════════════════════════════════════════════

def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    words = text.split()
    chunks, i = [], 0
    while i < len(words):
        chunk = " ".join(words[i : i + size])
        if chunk.strip():
            chunks.append(chunk)
        i += size - overlap
    return chunks

# ═══════════════════════════════════════════════════════════════════════════
# EMBEDDINGS
# ═══════════════════════════════════════════════════════════════════════════

async def embed_texts(texts: list[str]) -> list[list[float]]:
    all_embeddings = []
    for i in range(0, len(texts), 16):
        batch = texts[i : i + 16]
        resp = az_client.embeddings.create(
            model=EMBED_DEPLOYMENT,
            input=batch,
            dimensions=EMBED_DIMENSIONS,
        )
        all_embeddings.extend([e.embedding for e in resp.data])
    return all_embeddings

# ═══════════════════════════════════════════════════════════════════════════
# VECTOR STORE
# ═══════════════════════════════════════════════════════════════════════════

async def store_chunks(session_id: str, filename: str, chunks: list[str], embeddings: list[list[float]]):
    pool = await get_pool()
    async with pool.acquire() as conn:
        records = [
            (session_id, filename, idx, chunk, json.dumps(emb), json.dumps({"filename": filename}))
            for idx, (chunk, emb) in enumerate(zip(chunks, embeddings))
        ]
        await conn.executemany(
            """INSERT INTO document_chunks (session_id, filename, chunk_index, content, embedding, metadata)
               VALUES ($1, $2, $3, $4, $5::vector, $6::jsonb)""",
            records,
        )


async def semantic_search(session_id: str, query: str, k: int = TOP_K) -> list[dict]:
    query_emb = await embed_texts([query])
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT content, filename, chunk_index,
                      1 - (embedding <=> $1::vector) AS similarity
               FROM document_chunks
               WHERE session_id = $2
               ORDER BY embedding <=> $1::vector
               LIMIT $3""",
            json.dumps(query_emb[0]),
            session_id,
            k,
        )
    return [dict(r) for r in rows]


async def delete_session(session_id: str):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM document_chunks WHERE session_id = $1", session_id)
    _session_structured.pop(session_id, None)

# ═══════════════════════════════════════════════════════════════════════════
# AGENTIC GENERATION
# ═══════════════════════════════════════════════════════════════════════════

SECTION_QUERIES = {
    "idd_table":   "project team roles product owner business analyst IT lead KPMG technical lead developer version",
    "s1_overview": "integration overview purpose objective description summary",
    "s1_2":        "integration name data sent received target system vendor data flow direction outbound inbound",
    "s1_3":        "use case features functional requirements integration objective",
    "s2":          "requirements high level selection criteria business rules data scenarios error handling assumptions pre-requisites dependencies process steps",
    "s3":          "field mapping source column oracle field data type transformation rules sample data",
    "s5":          "unit test cases functional technical test scenario expected results",
    "s8_1":        "scheduler file name format delimiter compression archiving SFTP server folder path data volume SLA encryption email notification",
}

# Per-section retrieval depth overrides
SECTION_TOP_K = {
    "s2": TOP_K_LARGE,   # needs broad context to reconstruct all 20+ requirements
    "s3": TOP_K_LARGE,   # fallback only; direct extraction preferred
    "s5": TOP_K_LARGE,   # test cases span many scenarios
}

SECTION_PROMPTS = {
    "idd_table": """Extract team member names for these roles from the context.
Return ONLY valid JSON (no markdown):
{"productOwner":"","businessAnalyst":"","itLead":"","kpmgFunctionalLead":"","kpmgTechnicalLead":"","kpmgTechDeveloper":"","latestVersion":"v.1","changeDescription":"Initial version"}
Use "[TBD]" for any role not found in the context.""",

    "s1_overview": """Write a concise 2-3 sentence document description for the integration.
Start exactly with: "This document details the approach and steps required to..."
Return ONLY the plain text description, no JSON.""",

    "s1_2": """Extract integration details. Return ONLY valid JSON (no markdown):
{"integrationName":"","dataSentReceived":"","targetSystemVendor":"","dataFlowDirection":""}
Use the format 'Outbound from Oracle Cloud and Inbound to [target]' for data flow.""",

    "s1_3": """Generate use case table entries. Return ONLY valid JSON (no markdown):
{"useCases":[{"id":"1","type":"Use Case","description":""},{"id":"1.1","type":"Feature","description":""}]}""",

    "s2": """You are extracting requirements for a KPMG Integration Design Document.
Extract EVERY requirement found in the context. Do NOT truncate, summarise, or stop early.
Cover ALL of these categories — include every item you find:
  A. High Level Requirements  — broad objectives and integration scope
  B. Selection Criteria       — data inclusion/exclusion and filtering rules
  D. Data Scenarios           — happy-path and exception scenarios (employee hire, termination, rehire, name change, address change, supervisor change, LOA, return from LOA, duplicate handling, etc.)
  E. Error Handling           — notification approach, API failure handling
  F. Assumptions              — scoping assumptions (e.g. legal employers, role uniqueness)
  G. Pre-requisites / Dependencies — required system configurations
  H. Process Steps            — sequential workflow steps from trigger to notification

Return ONLY a valid JSON array (no markdown). Each element must have exactly these keys:
[{"num":"1","type":"A. High Level Requirements","description":"..."}]

Generate at least 20 items. If the context contains more, include ALL of them — never cut short.
Preserve exact wording from the context where available.""",

    "s3": """Extract EVERY field mapping row from the context.
Do NOT truncate. Include ALL rows present in the source material.
Return ONLY a valid JSON array (no markdown):
[{"lineType":"Detail","recordType":"N/A","positionStart":"N/A","positionEnd":"N/A","sourceTable":"N/A","sourceColumnName":"","dataType":"","maxLength":"","required":"Yes","oracleCloudFieldName":"","oracleCloudFieldDescription":"","sampleData":"","transformationRules":"","comments":""}]

Rules:
- Include every column/field you find — do not stop at 8 or 10 rows.
- Preserve exact source column names, Oracle field names, data types, and transformation rules from context.
- For fields not explicitly stated, use "N/A" or leave blank.
- Never invent field names or transformation logic not present in the context.""",

    "s5": """Generate unit test cases (both Functional and Technical types).
Return ONLY valid JSON array (no markdown):
[{"id":"TC#1","type":"Functional","scenario":"","scenarioDescription":"","expectedResults":""}]
Generate at least 10 test cases covering all major data scenarios found in context.""",

    "s8_1": """Extract non-functional requirements. Return ONLY valid JSON (no markdown):
{"scheduler":"","fileName":"","fileFormat":"","fileDelimiter":"","fileCompression":"","archiving":"","dataPurging":"","fileTransferType":"","sftpServer":"","sftpFolderPath":"","apiBasedInvocation":"","dataVolume":"","slaForTargetSystem":"","restart":"","dataEncryptionSecurity":"","emailNotificationOnSuccess":"","emailNotificationOnFailure":"","essJobName":"N/A","jiraCreationOnError":""}
Use "[TBD]" for fields not found.""",
}


async def generate_section(
    section_id: str,
    session_id: str,
    integration_name: str,
    target_system: str,
) -> Any:
    # ── Section 3: use structured extraction if available ─────────────────
    if section_id == "s3":
        structured = _session_structured.get(session_id, {})
        fm_rows = structured.get("field_mapping_rows")
        if fm_rows:
            log.info(f"s3: using {len(fm_rows)} directly-extracted field mapping rows")
            return fm_rows
        else:
            log.warning("s3: no structured extraction found — falling back to RAG")

    # ── Section 2: use structured extraction if available ─────────────────
    if section_id == "s2":
        structured = _session_structured.get(session_id, {})
        req_rows = structured.get("requirements_rows")
        if req_rows:
            log.info(f"s2: using {len(req_rows)} directly-extracted requirements rows")
            return req_rows
        else:
            log.info("s2: no direct requirements found — using enhanced RAG")

    # ── All other sections: RAG → GPT-4o ─────────────────────────────────
    top_k = SECTION_TOP_K.get(section_id, TOP_K)
    query = SECTION_QUERIES.get(section_id, integration_name)
    prompt_template = SECTION_PROMPTS.get(section_id, "Generate content for this IDD section.")

    chunks = await semantic_search(session_id, f"{integration_name} {query}", k=top_k)
    context = "\n\n---\n\n".join(
        f"[From: {c['filename']} | similarity: {c['similarity']:.2f}]\n{c['content']}"
        for c in chunks
    )

    # Raise token budget for data-heavy sections
    max_tokens = 6000 if section_id in ("s2", "s3", "s5") else 3000

    system_prompt = f"""You are an expert Oracle Cloud Integration Design Document (IDD) specialist at KPMG.
Integration Name: {integration_name}
Target System: {target_system}

Extract information PRECISELY from the provided context.
If data is not found in context, use intelligent defaults or "[TBD]".
Never invent specific names, IDs, or technical details not present in context.
Always return EXACTLY the format requested — no extra keys, no markdown fences.
CRITICAL: For array responses, include ALL items — never truncate the list."""

    user_message = f"""Context from uploaded documents:
{context}

Task: {prompt_template}"""

    response = az_client.chat.completions.create(
        model=CHAT_DEPLOYMENT,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_message},
        ],
        temperature=0.1,
        max_tokens=max_tokens,
    )

    raw = response.choices[0].message.content.strip()

    if section_id != "s1_overview":
        try:
            clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
            return json.loads(clean)
        except json.JSONDecodeError:
            match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", raw)
            if match:
                try:
                    return json.loads(match.group(0))
                except Exception:
                    pass
            log.warning(f"JSON parse failed for {section_id}, returning raw text")
            return raw
    return raw

# ═══════════════════════════════════════════════════════════════════════════
# WORD DOCUMENT BUILDER
# ═══════════════════════════════════════════════════════════════════════════

# KPMG colour palette
C_KPMG_BLUE   = RGBColor(0x1F, 0x38, 0x64)
C_HEADER_BLUE = RGBColor(0x2E, 0x75, 0xB6)
C_LIGHT_BLUE  = RGBColor(0xBD, 0xD7, 0xEE)
C_ALT_ROW     = RGBColor(0xEB, 0xF3, 0xFB)
C_TABLE_HDR   = RGBColor(0x1F, 0x38, 0x64)
C_NOTE_BG     = RGBColor(0xFF, 0xF2, 0xCC)
C_NOTE_BORDER = RGBColor(0xFF, 0xC1, 0x07)
C_WHITE       = RGBColor(0xFF, 0xFF, 0xFF)
C_GRAY        = RGBColor(0x59, 0x59, 0x59)
C_LIGHT_GRAY  = RGBColor(0xF2, 0xF2, 0xF2)
C_LOOKUP_HDR  = RGBColor(0x2E, 0x75, 0xB6)  # sub-table headers (section 3.1)


def _set_cell_bg(cell, rgb: RGBColor):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    hex_color = f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _set_cell_borders(cell, color: str = "BDD7EE"):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    for existing in tcPr.findall(qn("w:tcBorders")):
        tcPr.remove(existing)
    tcBorders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        tcBorders.append(el)
    tcPr.insert(0, tcBorders)


def _cell_text(cell, text: str, bold=False, italic=False, font_size=10,
               color: RGBColor = None, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    para = cell.paragraphs[0]
    para.alignment = align
    run = para.add_run(str(text or ""))
    run.bold = bool(bold)
    run.italic = bool(italic)
    run.font.size = Pt(font_size)
    run.font.name = "Calibri"
    if color:
        run.font.color.rgb = color


def _add_header_row(table, headers: list[str], widths_cm: list[float],
                    bg_color: RGBColor = None):
    row = table.rows[0]
    bg = bg_color or C_TABLE_HDR
    for i, (hdr, w) in enumerate(zip(headers, widths_cm)):
        cell = row.cells[i]
        cell.width = Inches(w / 2.54)
        _set_cell_bg(cell, bg)
        border_hex = f"{bg[0]:02X}{bg[1]:02X}{bg[2]:02X}"
        _set_cell_borders(cell, border_hex)
        _cell_text(cell, hdr, bold=True, font_size=9, color=C_WHITE)


def _add_data_row(table, values: list[str], widths_cm: list[float], alt: bool = False):
    row = table.add_row()
    for i, (val, w) in enumerate(zip(values, widths_cm)):
        cell = row.cells[i]
        cell.width = Inches(w / 2.54)
        if alt:
            _set_cell_bg(cell, C_ALT_ROW)
        _set_cell_borders(cell)
        _cell_text(cell, val, font_size=9)
    return row


def _heading(doc: DocxDocument, text: str, level: int = 1):
    para = doc.add_paragraph()
    para.style = f"Heading {level}"
    run = para.add_run(text)
    run.font.name = "Calibri"
    run.font.bold = True
    if level == 1:
        run.font.size = Pt(14)
        run.font.color.rgb = C_KPMG_BLUE
        pPr = para._p.get_or_add_pPr()
        pBdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:color"), "2E75B6")
        pBdr.append(bottom)
        pPr.append(pBdr)
    else:
        run.font.size = Pt(12)
        run.font.color.rgb = C_HEADER_BLUE


def _note(doc: DocxDocument, text: str):
    para = doc.add_paragraph()
    pPr = para._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "12")
    left.set(qn("w:color"), "FFC107")
    pBdr.append(left)
    pPr.insert(0, pBdr)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), "FFF2CC")
    pPr.append(shd)
    run = para.add_run(f"ℹ  {text}")
    run.font.name = "Calibri"
    run.font.size = Pt(9)
    run.font.italic = True
    run.font.color.rgb = RGBColor(0x7F, 0x60, 0x00)


def _build_lookup_table(doc: DocxDocument, title: str, headers: list[str],
                         rows: list[dict], col_width: float = 5.0):
    """Render a Section 3.1 lookup/transformation sub-table."""
    sub = doc.add_paragraph()
    sub_run = sub.add_run(title)
    sub_run.bold = True
    sub_run.font.name = "Calibri"
    sub_run.font.size = Pt(10)
    sub_run.font.color.rgb = C_HEADER_BLUE

    n_cols = len(headers)
    # Distribute column widths: total usable page width ~19 cm in narrow margins
    total_w = min(n_cols * col_width, 19.0)
    w_each = total_w / n_cols
    widths = [w_each] * n_cols

    table = doc.add_table(rows=1, cols=n_cols)
    _add_header_row(table, headers, widths, bg_color=C_LOOKUP_HDR)
    for i, row_dict in enumerate(rows):
        row_vals = [str(row_dict.get(h, "")) for h in headers]
        _add_data_row(table, row_vals, widths, alt=i % 2 == 1)
    doc.add_paragraph()


# Friendly display names for the known lookup keys
_LOOKUP_DISPLAY = {
    "ethnicity":   "Ethnicity Mapping",
    "user_status": "Assignment Status → Avature User Status",
    "person_type": "Assignment Status → Avature Person Type",
    "role_group":  "Role / Group Mapping",
}

# Preferred display order
_LOOKUP_ORDER = ["ethnicity", "user_status", "person_type", "role_group"]


def build_word_document(data: dict, integration_name: str, target_system: str) -> bytes:
    doc = DocxDocument()

    # Page margins (narrow for wide tables)
    for section in doc.sections:
        section.top_margin    = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin   = Inches(0.75)
        section.right_margin  = Inches(0.75)

    # ── Title Block ───────────────────────────────────────────────────────
    title_para = doc.add_paragraph()
    title_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = title_para.add_run("KPMG  |  Integration Design Document")
    run.font.name  = "Calibri"
    run.font.size  = Pt(9)
    run.font.color.rgb = C_GRAY

    doc.add_paragraph()

    heading_para = doc.add_paragraph()
    run2 = heading_para.add_run(data.get("title") or f"Integration Design Document — {integration_name}")
    run2.font.name  = "Calibri"
    run2.font.size  = Pt(18)
    run2.font.bold  = True
    run2.font.color.rgb = C_KPMG_BLUE
    heading_para.paragraph_format.space_after = Pt(6)

    pPr = heading_para._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:color"), "1F3864")
    pBdr.append(bottom)
    pPr.append(pBdr)
    doc.add_paragraph()

    # ── IDD Table ─────────────────────────────────────────────────────────
    _heading(doc, "Change Log & Team")
    t = data.get("idd_table") or {}
    if not isinstance(t, dict):
        t = {}

    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    _add_header_row(table, ["Role", "Person"], [6.0, 12.0])
    fields = [
        ("Product Owner",        t.get("productOwner", "[TBD]")),
        ("Business Analyst",     t.get("businessAnalyst", "[TBD]")),
        ("IT Lead",              t.get("itLead", "[TBD]")),
        ("KPMG Functional Lead", t.get("kpmgFunctionalLead", "[TBD]")),
        ("KPMG Technical Lead",  t.get("kpmgTechnicalLead", "[TBD]")),
        ("KPMG Tech Developer",  t.get("kpmgTechDeveloper", "[TBD]")),
        ("Latest Version",       t.get("latestVersion", "v.1")),
        ("Change Description",   t.get("changeDescription", "Initial version")),
    ]
    for i, (role, person) in enumerate(fields):
        row = table.add_row()
        _set_cell_borders(row.cells[0])
        _set_cell_borders(row.cells[1])
        if i % 2 == 1:
            _set_cell_bg(row.cells[0], C_ALT_ROW)
            _set_cell_bg(row.cells[1], C_ALT_ROW)
        _cell_text(row.cells[0], role, bold=True, font_size=9)
        _cell_text(row.cells[1], person, font_size=9)
    doc.add_paragraph()

    # ── Section 1 ─────────────────────────────────────────────────────────
    _heading(doc, "1. Overview")

    overview = data.get("s1_overview")
    if overview and isinstance(overview, str):
        _heading(doc, "1.1 Document Description", 2)
        para = doc.add_paragraph(overview)
        para.runs[0].font.name = "Calibri"
        para.runs[0].font.size = Pt(10)

    _heading(doc, "1.2 Integration Details", 2)
    s12 = data.get("s1_2") or {}
    if not isinstance(s12, dict):
        s12 = {}
    t12 = doc.add_table(rows=1, cols=2)
    t12.alignment = WD_TABLE_ALIGNMENT.LEFT
    _add_header_row(t12, ["Field", "Value"], [6.0, 12.0])
    for i, (k, v) in enumerate([
        ("Integration Name",       s12.get("integrationName", integration_name)),
        ("Data Sent/Received",     s12.get("dataSentReceived", "[TBD]")),
        ("Target System / Vendor", s12.get("targetSystemVendor", target_system)),
        ("Data Flow Direction",    s12.get("dataFlowDirection", f"Outbound from Oracle Cloud and Inbound to {target_system}")),
    ]):
        row = t12.add_row()
        _set_cell_borders(row.cells[0])
        _set_cell_borders(row.cells[1])
        if i % 2 == 1:
            _set_cell_bg(row.cells[0], C_ALT_ROW)
            _set_cell_bg(row.cells[1], C_ALT_ROW)
        _cell_text(row.cells[0], k, bold=True, font_size=9)
        _cell_text(row.cells[1], v, font_size=9)
    doc.add_paragraph()

    s13 = data.get("s1_3") or {}
    if isinstance(s13, dict) and s13.get("useCases"):
        _heading(doc, "1.3 Use Case", 2)
        cases = s13["useCases"]
        t13 = doc.add_table(rows=1, cols=3)
        _add_header_row(t13, ["Use Case / Features", "#", "Description"], [4.5, 1.5, 12.0])
        for i, c in enumerate(cases):
            _add_data_row(t13, [c.get("type", ""), c.get("id", ""), c.get("description", "")],
                          [4.5, 1.5, 12.0], alt=i % 2 == 1)
        doc.add_paragraph()

    # ── Section 2: Requirements / Objectives ─────────────────────────────
    # Renders ALL rows — whether from direct extraction or RAG.
    # Requirement type column is colour-coded by category to match the
    # Integration_doc reference format.
    _heading(doc, "2. Requirements / Objectives")
    reqs = data.get("s2") or []
    if isinstance(reqs, list) and reqs:
        t2 = doc.add_table(rows=1, cols=3)
        _add_header_row(t2, ["#", "Requirement Type", "Description"], [1.0, 5.5, 11.5])

        # Track category groups for alternating shading within each group
        prev_type = None
        group_alt = False
        for i, r in enumerate(reqs):
            req_type = r.get("type", "") if isinstance(r, dict) else ""
            req_num  = str(r.get("num", i + 1)) if isinstance(r, dict) else str(i + 1)
            req_desc = r.get("description", "") if isinstance(r, dict) else str(r)

            # Toggle alt shading when requirement type group changes
            if req_type != prev_type:
                group_alt = not group_alt
                prev_type = req_type

            row = t2.add_row()
            for ci, (val, w) in enumerate(zip([req_num, req_type, req_desc],
                                               [1.0, 5.5, 11.5])):
                c = row.cells[ci]
                c.width = Inches(w / 2.54)
                if group_alt:
                    _set_cell_bg(c, C_ALT_ROW)
                _set_cell_borders(c)
                is_type = (ci == 1)
                _cell_text(c, val, bold=is_type, font_size=9,
                           color=C_HEADER_BLUE if is_type else None)
    else:
        _note(doc, "Requirements to be populated based on transcript and documentation.")
    doc.add_paragraph()

    # ── Section 3: Mapping ────────────────────────────────────────────────
    # Main field mapping table — all rows from structured extraction or RAG.
    # Section 3.1 — lookup/transformation sub-tables (if extracted).
    _heading(doc, "3. Mapping")
    mapping = data.get("s3") or []
    if isinstance(mapping, list) and mapping:
        headers3 = [
            "Line Type", "Record Type", "Pos Start", "Pos End", "Source Table",
            "Source Column", "Data Type", "Max Len", "Required",
            "Oracle Field", "Oracle Description", "Sample Data",
            "Transform Rules", "Comments",
        ]
        widths3 = [2.0, 2.0, 1.5, 1.5, 2.0, 2.5, 1.8, 1.5, 1.5,
                   2.5, 2.5, 2.0, 2.5, 2.0]
        t3 = doc.add_table(rows=1, cols=len(headers3))
        _add_header_row(t3, headers3, widths3)
        for i, r in enumerate(mapping):
            _add_data_row(t3, [
                r.get("lineType", ""),
                r.get("recordType", ""),
                r.get("positionStart", ""),
                r.get("positionEnd", ""),
                r.get("sourceTable", ""),
                r.get("sourceColumnName", ""),
                r.get("dataType", ""),
                r.get("maxLength", ""),
                r.get("required", ""),
                r.get("oracleCloudFieldName", ""),
                r.get("oracleCloudFieldDescription", ""),
                r.get("sampleData", ""),
                r.get("transformationRules", ""),
                r.get("comments", ""),
            ], widths3, alt=i % 2 == 1)
    else:
        _note(doc, "Field mapping to be completed. Upload source integration document to populate this section.")
    doc.add_paragraph()

    # ── Section 3.1: Mapping Tables (lookup/transformation sub-tables) ────
    lookup_tables = data.get("s3_lookups") or {}
    if lookup_tables:
        _heading(doc, "3.1 Mapping Tables", 2)
        doc.add_paragraph()

        # Render in preferred order, then any additional unknown keys
        rendered = set()
        render_order = _LOOKUP_ORDER + [k for k in lookup_tables if k not in _LOOKUP_ORDER]

        for key in render_order:
            if key not in lookup_tables:
                continue
            lt = lookup_tables[key]
            lt_headers = lt.get("headers", [])
            lt_rows    = lt.get("rows", [])
            if not lt_headers or not lt_rows:
                continue
            display_name = _LOOKUP_DISPLAY.get(key, key.replace("_", " ").title())

            # Auto-size: narrow tables get wider columns
            n_cols = len(lt_headers)
            col_w = min(6.5, max(3.5, 18.0 / n_cols))
            _build_lookup_table(doc, display_name, lt_headers, lt_rows, col_width=col_w)
            rendered.add(key)
    else:
        # No lookups extracted — render a placeholder under 3.1
        _heading(doc, "3.1 Mapping Tables", 2)
        _note(doc, "Upload source integration document containing lookup/transformation tables to auto-populate this section.")
        doc.add_paragraph()

    # ── Section 4 ─────────────────────────────────────────────────────────
    _heading(doc, "4. Sample File Layout")
    _note(doc, "User to upload sample file layout. Supported formats: CSV, Excel, JSON, XML, Fixed-Width.")
    doc.add_paragraph()

    # ── Section 5: Unit Test Cases ────────────────────────────────────────
    _heading(doc, "5. Unit Test Cases")
    tcs = data.get("s5") or []
    if isinstance(tcs, list) and tcs:
        t5 = doc.add_table(rows=1, cols=5)
        _add_header_row(t5,
                        ["Test Case", "Type", "Scenario", "Scenario Description", "Expected Results"],
                        [2.0, 2.5, 3.5, 6.0, 6.0])
        for i, tc in enumerate(tcs):
            tc_type = tc.get("type", "") if isinstance(tc, dict) else ""
            alt_color = C_ALT_ROW if tc_type == "Technical" else (C_LIGHT_GRAY if i % 2 == 1 else None)
            row = t5.add_row()
            for ci, (val, w) in enumerate(zip(
                [
                    tc.get("id", "") if isinstance(tc, dict) else "",
                    tc_type,
                    tc.get("scenario", "") if isinstance(tc, dict) else "",
                    tc.get("scenarioDescription", "") if isinstance(tc, dict) else "",
                    tc.get("expectedResults", "") if isinstance(tc, dict) else "",
                ],
                [2.0, 2.5, 3.5, 6.0, 6.0]
            )):
                cell = row.cells[ci]
                cell.width = Inches(w / 2.54)
                if alt_color:
                    _set_cell_bg(cell, alt_color)
                _set_cell_borders(cell)
                _cell_text(cell, val, bold=(ci == 0), font_size=9)
    doc.add_paragraph()
    utp_para = doc.add_paragraph()
    utp_run = utp_para.add_run("UTP Link: [Unit Testing Document — link to be provided]")
    utp_run.font.name   = "Calibri"
    utp_run.font.size   = Pt(9)
    utp_run.font.italic = True
    utp_run.font.color.rgb = C_GRAY
    doc.add_paragraph()

    # ── Section 6 & 7 ─────────────────────────────────────────────────────
    _heading(doc, "6. Process Diagram")
    _note(doc, "User to insert process flow diagram and accompanying process steps.")
    doc.add_paragraph()

    _heading(doc, "7. Pattern Diagram")
    _note(doc, "User to insert integration pattern diagram with accompanying flow steps, or state N/A if not applicable.")
    doc.add_paragraph()

    # ── Section 8 NFR ─────────────────────────────────────────────────────
    _heading(doc, "8. Non-Functional Requirements")
    _heading(doc, "8.1 Non-Functional Requirements List", 2)
    nfr = data.get("s8_1") or {}
    if isinstance(nfr, dict):
        t8 = doc.add_table(rows=1, cols=3)
        _add_header_row(t8, ["Non-Functional Requirement", "Details", "Comments"],
                        [6.0, 9.0, 4.0])
        nfr_fields = [
            ("Scheduler",                     nfr.get("scheduler")),
            ("File Name",                     nfr.get("fileName")),
            ("File Format",                   nfr.get("fileFormat")),
            ("File Delimiter",                nfr.get("fileDelimiter")),
            ("File Compression",              nfr.get("fileCompression")),
            ("Archiving",                     nfr.get("archiving")),
            ("Data Purging",                  nfr.get("dataPurging")),
            ("File Transfer Type",            nfr.get("fileTransferType")),
            ("SFTP Server",                   nfr.get("sftpServer")),
            ("SFTP Folder / Directory Path",  nfr.get("sftpFolderPath")),
            ("API Based Invocation",          nfr.get("apiBasedInvocation")),
            ("Data Volume",                   nfr.get("dataVolume")),
            ("SLA for Target System",         nfr.get("slaForTargetSystem")),
            ("Restart",                       nfr.get("restart")),
            ("Data Encryption / Security",    nfr.get("dataEncryptionSecurity")),
            ("Email Notification on Success", nfr.get("emailNotificationOnSuccess")),
            ("Email Notification on Failure", nfr.get("emailNotificationOnFailure")),
            ("ESS Job Name (if applicable)",  nfr.get("essJobName")),
            ("JIRA Creation on Error/Failure",nfr.get("jiraCreationOnError")),
        ]
        for i, (k, v) in enumerate(nfr_fields):
            row = t8.add_row()
            for ci, (val, w) in enumerate(zip([k, v or "[TBD]", ""], [6.0, 9.0, 4.0])):
                cell = row.cells[ci]
                cell.width = Inches(w / 2.54)
                if i % 2 == 1:
                    _set_cell_bg(cell, C_ALT_ROW)
                _set_cell_borders(cell)
                _cell_text(cell, val, bold=(ci == 0), font_size=9)
    doc.add_paragraph()

    _heading(doc, "8.2 Email Notification Detail", 2)
    t82 = doc.add_table(rows=1, cols=3)
    _add_header_row(t82, ["Scenario", "Email Section", "Details"], [3.5, 4.0, 10.5])
    for scenario, section, details in [
        ("On Error",   "Subject",       "[Integration Name] - Error Notification"),
        ("",           "To",            "[email@domain.com, email2@domain.com]"),
        ("",           "Body/Message",  "Instance ID, Integration ID, Name, Run DateTime, Parameters, Error Details, Log File Location"),
        ("On Success", "Subject",       "[Integration Name] - Success Notification"),
        ("",           "To",            "[email@domain.com, email2@domain.com]"),
        ("",           "Body/Message",  "Instance ID, Integration ID, Name, Run DateTime, Parameters, Log File Location"),
    ]:
        row = t82.add_row()
        bg = C_NOTE_BG if scenario == "On Error" else None
        for ci, (val, w) in enumerate(zip([scenario, section, details], [3.5, 4.0, 10.5])):
            cell = row.cells[ci]
            cell.width = Inches(w / 2.54)
            if bg:
                _set_cell_bg(cell, bg)
            _set_cell_borders(cell)
            _cell_text(cell, val, bold=(ci < 2 and val), font_size=9)
    doc.add_paragraph()

    # ── Section 9 Error Notification Matrix ──────────────────────────────
    _heading(doc, "9. Error Notification Matrix")
    error_scenarios = [
        "Blank File Error",
        "Missing Lookup Definition Error",
        "Lookup Value Validation",
        "COA Lookup Validation",
        "Validation and Transformation Errors (Missing Source Fields, Duplicate Data etc.)",
        "File Archive Permission Error",
        "Download File to ICS Error",
        "Read/List/Write File Error",
        "Write Property File Error",
        "Zip/Unzip File Creation Error",
        "FBDI File Preparation Error",
        "Download FBDI/HDL File Error",
        "Zip File Creation (FBDI/HDL + Property) Error",
        "ERP Service Call Error",
        "FBDI/HDL Archive Error",
        "REST API Invoke Downtime Error",
        "Cloud Data Validation Error",
    ]
    t9 = doc.add_table(rows=1, cols=5)
    _add_header_row(t9,
                    ["Error Scenario", "Notify Boundary System", "Notify IT Team",
                     "Notify Business Team", "Comments"],
                    [7.5, 3.0, 2.5, 3.0, 3.0])
    for i, s in enumerate(error_scenarios):
        _add_data_row(t9, [s, "Y / N", "Y / N", "Y / N", ""],
                      [7.5, 3.0, 2.5, 3.0, 3.0], alt=i % 2 == 1)
    doc.add_paragraph()

    # ── Remaining Sections (user input) ───────────────────────────────────
    for title, note in [
        ("10. Scheduling",          "User to input scheduling configuration details."),
        ("11. Tech Artifacts",      None),
        ("11.1 Technical Objects",  "User to input technical objects."),
        ("11.2 Lookup Parameters",  "User to input lookup parameters."),
        ("12. Migration Steps",     None),
        ("12.1 SFTP Folder Creation",
         "User to input SFTP folder creation steps, if applicable. Otherwise, state reason why not applicable."),
        ("12.2 Code Deployment",    "User to input code deployment steps or N/A if not applicable."),
        ("12.3 OIC Deployment",     "User to input OIC deployment steps."),
        ("13. Execution Steps",     "User to input execution steps."),
        ("14. Open & Closed Issues", None),
    ]:
        dot_count = title.count(".")
        lvl = 2 if dot_count >= 2 else 1
        _heading(doc, title, lvl)
        if note:
            _note(doc, note)
        doc.add_paragraph()

    # Open/Closed Issues table
    t14 = doc.add_table(rows=1, cols=6)
    _add_header_row(t14, ["#", "Status", "Date Opened", "Description", "Owner", "Resolution"],
                    [1.0, 2.5, 2.5, 6.0, 3.0, 4.0])
    row = t14.add_row()
    for ci in range(6):
        _set_cell_borders(row.cells[ci])
    _cell_text(row.cells[3], "No open issues at this time.", italic=True, font_size=9, color=C_GRAY)
    doc.add_paragraph()

    # ── Abbreviations ─────────────────────────────────────────────────────
    _heading(doc, "Abbreviations")
    abbrevs = [
        ("OIC",  "Oracle Integration Cloud"),
        ("HCM",  "Human Capital Management"),
        ("SFTP", "Secure File Transfer Protocol"),
        ("OCI",  "Oracle Cloud Infrastructure"),
        ("FBDI", "File Based Data Import"),
        ("HDL",  "HCM Data Loader"),
        ("API",  "Application Programming Interface"),
        ("IDD",  "Integration Design Document"),
        ("ERP",  "Enterprise Resource Planning"),
        ("RAG",  "Retrieval-Augmented Generation"),
    ]
    tab = doc.add_table(rows=1, cols=2)
    _add_header_row(tab, ["Abbreviation", "Description"], [4.0, 15.0])
    for i, (abbr, desc) in enumerate(abbrevs):
        _add_data_row(tab, [abbr, desc], [4.0, 15.0], alt=i % 2 == 1)

    # Serialise to bytes
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    raw_bytes = buf.read()
    return _fix_docx_xml(raw_bytes)


def _fix_docx_xml(docx_bytes: bytes) -> bytes:
    """Post-process the DOCX ZIP to fix XML element ordering issues."""
    in_buf  = io.BytesIO(docx_bytes)
    out_buf = io.BytesIO()

    with zipfile.ZipFile(in_buf, "r") as zin, zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")

                def fix_tcp(m):
                    inner = m.group(1)
                    bm = re.search(r"<w:tcBorders>.*?</w:tcBorders>", inner, re.DOTALL)
                    wm = re.search(r"<w:tcW[^/]*/>", inner)
                    if bm and wm:
                        cleaned = inner.replace(wm.group(0), "")
                        cleaned = cleaned.replace(bm.group(0), wm.group(0) + "\n        " + bm.group(0))
                        return f"<w:tcPr>{cleaned}</w:tcPr>"
                    return m.group(0)

                xml = re.sub(r"<w:tcPr>(.*?)</w:tcPr>", fix_tcp, xml, flags=re.DOTALL)
                xml = re.sub(r"\s*<w:pBdr>\s*<w:bottom[^/]*/>\s*</w:pBdr>", "", xml)
                data = xml.encode("utf-8")
            elif item.filename == "word/settings.xml":
                xml = data.decode("utf-8")
                xml = re.sub(
                    r'(<w:zoom)([^>]*?)(/?>)',
                    lambda m: m.group(0) if 'w:percent' in m.group(0)
                              else m.group(1) + ' w:percent="100"' + m.group(2) + m.group(3),
                    xml,
                )
                data = xml.encode("utf-8")
            zout.writestr(item, data)

    out_buf.seek(0)
    return out_buf.read()

# ═══════════════════════════════════════════════════════════════════════════
# FASTAPI APP
# ═══════════════════════════════════════════════════════════════════════════

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    if _pool:
        await _pool.close()


app = FastAPI(title="IDD RAG Agent", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_jobs: dict[str, dict] = {}


class GenerateRequest(BaseModel):
    session_id: str
    integration_name: str
    target_system: str
    enabled_sections: list[str] = list(SECTION_QUERIES.keys())


# ── Upload endpoint ────────────────────────────────────────────────────────
@app.post("/upload")
async def upload_documents(
    session_id: str = Form(...),
    files: list[UploadFile] = File(...),
):
    """
    For each uploaded file:
    1. Parse text → chunk → embed → store in pgvector  (RAG pipeline)
    2. Run structured extraction pass → cache in _session_structured
       This gives /generate direct access to all field mapping rows,
       lookup tables, and requirements rows without token-budget constraints.
    """
    results = []
    for file in files:
        file_data = await file.read()
        try:
            # ── RAG pipeline ────────────────────────────────────────────
            text = parse_document(file.filename, file_data)
            chunks = chunk_text(text)
            embeddings = await embed_texts(chunks)
            await store_chunks(session_id, file.filename, chunks, embeddings)

            # ── Structured extraction pipeline ───────────────────────────
            structured = extract_structured_from_file(file.filename, file_data)
            if structured:
                existing = _session_structured.get(session_id, {})
                _session_structured[session_id] = merge_structured(existing, structured)
                log.info(
                    f"Structured extraction from {file.filename}: "
                    f"fm_rows={len(structured.get('field_mapping_rows', []))}, "
                    f"lookups={list(structured.get('lookup_tables', {}).keys())}, "
                    f"req_rows={len(structured.get('requirements_rows', []))}"
                )

            results.append({
                "filename": file.filename,
                "chunks": len(chunks),
                "field_mapping_rows": len(structured.get("field_mapping_rows", [])),
                "lookup_tables": list(structured.get("lookup_tables", {}).keys()),
                "requirements_rows": len(structured.get("requirements_rows", [])),
                "status": "ok",
            })
            log.info(f"Ingested {file.filename}: {len(chunks)} chunks")

        except Exception as e:
            log.error(f"Failed to ingest {file.filename}: {e}")
            results.append({"filename": file.filename, "status": "error", "error": str(e)})

    return {"session_id": session_id, "results": results}


# ── Generate IDD with SSE streaming ───────────────────────────────────────
@app.post("/generate")
async def generate_idd(req: GenerateRequest):
    async def event_stream() -> AsyncGenerator[str, None]:
        def emit(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        yield emit("start", {"message": "IDD generation started", "session_id": req.session_id})

        all_data: dict[str, Any] = {}
        sections = [s for s in SECTION_QUERIES if s in req.enabled_sections]

        # Title
        yield emit("progress", {"step": "title", "label": "Generating title...", "pct": 5})
        all_data["title"] = f"Integration Design Document — {req.integration_name}"

        label_map = {
            "idd_table":   "Extracting team roster...",
            "s1_overview": "Writing document description...",
            "s1_2":        "Extracting integration details...",
            "s1_3":        "Generating use cases...",
            "s2":          "Generating requirements...",
            "s3":          "Building field mapping...",
            "s5":          "Generating test cases...",
            "s8_1":        "Extracting non-functional requirements...",
        }

        for i, section_id in enumerate(sections):
            pct = 10 + int((i / len(sections)) * 78)
            yield emit("progress", {
                "step":  section_id,
                "label": label_map.get(section_id, f"Generating {section_id}..."),
                "pct":   pct,
            })
            try:
                result = await generate_section(
                    section_id, req.session_id,
                    req.integration_name, req.target_system,
                )
                all_data[section_id] = result
                yield emit("section_done", {"section": section_id, "pct": pct + 5})
            except Exception as e:
                log.error(f"Section {section_id} failed: {e}")
                yield emit("section_error", {"section": section_id, "error": str(e)})
                all_data[section_id] = None

        # Attach lookup tables to all_data for the docx builder
        structured = _session_structured.get(req.session_id, {})
        all_data["s3_lookups"] = structured.get("lookup_tables", {})

        yield emit("progress", {"step": "docx", "label": "Building Word document...", "pct": 92})
        try:
            docx_bytes = build_word_document(all_data, req.integration_name, req.target_system)
            doc_b64 = base64.b64encode(docx_bytes).decode()
            yield emit("complete", {
                "pct": 100,
                "message": "IDD generated successfully",
                "doc_b64": doc_b64,
                "filename": f"IDD_{req.integration_name[:40].replace(' ', '_').replace('/', '_')}.docx",
            })
        except Exception as e:
            log.error(f"DOCX build failed: {e}")
            yield emit("error", {"message": f"Document build failed: {e}"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Session structured data endpoint (diagnostic) ─────────────────────────
@app.get("/session/{session_id}/structured")
async def get_session_structured(session_id: str):
    """Returns a summary of what structured data was extracted for this session."""
    s = _session_structured.get(session_id, {})
    return {
        "session_id": session_id,
        "field_mapping_rows": len(s.get("field_mapping_rows", [])),
        "lookup_tables": {k: len(v["rows"]) for k, v in s.get("lookup_tables", {}).items()},
        "requirements_rows": len(s.get("requirements_rows", [])),
    }


# ── Delete session data ────────────────────────────────────────────────────
@app.delete("/session/{session_id}")
async def delete_session_endpoint(session_id: str):
    await delete_session(session_id)
    return {"message": f"Session {session_id} deleted"}


# ── Health check ───────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "version": "2.0.0", "timestamp": time.time()}
