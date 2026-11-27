# JD-Tailor Engine 🎯

An autonomous ATS resume compiler modeled on the **latest 2025–2026 Big Tech / FAANG SWE resume format** (*The Pragmatic Engineer*, *Tech Interview Handbook*, and `r/EngineeringResumes`), featuring **Dedicated Single-Track Specialist Mode** across **MERN**, **PHP**, and **Python**.

---

## Why Single-Track Specialist Mode?
Recruiters and ATS screeners reject "jack-of-all-trades" resumes that list unrelated stacks side by side. `jd-tailor-engine` automatically detects the target track (`mern`, `php`, or `python`) from any Job Description (or accepts `--track`) and builds a **100% ecosystem-isolated resume**:
- **`mern` Track**: Strictly `TypeScript`, `Node.js`, `Express.js`, `NestJS`, `React.js`, `Next.js`, `MongoDB`, `PostgreSQL`, `Redis`, `RabbitMQ`, `BullMQ` (Zero PHP/Python clutter). Projects: *Shramik v2*, *EduYug*, *ModCart*, *Acquisitions*, *Microservices*.
- **`php` Track**: Strictly `PHP 8.2+`, `Laravel 12`, `OpenCart`, `CS-Cart`, `MySQL 8.0`, `RabbitMQ`, `Redis`, `SOLID & 8 GoF Patterns`, `Amazon SP-API`, `eBay SOAP/XML`, `Razorpay` (Zero MERN/Python clutter). Projects: *Laravel Marketplace Escrow API*, *CS-Cart Razorpay Payment Gateway*.
- **`python` Track**: Strictly `Python 3`, `Django`, `Django REST Framework`, `FastAPI`, `AsyncIO`, `PostgreSQL`, `Redis`, `RabbitMQ`, `Playwright`, `Docker`, `AWS` (Zero PHP/MERN clutter). Projects: *JobSearch (Python ATS Scraper)*, *JD-Tailor Engine*.

---

## Usage

### 1. Auto-Detect Track Directly From JD
```bash
python3 src/tailor.py \
  --jd "Hiring Laravel Backend Developer experienced in PHP 8, MySQL row locking, REST APIs, and Razorpay."
```

### 2. Force Specific Dedicated Track (`mern` | `php` | `python`)
```bash
# MERN / Full-Stack Track
python3 src/tailor.py --track mern --jd "TypeScript, Next.js, Node.js, MongoDB, Redis"

# PHP / Laravel Track
python3 src/tailor.py --track php --jd "PHP 8, Laravel, MySQL, REST APIs, RabbitMQ"

# Python / FastAPI Track
python3 src/tailor.py --track python --jd "Python 3, FastAPI, PostgreSQL, RabbitMQ, Docker, AWS"
```
