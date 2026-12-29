import csv
import hashlib
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

try:
    from PyPDF2 import PdfReader
except ImportError:
    PdfReader = None
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import (
    ADMIN_KEY,
    AGENTROUTER_API_KEY,
    ALLOWED_ORIGINS,
    DATA_DIR,
    GEMINI_API_KEY,
    GOOGLE_SHEET_WEBHOOK_URL,
    KB_DIR,
    UPLOADED_NOTICES_DIR,
)
from github_sync import (
    delete_file_from_github,
    is_github_configured,
    pull_uploaded_notices_from_github,
    sync_file_to_github,
)
from llm_client import LLMRouter
from rag_engine import HybridRAGEngine, get_smart_fallback_response

app = FastAPI(title="REC Bijnor High-Accuracy Chatbot API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "x-admin-key"],
)

_rate_lock = threading.Lock()
_rate_buckets: Dict[str, deque] = defaultdict(deque)


def _check_rate_limit(request: Request, bucket: str, max_requests: int, window_sec: int = 60) -> None:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else "unknown")
    key = f"{bucket}:{client_ip}"
    now = time.monotonic()
    with _rate_lock:
        dq = _rate_buckets[key]
        while dq and now - dq[0] > window_sec:
            dq.popleft()
        if len(dq) >= max_requests:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a minute and try again.",
            )
        dq.append(now)


def _require_admin(x_admin_key: Optional[str]) -> None:
    if not ADMIN_KEY:
        raise HTTPException(status_code=503, detail="Server ADMIN_KEY is not configured.")
    if not x_admin_key or not secrets.compare_digest(x_admin_key, ADMIN_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing Admin Key.")

pull_uploaded_notices_from_github(UPLOADED_NOTICES_DIR)
rag = HybridRAGEngine()
llm = LLMRouter()


class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, str]] = []


class ChatResponse(BaseModel):
    answer: str
    provider: str
    confidence: float
    sources: List[Dict[str, str]]


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "total_chunks": len(rag.chunks),
        "total_docs": len({c.source_file for c in rag.chunks}),
        "embeddings_enabled": rag.has_embeddings,
        "gemini_configured": bool(GEMINI_API_KEY and not GEMINI_API_KEY.startswith("your_")),
        "agentrouter_configured": bool(AGENTROUTER_API_KEY and not AGENTROUTER_API_KEY.startswith("your_")),
        "github_configured": is_github_configured(),
    }


@app.post("/api/reload-kb")
def reload_kb(x_admin_key: Optional[str] = Header(None)):
    _require_admin(x_admin_key)
    stats = rag.reload_index()
    return {"status": "reloaded", "kb_stats": stats}


GREETING_PATTERNS = {
    "hi", "hello", "hey", "hii", "hiii", "namaste", "good morning",
    "good afternoon", "good evening", "hola", "greetings",
}
THANKS_PATTERNS = {"thanks", "thank you", "thankyou", "thx", "ty"}
IDENTITY_PATTERNS = {"who are you", "what can you do", "help", "about you"}


def handle_conversational_intent(query: str) -> Optional[ChatResponse]:
    cleaned = re.sub(r"[^a-z0-9\s]", "", query.lower()).strip()
    if cleaned in GREETING_PATTERNS:
        return ChatResponse(
            answer=(
                "Hello! Welcome to the **Rajkiya Engineering College, Bijnor** Official AI Assistant.\n\n"
                "How can I help you today? You can ask me about:\n"
                "- **Admissions & Seat Matrix** (2026-27)\n"
                "- **Fee Structure & Scholarships**\n"
                "- **Academic Calendar & Class Timetables**\n"
                "- **Departments, HODs & Faculty Contacts**\n"
                "- **Hostel, Mess, Central Library & Campus Facilities**\n"
                "- **Placements, Clubs & Student Processes**"
            ),
            provider="greeting_handler",
            confidence=1.0,
            sources=[],
        )
    if cleaned in THANKS_PATTERNS:
        return ChatResponse(
            answer="You're welcome! Feel free to ask if you have any other questions about REC Bijnor.",
            provider="greeting_handler",
            confidence=1.0,
            sources=[],
        )
    if cleaned in IDENTITY_PATTERNS:
        return ChatResponse(
            answer=(
                "I am the official AI Assistant for **Rajkiya Engineering College, Bijnor** (AKTU College Code: 735). "
                "I answer questions strictly from verified college records and direct you to the appropriate college office whenever official confirmation is needed."
            ),
            provider="greeting_handler",
            confidence=1.0,
            sources=[],
        )
    return None


