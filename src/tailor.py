#!/usr/bin/env python3
"""
JD-Tailor Engine — Compiles ATS-optimized resumes customized to any target Job Description.
"""

import sys
import os
import json
import re
import subprocess
import argparse
from pathlib import Path

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

def extract_jd_keywords(jd_text: str):
    """Simple keyword extraction scoring against common engineering tech terms."""
    known_tech = [
        "Node.js", "TypeScript", "React", "Next.js", "Python", "FastAPI", "PHP", "Laravel",
        "NestJS", "Express", "RabbitMQ", "Redis", "PostgreSQL", "MySQL", "MongoDB",
        "AWS", "Docker", "pgvector", "Stripe", "REST", "GraphQL", "Microservices"
    ]
    matched = []
    text_lower = jd_text.lower()
    for tech in known_tech:
        pattern = r'\b' + re.escape(tech.lower()) + r'\b'
        if re.search(pattern, text_lower):
            matched.append(tech)
    return matched

def rank_bullets(bullets, matched_keywords):
    """Sort and emphasize bullets based on match with target JD keywords."""
    scored = []
    for b in bullets:
        score = 0
        b_kws = b.get("keywords", [])
        for kw in b_kws:
            for m in matched_keywords:
                if kw.lower() in m.lower() or m.lower() in kw.lower():
                    score += 2
        text = b.get("text", "")
        for m in matched_keywords:
            if m.lower() in text.lower():
                score += 1
        scored.append((score, text))
    
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s[1] for s in scored]

def render_resume(vault, jd_keywords, target_title=None):
    basics = vault["basics"]
    skills = vault["skills"]
    
    headline = target_title or basics["label"]
    if jd_keywords:
        top_kws = ", ".join(jd_keywords[:4])
        headline = f"{headline} ({top_kws}) — Immediate Joiner"

    # Build Experience HTML
    exp_html = []
    for exp in vault.get("experience", []):
        ranked_bullets = rank_bullets(exp.get("bullets", []), jd_keywords)
        bullets_li = "".join([f"<li>{b}</li>" for b in ranked_bullets])
        exp_html.append(f"""
        <div class="entry-header">
          <div><span class="entry-title">{exp['role']}</span> — <span class="entry-subtitle">{exp['company']}</span></div>
          <div class="entry-meta">{exp['period']} | {exp['location']}</div>
        </div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    # Build Projects HTML
    proj_html = []
    for p in vault.get("projects", []):
        bullets_li = "".join([f"<li>{b}</li>" for b in p.get("bullets", [])])
        links_str = ""
        if p.get("live"):
            links_str += f' | <a href="{p["live"]}">Live App</a>'
        proj_html.append(f"""
        <div class="entry-header">
          <div><span class="entry-title">{p['name']}</span>{links_str}</div>
          <div class="entry-meta">{p['period']}</div>
        </div>
        <div style="font-size: 8.5pt; color: #4b5563; margin-top: 1px;">Stack: {', '.join(p['tech'])}</div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    # Build Education HTML
    edu_html = []
    for e in vault.get("education", []):
        edu_html.append(f"""
        <div class="entry-header">
          <div><span class="entry-title">{e['degree']}</span> — <span class="entry-subtitle">{e['institution']}</span></div>
          <div class="entry-meta">{e['period']} | Score: {e['score']}</div>
        </div>
        """)

    template_path = Path(__file__).parent.parent / "templates" / "ats_resume_template.html"
    with open(template_path) as f:
        html = f.read()

    html = html.replace("{{ name }}", basics["name"])
    html = html.replace("{{ role_headline }}", headline)
    html = html.replace("{{ location }}", basics["location"])
    html = html.replace("{{ phone }}", basics["phone"])
    html = html.replace("{{ email }}", basics["email"])
    html = html.replace("{{ links.portfolio }}", basics["links"]["portfolio"])
    html = html.replace("{{ links.linkedin }}", basics["links"]["linkedin"])
    html = html.replace("{{ links.github }}", basics["links"]["github"])
    html = html.replace("{{ summary }}", basics["summary"])
    html = html.replace("{{ skills.languages }}", ", ".join(skills["languages"]))
    html = html.replace("{{ skills.backend }}", ", ".join(skills["backend"]))
    html = html.replace("{{ skills.frontend }}", ", ".join(skills["frontend"]))
    html = html.replace("{{ skills.databases }}", ", ".join(skills["databases_caching"]))
    html = html.replace("{{ skills.cloud }}", ", ".join(skills["cloud_devops"]))
    html = html.replace("{{ experience_html }}", "\n".join(exp_html))
    html = html.replace("{{ projects_html }}", "\n".join(proj_html))
    html = html.replace("{{ education_html }}", "\n".join(edu_html))

    return html

def compile_pdf(html_content: str, output_pdf_path: str):
    temp_html = Path(output_pdf_path).with_suffix(".html")
    with open(temp_html, "w") as f:
        f.write(html_content)

    cmd = [
        CHROME_BIN,
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={output_pdf_path}",
        str(temp_html)
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if temp_html.exists():
        temp_html.unlink()
    return output_pdf_path

def main():
    parser = argparse.ArgumentParser(description="Tailor resume to target JD")
    parser.add_argument("--jd", type=str, help="Job description text or file path")
    parser.add_argument("--role", type=str, default="Software Engineer", help="Target role title")
    parser.add_argument("--output", type=str, default="tailored_resume.pdf", help="Output PDF filename")

    args = parser.parse_args()

    vault_path = Path(__file__).parent / "master_vault.json"
    with open(vault_path) as f:
        vault = json.load(f)

    jd_text = ""
    if args.jd:
        if os.path.exists(args.jd):
            with open(args.jd) as f:
                jd_text = f.read()
        else:
            jd_text = args.jd

    matched_kws = extract_jd_keywords(jd_text)
    print(f"[*] Matched JD keywords: {matched_kws}")

    html = render_resume(vault, matched_kws, target_title=args.role)
    out_dir = Path(__file__).parent.parent / "output"
    out_dir.mkdir(exist_ok=True)
    out_pdf = out_dir / args.output

    print(f"[*] Compiling PDF via Chrome Headless...")
    compile_pdf(html, str(out_pdf))
    print(f"[✓] Tailored ATS resume generated successfully: {out_pdf}")

if __name__ == "__main__":
    main()
