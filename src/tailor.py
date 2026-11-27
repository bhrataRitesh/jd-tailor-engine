#!/usr/bin/env python3
"""
JD-Tailor Engine — Compiles elite FAANG / Jake's format ATS-optimized resumes.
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
    known_tech = [
        "Node.js", "TypeScript", "React", "Next.js", "Python", "FastAPI", "PHP", "Laravel",
        "NestJS", "Express", "RabbitMQ", "BullMQ", "Redis", "PostgreSQL", "MySQL", "MongoDB",
        "AWS", "Docker", "pgvector", "Stripe", "Razorpay", "Playwright", "REST", "Microservices"
    ]
    matched = []
    text_lower = jd_text.lower()
    for tech in known_tech:
        pattern = r'\b' + re.escape(tech.lower()) + r'\b'
        if re.search(pattern, text_lower):
            matched.append(tech)
    return matched

def rank_bullets(bullets, matched_keywords):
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

def render_resume(vault, jd_keywords):
    basics = vault["basics"]
    skills = vault["skills"]

    # Education HTML
    edu_html = []
    for e in vault.get("education", []):
        edu_html.append(f"""
        <div class="entry-header">
          <div class="left-col">
            <span class="bold-title">{e['institution']}</span>
          </div>
          <div class="right-col">{e['period']}</div>
        </div>
        <div class="entry-header" style="margin-top: 0.5px;">
          <div class="left-col"><span class="italic-sub">{e['degree']}</span> — <strong>{e['score']}</strong></div>
          <div class="right-col" style="color: #4b5563;">{e['location']}</div>
        </div>
        """)

    # Experience HTML
    exp_html = []
    for exp in vault.get("experience", []):
        ranked_bullets = rank_bullets(exp.get("bullets", []), jd_keywords)
        bullets_li = "".join([f"<li>{b}</li>" for b in ranked_bullets])
        exp_html.append(f"""
        <div class="entry-header">
          <div class="left-col">
            <span class="bold-title">{exp['role']}</span> — <span class="italic-sub">{exp['company']}</span>
          </div>
          <div class="right-col">{exp['period']} | {exp['location']}</div>
        </div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    # Projects HTML
    proj_html = []
    for p in vault.get("projects", []):
        bullets_li = "".join([f"<li>{b}</li>" for b in p.get("bullets", [])])
        links_parts = []
        if p.get("github"):
            links_parts.append(f'<a href="{p["github"]}">Code</a>')
        if p.get("live"):
            links_parts.append(f'<a href="{p["live"]}">Live App</a>')
        links_str = f" [{', '.join(links_parts)}]" if links_parts else ""

        proj_html.append(f"""
        <div class="entry-header">
          <div class="left-col">
            <span class="bold-title">{p['name']}</span>{links_str} <span class="italic-sub">| {p['tech']}</span>
          </div>
          <div class="right-col">{p['period']}</div>
        </div>
        <ul class="bullets">
          {bullets_li}
        </ul>
        """)

    template_path = Path(__file__).parent.parent / "templates" / "ats_resume_template.html"
    with open(template_path) as f:
        html = f.read()

    html = html.replace("{{ name }}", basics["name"])
    html = html.replace("{{ location }}", basics["location"])
    html = html.replace("{{ phone }}", basics["phone"])
    html = html.replace("{{ email }}", basics["email"])
    html = html.replace("{{ links.portfolio }}", basics["links"]["portfolio"])
    html = html.replace("{{ links.linkedin }}", basics["links"]["linkedin"])
    html = html.replace("{{ links.github }}", basics["links"]["github"])
    html = html.replace("{{ skills.languages }}", ", ".join(skills["languages"]))
    html = html.replace("{{ skills.frameworks }}", ", ".join(skills["backend"]))
    html = html.replace("{{ skills.databases }}", ", ".join(skills["databases_caching"]))
    html = html.replace("{{ skills.cloud }}", ", ".join(skills["cloud_devops"]))
    html = html.replace("{{ education_html }}", "\n".join(edu_html))
    html = html.replace("{{ experience_html }}", "\n".join(exp_html))
    html = html.replace("{{ projects_html }}", "\n".join(proj_html))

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
    parser = argparse.ArgumentParser(description="Tailor FAANG-standard resume to target JD")
    parser.add_argument("--jd", type=str, default="", help="Job description text or file path")
    parser.add_argument("--output", type=str, default="Ritesh_Yadav_Resume.pdf", help="Output PDF filename")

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

    html = render_resume(vault, matched_kws)
    out_dir = Path(__file__).parent.parent / "output"
    out_dir.mkdir(exist_ok=True)
    out_pdf = out_dir / args.output

    print(f"[*] Compiling FAANG-Standard PDF via Chrome Headless...")
    compile_pdf(html, str(out_pdf))
    print(f"[✓] Generated verified ATS resume: {out_pdf}")

if __name__ == "__main__":
    main()