FOLLOWUP_MARKERS = {
    "his", "her", "their", "them", "they", "it", "its", "that", "this", "those",
    "unka", "unki", "unke", "uska", "uski", "iska", "iski", "what about", "how about", "and for",
}


def build_contextual_query(query: str, history: List[Dict[str, str]]) -> str:
    if not history:
        return query
    words = set(re.findall(r"[a-z]+", query.lower()))
    ql = query.lower()
    is_followup = len(query.split()) <= 7 or any(m in words or m in ql for m in FOLLOWUP_MARKERS)
    if not is_followup:
        return query
    prev_users = [m.get("content", "").strip() for m in history if m.get("role") == "user" and m.get("content", "").strip()]
    # Skip if the last item in history is already the exact current query
    if prev_users and prev_users[-1].lower() == query.lower():
        prev_users = prev_users[:-1]
    if not prev_users:
        return query
    return f"{query} ({prev_users[-1]})"


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest, request: Request):
    _check_rate_limit(request, "chat", max_requests=25, window_sec=60)
    query = req.message.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if len(query) > 2000:
        raise HTTPException(status_code=400, detail="Message is too long (max 2000 characters).")

    conv_reply = handle_conversational_intent(query)
    if conv_reply is not None:
        return conv_reply

    search_query = build_contextual_query(query, req.history)
    hits, best_score = rag.retrieve(search_query, top_k=12)

    # Confidence Gatekeeper: if retrieval match is weak, do NOT guess
    if not hits or not rag.is_confident(best_score):
        return ChatResponse(
            answer=get_smart_fallback_response(query),
            provider="verified_contact_fallback",
            confidence=round(best_score, 3),
            sources=[],
        )

    context_blocks = []
    seen_sources = []
    seen_files = set()
    for chunk, score in hits:
        context_blocks.append(chunk.text)
        if chunk.source_file not in seen_files:
            seen_files.add(chunk.source_file)
            seen_sources.append({
                "title": chunk.source_label,
                "file": chunk.source_file,
                "group": chunk.folder_group,
            })

    context_text = "\n\n---\n\n".join(context_blocks)

    try:
        answer, provider = llm.generate(query, context_text, req.history)
    except RuntimeError as e:
        # Graceful fallback even if API keys aren't set yet
        answer = (
            f"**Note:** LLM API keys are not configured (`{e}`).\n\n"
            + get_smart_fallback_response(query)
        )
        provider = "offline_fallback"

    return ChatResponse(
        answer=answer,
        provider=provider,
        confidence=round(best_score, 3),
        sources=seen_sources[:4],
    )


class FeedbackRequest(BaseModel):
    feedback_type: str  # "normal" or "wrong_answer"
    feedback_text: Optional[str] = ""
    question: Optional[str] = ""
    bot_response: Optional[str] = ""
    name: Optional[str] = ""
    email: Optional[str] = ""


