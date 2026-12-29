# REC Bijnor AI Assistant

Official, high-accuracy AI Chatbot for **Rajkiya Engineering College, Bijnor** (`AKTU College Code: 735`), built with **FastAPI**, **React (Vite)**, and **Hybrid RAG** over verified college records (`recb.ac.in`, official 2026–27 notices, timetables, fee structure, and Information Brochure).

---

## Key Features

- **Zero-Hallucination Grounded RAG:**
  - Answers strictly from verified college records (`temperature=0.0`) with source citations.
  - Automatically directs users to the exact concerned college office email/helpline when verified data is unavailable.
  - **Year & Session-Aware Retrieval:** Prioritizes the latest 2026–27 / uploaded notices by default, while accurately retrieving specific historical years when requested.
  - **Follow-Up Context Expansion & Typo Tolerance:** Combines Word + Character N-gram (`char_wb`) TF-IDF, abbreviation/synonym expansion, and multi-turn follow-up context.
- **LLM Routing & Exact Calculations:**
  - Primary LLM: **Google Gemini API** (`gemini-3.5-flash-lite`) with **AgentRouter** (`https://agentrouter.org/v1`) fallback.
  - Built-in Python **Calculator & Statistics Tools** (`calculate_expression`, `calculate_statistics`) for accurate sums, means, medians, and fee/placement calculations.
- **Admin Notice Upload & Vision OCR:**
  - Upload `.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.md`, `.txt`, `.csv`, or paste raw text directly from the UI.
  - Automatic **Gemini Vision OCR** for scanned PDFs and images (including logo/badge text extraction), multi-angle entity enrichment, and content-hash duplicate detection.
- **Manage, Edit & Chat Correction Agent:**
  - **Manage / Edit** tab to view, edit, or delete uploaded notices directly from the UI.
  - **Admin Correction Agent** in chat (`Fix Info` button or `/fix ...` command) that locates all matching files, shows an Old vs. New diff preview, and updates all affected records upon confirmation (`ADMIN_KEY` protected).
- **Persistent GitHub Auto-Sync:**
  - Automatically pulls uploaded notices from GitHub on server startup/wake and commits additions, edits, and deletions back to GitHub.
- **Feedback & Reporting Panel:**
  - Right-side responsive panel supporting **Normal Feedback** and **Wrong Answer** reports (Question + Bot Response), synced to **Google Sheets** (with optional email alerts via Google Apps Script) and backed up to CSV.
- **Mobile-Optimized UI & CI/CD:**
  - Responsive mobile tab switcher (`Chat Assistant` / `Feedback & Report`), swipeable quick chips, and scrollable tables.
  - Automated **GitHub Actions CI/CD** workflow (`.github/workflows/ci-cd.yml`) to build, test, and deploy to **Render** via Docker.

---

## Tech Stack

- **Frontend:** React 18, Vite, `react-markdown`, `remark-gfm`, `lucide-react`
- **Backend:** FastAPI, Uvicorn, Python 3.12+, `scikit-learn`, `numpy`, `PyMuPDF` (`fitz`)
- **AI / LLM:** `google-genai` (Gemini API + Vision OCR + Function Calling), `openai` SDK (AgentRouter fallback)
- **Deployment:** Docker, Render, GitHub Actions

---

## Project Structure

```text
college-chat-bot/
├── backend/
│   ├── main.py              # FastAPI app, RAG, upload/edit/delete, feedback & admin endpoints
│   ├── rag_engine.py        # Hybrid TF-IDF + char n-gram RAG, session ranking & contact fallback
│   ├── llm_client.py        # Gemini + AgentRouter client, Vision OCR & correction proposals
│   ├── tools.py             # Safe arithmetic & statistics (mean/median/sum) tools
│   ├── github_sync.py       # GitHub Contents API startup pull, commit & delete sync
│   ├── config.py            # Environment configuration loader
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── public/recb-logo.jpg
│   ├── src/App.jsx          # Chat UI, Upload/Manage modal, Admin Fix modal & Feedback panel
│   ├── src/App.css
│   └── package.json
├── recb_knowledge_base/
│   ├── college_provided/    # Verified 2026-27 facts, calendar, fees, timetables, brochure OCR
│   ├── web_pages/           # Extracted pages from recb.ac.in
│   ├── pdf_texts/           # Extracted text from official PDFs
│   ├── uploaded_notices/    # Admin-uploaded notices & circulars
│   └── manifest.json
├── .github/workflows/ci-cd.yml
└── Dockerfile
```

---

## Local Setup

### 1. Configure Environment Variables
Copy `backend/.env.example` to `backend/.env` and fill in your keys:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
AGENTROUTER_API_KEY=your_agentrouter_api_key
AGENTROUTER_BASE_URL=https://agentrouter.org/v1
AGENTROUTER_MODEL=gpt-4o-mini
ADMIN_KEY=your_admin_password
GOOGLE_SHEET_WEBHOOK_URL=your_apps_script_web_app_url
GITHUB_TOKEN=your_github_pat_token
GITHUB_REPO=your_username/recb-ai-assistant
GITHUB_BRANCH=main
```

### 2. Run Backend
```bash
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

### 3. Run Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Author

**Neeraj Kumar**
- **LinkedIn:** https://www.linkedin.com/in/neeraj-kumar-data-scientist/
- **Portfolio:** https://personal-portfolio-1-uo2v.onrender.com/
