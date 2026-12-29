import json
import time
from typing import Dict, List, Tuple

from openai import OpenAI

from config import (
    AGENTROUTER_API_KEY,
    AGENTROUTER_BASE_URL,
    AGENTROUTER_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)
from tools import calculate_expression, calculate_statistics

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

SYSTEM_PROMPT = """You are the official, high-accuracy AI Assistant for Rajkiya Engineering College, Bijnor (REC Bijnor, AKTU College Code: 735).

STRICT ACCURACY & ZERO-HALLUCINATION RULES:
1. Answer ONLY using the facts explicitly present in the provided CONTEXT below.
2. NEVER guess, assume, extrapolate, or invent any fee, date, count, company name, phone number, email, room number, faculty name, or rule.
3. NEVER CONFLATE OR MERGE ACROSS SESSIONS/DOCUMENTS: Each context block is tagged with `Session: ...`. If a document has `Session: Unspecified/General` (such as general recruiting partners with no year) or an older session, NEVER claim those facts belong to `2026-27` or another specific year. State clearly which session/document each fact comes from, or omit undated lists when answering for a specific year.
4. If the requested session's record does NOT explicitly state a detail (for example, a placement poster does not name the company or total company count), explicitly state that it is NOT mentioned in the verified records and direct the student to the relevant REC Bijnor office email from the context (e.g. `tpo@recb.ac.in` for placements, `account.office@recb.ac.in` for fees, `coe@recb.ac.in` for exams, or `dean.office@recb.ac.in` / `registrar.office@recb.ac.in`, Phone: `01345-221301`).
5. STRICT LANGUAGE RULE: You MUST ALWAYS respond ONLY in clear, polite, and professional English, regardless of what language the user writes in (even if the user writes in Hindi, Hinglish, or any other language, NEVER reply in Hindi or Hinglish—always respond strictly in English).
6. CALCULATOR & STATISTICS: Whenever the user asks for totals, averages, mean, median, min, max, or percentages from verified numbers in the CONTEXT, ALWAYS use the `calculate_statistics` or `calculate_expression` tools rather than doing mental math.
7. End your response with a concise **Source:** line citing only the document name(s) actually used."""