def _safe_csv_cell(val: str) -> str:
    if val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, request: Request):
    _check_rate_limit(request, "feedback", max_requests=10, window_sec=60)
    ftype = req.feedback_type.strip().lower()
    if ftype not in {"normal", "wrong_answer"}:
        raise HTTPException(status_code=400, detail="Invalid feedback type.")

    ftext = (req.feedback_text or "").strip()[:4000]
    qtext = (req.question or "").strip()[:2000]
    rtext = (req.bot_response or "").strip()[:4000]

    if ftype == "normal" and not ftext:
        raise HTTPException(status_code=400, detail="Please enter your feedback.")
    if ftype == "wrong_answer" and (not qtext or not rtext):
        raise HTTPException(
            status_code=400,
            detail="Please provide both the question asked and the chatbot response.",
        )

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    name = (req.name or "").strip()[:120]
    email = (req.email or "").strip()[:160]

    # Save local CSV backup (neutralizing formula prefixes)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = DATA_DIR / "feedback_log.csv"
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["Timestamp", "Type", "Name", "Email", "Feedback", "Question", "Bot_Response"])
        writer.writerow([
            timestamp,
            ftype,
            _safe_csv_cell(name),
            _safe_csv_cell(email),
            _safe_csv_cell(ftext),
            _safe_csv_cell(qtext),
            _safe_csv_cell(rtext),
        ])

    sheet_synced = False
    if GOOGLE_SHEET_WEBHOOK_URL:
        try:
            resp = requests.post(
                GOOGLE_SHEET_WEBHOOK_URL,
                json={
                    "timestamp": timestamp,
                    "type": ftype,
                    "name": name,
                    "email": email,
                    "feedback": ftext,
                    "question": qtext,
                    "bot_response": rtext,
                },
                timeout=10,
            )
            sheet_synced = resp.status_code in (200, 201, 302)
        except Exception as e:
            print(f"[Feedback] Google Sheet webhook error: {e}")

    return {
        "status": "submitted",
        "sheet_synced": sheet_synced,
        "message": "Thank you! Your feedback has been recorded.",
    }


class ProposeFixRequest(BaseModel):
    instruction: str
    last_question: Optional[str] = ""
    last_answer: Optional[str] = ""


class ApplyFixItem(BaseModel):
    file: str
    proposed_content: str
    summary: Optional[str] = "Admin correction"


class ApplyFixRequest(BaseModel):
    changes: List[ApplyFixItem]


def _safe_kb_md_path(rel_path: str) -> Path:
    clean = rel_path.replace("\\", "/").strip("/")
    allowed_prefixes = ("uploaded_notices/", "college_provided/", "web_pages/")
    if not clean.startswith(allowed_prefixes) or ".." in clean or not clean.endswith(".md"):
        raise HTTPException(status_code=400, detail="Invalid knowledge base file path.")
    target = (KB_DIR / clean).resolve()
    if KB_DIR.resolve() not in target.parents or not target.exists():
        raise HTTPException(status_code=404, detail="Target knowledge base file not found.")
    return target


@app.post("/api/admin/propose-fix")
def propose_fix(req: ProposeFixRequest, x_admin_key: Optional[str] = Header(None)):
    _require_admin(x_admin_key)

    instruction = req.instruction.strip()
    if len(instruction) < 5:
        raise HTTPException(status_code=400, detail="Please enter a clear correction instruction.")

    search_query = f"{req.last_question or ''} {instruction}".strip()
    hits, _ = rag.retrieve(search_query, top_k=12)
    candidate_files = []
    seen = set()
    for chunk, _ in hits:
        if chunk.source_file not in seen and chunk.source_file.startswith(("uploaded_notices/", "college_provided/", "web_pages/")):
            seen.add(chunk.source_file)
            candidate_files.append(chunk.source_file)

    changes = []
    for rel_path in candidate_files[:8]:
        target = _safe_kb_md_path(rel_path)
        file_content = target.read_text(encoding="utf-8", errors="ignore")
        proposal = llm.propose_file_fix(
            instruction=instruction,
            rel_path=rel_path,
            file_content=file_content,
            last_question=req.last_question or "",
            last_answer=req.last_answer or "",
        )
        find_text = proposal.get("find_text", "")
        replace_text = proposal.get("replace_text", "")
        if proposal.get("action") == "update" and find_text and find_text in file_content:
            proposed_content = file_content.replace(find_text, replace_text)
            changes.append({
                "file": rel_path,
                "summary": proposal.get("summary", "Proposed update"),
                "old_snippet": find_text,
                "new_snippet": replace_text if replace_text else "(Deleted)",
                "proposed_content": proposed_content,
            })

    if changes:
        return {
            "status": "preview",
            "total_files": len(changes),
            "changes": changes,
        }

    raise HTTPException(
        status_code=404,
        detail="Could not locate the exact text to update in the knowledge base. Try specifying the notice/document name or use Manage / Edit.",
    )


