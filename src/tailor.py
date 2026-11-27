#!/usr/bin/env python3
"""
JD-Tailor Engine — Single-Track Specialist Mode (MERN | PHP | Python)
Compiles modern 2025-2026 FAANG / Big Tech ATS-optimized 1-page resumes
strictly dedicated to the target language ecosystem so recruiters see deep specialization.
"""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
REPO_ROOT = Path(__file__).resolve().parent.parent

TECH_ALIASES: Dict[str, List[str]] = {
    "Node.js": ["node.js", "nodejs", "node js"],
    "TypeScript": ["typescript", "ts"],
    "JavaScript (ES6+)": ["javascript", "js", "es6", "es6+"],
    "React.js": ["react.js", "reactjs", "react"],
    "Next.js": ["next.js", "nextjs"],
    "Python 3": ["python", "python3", "python 3"],
    "Django": ["django"],
    "Django REST Framework": ["drf", "django rest framework"],
    "FastAPI": ["fastapi", "fast api"],
    "Pydantic": ["pydantic"],
    "AsyncIO": ["asyncio", "async/await"],
    "PHP (8.2+)": ["php"],
    "Laravel 12": ["laravel"],
    "OpenCart": ["opencart", "open cart"],
    "CS-Cart": ["cs-cart", "cscart"],
    "NestJS": ["nestjs", "nest.js"],
    "Express.js": ["express.js", "expressjs", "express"],
    "RabbitMQ": ["rabbitmq", "amqp"],
    "BullMQ": ["bullmq"],
    "Redis": ["redis"],
    "PostgreSQL (pgvector)": ["postgresql", "postgres", "pgvector"],
    "MySQL 8.0": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Drizzle ORM": ["drizzle"],
    "AWS (EC2, IAM)": ["aws", "ec2", "iam", "s3"],
    "Docker": ["docker", "container", "containers", "containerized"],
    "Playwright": ["playwright", "e2e"],
    "Jest & Supertest": ["jest", "supertest"],
    "REST APIs": ["rest", "restful", "api", "apis"],
    "Microservices": ["microservices", "microservice", "distributed"],
    "Stripe": ["stripe"],
    "Razorpay": ["razorpay"],
    "GitLab CI/CD": ["ci/cd", "gitlab", "github actions"],
    "SOLID Principles": ["solid", "lld", "design patterns", "gof", "oop"],
    "Amazon SP-API": ["amazon sp-api", "sp-api"],
    "eBay Trading API (SOAP/XML)": ["ebay", "soap", "xml"],
    "OpenAI API (Chat & Embeddings)": ["openai", "llm", "gpt", "chatgpt", "embeddings", "generative ai", "gen ai"],
    "Pinecone Vector DB": ["pinecone", "vector db", "vector database"],
    "RAG Architecture": ["rag", "retrieval augmented generation", "semantic search"],
    "PM2": ["pm2"],
    "JWT Auth": ["jwt", "rbac", "oauth"],
    "Tailwind CSS": ["tailwind", "tailwindcss"],
    "Redux Toolkit": ["redux", "redux toolkit"],
}

TRACK_SIGNATURES: Dict[str, List[str]] = {
    "php": ["php", "laravel", "opencart", "cs-cart", "cscart", "symfony", "codeigniter", "wordpress", "composer", "eloquent", "cakephp"],
    "python": ["python", "django", "fastapi", "drf", "flask", "asyncio", "pydantic", "celery", "sqlalchemy", "beautifulsoup", "pandas"],
    "mern": ["mern", "react", "react.js", "next.js", "nextjs", "node.js", "nodejs", "express", "nestjs", "mongodb", "typescript", "redux"],
}


