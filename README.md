# JD-Tailor & Zero-Token Auto-Apply Engine 🎯

An end-to-end **ATS Resume Compiler + Zero-Token Job Application Engine** engineered to achieve **90–95% lower LLM token burn** while generating dedicated, single-track, FAANG-standard 1-page PDFs for **MERN**, **PHP**, and **Python** engineering roles.

---

## Why Zero-Token Architecture?

Traditional AI browser agents serialize entire accessibility DOM trees on every click (~20k–50k tokens per step, ~200k tokens per application). This engine shifts 95% of the pipeline to **deterministic local Python execution (`$0` tokens)**:

1. **Regex NLP Track Routing & PDF Compilation (`src/tailor.py`)**: Detects stack (`mern` | `php` | `python`), scores JD fit (`0–100%`), elevates matched skills & CAR accomplishments, compiles a verified 1-page PDF via Headless Chrome + `pypdf` integrity verification in `<400ms` (**0 tokens**).
2. **Deterministic Screening Solver + SQLite Cache (`src/question_solver.py` + `src/ledger_db.py`)**: Resolves 90%+ of CTC, Notice Period (`0 days`), Experience (`2 yrs` / stack-specific), Education (`MCA`), Relocation, and Authorization prompts via rules & persistent SQLite Q&A cache (**0 tokens**).
3. **Playwright Direct File Upload (`src/adapters/indeed.py`)**: Attaches custom local PDFs directly with `.set_input_files()` (zero MCP workspace sandbox errors), tracks deduplication via SHA-256 `(company::title)`, and enforces a **Human-in-the-Loop CAPTCHA Gate** (pauses safely without attempting to bypass CAPTCHAs).
4. **Local 1-Click Tailor Bridge + Bookmarklet (`src/local_bridge.py` + `extension/bookmarklet.js`)**: While browsing any job site manually, one click on the bookmarklet extracts the JD, compiles the custom PDF, copies the path to the macOS clipboard, and opens a clean notification overlay (**0 tokens**).

---

## Architecture

```
JD Source (Playwright / Bookmarklet)
   ├──> SHA-256 Dedup Check (data/applications.db)
   ├──> Track & Keyword Scoring (src/tailor.py + master_vault.json)
   ├──> Headless Chrome 1-Page PDF Compile + pypdf Integrity Check
   ├──> Screening Form Solver (src/question_solver.py -> Rules -> qa_cache -> unknown queue)
   └──> Application Submit / Human CAPTCHA Gate -> SQLite Audit Ledger
```

---

## Usage

### 1. First-Time Login (Persistent Chrome Session)
Sign in once across Indeed, Naukri, LinkedIn, and Cutshort inside `~/.autoapply-chrome-profile`:
```bash
python3 -m src.auto_apply login
```

### 2. Zero-Token Auto-Apply Sprint (Indeed)
Test scoring & custom PDF compilation without submitting (`--dry-run`):
```bash
python3 -m src.auto_apply apply --platform indeed --query "MERN Developer" --track mern --limit 5 --dry-run
```
Run live interactive sprint (auto-attaches tailored PDF per JD, pauses cleanly if CAPTCHA or an unseen question appears):
```bash
python3 -m src.auto_apply apply --platform indeed --query "Python FastAPI Developer" --track python --limit 5 --interactive
```

### 3. Standalone Custom PDF Compilation (Backwards-Compatible CLI)
```bash
python3 src/tailor.py --track auto --company "Acme" --jd "Hiring PHP 8 Laravel developer with MySQL row locking and Razorpay webhooks"
```

### 4. Manual Browsing Hybrid Mode (1-Click Bookmarklet)
Start the local HTTP bridge (`127.0.0.1:8765`), generate the bookmarklet URI, and save it to Chrome's bookmarks bar:
```bash
python3 -m src.auto_apply bookmarklet
python3 -m src.auto_apply serve
```

### 5. Ledger Audit & Unseen Question Batch Resolution
```bash
python3 -m src.auto_apply status
python3 -m src.auto_apply export-unknown
python3 -m src.auto_apply solve --question "Your expected notice period?" --teach "Immediate Joiner"
```

### 6. Run Verification Suite
```bash
python3 -m unittest discover -s tests -v
```
