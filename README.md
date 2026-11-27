# JD-Tailor Engine 🎯

An autonomous ATS resume compiler that dynamically customizes, re-weights, and compiles pixel-perfect single-page resumes tailored specifically to any target Job Description (JD).

---

## Features
- **Master Experience Vault (`src/master_vault.json`)**: Structured single-source-of-truth for all metrics, projects, and tech stacks.
- **Dynamic CAR Re-ranking**: Evaluates incoming JDs and re-orders bullet points to emphasize exact matched keywords (Node.js, TypeScript, React, Python, FastAPI, RabbitMQ, Redis, etc.).
- **Sub-Second PDF Compilation**: Compiles clean, ATS-scannable single-page PDFs in under 500ms using Chrome Headless (`--print-to-pdf`) without needing 2GB LaTeX distributions.
- **Automated Workflow Integration**: Can be imported directly by application runners on Indeed, Cutshort, LinkedIn, and Naukri to upload a fresh customized PDF for each company.

---

## Usage

### 1. Basic Generation with Raw JD String
```bash
python3 src/tailor.py \
  --role "Full Stack Engineer" \
  --jd "We are seeking a Full Stack Engineer with strong experience in TypeScript, React.js, Next.js, and Node.js microservices." \
  --output "fullstack_typescript_resume.pdf"
```

### 2. Generation from a Saved JD File
```bash
python3 src/tailor.py \
  --role "Backend Engineer" \
  --jd "path/to/job_description.txt" \
  --output "backend_python_resume.pdf"
```

All generated PDFs are written to the `output/` directory.

---

## Directory Structure
```
jd-tailor-engine/
├── src/
│   ├── master_vault.json      # Structured profile & CAR accomplishment store
│   └── tailor.py              # Keyword parser, CAR bullet ranker & compiler
├── templates/
│   └── ats_resume_template.html # Clean single-page ATS-compliant HTML/CSS
├── output/                    # Generated tailored PDFs
└── README.md
```

---

## Candidate Profile
- **Name**: Ritesh Yadav
- **Status**: Notice period fully served / Immediate Joiner (0 days notice)
- **Experience**: 1.5+ years at Webkul Software Pvt. Ltd.
- **Contact**: `ratohikumar@gmail.com` | `+91-8434041818`