def _word_match(alias: str, text_lower: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(alias.lower()) + r"(?![a-z0-9])"
    return bool(re.search(pattern, text_lower))


def _slugify(text: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return cleaned[:max_len] or "Custom"


def load_vault(vault_path: Optional[Path] = None) -> Dict[str, Any]:
    path = vault_path or (Path(__file__).resolve().parent / "master_vault.json")
    return json.loads(path.read_text(encoding="utf-8"))


def detect_track(jd_text: str, explicit_track: str = "auto") -> str:
    """Detect whether the target JD belongs to mern, php, or python."""
    if explicit_track in ("mern", "php", "python"):
        return explicit_track
    if not jd_text:
        return "mern"

    text_lower = jd_text.lower()
    scores: Dict[str, int] = {}
    for track, kws in TRACK_SIGNATURES.items():
        track_score = 0
        for idx, kw in enumerate(kws):
            if _word_match(kw, text_lower):
                track_score += 3 if idx < 2 else 1
        scores[track] = track_score

    best_track = max(scores, key=lambda t: (scores[t], t == "mern"))
    return best_track if scores[best_track] > 0 else "mern"


def extract_jd_keywords(jd_text: str, allowed_skills_flat: Optional[List[str]] = None) -> List[str]:
    """Extract canonical technical keywords matched in target job description."""
    if not jd_text:
        return []
    text_lower = jd_text.lower()
    matched: List[str] = []
    allowed_lower = {s.lower() for s in allowed_skills_flat} if allowed_skills_flat else None

    for canonical, aliases in TECH_ALIASES.items():
        if allowed_lower is not None and canonical.lower() not in allowed_lower:
            if not any(any(_word_match(a, item) for a in aliases) for item in allowed_lower):
                continue
        if any(_word_match(alias, text_lower) for alias in aliases):
            matched.append(canonical)
    return matched


def compute_ats_fit(jd_text: str, track_name: str, vault: Dict[str, Any]) -> Tuple[float, List[str], List[str]]:
    """
    Compute deterministic JD fit percentage (0-100) comparing global technical
    requirements detected in JD vs matched skills supported on the chosen track.
    Returns (score_pct, track_matched_kws, all_jd_kws).
    """
    all_jd_kws = extract_jd_keywords(jd_text, allowed_skills_flat=None)
    allowed_skills = [item for grp in vault["tracks"][track_name]["skills"] for item in grp["items"]]
    track_matched = extract_jd_keywords(jd_text, allowed_skills)

    if not all_jd_kws:
        # Fallback if JD has very sparse recognizable stack tags
        return 75.0, track_matched, all_jd_kws

    overlap_ratio = len(track_matched) / max(len(all_jd_kws), 1)
    # Experience & immediate joiner suitability weights match jd_tailored_resume_engine_design
    score = (overlap_ratio * 65.0) + 20.0 + (15.0 if len(track_matched) >= 3 else 5.0 * len(track_matched))
    return round(min(score, 99.0), 1), track_matched, all_jd_kws


def score_text_against_keywords(
    keywords_list: List[str],
    text: str,
    jd_keywords: List[str],
    extra_stack_text: str = "",
) -> int:
    """Score relevance of a bullet or project against matched JD keywords."""
    if not jd_keywords:
        return 0
    score = 0
    combined_kws = " ".join(keywords_list).lower()
    clean_text = re.sub(r"<[^>]+>", "", text).lower()
    stack_lower = extra_stack_text.lower()

    for kw in jd_keywords:
        aliases = TECH_ALIASES.get(kw, [kw.lower()])
        if stack_lower and any(_word_match(a, stack_lower) for a in aliases):
            score += 4
        elif any(_word_match(a, combined_kws) for a in aliases):
            score += 3
        elif any(_word_match(a, clean_text) for a in aliases):
            score += 2
    return score


def prioritize_skill_items(items: List[str], jd_keywords: List[str]) -> str:
    """Reorder skills within each category so exact JD-matched skills lead and get bolded."""
    if not jd_keywords:
        return ", ".join(items)

    matched_items = []
    other_items = []
    for item in items:
        item_lower = item.lower()
        is_hit = False
        for kw in jd_keywords:
            aliases = TECH_ALIASES.get(kw, [kw.lower()])
            if any(_word_match(a, item_lower) for a in aliases):
                is_hit = True
                break
        if is_hit:
            matched_items.append(f"<strong>{item}</strong>")
        else:
            other_items.append(item)
    return ", ".join(matched_items + other_items)


def select_experience_bullets(exp: Dict[str, Any], jd_keywords: List[str], max_bullets: int = 5) -> List[str]:
    """Select top bullets while pinning flagship 'always_include' accomplishments at #1."""
    bullets = exp.get("bullets", [])
    pinned = [b for b in bullets if b.get("always_include")]
    unpinned = [b for b in bullets if not b.get("always_include")]

    scored_unpinned = []
    for idx, b in enumerate(unpinned):
        score = score_text_against_keywords(b.get("keywords", []), b.get("text", ""), jd_keywords)
        scored_unpinned.append((score, -idx, b["text"]))
    scored_unpinned.sort(key=lambda x: (x[0], x[1]), reverse=True)

    result = [b["text"] for b in pinned] + [item[2] for item in scored_unpinned]
    return result[:max_bullets]


def select_projects(projects: List[Dict[str, Any]], jd_keywords: List[str], max_projects: int = 3) -> List[Dict[str, Any]]:
    """Pick top matching projects from the active track's dedicated project pool."""
    scored = []
    for idx, p in enumerate(projects):
        proj_text = p.get("name", "") + " " + p.get("tech", "") + " " + " ".join(p.get("bullets", []))
        score = score_text_against_keywords(
            p.get("keywords", []), proj_text, jd_keywords, extra_stack_text=p.get("tech", "")
        )
        scored.append((score, -idx, p))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [item[2] for item in scored[:max_projects]]


def render_resume(
    vault: Dict[str, Any],
    track_name: str,
    jd_keywords: List[str],
    target_role: Optional[str] = None,
    max_webkul_bullets: int = 5,
    max_projects: int = 3,
    density: str = "normal",
) -> Tuple[str, List[Dict[str, Any]]]:
    basics = vault["basics"]
    track = vault["tracks"][track_name]

    headline_role = target_role or track["default_headline"]
    headline = f"{headline_role}  •  1.5+ Yrs Experience  •  {basics['availability']}"

    default_top = {
        "mern": ["Node.js", "TypeScript", "React.js", "Next.js", "PostgreSQL/MongoDB"],
        "php": ["PHP 8.2+", "Laravel 12", "OpenCart", "CS-Cart", "MySQL 8.0"],
        "python": ["Python 3", "Django", "FastAPI", "PostgreSQL", "RabbitMQ"],
    }
    top_skills_list = jd_keywords[:5] if len(jd_keywords) >= 3 else default_top[track_name]
    summary = track["summary_template"].replace("{TOP_SKILLS}", ", ".join(top_skills_list))

    skills_html = []
    for group in track["skills"]:
        vals = prioritize_skill_items(group["items"], jd_keywords)
        skills_html.append(
            f'<div class="skills-row"><span class="cat">{group["category"]}:</span> '
            f'<span class="vals">{vals}</span></div>'
        )

    exp_html = []
    for idx, exp in enumerate(track.get("experience", [])):
        limit = max_webkul_bullets if idx == 0 else len(exp.get("bullets", []))
        chosen_bullets = select_experience_bullets(exp, jd_keywords, max_bullets=limit)
        bullets_li = "".join([f"<li>{b}</li>" for b in chosen_bullets])
        exp_html.append(f"""
        <div class="entry-header {'compact' if idx > 0 else ''}">
          <div class="left">
            <span class="primary">{exp['role']}</span> — <span class="secondary">{exp['company']}</span>
          </div>
          <div class="right">{exp['period']} | {exp['location']}</div>
        </div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    chosen_projects = select_projects(track.get("projects", []), jd_keywords, max_projects=max_projects)
    proj_html = []
    for idx, p in enumerate(chosen_projects):
        bullets_li = "".join([f"<li>{b}</li>" for b in p.get("bullets", [])])
        link_parts = []
        if p.get("github"):
            link_parts.append(f'<a href="{p["github"]}">GitHub</a>')
        if p.get("live"):
            link_parts.append(f'<a href="{p["live"]}">Live</a>')
        links_str = f'<span class="links">({" | ".join(link_parts)})</span>' if link_parts else ""

        proj_html.append(f"""
        <div class="entry-header {'compact' if idx > 0 else ''}">
          <div class="left">
            <span class="primary">{p['name']}</span>{links_str} <span class="tech">| {p['tech']}</span>
          </div>
          <div class="right">{p['period']}</div>
        </div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    edu_html = []
    for e in vault.get("education", []):
        edu_html.append(f"""
        <div class="entry-header compact">
          <div class="left">
            <span class="primary">{e['institution']}</span>
          </div>
          <div class="right">{e['period']} | {e['location']}</div>
        </div>
        <div class="entry-header" style="margin-top: 1px;">
          <div class="left"><span class="secondary">{e['degree']}</span> — {e['score']}</div>
        </div>
        """)

    if density == "tight":
        page_margin = "0.32in 0.40in"
        font_size = "8.9pt"
        line_height = "1.30"
        section_gap = "6px"
        bullet_gap = "1.8px"
    else:
        page_margin = "0.38in 0.44in"
        font_size = "9.2pt"
        line_height = "1.34"
        section_gap = "7.5px"
        bullet_gap = "2.2px"

    template_path = REPO_ROOT / "templates" / "ats_resume_template.html"
    html = template_path.read_text(encoding="utf-8")

    # Sanity check against corrupted template placeholders
    if "{{ name }}" not in html or "{{ experience_html }}" not in html:
        raise RuntimeError(f"Corrupted HTML template at {template_path}: missing required placeholders")

    replacements = {
        "{{ name }}": basics["name"],
        "{{ headline }}": headline,
        "{{ phone }}": basics["phone"],
        "{{ email }}": basics["email"],
        "{{ links.linkedin }}": basics["links"]["linkedin"],
        "{{ links.github }}": basics["links"]["github"],
        "{{ links.leetcode }}": basics["links"]["leetcode"],
        "{{ leetcode_note }}": basics["leetcode_note"],
        "{{ links.portfolio }}": basics["links"]["portfolio"],
        "{{ summary }}": summary,
        "{{ skills_html }}": "\n".join(skills_html),
        "{{ experience_html }}": "\n".join(exp_html),
        "{{ projects_html }}": "\n".join(proj_html),
        "{{ education_html }}": "\n".join(edu_html),
        "{{ page_margin }}": page_margin,
        "{{ font_size }}": font_size,
        "{{ line_height }}": line_height,
        "{{ section_gap }}": section_gap,
        "{{ bullet_gap }}": bullet_gap,
    }
    for k, v in replacements.items():
        html = html.replace(k, v)

    return html, chosen_projects


def count_pdf_pages(pdf_path: str) -> int:
    """Count exact PDF pages without external dependencies."""
    data = Path(pdf_path).read_bytes()
    matches = re.findall(rb"/Type\s*/Page\b", data)
    return len(matches)


def verify_pdf_integrity(pdf_path: str, expected_name: str = "Ritesh Yadav") -> Tuple[bool, int, int, str]:
    """
    Verify generated PDF is non-blank, strictly single-page (or page count), and extractable text.
    Returns (is_valid, page_count, size_bytes, error_msg).
    """
    path = Path(pdf_path)
    if not path.exists():
        return False, 0, 0, f"PDF missing at {pdf_path}"
    size_bytes = path.stat().st_size
    if size_bytes < 15_000:
        return False, 0, size_bytes, f"PDF suspiciously small ({size_bytes} bytes — likely blank render)"

    pages = count_pdf_pages(pdf_path)
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        pages = len(reader.pages)
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        normalized_text = re.sub(r"\s+", " ", text).strip().lower()
        if expected_name.lower() not in normalized_text or len(normalized_text) < 500:
            return False, pages, size_bytes, "Extracted PDF text missing candidate name or content"
    except ImportError:
        pass

    return True, pages, size_bytes, ""


def compile_pdf(html_content: str, output_pdf_path: str) -> str:
    out_path = Path(output_pdf_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_html = out_path.with_suffix(".html")
    temp_html.write_text(html_content, encoding="utf-8")

    try:
        cmd = [
            CHROME_BIN,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_path}",
            temp_html.as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    finally:
        if temp_html.exists():
            temp_html.unlink()
    return str(out_path)


def tailor_resume_for_jd(
    jd_text: str,
    track: str = "auto",
    role: Optional[str] = None,
    company: str = "",
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Compile a verified 1-page single-track tailored PDF and return metadata."""
    vault = load_vault()
    track_name = detect_track(jd_text, track)
    fit_score, matched_kws, all_jd_kws = compute_ats_fit(jd_text, track_name, vault)

    if output_path:
        out_pdf = Path(output_path)
        if not out_pdf.is_absolute():
            out_pdf = REPO_ROOT / "output" / out_pdf
    elif company:
        tailored_dir = REPO_ROOT / "output" / "tailored"
        tailored_dir.mkdir(parents=True, exist_ok=True)
        out_pdf = tailored_dir / f"Ritesh_Yadav_{_slugify(company)}_{track_name.upper()}.pdf"
    else:
        out_dir = REPO_ROOT / "output"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_pdf = out_dir / f"Ritesh_Yadav_{track_name.upper()}_Specialist.pdf"

    attempts = [
        (5, 3, "normal"),
        (5, 3, "tight"),
        (4, 2, "normal"),
    ]
    pages = 0
    size_bytes = 0
    selected_projects: List[Dict[str, Any]] = []

    for webkul_n, proj_n, density in attempts:
        html, selected_projects = render_resume(
            vault,
            track_name,
            matched_kws,
            target_role=role,
            max_webkul_bullets=webkul_n,
            max_projects=proj_n,
            density=density,
        )
        compile_pdf(html, str(out_pdf))
        valid, pages, size_bytes, err = verify_pdf_integrity(str(out_pdf), vault["basics"]["name"])
        if not valid:
            raise RuntimeError(f"Resume PDF compilation integrity failure: {err}")
        if pages == 1:
            break

    return {
        "track": track_name,
        "match_score": fit_score,
        "matched_keywords": matched_kws,
        "all_jd_keywords": all_jd_kws,
        "selected_projects": [p["name"] for p in selected_projects],
        "pdf_path": str(out_pdf.resolve()),
        "pages": pages,
        "size_bytes": size_bytes,
    }


def main():
    parser = argparse.ArgumentParser(description="Compile track-dedicated 2025-2026 FAANG 1-page resume")
    parser.add_argument("--jd", type=str, default="", help="Job description text or file path")
    parser.add_argument("--track", type=str, default="auto", choices=["auto", "mern", "php", "python"], help="Force specialist track or auto-detect from JD")
    parser.add_argument("--role", type=str, default=None, help="Override headline role title")
    parser.add_argument("--company", type=str, default="", help="Company slug for tailored output path")
    parser.add_argument("--output", type=str, default="", help="Output PDF filename (auto-named if omitted)")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output")
    args = parser.parse_args()

    jd_text = Path(args.jd).read_text(encoding="utf-8") if args.jd and os.path.exists(args.jd) else args.jd
    result = tailor_resume_for_jd(
        jd_text=jd_text,
        track=args.track,
        role=args.role,
        company=args.company,
        output_path=args.output or None,
    )

    if args.json:
        print(json.dumps(result, indent=2))
        return

    print(f"[*] Active Track: {result['track'].upper()} (Dedicated Specialist Mode | Fit: {result['match_score']}%)")
    print(f"[*] Matched Track Keywords ({len(result['matched_keywords'])}): {result['matched_keywords']}")
    print(f"[*] Selected Projects: {result['selected_projects']}")
    print(f"[*] Compiled PDF: {result['pdf_path']} (Pages: {result['pages']}, Size: {result['size_bytes'] // 1024}KB)")


if __name__ == "__main__":
    main()
