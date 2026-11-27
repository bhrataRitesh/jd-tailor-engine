# JD-Tailor Engine 🎯

An autonomous ATS resume compiler modeled on the **latest 2025–2026 Big Tech / FAANG SWE resume format** (*The Pragmatic Engineer*, *Tech Interview Handbook*, and `r/EngineeringResumes`).

---

## Why This Matches Top 2025–2026 FAANG Standards
1. **Experienced SWE Section Order**: `Header` → `Summary` → `Technical Skills` → `Work Experience` → `Selected Projects` → `Education (MCA Only)`. (Education stays at the bottom for engineers with 1.5+ years of production experience).
2. **Strict Single-Column Typography**: Crisp sans-serif (`Helvetica Neue` / `Arial`), zero nested tables or multi-column sidebars that break **Ashby**, **Greenhouse**, **Lever**, and **Workday** ATS parsers.
3. **Google X-Y-Z & CAR Bullets**: Every point quantifies impact (`~90% import latency cut`, `sub-50ms API latency`, `100% sync reliability`).
4. **Dynamic Per-JD Selection**: Matches keywords against your verified **8-project vault** and **8 Webkul CAR bullets**, re-orders skills so JD matches appear first, selects the top-matching projects (e.g., *Laravel Escrow API* for PHP JDs vs *Shramik v2 + ModCart + EduYug* for MERN/TypeScript JDs), and verifies **1-page PDF compliance** automatically.

---

## Usage

### Generate for a MERN / TypeScript Role
```bash
python3 src/tailor.py \
  --role "Full Stack Engineer (MERN & TypeScript)" \
  --jd "Seeking Full Stack Engineer with TypeScript, React.js, Next.js, Node.js, MongoDB, and Redis." \
  --output "Ritesh_Yadav_MERN.pdf"
```

### Generate for a Python / Backend Role
```bash
python3 src/tailor.py \
  --role "Backend Software Engineer (Python & Distributed Systems)" \
  --jd "Hiring Backend Engineer experienced in Python, FastAPI, RabbitMQ, PostgreSQL, Docker, and AWS microservices." \
  --output "Ritesh_Yadav_Backend.pdf"
```

### Generate for a PHP / Laravel Role
```bash
python3 src/tailor.py \
  --role "Backend Engineer (PHP & Laravel)" \
  --jd "Looking for PHP Laravel Developer with MySQL locking, REST APIs, Razorpay webhooks, and SOLID design patterns." \
  --output "Ritesh_Yadav_PHP.pdf"
```
