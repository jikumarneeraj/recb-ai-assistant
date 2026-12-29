import difflib
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config import DATA_DIR, ENABLE_GEMINI_EMBEDDINGS, GEMINI_API_KEY, GEMINI_EMBED_MODEL, KB_DIR

try:
    from google import genai
except ImportError:
    genai = None


@dataclass
class Chunk:
    chunk_id: str
    source_file: str
    source_label: str
    folder_group: str
    priority: float
    sessions: List[str]
    text: str


FALLBACK_CONTACTS = [
    (
        ["fee", "fees", "tuition", "payment", "refund", "caution", "receipt", "dd", "account", "challan"],
        "Accounts / Fee Counter",
        "account.office@recb.ac.in",
        "For fee structure verification, fee receipts, caution money refunds, or payment queries, please contact the Accounts Office.",
    ),
    (
        ["admission", "counseling", "counselling", "uptac", "jee", "cuet", "seat", "lateral", "reporting", "bonafide", "tc", "migration", "character", "no dues", "no-dues"],
        "Admission Cell / Dean Office",
        "dean.office@recb.ac.in, deanacademic@recb.ac.in",
        "For admissions, document verification, Bonafide certificates, TC/Migration, or No-Dues processing, please contact the Dean Office.",
    ),
    (
        ["exam", "result", "back", "carry", "admit", "marksheet", "ufm", "grace", "scrutiny", "challenge", "coe", "ct", "sessional"],
        "Examination Cell",
        "coe@recb.ac.in",
        "For examination schedules, results, back papers, scrutiny, or marksheets, please contact the Examination Cell.",
    ),
    (
        ["scholarship", "up scholarship", "fee waiver", "reimbursement"],
        "Scholarship Nodal Officer (Dean Office, 1st Floor)",
        "scholarshipcell@recb.ac.in",
        "For scholarship form verification, status updates, or deadlines, please contact the Scholarship Cell at the Dean Office (1st Floor).",
    ),
    (
        ["hostel", "mess", "warden", "room", "allotment", "bh2", "bh3", "bh4", "gh", "girls hostel", "boys hostel", "dsw"],
        "Hostel & DSW Office",
        "dsw@recb.ac.in (Boys: warden.bh1@recb.ac.in, warden.bh2@recb.ac.in, warden.bh3@recb.ac.in, warden.bh4@recb.ac.in | Girls: warden.gh@recb.ac.in)",
        "For hostel room allotment, mess matters, or warden assistance, please contact the DSW Office or the respective Hostel Warden.",
    ),
    (
        ["placement", "internship", "tpo", "job", "company", "recruiter", "package", "noc"],
        "Training & Placement Cell (TPO)",
        "tpo@recb.ac.in",
        "For campus placements, recruitment drives, or internship NOCs, please contact the Training & Placement Cell.",
    ),
    (
        ["library", "book", "issue", "fine", "nptel", "journal"],
        "Central Library (9:00 AM – 5:00 PM)",
        "centrallibrary@recb.ac.in",
        "For book issuance, returns, or library fine policies, please contact the Central Library.",
    ),
    (
        ["it ", "information technology", "bcs", "bit"],
        "HOD, Information Technology (1st Floor)",
        "hod.it@recb.ac.in (Dr. Ishan Bhardwaj)",
        "For academic queries related to the IT Department, please contact the Head of Department (IT).",
    ),
    (
        ["ee ", "electrical", "bee"],
        "HOD, Electrical Engineering (2nd Floor)",
        "hod.ee@recb.ac.in (Dr. Archana Sharma)",
        "For academic queries related to the Electrical Engineering Department, please contact the Head of Department (EE).",
    ),
    (
        ["ce ", "civil", "bce"],
        "HOD, Civil Engineering (Ground Floor)",
        "hod.ce@recb.ac.in (Mrs. Shagun Pandey)",
        "For academic queries related to the Civil Engineering Department, please contact the Head of Department (CE).",
    ),
    (
        ["ash", "applied science", "first year", "1st year", "physics", "chemistry", "maths"],
        "HOD, Applied Science & Humanities (3rd Floor)",
        "hod.ash@recb.ac.in (Dr. Hemaunt Kumar)",
        "For 1st Year or Applied Science & Humanities queries, please contact the Head of Department (ASH).",
    ),
    (
        ["ragging", "anti-ragging", "antiragging", "harassment", "bully", "proctor"],
        "Anti-Ragging Cell",
        "antiraggingrecb@recb.ac.in",
        "For any ragging complaints, safety concerns, or anti-ragging support, please contact the Anti-Ragging Cell immediately.",
    ),
    (
        ["grievance", "complaint", "complaints", "redressal", "issue"],
        "Grievance Redressal Cell",
        "grievancecell@recb.ac.in",
        "For student grievances or formal complaints, please contact the Grievance Cell.",
    ),
    (
        ["sc/st", "scst", "sc st"],
        "SC/ST Cell",
        "scstcell@recb.ac.in",
        "For SC/ST Cell support or welfare queries, please contact the SC/ST Cell.",
    ),
    (
        ["startup", "incubation", "entrepreneur"],
        "Startup / Incubation Cell",
        "incubation@recb.ac.in (Dr. Ishan Bhardwaj)",
        "For startup mentoring, innovation, or incubation support, please contact the Incubation Cell.",
    ),
]