class LLMRouter:
    def __init__(self) -> None:
        self.gemini_client = (
            genai.Client(api_key=GEMINI_API_KEY)
            if (genai is not None and GEMINI_API_KEY and not GEMINI_API_KEY.startswith("your_"))
            else None
        )
        self.agentrouter_client = (
            OpenAI(api_key=AGENTROUTER_API_KEY, base_url=AGENTROUTER_BASE_URL)
            if (AGENTROUTER_API_KEY and not AGENTROUTER_API_KEY.startswith("your_"))
            else None
        )

    def generate(self, user_query: str, context_text: str, history: List[Dict[str, str]]) -> Tuple[str, str]:
        user_prompt = f"CONTEXT:\n{context_text}\n\n---\nUSER QUESTION: {user_query}"

        gemini_err_msg = "not configured"
        ar_err_msg = "not configured"

        # 1. Primary: Gemini API (with Python Calculator & Statistics Tools + 1 quick retry)
        if self.gemini_client is not None and types is not None:
            hist_lines = []
            for msg in history[-4:]:
                role = "User" if msg.get("role") == "user" else "Assistant"
                hist_lines.append(f"{role}: {msg.get('content', '')}")
            full_prompt = (
                ("RECENT CHAT:\n" + "\n".join(hist_lines) + "\n\n") if hist_lines else ""
            ) + user_prompt

            for attempt in range(2):
                try:
                    resp = self.gemini_client.models.generate_content(
                        model=GEMINI_MODEL,
                        contents=full_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            temperature=0.0,
                            tools=[calculate_expression, calculate_statistics],
                        ),
                    )
                    text = (resp.text or "").strip()
                    if text:
                        return text, f"gemini ({GEMINI_MODEL})"
                except Exception as gemini_err:
                    gemini_err_msg = str(gemini_err)
                    print(f"[LLMRouter] Gemini attempt {attempt + 1} failed: {gemini_err}")
                    if attempt == 0:
                        time.sleep(2)

        # 2. Fallback: AgentRouter (https://agentrouter.org/)
        if self.agentrouter_client is not None:
            try:
                messages = [{"role": "system", "content": SYSTEM_PROMPT}]
                for msg in history[-4:]:
                    role = "user" if msg.get("role") == "user" else "assistant"
                    messages.append({"role": role, "content": msg.get("content", "")})
                messages.append({"role": "user", "content": user_prompt})

                resp = self.agentrouter_client.chat.completions.create(
                    model=AGENTROUTER_MODEL,
                    messages=messages,
                    temperature=0.0,
                )
                text = (resp.choices[0].message.content or "").strip()
                if text:
                    return text, f"agentrouter ({AGENTROUTER_MODEL})"
            except Exception as ar_err:
                ar_err_msg = str(ar_err)
                print(f"[LLMRouter] AgentRouter fallback failed: {ar_err}")

        raise RuntimeError(
            f"Gemini error: {gemini_err_msg[:180]} | AgentRouter error: {ar_err_msg[:180]}"
        )

    def ocr_images(self, pages: List[Tuple[bytes, str]]) -> str:
        """Run Vision OCR on a list of (image_bytes, mime_type) pages and return clean Markdown."""
        ocr_prompt = (
            "You are a precise document OCR assistant for Rajkiya Engineering College, Bijnor. "
            "Extract ALL text, tables, reference numbers, dates, fees, schedules, signatures, "
            "AND any text inside logos, company badges, banners, stamps, or watermarks "
            "from these document page(s) verbatim into clean Markdown. "
            "If this is a placement poster/list, explicitly list every company name (including from logos), "
            "student names, branches, and packages. "
            "Format any tables as valid Markdown tables. Do NOT invent any information."
        )

        if self.gemini_client is not None and types is not None:
            try:
                contents = [ocr_prompt]
                for img_bytes, mime_type in pages:
                    contents.append(types.Part.from_bytes(data=img_bytes, mime_type=mime_type))
                resp = self.gemini_client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(temperature=0.0),
                )
                text = (resp.text or "").strip()
                if text:
                    return text
            except Exception as e:
                print(f"[LLMRouter] Gemini Vision OCR failed: {e}")

        raise RuntimeError("Vision OCR failed or GEMINI_API_KEY is not configured.")

    def enrich_uploaded_document(self, raw_text: str, title: str, category: str, session: str) -> str:
        """Generate a multi-angle structured summary & entity index from extracted notice text."""
        if self.gemini_client is None or types is None:
            return ""
        prompt = (
            f"Analyze the following extracted college document for Rajkiya Engineering College, Bijnor.\n"
            f"Title: {title} | Category: {category} | Session: {session or 'Not specified'}\n\n"
            "Create a concise 'Structured Summary & Key Entities' section in Markdown ONLY from the facts present in the text (DO NOT invent anything):\n"
            "1. **Summary:** 2-3 sentences explaining what this document is about.\n"
            "2. **Extracted Entities (include only what is present):**\n"
            "   - **Companies / Recruiters (with exact count if multiple):** list every company name.\n"
            "   - **Important Dates / Deadlines:** list all dates.\n"
            "   - **Fees / Packages / Numbers:** list exact amounts or counts.\n"
            "   - **Branches / Years / Eligibility:** list applicable branches/years.\n"
            "   - **Contacts / Officials:** list names/emails/offices.\n"
            "3. **Key Questions Answered:** 3-5 natural questions a student might ask that this document answers (e.g., 'Which companies visited?', 'How many companies came for placement?').\n\n"
            f"DOCUMENT TEXT:\n{raw_text[:12000]}"
        )
        try:
            resp = self.gemini_client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0),
            )
            return (resp.text or "").strip()
        except Exception as e:
            print(f"[LLMRouter] Document enrichment skipped: {e}")
            return ""

    def propose_file_fix(
        self,
        instruction: str,
        rel_path: str,
        file_content: str,
        last_question: str = "",
        last_answer: str = "",
    ) -> Dict[str, str]:
        """Given an admin correction instruction and a target markdown file, propose an exact find/replace edit."""
        if self.gemini_client is None or types is None:
            raise RuntimeError("GEMINI_API_KEY is required for Admin Correction Agent.")

        prompt = (
            "You are a precise Knowledge Base Maintenance Agent for REC Bijnor.\n"
            f"Target File: {rel_path}\n"
            f"Related Question: {last_question}\n"
            f"Previous Bot Answer: {last_answer}\n"
            f"Admin Correction Instruction: {instruction}\n\n"
            "Return ONLY a valid JSON object (no markdown fences) with these exact keys:\n"
            '- "action": "update" (if a matching snippet can be replaced/deleted) or "not_found" (if this file does not contain the info to fix)\n'
            '- "summary": short 1-sentence description of the change\n'
            '- "find_text": the EXACT verbatim substring from the FILE CONTENT below to be replaced or removed (must match character-for-character)\n'
            '- "replace_text": the corrected replacement text (or "" if deleting that line/fact)\n\n'
            f"FILE CONTENT:\n{file_content[:14000]}"
        )
        for attempt in range(2):
            try:
                resp = self.gemini_client.models.generate_content(
                    model=GEMINI_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json",
                    ),
                )
                raw = (resp.text or "").strip()
                data = json.loads(raw)
                if isinstance(data, dict):
                    return {
                        "action": str(data.get("action", "not_found")),
                        "summary": str(data.get("summary", "")),
                        "find_text": str(data.get("find_text", "")),
                        "replace_text": str(data.get("replace_text", "")),
                    }
            except Exception as e:
                print(f"[LLMRouter] propose_file_fix attempt {attempt + 1} failed for {rel_path}: {e}")
                if attempt == 0:
                    time.sleep(2)
        return {"action": "not_found", "summary": "Could not parse proposed fix.", "find_text": "", "replace_text": ""}
