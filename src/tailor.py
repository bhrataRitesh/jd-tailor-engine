#!/usr/bin/env python3
"""
JD-Tailor Engine — Compiles modern 2025-2026 FAANG / Big Tech ATS-optimized 1-page resumes
from verified master_vault data.
"""

import os
import re
import json
import argparse
import subprocess
from pathlib import Path

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

TECH_ALIASES = {
    "Node.js": ["node.js", "nodejs", "node js"],
    "TypeScript": ["typescript", "ts"],
    "JavaScript": ["javascript", "js", "es6"],
    "React.js": ["react.js", "reactjs", "react"],
    "Next.js": ["next.js", "nextjs"],
    "Python": ["python"],
    "FastAPI": ["fastapi"],
    "PHP": ["php"],
    "Laravel": ["laravel"],
    "NestJS": ["nestjs", "nest.js"],
    "Express.js": ["express.js", "expressjs", "express"],
    "RabbitMQ": ["rabbitmq", "amqp"],
    "BullMQ": ["bullmq"],
    "Redis": ["redis"],
    "PostgreSQL": ["postgresql", "postgres", "pgvector"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Drizzle ORM": ["drizzle"],
    "AWS": ["aws", "ec2", "iam", "s3"],
    "Docker": ["docker", "container"],
    "Playwright": ["playwright", "e2e"],
    "Jest": ["jest", "supertest"],
    "REST APIs": ["rest", "restful", "api"],
    "Microservices": ["microservices", "microservice", "distributed"],
    "Stripe": ["stripe"],
    "Razorpay": ["razorpay"],
    "GitLab CI/CD": ["ci/cd", "gitlab", "github actions"],
    "System Design & LLD": ["system design", "lld", "solid", "design patterns"],
}

PRIMARY_LANGUAGES = {"Python", "PHP", "TypeScript", "Node.js", "React.js", "FastAPI", "Laravel"}


def _word_match(alias: str, text_lower: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(alias.lower()) + r"(?![a-z0-9])"
    return bool(re.search(pattern, text_lower))


def extract_jd_keywords(jd_text: str):
    """Extract canonical technical keywords matched in target job description."""
    if not jd_text:
        return []
    text_lower = jd_text.lower()
    matched = []
    for canonical, aliases in TECH_ALIASES.items():
        if any(_word_match(alias, text_lower) for alias in aliases):
            matched.append(canonical)
    return matched


def score_text_against_keywords(keywords_list, text, jd_keywords, extra_stack_text=""):
    """Score relevance of an item/bullet/project against matched JD keywords."""
    if not jd_keywords:
        return 0
    score = 0
    combined_kws = " ".join(keywords_list).lower()
    clean_text = re.sub(r"<[^>]+>", "", text).lower()
    stack_lower = extra_stack_text.lower()

    for kw in jd_keywords:
        aliases = TECH_ALIASES.get(kw, [kw.lower()])
        weight = 5 if kw in PRIMARY_LANGUAGES else 3
        if stack_lower and any(_word_match(a, stack_lower) for a in aliases):
            score += weight + 2
        elif any(_word_match(a, combined_kws) for a in aliases):
            score += weight
        elif any(_word_match(a, clean_text) for a in aliases):
            score += 2
    return score


def prioritize_skill_items(items, jd_keywords):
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


def select_experience_bullets(exp, jd_keywords, max_bullets=5):
    """Select top bullets while always pinning flagship 'always_include' bullets at #1."""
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


def select_projects(projects, jd_keywords, max_projects=3):
    """Pick the top N portfolio projects tailored to the target job description."""
    scored = []
    for idx, p in enumerate(projects):
        proj_text = p.get("name", "") + " " + p.get("tech", "") + " " + " ".join(p.get("bullets", []))
        score = score_text_against_keywords(
            p.get("keywords", []), proj_text, jd_keywords, extra_stack_text=p.get("tech", "")
        )
        scored.append((score, -idx, p))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [item[2] for item in scored[:max_projects]]


def render_resume(vault, jd_keywords, target_role=None, max_webkul_bullets=5, max_projects=3, density="normal"):
    basics = vault["basics"]
    headline_role = target_role or basics["default_headline"]
    headline = f"{headline_role}  •  1.5+ Yrs Experience  •  {basics['availability']}"

    top_skills_list = jd_keywords[:5] if jd_keywords else ["Node.js", "TypeScript", "Python", "RabbitMQ", "PostgreSQL/Redis"]
    summary = basics["base_summary"].replace("{TOP_SKILLS}", ", ".join(top_skills_list))

    # Skills HTML
    skills_html = []
    for group in vault["skills"]:
        vals = prioritize_skill_items(group["items"], jd_keywords)
        skills_html.append(
            f'<div class="skills-row"><span class="cat">{group["category"]}:</span> '
            f'<span class="vals">{vals}</span></div>'
        )

    # Experience HTML
    exp_html = []
    for idx, exp in enumerate(vault.get("experience", [])):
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

    # Projects HTML
    chosen_projects = select_projects(vault.get("projects", []), jd_keywords, max_projects=max_projects)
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

    # Education HTML (Clean 2-line FAANG layout — MCA Only, zero ugly line wrap)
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
        font_size = "8.8pt"
        line_height = "1.28"
        section_gap = "5px"
        bullet_gap = "1.4px"
    else:
        page_margin = "0.36in 0.42in"
        font_size = "9.1pt"
        line_height = "1.32"
        section_gap = "6.5px"
        bullet_gap = "1.8px"

    template_path = Path(__file__).parent.parent / "templates" / "ats_resume_template.html"
    html = template_path.read_text()

    replacements = {
        "{{ name }}": basics["name"],
        "{{ headline }}": headline,
        "{{ location }}": basics["location"],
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
    """Count exact PDF pages from PDF object tree without external libraries."""
    data = Path(pdf_path).read_bytes()
    matches = re.findall(rb"/Type\s*/Page\b", data)
    return len(matches)


def compile_pdf(html_content: str, output_pdf_path: str):
    temp_html = Path(output_pdf_path).with_suffix(".html")
    temp_html.write_text(html_content)

    cmd = [
        CHROME_BIN,
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={output_pdf_path}",
        str(temp_html),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if temp_html.exists():
        temp_html.unlink()
    return output_pdf_path


def main():
    parser = argparse.ArgumentParser(description="Compile tailored 2025-2026 FAANG-standard 1-page resume")
    parser.add_argument("--jd", type=str, default="", help="Job description text or file path")
    parser.add_argument("--role", type=str, default=None, help="Target role title for header tagline")
    parser.add_argument("--output", type=str, default="Ritesh_Yadav_Resume.pdf", help="Output PDF filename")
    args = parser.parse_args()

    vault_path = Path(__file__).parent / "master_vault.json"
    vault = json.loads(vault_path.read_text())

    jd_text = Path(args.jd).read_text() if args.jd and os.path.exists(args.jd) else args.jd
    matched_kws = extract_jd_keywords(jd_text)

    out_dir = Path(__file__).parent.parent / "output"
    out_dir.mkdir(exist_ok=True)
    out_pdf = out_dir / args.output

    attempts = [
        (5, 3, "normal"),
        (5, 3, "tight"),
        (4, 2, "normal"),
    ]
    pages = 0
    selected_projects = []
    for webkul_n, proj_n, density in attempts:
        html, selected_projects = render_resume(
            vault, matched_kws, target_role=args.role,
            max_webkul_bullets=webkul_n, max_projects=proj_n, density=density
        )
        compile_pdf(html, str(out_pdf))
        pages = count_pdf_pages(str(out_pdf))
        if pages == 1:
            break

    print(f"[*] Matched JD Keywords ({len(matched_kws)}): {matched_kws}")
    print(f"[*] Selected Projects: {[p['name'] for p in selected_projects]}")
    print(f"[*] Compiled PDF: {out_pdf} (Pages: {pages})")


if __name__ == "__main__":
    main()