def get_smart_fallback_response(query: str) -> str:
    q = f" {query.lower()} "
    matched = []
    for keywords, office, email, note in FALLBACK_CONTACTS:
        if any(k in q for k in keywords):
            matched.append((office, email, note))

    lines = [
        "I do not have a **100% verified answer** to this question in my current college records. To ensure accuracy, please contact the relevant college office directly:\n"
    ]
    if matched:
        for office, email, note in matched[:2]:
            lines.append(f"- **{office}**")
            lines.append(f"  - Email: `{email}`")
            lines.append(f"  - Details: {note}")
    else:
        lines.append("- **Registrar Office:** `registrar.office@recb.ac.in` / `registrar@recb.ac.in`")
        lines.append("- **Dean Office / Admission Cell:** `dean.office@recb.ac.in` / `deanacademic@recb.ac.in`")

    lines.append("\n**College Helpline:** `01345-221301` | **Official Website:** https://recb.ac.in")
    return "\n".join(lines)


QUERY_SYNONYMS = {
    "cricket": "sports club games",
    "football": "sports club games",
    "volleyball": "sports club games",
    "basketball": "sports club games",
    "badminton": "sports club games",
    "chess": "sports club games",
    "athletics": "sports club games",
    "sport": "sports club",
    "dance": "cultural club",
    "singing": "cultural club",
    "music": "cultural club",
    "coding": "tech hobby club",
    "hackathon": "tech hobby club",
    "debate": "literary club",
    "poetry": "literary club",
    "bus": "transport",
    "wifi": "wi-fi internet",
    "scholarship": "scholarship cell dean office",
    "bonafide": "dean office certificate",
    "timetable": "time-table schedule",
    "algorithm": "design and analysis of algorithm bcs503",
    "algorithms": "design and analysis of algorithm bcs503",
    "compiler": "compiler design bit052",
    "python": "python programming bcc302",
    "data structure": "data structure bcs301",
    "robotics": "robotics bee051",
    "control system": "control system bee502",
    "power system": "power system bee501 bee701",
    "fluid": "fluid mechanics bce303",
    "surveying": "surveying and geomatics bce302",
    "geotechnical": "geotechnical engg bce501",
    "physics": "applied physics aas101a aas101d aas151",
    "chemistry": "applied chemistry aas102d aas152d",
    "room": "room no classroom",
    "classroom": "room no",
    "fee": "fee structure tuition institute fee hostel maintenance mess charge",
    "fees": "fee structure tuition institute fee hostel maintenance mess charge",
    "academic": "institute fee tuition fee",
    "hostel": "hostel maintenance mess charge timings warden",
    "company": "companies placement recruiting partners",
    "companies": "company placement recruiting partners",
    "visited": "placement recruiting partners companies",
    "strength": "total intake seats class students",
    "students": "intake seats total capacity class",
    "ac": "air conditioning air-conditioned classroom",
    "air": "ac air conditioning classroom",
    "boys": "male boy student",
    "boy": "male boys student",
    "girls": "female girl student",
    "girl": "female girls student",
    "representative": "cr class representative",
    "representatives": "cr class representatives",
}