@app.post("/api/admin/apply-fix")
def apply_fix(req: ApplyFixRequest, x_admin_key: Optional[str] = Header(None)):
    _require_admin(x_admin_key)

    if not req.changes:
        raise HTTPException(status_code=400, detail="No changes provided.")

    updated_files = []
    all_synced = True
    errors = []
    for item in req.changes:
        target = _safe_kb_md_path(item.file)
        new_content = item.proposed_content.strip()
        if len(new_content) < 15:
            raise HTTPException(status_code=400, detail=f"Proposed content for {item.file} is too short.")

        target.write_text(new_content + "\n", encoding="utf-8")
        clean_rel = item.file.replace("\\", "/").strip("/")
        synced, err = sync_file_to_github(
            f"recb_knowledge_base/{clean_rel}",
            new_content + "\n",
            f"Admin chat correction: {item.summary or clean_rel}",
        )
        if not synced:
            all_synced = False
            if err:
                errors.append(f"{clean_rel}: {err}")
        updated_files.append(clean_rel)

    stats = rag.reload_index()
    return {
        "status": "applied",
        "files": updated_files,
        "github_synced": all_synced,
        "github_error": "; ".join(errors),
        "kb_stats": stats,
    }


@app.get("/api/notices")
def list_uploaded_notices(x_admin_key: Optional[str] = Header(None)):
    _require_admin(x_admin_key)

    UPLOADED_NOTICES_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(UPLOADED_NOTICES_DIR.glob("*.md"), reverse=True)
    notices = []
    for f in files:
        first_line = f.read_text(encoding="utf-8", errors="ignore").splitlines()[0] if f.stat().st_size > 0 else f.stem
        notices.append({
            "filename": f.name,
            "title": first_line.lstrip("# ").strip(),
            "size_bytes": f.stat().st_size,
            "modified_at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
        })
    return {"notices": notices, "total_docs": len({c.source_file for c in rag.chunks})}


def _safe_notice_path(filename: str) -> Path:
    if not filename or Path(filename).name != filename or not filename.endswith(".md"):
        raise HTTPException(status_code=400, detail="Invalid notice filename.")
    target = UPLOADED_NOTICES_DIR / filename
    if not target.exists():
        raise HTTPException(status_code=404, detail="Notice not found.")
    return target


@app.get("/api/notices/{filename}")
def get_notice_content(filename: str, x_admin_key: Optional[str] = Header(None)):
    _require_admin(x_admin_key)

    target = _safe_notice_path(filename)
    content = target.read_text(encoding="utf-8", errors="ignore")
    first_line = content.splitlines()[0] if content else filename
    return {
        "filename": filename,
        "title": first_line.lstrip("# ").strip(),
        "content": content,
    }


class UpdateNoticeRequest(BaseModel):
    content: str


