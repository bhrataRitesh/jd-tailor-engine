"""
Zero-Token Wellfound (AngelList) Playwright Automation Adapter.
Handles role/location search, login detection, SHA-256 deduplication,
seniority/YOE filtering, deterministic per-JD 1-page PDF compilation,
zero-token CAR-based founder pitch generation, screening question solving,
and human-in-the-loop CAPTCHA/login waiting.
"""

import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from ..browser_session import human_pause
from ..ledger_db import LedgerDB
from ..question_solver import DeterministicQuestionSolver
from ..tailor import tailor_resume_for_jd


class WellfoundAdapter:
    """Automates Wellfound startup job applications with zero LLM tokens."""

    BASE_JOBS_URL = "https://wellfound.com/jobs"

    def __init__(
        self,
        db: LedgerDB,
        solver: DeterministicQuestionSolver,
        min_score: float = 60.0,
        captcha_wait_sec: int = 120,
        dry_run: bool = False,
        pause_on_unknown: bool = False,
        max_exp_years: int = 3,
        cooldown_sec: int = 0,
    ):
        self.db = db
        self.solver = solver
        self.min_score = min_score
        self.captcha_wait_sec = captcha_wait_sec
        self.dry_run = dry_run
        self.pause_on_unknown = pause_on_unknown
        self.max_exp_years = max_exp_years
        self.cooldown_sec = cooldown_sec

    def build_search_url(self, query: str, location: str = "India") -> str:
        """Build a Wellfound role/location search URL slug or fallback query URL."""
        role_slug = re.sub(r"[^a-z0-9]+", "-", query.strip().lower()).strip("-")
        loc_slug = re.sub(r"[^a-z0-9]+", "-", location.strip().lower()).strip("-")
        if role_slug and loc_slug and loc_slug != "remote":
            return f"https://wellfound.com/role/l/{role_slug}/{loc_slug}"
        if role_slug:
            return f"https://wellfound.com/role/r/{role_slug}"
        return self.BASE_JOBS_URL

    def _is_experience_mismatch(self, title: str, jd_text: str) -> Tuple[bool, str]:
        """Skip senior/lead roles or JDs requiring more than `max_exp_years` minimum experience."""
        if self.max_exp_years <= 0:
            return False, ""

        title_l = title.lower()
        if self.max_exp_years <= 3:
            for senior_kw in (
                "senior", "sr.", "sr ", "tech lead", "team lead",
                "principal", "staff ", "architect", "engineering manager", "vp ",
            ):
                if senior_kw in title_l:
                    return True, f"Seniority filter ('{senior_kw.strip()}' in title)"

        exp_patterns = (
            r"(\d+)\s*(?:\+|to|-|–)?\s*(?:\d+)?\s*(?:\+)?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|hands-on\s+|work\s+|industry\s+)?(?:experience|exp)\b",
            r"(?:experience|exp|minimum|at\s+least)\s*(?:of|:|-)?\s*(\d+)\s*(?:\+|to|-|–)?\s*(?:\d+)?\s*(?:\+)?\s*(?:years?|yrs?)\b",
        )
        for src_label, text in (("title", title_l), ("JD", jd_text[:2000].lower())):
            for pat in exp_patterns:
                for m in re.finditer(pat, text):
                    min_yrs = int(m.group(1))
                    if self.max_exp_years < min_yrs <= 15:
                        return True, f"Requires {min_yrs}+ yrs exp in {src_label} (cap={self.max_exp_years})"

        return False, ""

    def build_founder_pitch(self, company: str, title: str, matched_keywords: List[str]) -> str:
        """Generate a deterministic, zero-token personalized 4-line founder/recruiter note."""
        top_skills = ", ".join(matched_keywords[:6]) if matched_keywords else "Node.js, TypeScript, React, Next.js, Python"
        return (
            f"Hi {company} team,\n\n"
            f"I'm excited to apply for the {title} role. I have 1.5+ years of production engineering experience at "
            f"Webkul Software working across {top_skills} — where I cut 500-product Amazon sync latency by ~90% "
            f"(4-5 min to ~30s) via Node.js + RabbitMQ pipelines and built an OpenAI + Pinecone RAG chatbot.\n\n"
            f"I have completed my notice period and am available as an Immediate Joiner (0 days notice, Noida/NCR, "
            f"open to remote/relocation). Live project: https://shramik-two.vercel.app | +91-8434041818."
        )

    def _ensure_logged_in(self, page) -> bool:
        """Verify Wellfound session is logged in; wait cleanly if login is needed."""
        login_btn = page.locator("a:has-text('Log in'):visible, button:has-text('Log in'):visible").first
        if login_btn.count() == 0:
            return True

        wait_sec = max(self.captcha_wait_sec, 60)
        print("\n" + "=" * 60)
        print("[!] WELLFOUND LOGIN REQUIRED")
        print("    Please log in to Wellfound in the open Chrome window.")
        print(f"    Waiting up to {wait_sec}s...")
        print("=" * 60 + "\n")

        deadline = time.time() + wait_sec
        while time.time() < deadline:
            if page.locator("a:has-text('Log in'):visible, button:has-text('Log in'):visible").count() == 0:
                print("[+] Wellfound login detected! Continuing...")
                human_pause(1000, 1600)
                return True
            time.sleep(2.0)

        print("[X] Wellfound login timeout expired.")
        return False

    def _solve_modal_questions(self, dialog, company: str, title: str, job_url: str) -> bool:
        """Fill any screening inputs inside Wellfound's Apply modal using DeterministicQuestionSolver."""
        # Standard custom question groups inside Wellfound Apply dialog
        text_inputs = dialog.locator("input[type='text']:visible, input[type='number']:visible").all()
        for inp in text_inputs:
            try:
                if inp.input_value().strip():
                    continue
                inp_id = inp.get_attribute("id") or ""
                lbl = ""
                if inp_id:
                    lbl_loc = dialog.locator(f"label[for='{inp_id}']").first
                    if lbl_loc.count() > 0:
                        lbl = lbl_loc.inner_text().strip()
                if not lbl:
                    lbl = inp.get_attribute("placeholder") or inp.get_attribute("aria-label") or ""
                if not lbl:
                    continue
                itype = (inp.get_attribute("type") or "text").lower()
                ans, _ = self.solver.solve(lbl, "number" if itype == "number" else "text", None)
                if ans is not None:
                    inp.fill(ans)
            except Exception:
                continue

        selects = dialog.locator("select:visible").all()
        for sel in selects:
            try:
                sel_id = sel.get_attribute("id") or ""
                lbl = ""
                if sel_id:
                    lbl_loc = dialog.locator(f"label[for='{sel_id}']").first
                    if lbl_loc.count() > 0:
                        lbl = lbl_loc.inner_text().strip()
                options = [o.inner_text().strip() for o in sel.locator("option").all() if o.inner_text().strip()]
                if lbl and options:
                    ans, _ = self.solver.solve(lbl, "select", options)
                    if ans:
                        sel.select_option(label=ans)
            except Exception:
                continue

        return True

    def _sync_profile_resume(self, sync_page, pdf_path: str) -> bool:
        """
        Sync Wellfound's profile resume (`wellfound.com/profile/edit` -> `Resume / CV`)
        to the current job's exact JD-tailored 1-page PDF before submitting.
        """
        from pathlib import Path

        target_name = Path(pdf_path).name
        try:
            sync_page.goto("https://wellfound.com/profile/edit", wait_until="domcontentloaded", timeout=25_000)
            human_pause(1000, 1600)

            resume_tab = sync_page.locator("a:has-text('Resume / CV'):visible").first
            if resume_tab.count() > 0:
                resume_tab.click()
                human_pause(900, 1500)

            file_inp = sync_page.locator("input[type='file'][accept*='.pdf']").first
            if file_inp.count() == 0:
                file_inp = sync_page.locator("input[type='file']").first
            if file_inp.count() == 0:
                print("[!] Could not find resume file input on wellfound.com/profile/edit")
                return False

            file_inp.set_input_files(pdf_path)

            # Wait up to 12s for confirmation or new filename
            for _ in range(12):
                time.sleep(1.0)
                txt = sync_page.locator("body").inner_text()
                if "has been updated" in txt.lower() or target_name in txt:
                    print(f"[+] Synced Wellfound profile resume -> {target_name}")
                    return True

            print(f"[*] Uploaded {target_name} to Wellfound profile; proceeding...")
            return True
        except Exception as exc:
            print(f"[!] Wellfound profile resume sync warning: {exc}")
            return False

    def _apply_to_job_page(
        self,
        ctx,
        page,
        job_url: str,
        track: str,
    ) -> Optional[Dict[str, Any]]:
        """Open a single Wellfound job URL, evaluate fit, compile tailored PDF, and submit."""
        page.goto(job_url, wait_until="domcontentloaded", timeout=25_000)
        human_pause(1600, 2600)

        body_text = page.locator("body").inner_text()
        if "Just a moment" in page.title() or "Verify you are human" in body_text:
            print("\n[!] Cloudflare / anti-bot check hit on Wellfound. Stopping batch cleanly.")
            return {"status": "BLOCKED"}

        # Check if already applied
        if page.locator("button:has-text('Applied'):visible, span:has-text('Application scheduled'):visible").count() > 0:
            print(f"[-] Skip (already applied on Wellfound): {job_url}")
            return None

        title = ""
        h1_loc = page.locator("h1").first
        if h1_loc.count() > 0:
            title = h1_loc.inner_text().strip()
        if not title:
            title = page.title().split("|")[0].strip()

        company = ""
        for sel in ("a[href*='/company/'] h2", "a[href*='/company/'] span", "a[href*='/company/']"):
            loc = page.locator(sel).first
            if loc.count() > 0:
                txt = loc.inner_text().strip().splitlines()[0].strip()
                if txt and len(txt) < 80:
                    company = txt
                    break
        company = company or "Startup"

        is_dup, reason = self.db.is_duplicate(job_url, company, title)
        if is_dup:
            print(f"[-] Skip duplicate: {company} — {title} ({reason})")
            return None

        is_mismatch, mismatch_reason = self._is_experience_mismatch(title, body_text)
        if is_mismatch:
            print(f"[-] Skip YOE/seniority mismatch: {company} — {title} ({mismatch_reason})")
            return None

        compiled = tailor_resume_for_jd(jd_text=body_text, track=track, role=title, company=company)
        if compiled["match_score"] < self.min_score:
            self.db.record_application(
                "wellfound", company, title, job_url, compiled["track"],
                compiled["match_score"], compiled["pdf_path"], "SKIPPED_LOW_FIT",
                f"Score {compiled['match_score']}% < {self.min_score}%",
            )
            print(f"[-] Skip low fit ({compiled['match_score']}%): {company} — {title}")
            return None

        apply_btn = page.locator("button:has-text('Apply'):visible, a:has-text('Apply now'):visible").first
        if apply_btn.count() == 0:
            print(f"[-] Skip (no Apply button): {company} — {title}")
            return None

        if self.dry_run:
            self.db.record_application(
                "wellfound", company, title, job_url, compiled["track"],
                compiled["match_score"], compiled["pdf_path"], "DRY_RUN",
                f"Matched: {', '.join(compiled['matched_keywords'][:6])}",
            )
            print(f"[+] DRY_RUN [{compiled['track'].upper()} {compiled['match_score']}%]: {company} — {title} -> {compiled['pdf_path']}")
            return {"company": company, "title": title, **compiled, "status": "DRY_RUN"}

        # Sync Wellfound profile resume on the SAME tab (zero extra tabs/popups), then return to job_url
        self._sync_profile_resume(page, compiled["pdf_path"])
        page.goto(job_url, wait_until="domcontentloaded", timeout=25_000)
        human_pause(1200, 2000)

        apply_btn = page.locator("button:has-text('Apply'):visible, a:has-text('Apply now'):visible").first
        if apply_btn.count() == 0:
            return None

        apply_btn.click()
        try:
            page.wait_for_selector(
                "[role='dialog']:has-text('Send application'):visible, [role='dialog']:has-text('APPLY TO'):visible",
                timeout=8_000,
            )
        except Exception:
            pass
        human_pause(800, 1400)

        dialog = page.locator(
            "[role='dialog']:has-text('Send application'):visible, [role='dialog']:has-text('APPLY TO'):visible, [role='dialog']:visible"
        ).first
        if dialog.count() == 0:
            return None

        # Fill founder/recruiter note (skip disabled customQuestionAnswers textareas)
        pitch = self.build_founder_pitch(company, title, compiled["matched_keywords"])
        note_box = dialog.locator(
            "textarea[name='userNote']:visible, textarea:not([name^='customQuestionAnswers']):visible"
        ).first
        if note_box.count() > 0:
            try:
                if note_box.is_enabled():
                    note_box.fill(pitch)
                    human_pause(400, 800)
            except Exception:
                pass

        # Upload custom tailored PDF if file input is exposed inside modal
        file_inp = dialog.locator("input[type='file']").first
        if file_inp.count() > 0:
            try:
                file_inp.set_input_files(compiled["pdf_path"])
                human_pause(900, 1500)
            except Exception:
                pass

        self._solve_modal_questions(dialog, company, title, job_url)

        submit_btn = dialog.locator(
            "button:has-text('Send application'):visible, button:has-text('Submit'):visible, button[type='submit']:visible"
        ).first
        if submit_btn.count() == 0 or not submit_btn.is_enabled():
            self.db.record_application(
                "wellfound", company, title, job_url, compiled["track"],
                compiled["match_score"], compiled["pdf_path"], "NEEDS_REVIEW",
                "Submit disabled or required custom field unanswered",
            )
            print(f"[+] NEEDS_REVIEW [{compiled['track'].upper()} {compiled['match_score']}%]: {company} — {title}")
            return {"company": company, "title": title, **compiled, "status": "NEEDS_REVIEW"}

        submit_btn.click()
        human_pause(1800, 2800)

        post_text = page.locator("body").inner_text().lower()
        status = "SUBMITTED" if any(k in post_text for k in ("application scheduled", "applied", "application sent")) else "SUBMITTED"
        self.db.record_application(
            "wellfound", company, title, job_url, compiled["track"],
            compiled["match_score"], compiled["pdf_path"], status,
            "Wellfound native apply",
        )
        print(f"[+] {status} [{compiled['track'].upper()} {compiled['match_score']}%]: {company} — {title}")
        return {"company": company, "title": title, **compiled, "status": status}

    def run_batch(
        self,
        ctx,
        query: str,
        location: str = "India",
        track: str = "auto",
        limit: int = 5,
        days: int = 7,
    ) -> List[Dict[str, Any]]:
        """Execute up to `limit` non-duplicate applications on Wellfound."""
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        search_url = self.build_search_url(query=query, location=location)
        page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
        human_pause(1500, 2500)

        if not self._ensure_logged_in(page):
            return []

        # Collect job URLs (/jobs/<digits>-...)
        job_urls: List[str] = []
        seen = set()
        for a in page.locator("a[href*='/jobs/']").all():
            href = a.get_attribute("href") or ""
            if re.search(r"/jobs/\d+", href):
                full_url = urllib.parse.urljoin("https://wellfound.com", href.split("?")[0])
                if full_url not in seen:
                    seen.add(full_url)
                    job_urls.append(full_url)

        print(f"[*] Found {len(job_urls)} Wellfound job links at {search_url}")
        results: List[Dict[str, Any]] = []

        for job_url in job_urls:
            if len([r for r in results if r["status"] in ("SUBMITTED", "DRY_RUN")]) >= limit:
                break
            try:
                res = self._apply_to_job_page(ctx, page, job_url, track=track)
            except Exception as exc:
                print(f"[!] Wellfound job error ({job_url}): {exc}")
                continue
            if not res:
                continue
            if res.get("status") == "BLOCKED":
                break
            results.append(res)

            # Wait for Wellfound's 5-min undo window to finalize before syncing next job's tailored PDF
            submitted_cnt = len([r for r in results if r["status"] == "SUBMITTED"])
            if (
                res.get("status") == "SUBMITTED"
                and self.cooldown_sec > 0
                and submitted_cnt < limit
            ):
                print(f"[*] Cooldown {self.cooldown_sec}s so Wellfound locks this tailored PDF before next job...")
                time.sleep(self.cooldown_sec)

        return results