WORD_ABBREVIATIONS = {
    "cr": "class representative representatives",
    "crs": "class representative representatives",
    "ai": "artificial intelligence bcs701 bcs751",
    "iot": "internet of things bcs070",
    "dbms": "database management system bcs501",
    "daa": "design and analysis of algorithm bcs503",
    "coa": "computer organization and architecture bcs302",
    "uhv": "universal human values bve301",
    "ce": "civil engineering",
    "ee": "electrical engineering",
    "it": "information technology",
    "hod": "head of department",
    "tpo": "training placement cell",
    "ct": "class test",
}

PHRASE_SYNONYMS = {
    "final year": "year iv sem vii 4th year",
    "4th year": "year iv sem vii final year",
    "fourth year": "year iv sem vii final year",
    "3rd year": "year iii sem v",
    "third year": "year iii sem v",
    "2nd year": "year ii sem iii",
    "second year": "year ii sem iii",
    "1st year": "year i sem i",
    "first year": "year i sem i",
}


class HybridRAGEngine:
    def __init__(self) -> None:
        self.chunks: List[Chunk] = []
        self.vectorizer: Optional[TfidfVectorizer] = None
        self.tfidf_matrix = None
        self.char_vectorizer: Optional[TfidfVectorizer] = None
        self.char_matrix = None
        self.embeddings: Optional[np.ndarray] = None
        self.has_embeddings: bool = False
        self._genai_client = (
            genai.Client(api_key=GEMINI_API_KEY)
            if (genai is not None and GEMINI_API_KEY and not GEMINI_API_KEY.startswith("your_"))
            else None
        )
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.cache_path = DATA_DIR / "embeddings_cache.npz"
        self.reload_index()

    def _split_markdown(self, text: str, max_chars: int = 1600) -> List[str]:
        # Keep small/medium documents intact as 1 chunk so tables & summaries stay together
        if len(text.strip()) <= 3500:
            return [text.strip()]
        # Split on H2 headers first to keep tables and sections coherent
        sections = re.split(r"(?m)(?=^##\s+)", text.strip())
        result: List[str] = []
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            if len(sec) <= max_chars:
                result.append(sec)
            else:
                # Split large sections by H3 or double newline
                sub_parts = re.split(r"(?m)(?=^###\s+)|\n\n+", sec)
                buf = ""
                for part in sub_parts:
                    part = part.strip()
                    if not part:
                        continue
                    if len(buf) + len(part) + 2 <= max_chars:
                        buf = f"{buf}\n\n{part}".strip() if buf else part
                    else:
                        if buf:
                            result.append(buf)
                        if len(part) > max_chars:
                            # Hard line-based split for very large tables
                            lines = part.splitlines()
                            lbuf = ""
                            for ln in lines:
                                if len(lbuf) + len(ln) + 1 <= max_chars:
                                    lbuf = f"{lbuf}\n{ln}".strip() if lbuf else ln
                                else:
                                    if lbuf:
                                        result.append(lbuf)
                                    lbuf = ln
                            if lbuf:
                                result.append(lbuf)
                            buf = ""
                        else:
                            buf = part
                if buf:
                    result.append(buf)
        return result

    def _load_chunks_from_disk(self) -> List[Chunk]:
        groups = [
            ("uploaded_notices", 1.30),
            ("college_provided", 1.25),
            ("web_pages", 1.00),
            ("pdf_texts", 0.95),
        ]
        chunks: List[Chunk] = []
        for folder_name, priority in groups:
            folder = KB_DIR / folder_name
            if not folder.exists():
                continue
            for md_file in sorted(folder.glob("*.md")):
                try:
                    raw = md_file.read_text(encoding="utf-8", errors="ignore").strip()
                except Exception:
                    continue
                if len(raw) < 30:
                    continue
                # Extract title from first H1 if present
                m = re.match(r"^#\s+(.+)", raw)
                doc_title = m.group(1).strip() if m else md_file.stem
                rel_path = f"{folder_name}/{md_file.name}"
                parts = self._split_markdown(raw)
                # Extract academic sessions/years from filename + doc header
                header_sample = f"{md_file.name} {raw[:500]}"
                doc_sessions = self._extract_sessions(header_sample)
                for idx, part in enumerate(parts):
                    cid = hashlib.sha1(f"{rel_path}:{idx}:{part}".encode("utf-8")).hexdigest()[:16]
                    chunk_sessions = list(set(doc_sessions + self._extract_sessions(part)))
                    sess_label = ", ".join(chunk_sessions) if chunk_sessions else "Unspecified/General"
                    chunks.append(
                        Chunk(
                            chunk_id=cid,
                            source_file=rel_path,
                            source_label=doc_title,
                            folder_group=folder_name,
                            priority=priority,
                            sessions=chunk_sessions,
                            text=f"[Source: {doc_title} | File: {rel_path} | Session: {sess_label}]\n{part}",
                        )
                    )
        return chunks

    def _load_cached_embeddings(self) -> Dict[str, np.ndarray]:
        if not self.cache_path.exists():
            return {}
        try:
            data = np.load(self.cache_path, allow_pickle=False)
            keys = data["keys"]
            vecs = data["vecs"]
            return {str(k): vecs[i] for i, k in enumerate(keys)}
        except Exception:
            return {}

    def _save_cached_embeddings(self, cache: Dict[str, np.ndarray]) -> None:
        if not cache:
            return
        keys = np.array(list(cache.keys()))
        vecs = np.vstack([cache[k] for k in keys])
        np.savez_compressed(self.cache_path, keys=keys, vecs=vecs)

    def _sync_embeddings(self) -> None:
        if not ENABLE_GEMINI_EMBEDDINGS or self._genai_client is None or not self.chunks:
            self.embeddings = None
            self.has_embeddings = False
            return

        cache = self._load_cached_embeddings()
        missing = [c for c in self.chunks if c.chunk_id not in cache]
        if missing:
            batch_size = 80
            for i in range(0, len(missing), batch_size):
                batch = missing[i : i + batch_size]
                try:
                    resp = self._genai_client.models.embed_content(
                        model=GEMINI_EMBED_MODEL,
                        contents=[c.text for c in batch],
                    )
                    for c, emb in zip(batch, resp.embeddings):
                        cache[c.chunk_id] = np.array(emb.values, dtype=np.float32)
                    self._save_cached_embeddings(cache)
                except Exception as e:
                    print(f"[HybridRAG] Embedding batch {i} failed: {e}")
                    break

        if all(c.chunk_id in cache for c in self.chunks):
            try:
                mat = np.vstack([cache[c.chunk_id] for c in self.chunks])
                norms = np.linalg.norm(mat, axis=1, keepdims=True) + 1e-10
                self.embeddings = mat / norms
                self.has_embeddings = True
                return
            except Exception:
                pass

        self.embeddings = None
        self.has_embeddings = False

    def reload_index(self) -> Dict[str, int]:
        self.chunks = self._load_chunks_from_disk()
        if not self.chunks:
            self.vectorizer = None
            self.tfidf_matrix = None
            self.char_vectorizer = None
            self.char_matrix = None
            self.embeddings = None
            self.has_embeddings = False
            return {"total_chunks": 0, "total_docs": 0}

        texts = [c.text for c in self.chunks]
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            sublinear_tf=True,
        )
        self.tfidf_matrix = self.vectorizer.fit_transform(texts)
        self.char_vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
        )
        self.char_matrix = self.char_vectorizer.fit_transform(texts)
        self._sync_embeddings()
        unique_docs = len({c.source_file for c in self.chunks})
        return {"total_chunks": len(self.chunks), "total_docs": unique_docs}

    @staticmethod
    def _extract_sessions(text: str) -> List[str]:
        # Match academic sessions like 2026-27, 2025-26, 2024-25 and standalone years 2018-2030
        sessions = set()
        for m in re.findall(r"\b(20\d{2})\s*[-–]\s*(\d{2,4})\b", text):
            y1, y2 = m[0], m[1][-2:]
            sessions.add(f"{y1}-{y2}")
            sessions.add(y1)
        for y in re.findall(r"\b(20[1-3]\d)\b", text):
            sessions.add(y)
        return sorted(sessions)

    def _expand_query(self, query: str) -> str:
        ql = query.lower()
        extras = [v for k, v in QUERY_SYNONYMS.items() if k in ql]
        for phrase, exp in PHRASE_SYNONYMS.items():
            if phrase in ql:
                extras.append(exp)
        # Handle apostrophes like CR's -> cr
        normalized_ql = re.sub(r"'s\b", "", ql)
        words = re.findall(r"[a-z0-9]+", normalized_ql)
        syn_keys = list(QUERY_SYNONYMS.keys())
        for w in words:
            if w in WORD_ABBREVIATIONS:
                extras.append(WORD_ABBREVIATIONS[w])
            elif len(w) >= 4 and w not in QUERY_SYNONYMS:
                matches = difflib.get_close_matches(w, syn_keys, n=1, cutoff=0.78)
                if matches:
                    extras.append(QUERY_SYNONYMS[matches[0]])
        return f"{query} {' '.join(extras)}" if extras else query

    def retrieve(self, query: str, top_k: int = 6) -> Tuple[List[Tuple[Chunk, float]], float]:
        if not self.chunks or self.vectorizer is None or self.char_vectorizer is None:
            return [], 0.0

        expanded_query = self._expand_query(query)
        q_vec = self.vectorizer.transform([expanded_query])
        word_scores = cosine_similarity(q_vec, self.tfidf_matrix).flatten()

        q_char = self.char_vectorizer.transform([expanded_query])
        char_scores = cosine_similarity(q_char, self.char_matrix).flatten()

        tfidf_scores = 0.60 * word_scores + 0.40 * char_scores

        combined = tfidf_scores.copy()
        if self.has_embeddings and self.embeddings is not None and self._genai_client is not None:
            try:
                resp = self._genai_client.models.embed_content(
                    model=GEMINI_EMBED_MODEL,
                    contents=[query],
                )
                q_emb = np.array(resp.embeddings[0].values, dtype=np.float32)
                q_emb = q_emb / (np.linalg.norm(q_emb) + 1e-10)
                sem_scores = self.embeddings @ q_emb
                # Weighted hybrid: 65% semantic + 35% exact TF-IDF
                combined = 0.65 * sem_scores + 0.35 * tfidf_scores
            except Exception:
                pass

        # Apply freshness/verification priority + year/session-aware boost
        query_sessions = set(self._extract_sessions(query))
        multipliers = []
        for c in self.chunks:
            mult = c.priority
            if query_sessions:
                chunk_sess = set(c.sessions)
                if chunk_sess & query_sessions:
                    mult *= 1.65  # Strong boost for exact requested year/session
                elif chunk_sess:
                    mult *= 0.55  # Penalize conflicting year/session
                else:
                    mult *= 0.75  # Penalize undated/general pages when a specific year is asked
            else:
                # No specific year requested: gently prefer newest 2026-27 / uploaded notices
                if "2027-28" in c.sessions or "2027" in c.sessions:
                    mult *= 1.15
                elif "2026-27" in c.sessions or "2026" in c.sessions:
                    mult *= 1.10
            multipliers.append(mult)

        final_scores = combined * np.array(multipliers, dtype=np.float32)

        top_indices = np.argsort(final_scores)[::-1][:top_k]
        results = [(self.chunks[int(i)], float(final_scores[int(i)])) for i in top_indices]
        best_score = results[0][1] if results else 0.0
        return results, best_score

    def is_confident(self, best_score: float) -> bool:
        threshold = 0.38 if self.has_embeddings else 0.09
        return best_score >= threshold