@app.put("/api/notices/{filename}")
def update_notice_content(
    filename: str,
    req: UpdateNoticeRequest,
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(x_admin_key)

    target = _safe_notice_path(filename)
    new_content = req.content.strip()
    if len(new_content) < 15:
        raise HTTPException(status_code=400, detail="Notice content is too short.")

    target.write_text(new_content + "\n", encoding="utf-8")
    github_synced, github_error = sync_file_to_github(
        f"recb_knowledge_base/uploaded_notices/{filename}",
        new_content + "\n",
        f"Edit notice via UI: {filename}",
    )
    stats = rag.reload_index()
    return {
        "status": "updated",
        "filename": filename,
        "github_synced": github_synced,
        "github_error": github_error,
        "kb_stats": stats,
    }


@app.delete("/api/notices/{filename}")
def delete_notice(
    filename: str,
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(x_admin_key)

    target = _safe_notice_path(filename)
    target.unlink()

    # Remove from manifest.json if present
    manifest_path = KB_DIR / "manifest.json"
    manifest_text = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            existing_list = [
                x for x in manifest.get("uploaded_notices", [])
                if x.get("file") != f"uploaded_notices/{filename}"
            ]
            manifest["uploaded_notices"] = existing_list
            manifest.setdefault("summary", {})["uploaded_notices_count"] = len(existing_list)
            manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False)
            manifest_path.write_text(manifest_text, encoding="utf-8")
        except Exception:
            pass

    github_deleted = delete_file_from_github(
        f"recb_knowledge_base/uploaded_notices/{filename}",
        f"Delete notice via UI: {filename}",
    )
    if github_deleted and manifest_text:
        sync_file_to_github(
            "recb_knowledge_base/manifest.json",
            manifest_text,
            f"Update manifest after deleting: {filename}",
        )

    stats = rag.reload_index()
    return {
        "status": "deleted",
        "filename": filename,
        "github_synced": github_deleted,
        "kb_stats": stats,
    }


class TextUploadRequest(BaseModel):
    title: str
    content: str
    category: str = "LinkedIn / Notice"
    session: Optional[str] = None
    source_url: Optional[str] = None


@app.post("/api/upload-text")
def upload_text_notice(
    req: TextUploadRequest,
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(x_admin_key)

    extracted_text = req.content.strip()
    if len(extracted_text) < 15:
        raise HTTPException(status_code=400, detail="Content is too short.")

    UPLOADED_NOTICES_DIR.mkdir(parents=True, exist_ok=True)
    notice_title = req.title.strip() or "LinkedIn Post"
    session_tag = (req.session or "").strip()
    norm_body = re.sub(r"\s+", " ", extracted_text.lower()).strip()
    content_hash = hashlib.sha256(norm_body.encode("utf-8")).hexdigest()[:16]

    for existing_md in UPLOADED_NOTICES_DIR.glob("*.md"):
        try:
            existing_raw = existing_md.read_text(encoding="utf-8", errors="ignore")
            if f"**Content-Hash:** `{content_hash}`" in existing_raw:
                return {
                    "status": "duplicate_skipped",
                    "file": f"uploaded_notices/{existing_md.name}",
                    "title": notice_title,
                    "kb_stats": {
                        "total_chunks": len(rag.chunks),
                        "total_docs": len({c.source_file for c in rag.chunks}),
                    },
                }
        except Exception:
            continue

    slug_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{notice_title}_{session_tag}".strip("_")).lower()
    md_filename = f"{slug_base}.md"
    md_path = UPLOADED_NOTICES_DIR / md_filename
    action = "updated" if md_path.exists() else "created"

    src_label = req.source_url.strip() if req.source_url else "Admin Text / LinkedIn Paste"
    session_line = f"- **Academic Session / Year:** {session_tag}\n" if session_tag else ""
    enriched_section = llm.enrich_uploaded_document(extracted_text, notice_title, req.category, session_tag)
    enriched_block = f"\n\n---\n\n## Structured Summary & Searchable Entities\n\n{enriched_section}" if enriched_section else ""

    md_content = (
        f"# {notice_title}\n"
        f"- **Source:** {src_label}\n"
        f"- **Category:** {req.category}\n"
        f"{session_line}"
        f"- **Content-Hash:** `{content_hash}`\n"
        f"- **Uploaded At:** {datetime.now().isoformat(timespec='seconds')}\n\n"
        f"---\n\n"
        f"{extracted_text}"
        f"{enriched_block}\n"
    )
    md_path.write_text(md_content, encoding="utf-8")
    github_synced, github_error = sync_file_to_github(
        f"recb_knowledge_base/uploaded_notices/{md_filename}",
        md_content,
        f"Add/update notice via UI: {notice_title}",
    )
    stats = rag.reload_index()
    return {
        "status": action,
        "github_synced": github_synced,
        "github_error": github_error,
        "file": f"uploaded_notices/{md_filename}",
        "title": notice_title,
        "chars_extracted": len(extracted_text),
        "kb_stats": stats,
    }


@app.post("/api/upload-notice")
async def upload_notice(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    category: Optional[str] = Form("Notice"),
    session: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    x_admin_key: Optional[str] = Header(None),
):
    _require_admin(x_admin_key)

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    ext = Path(file.filename).suffix.lower()
    image_exts = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    if ext not in {".pdf", ".md", ".txt", ".csv"} and ext not in image_exts:
        raise HTTPException(
            status_code=400,
            detail="Supported formats: .pdf, .png, .jpg, .jpeg, .webp, .md, .txt, .csv",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File size exceeds 15 MB limit.")

    UPLOADED_NOTICES_DIR.mkdir(parents=True, exist_ok=True)
    pdfs_dir = KB_DIR / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)

    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(file.filename).stem).strip("_") or "notice"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    notice_title = (title or Path(file.filename).stem).strip()
    ocr_used = False

    if ext in image_exts:
        try:
            extracted_text = llm.ocr_images([(raw_bytes, image_exts[ext])])
            ocr_used = True
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Image OCR failed: {e}")
    elif ext == ".pdf":
        saved_pdf = pdfs_dir / f"{timestamp}_{safe_stem}.pdf"
        saved_pdf.write_bytes(raw_bytes)
        pages = []
        if fitz is not None:
            doc = fitz.open(saved_pdf)
            for idx, page in enumerate(doc, start=1):
                ptxt = page.get_text("text").strip()
                if ptxt:
                    pages.append(f"### Page {idx}\n\n{ptxt}")
            extracted_text = "\n\n".join(pages).strip()
            # Automatic Vision OCR fallback for scanned PDFs
            if len(extracted_text) < 30:
                img_pages = []
                for idx in range(min(len(doc), 10)):
                    pix = doc[idx].get_pixmap(dpi=180)
                    img_pages.append((pix.tobytes("png"), "image/png"))
                doc.close()
                try:
                    extracted_text = llm.ocr_images(img_pages)
                    ocr_used = True
                except Exception as e:
                    raise HTTPException(status_code=500, detail=f"Scanned PDF OCR failed: {e}")
            else:
                doc.close()
        elif PdfReader is not None:
            reader = PdfReader(str(saved_pdf))
            for idx, page in enumerate(reader.pages, start=1):
                ptxt = (page.extract_text() or "").strip()
                if ptxt:
                    pages.append(f"### Page {idx}\n\n{ptxt}")
            extracted_text = "\n\n".join(pages).strip()
            if len(extracted_text) < 30:
                raise HTTPException(
                    status_code=422,
                    detail="Scanned PDF detected, but PyMuPDF (fitz) is needed to render pages for OCR. Run with python -m uvicorn.",
                )
        else:
            raise HTTPException(
                status_code=500,
                detail="PDF parser not installed. Run: pip install PyMuPDF",
            )
    else:
        extracted_text = raw_bytes.decode("utf-8", errors="ignore").strip()

    extra_note = (note or "").strip()
    if extra_note:
        extracted_text = f"## Admin Note / Additional Context\n\n{extra_note}\n\n---\n\n{extracted_text}"

    session_tag = (session or "").strip()
    norm_body = re.sub(r"\s+", " ", extracted_text.lower()).strip()
    content_hash = hashlib.sha256(norm_body.encode("utf-8")).hexdigest()[:16]

    # Content-based duplicate check across existing uploaded notices
    for existing_md in UPLOADED_NOTICES_DIR.glob("*.md"):
        try:
            existing_raw = existing_md.read_text(encoding="utf-8", errors="ignore")
            if f"**Content-Hash:** `{content_hash}`" in existing_raw:
                return {
                    "status": "duplicate_skipped",
                    "ocr_used": ocr_used,
                    "file": f"uploaded_notices/{existing_md.name}",
                    "title": notice_title,
                    "session": session_tag or None,
                    "chars_extracted": len(extracted_text),
                    "kb_stats": {
                        "total_chunks": len(rag.chunks),
                        "total_docs": len({c.source_file for c in rag.chunks}),
                    },
                }
            # Also compare body text for older files that predate Content-Hash
            parts = existing_raw.split("---\n\n", 1)
            if len(parts) > 1:
                old_body = parts[1].split("\n\n---\n\n## Structured Summary", 1)[0]
                if re.sub(r"\s+", " ", old_body.lower()).strip() == norm_body:
                    return {
                        "status": "duplicate_skipped",
                        "ocr_used": ocr_used,
                        "file": f"uploaded_notices/{existing_md.name}",
                        "title": notice_title,
                        "session": session_tag or None,
                        "chars_extracted": len(extracted_text),
                        "kb_stats": {
                            "total_chunks": len(rag.chunks),
                            "total_docs": len({c.source_file for c in rag.chunks}),
                        },
                    }
        except Exception:
            continue

    slug_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{notice_title}_{session_tag}".strip("_")).lower()
    md_filename = f"{slug_base}.md"
    md_path = UPLOADED_NOTICES_DIR / md_filename
    action = "updated" if md_path.exists() else "created"

    session_line = f"- **Academic Session / Year:** {session_tag}\n" if session_tag else ""
    enriched_section = llm.enrich_uploaded_document(extracted_text, notice_title, category or "Notice", session_tag)
    enriched_block = f"\n\n---\n\n## Structured Summary & Searchable Entities\n\n{enriched_section}" if enriched_section else ""

    md_content = (
        f"# {notice_title}\n"
        f"- **Source:** Uploaded Admin Notice ({file.filename})\n"
        f"- **Category:** {category}\n"
        f"{session_line}"
        f"- **Content-Hash:** `{content_hash}`\n"
        f"- **Uploaded At:** {datetime.now().isoformat(timespec='seconds')}\n\n"
        f"---\n\n"
        f"{extracted_text}"
        f"{enriched_block}\n"
    )
    md_path.write_text(md_content, encoding="utf-8")

    # Update manifest.json (replace entry if same file updated)
    manifest_path = KB_DIR / "manifest.json"
    manifest_text = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            existing_list = [
                x for x in manifest.get("uploaded_notices", [])
                if x.get("file") != f"uploaded_notices/{md_filename}"
            ]
            existing_list.append({
                "file": f"uploaded_notices/{md_filename}",
                "title": notice_title,
                "category": category,
                "session": session_tag or None,
                "uploaded_at": datetime.now().isoformat(timespec="seconds"),
            })
            manifest["uploaded_notices"] = existing_list
            manifest.setdefault("summary", {})["uploaded_notices_count"] = len(existing_list)
            manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False)
            manifest_path.write_text(manifest_text, encoding="utf-8")
        except Exception:
            pass

    github_synced, github_error = sync_file_to_github(
        f"recb_knowledge_base/uploaded_notices/{md_filename}",
        md_content,
        f"Add/update notice via UI: {notice_title}",
    )
    if github_synced and manifest_text:
        sync_file_to_github(
            "recb_knowledge_base/manifest.json",
            manifest_text,
            f"Update manifest for notice: {notice_title}",
        )

    stats = rag.reload_index()
    return {
        "status": action,
        "ocr_used": ocr_used,
        "github_synced": github_synced,
        "github_error": github_error,
        "file": f"uploaded_notices/{md_filename}",
        "title": notice_title,
        "session": session_tag or None,
        "chars_extracted": len(extracted_text),
        "kb_stats": stats,
    }


FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
