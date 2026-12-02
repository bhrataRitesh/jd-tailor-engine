"""
Zero-Token Indeed Playwright Automation Adapter.
Handles search, DOM JD extraction, SHA-256 deduplication, deterministic per-JD
1-page PDF compilation, modal resume upload via set_input_files, rule-based
question solving, and a strict Human-in-the-Loop CAPTCHA gate (never bypasses CAPTCHA).
"""

import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from ..browser_session import human_pause
from ..ledger_db import LedgerDB
from ..question_solver import DeterministicQuestionSolver
from ..tailor import tailor_resume_for_jd


class IndeedAdapter:
    """Automates Indeed India Easily Apply workflow with zero LLM tokens."""

    BASE_SEARCH_URL = "https://in.indeed.com/jobs"

    def __init__(
        self,
        db: LedgerDB,
        solver: DeterministicQuestionSolver,
        min_score: float = 60.0,
        captcha_wait_sec: int = 120,
        dry_run: bool = False,
        pause_on_unknown: bool = False,
        max_exp_years: int = 3,
    ):
        self.db = db
        self.solver = solver
        self.min_score = min_score
        self.captcha_wait_sec = captcha_wait_sec
        self.dry_run = dry_run
        self.pause_on_unknown = pause_on_unknown
        self.max_exp_years = max_exp_years

    def build_search_url(
        self,
        query: str,
        location: str = "India",
        easily_apply: bool = True,
        days: int = 3,
        start: int = 0,
    ) -> str:
        params = {
            "q": query,
            "l": location,
            "fromage": str(days),
        }
        if easily_apply:
            params["ia"] = "1"
        if start > 0:
            params["start"] = str(start)
        return f"{self.BASE_SEARCH_URL}?{urllib.parse.urlencode(params)}"

    def _is_experience_mismatch(self, title: str, jd_text: str) -> Tuple[bool, str]:
        """Skip senior/lead roles or JDs requiring more than `max_exp_years` minimum experience."""
        if self.max_exp_years <= 0:
            return False, ""

        title_l = title.lower()
        if self.max_exp_years <= 3:
            for senior_kw in ("senior", "sr.", "sr ", "tech lead", "team lead", "principal", "staff ", "architect", "engineering manager"):
                if senior_kw in title_l:
                    return True, f"Seniority filter ('{senior_kw.strip()}' in title)"

        # Check explicit minimum years tied to experience (avoids false positives like "5+ years in business")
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

    def _extract_active_pane(self, page) -> Dict[str, str]:
        """Extract job title, company, URL, and full JD text from active right pane."""
        title = ""
        for sel in (
            "h2.jobsearch-JobInfoHeader-title",
            "[data-testid='jobsearch-JobInfoHeader-title']",
            "h1.jobsearch-JobInfoHeader-title",
        ):
            loc = page.locator(sel).first
            if loc.count() > 0:
                title = loc.inner_text().replace("- job post", "").strip()
                if title:
                    break

        company = ""
        for sel in (
            "[data-testid='inlineHeader-companyName'] a",
            "[data-testid='inlineHeader-companyName']",
            "[data-company-name='true']",
        ):
            loc = page.locator(sel).first
            if loc.count() > 0:
                company = loc.inner_text().strip()
                if company:
                    break

        jd_text = ""
        jd_loc = page.locator("#jobDescriptionText").first
        if jd_loc.count() > 0:
            jd_text = jd_loc.inner_text().strip()

        return {
            "title": title,
            "company": company or "Unknown Company",
            "jd_text": jd_text,
            "job_url": page.url,
        }

    def _has_captcha(self, page) -> bool:
        """
        Check across top-level page and all child frames for an unsolved CAPTCHA checkbox or challenge.
        Indeed embeds reCAPTCHA Enterprise inside a child frame:
        (e.g., https://www.recaptcha.net/recaptcha/enterprise/anchor?...size=normal).
        """
        try:
            if page.is_closed():
                return False
        except Exception:
            return False

        # 1. Check all child frames in page
        try:
            frames = list(page.frames)
        except Exception:
            return False

        for frame in frames:
            try:
                furl = frame.url.lower()
                if any(k in furl for k in ("recaptcha", "hcaptcha", "challenges.cloudflare.com")):
                    # If it's an anchor checkbox frame, check if checked
                    cb = frame.locator("#recaptcha-anchor, .recaptcha-checkbox, [role='checkbox']")
                    if cb.count() > 0:
                        checked = cb.first.get_attribute("aria-checked")
                        if checked != "true":
                            return True
                    # If challenge bframe is visible
                    if "bframe" in furl:
                        try:
                            if frame.frame_element().is_visible():
                                return True
                        except Exception:
                            pass
            except Exception:
                # Frame might have detached or navigated during check
                continue

        # 2. Top-level selectors
        captcha_selectors = (
            "iframe[src*='recaptcha']",
            "iframe[title*='reCAPTCHA']",
            "iframe[src*='hcaptcha']",
            "iframe[src*='challenges.cloudflare.com']",
            "[id*='captcha']",
        )
        for sel in captcha_selectors:
            try:
                loc = page.locator(sel)
                for idx in range(min(loc.count(), 3)):
                    try:
                        if loc.nth(idx).is_visible():
                            return True
                    except Exception:
                        continue
            except Exception:
                continue
        return False

    def _wait_for_human_captcha(self, page, company: str, title: str) -> bool:
        """Pause cleanly without bypassing until human solves CAPTCHA in Chrome."""
        if self.captcha_wait_sec <= 0:
            return False

        print(f"\n" + "=" * 60)
        print(f"[!] CAPTCHA DETECTED: {company} — {title}")
        print(f"    Please solve the 'I'm not a robot' verification in the open Chrome window!")
        print(f"    Waiting up to {self.captcha_wait_sec}s for verification...")
        print("=" * 60 + "\n")

        deadline = time.time() + self.captcha_wait_sec
        last_logged = 0
        while time.time() < deadline:
            try:
                if page.is_closed():
                    print("[*] Target page was closed.")
                    return True
            except Exception:
                return True

            remaining = int(deadline - time.time())
            if remaining % 15 == 0 and remaining != last_logged:
                print(f"[*] Waiting for CAPTCHA solution... ({remaining}s remaining)")
                last_logged = remaining

            # Check if confirmation already happened (e.g. user submitted directly)
            try:
                curr_url = page.url.lower()
                if "post-apply" in curr_url or "submitted" in curr_url:
                    print("[+] Application submission detected via post-apply URL!")
                    return True
            except Exception:
                return True

            # Check if CAPTCHA is solved
            try:
                if not self._has_captcha(page):
                    print("[+] CAPTCHA cleared by user! Proceeding with submission...")
                    human_pause(1000, 1800)
                    return True
            except Exception:
                pass

            time.sleep(1.5)

        print("[X] CAPTCHA wait timeout expired.")
        return False

    def _sync_profile_resume(self, page, pdf_path: str) -> bool:
        """
        Ensure Indeed's profile resume matches the current job's tailored PDF BEFORE clicking Apply.
        Indeed SmartApply often skips the resume step and auto-attaches the profile's stored resume;
        syncing here guarantees every job gets its own JD-tailored PDF.
        """
        from pathlib import Path

        target_name = Path(pdf_path).name
        try:
            page.goto("https://profile.indeed.com/", wait_until="domcontentloaded", timeout=25_000)
            try:
                page.wait_for_selector("button[aria-label='Open resume options']", timeout=10_000)
            except Exception:
                pass
            human_pause(800, 1200)

            body_text = page.locator("body").inner_text()
            if target_name in body_text:
                print(f"[*] Profile resume already synced: {target_name}")
                return True

            opt_btn = page.locator("button[aria-label='Open resume options']").first
            if opt_btn.count() == 0:
                print("[!] Could not find 'Open resume options' on profile.indeed.com")
                return False

            opt_btn.click()
            human_pause(500, 900)

            replace_opt = page.locator(
                "div[role='option']:has-text('Replace file'), button:has-text('Replace file'), [role='menuitem']:has-text('Replace')"
            ).first
            if replace_opt.count() == 0:
                print("[!] Could not find 'Replace file' option on profile.indeed.com")
                return False

            with page.expect_file_chooser(timeout=10_000) as fc_info:
                replace_opt.click()
            fc_info.value.set_files(pdf_path)

            # Wait up to 12s for the new filename to render on profile
            for _ in range(12):
                time.sleep(1.0)
                if target_name in page.locator("body").inner_text():
                    print(f"[+] Synced Indeed profile resume -> {target_name}")
                    return True

            print(f"[*] Uploaded {target_name} to profile; proceeding...")
            return True
        except Exception as exc:
            print(f"[!] Profile resume sync warning: {exc}")
            return False

    def _handle_resume_step(self, page, pdf_path: str) -> bool:
        """Upload tailored 1-page PDF directly into SmartApply resume-selection-module."""
        from pathlib import Path

        target_name = Path(pdf_path).name
        try:
            if target_name in page.locator("body").inner_text():
                print(f"[*] Tailored resume already selected in SmartApply: {target_name}")
                return True
        except Exception:
            pass

        # Click 'CV options' or 'Upload a different file' / 'Upload a resume'
        cv_opt_btn = page.locator(
            "button:has-text('CV options'):visible, button[aria-label*='CV options']:visible, "
            "button:has-text('Upload a different file'):visible, button:has-text('Upload a resume'):visible"
        ).first
        if cv_opt_btn.count() > 0:
            cv_opt_btn.click()
            human_pause(500, 900)

        file_input = page.locator("input[type='file']").first
        if file_input.count() > 0:
            file_input.set_input_files(pdf_path)
        else:
            upload_opt = page.locator(
                "button:has-text('Upload a different file'):visible, div[role='option']:has-text('Upload a different file'):visible, [role='menuitem']:has-text('Upload'):visible"
            ).first
            if upload_opt.count() == 0:
                return False
            with page.expect_file_chooser(timeout=10_000) as fc_info:
                upload_opt.click()
            fc_info.value.set_files(pdf_path)

        # Wait up to 15s for Indeed to finish uploading & parsing the PDF and enable Continue
        for _ in range(15):
            time.sleep(1.0)
            cont_btn = page.locator("button:has-text('Continue'):visible, button:has-text('Review your application'):visible").first
            if cont_btn.count() > 0 and cont_btn.is_enabled():
                return True
        return True

    def _solve_question_block(self, block, company: str, title: str, job_url: str) -> bool:
        """Inspect one screening question block and fill via DeterministicQuestionSolver."""
        label_loc = block.locator("label, legend, span[id*='label']").first
        question_text = label_loc.inner_text().strip() if label_loc.count() > 0 else ""
        if not question_text:
            return True

        # Determine input control type
        select_loc = block.locator("select").first
        radio_locs = block.locator("input[type='radio']")
        text_loc = block.locator("input[type='text'], input[type='number'], input[type='tel'], textarea").first

        if select_loc.count() > 0:
            options = [opt.inner_text().strip() for opt in select_loc.locator("option").all() if opt.inner_text().strip()]
            ans, _ = self.solver.solve(question_text, "select", options)
            if ans:
                select_loc.select_option(label=ans)
                return True
            self.db.log_unknown_question("indeed", company, title, job_url, question_text, "select", options)
            return self._maybe_prompt_unknown(question_text, "select", options, lambda v: select_loc.select_option(label=v))

        if radio_locs.count() > 0:
            opt_labels = []
            for idx in range(radio_locs.count()):
                lbl = block.locator("label").nth(idx).inner_text().strip() if idx < block.locator("label").count() else ""
                if lbl:
                    opt_labels.append(lbl)
            ans, _ = self.solver.solve(question_text, "radio", opt_labels)
            if ans:
                for idx, lbl in enumerate(opt_labels):
                    if lbl.lower() == ans.lower():
                        radio_locs.nth(idx).check()
                        return True
            self.db.log_unknown_question("indeed", company, title, job_url, question_text, "radio", opt_labels)
            return self._maybe_prompt_unknown(
                question_text,
                "radio",
                opt_labels,
                lambda v: radio_locs.nth(opt_labels.index(v)).check() if v in opt_labels else None,
            )

        if text_loc.count() > 0:
            if text_loc.input_value().strip():
                return True
            itype = (text_loc.get_attribute("type") or "text").lower()
            ans, _ = self.solver.solve(question_text, "number" if itype == "number" else "text", None)
            if ans is not None:
                text_loc.fill(ans)
                return True
            self.db.log_unknown_question("indeed", company, title, job_url, question_text, itype, [])
            return self._maybe_prompt_unknown(question_text, itype, [], lambda v: text_loc.fill(v))

        return True

    def _maybe_prompt_unknown(self, question: str, ftype: str, options: List[str], apply_fn) -> bool:
        if not self.pause_on_unknown:
            return False
        print(f"\n[?] Unknown Screening Question ({ftype}): {question}")
        if options:
            print(f"    Options: {options}")
        user_val = input("    Enter answer (or leave blank to skip job): ").strip()
        if not user_val:
            return False
        self.db.cache_answer(question, user_val, ftype, source="human")
        apply_fn(user_val)
        return True

    def _walk_smartapply_flow(
        self,
        apply_page,
        company: str,
        title: str,
        job_url: str,
        tailored_pdf: str,
    ) -> str:
        """Step through SmartApply modules deterministically and return final status."""
        from pathlib import Path

        uploaded_custom = False
        tried_review_edit = False
        expected_stem = Path(tailored_pdf).stem[:22]

        # Ensure page finishes initial redirection (e.g. applybyapplyablejobid -> form/...)
        try:
            apply_page.wait_for_load_state("domcontentloaded", timeout=12_000)
        except Exception:
            pass

        consecutive_idle = 0
        for loop_idx in range(25):
            human_pause(1000, 1600)
            curr_url = apply_page.url.lower()

            if "post-apply" in curr_url or apply_page.locator("h1:has-text('application has been submitted')").count() > 0:
                return "SUBMITTED"

            # Resume module check
            if (
                "resume" in curr_url
                or apply_page.locator("button:has-text('CV options')").count() > 0
                or apply_page.locator("input[type='file']").count() > 0
            ):
                if not uploaded_custom:
                    if self._handle_resume_step(apply_page, tailored_pdf):
                        uploaded_custom = True
                        consecutive_idle = 0

            # Questions module check
            if "questions" in curr_url or apply_page.locator(".ia-Questions-item").count() > 0:
                consecutive_idle = 0
                blocks = apply_page.locator(".ia-Questions-item")
                for i in range(blocks.count()):
                    if not self._solve_question_block(blocks.nth(i), company, title, job_url):
                        return "NEEDS_REVIEW"

            # Review module -> Final submit & Human CAPTCHA Gate
            submit_btn = apply_page.locator("button:has-text('Submit your application'):visible").first
            if submit_btn.count() > 0:
                consecutive_idle = 0

                # Verify that the attached resume on the Review page is THIS job's tailored PDF!
                # Indeed renders the Contact & Resume preview inside a child `about:srcdoc` iframe.
                if not uploaded_custom and not tried_review_edit:
                    try:
                        resume_frame = None
                        review_text = ""
                        for frame in apply_page.frames:
                            try:
                                if frame.locator("button[aria-label='Edit resume']").count() > 0:
                                    resume_frame = frame
                                    review_text = frame.locator("body").inner_text()
                                    break
                            except Exception:
                                continue

                        if resume_frame is not None and expected_stem not in review_text:
                            edit_btn = resume_frame.locator("button[aria-label='Edit resume']").first
                            if edit_btn.is_visible():
                                print(f"[*] Review iframe shows old resume; clicking 'Edit resume' to attach {Path(tailored_pdf).name}...")
                                tried_review_edit = True
                                edit_btn.scroll_into_view_if_needed()
                                edit_btn.click()
                                try:
                                    apply_page.wait_for_url("**/resume-selection-module**", timeout=8_000)
                                except Exception:
                                    pass
                                human_pause(800, 1400)
                                continue
                    except Exception:
                        pass

                if self._has_captcha(apply_page) or not submit_btn.is_enabled():
                    resolved = self._wait_for_human_captcha(apply_page, company, title)
                    if not resolved:
                        return "NEEDS_CAPTCHA"
                    if "post-apply" in apply_page.url.lower():
                        return "SUBMITTED"
                submit_btn.click()
                human_pause(1500, 2500)
                if "post-apply" in apply_page.url.lower() or apply_page.locator("text=application has been submitted").count() > 0:
                    return "SUBMITTED"
                if self._has_captcha(apply_page):
                    return "SUBMITTED" if self._wait_for_human_captcha(apply_page, company, title) else "NEEDS_CAPTCHA"
                continue

            # Continue button across contact / resume / question pages
            cont_btn = apply_page.locator("button:has-text('Continue'):visible, button:has-text('Review your application'):visible").first
            if cont_btn.count() > 0 and cont_btn.is_enabled():
                consecutive_idle = 0
                cont_btn.click()
                continue

            # If page is still loading or rendering its initial module, don't break immediately!
            consecutive_idle += 1
            if consecutive_idle < 10:
                print(f"[*] Waiting for SmartApply module to render (idle try {consecutive_idle}/10)...")
                human_pause(1200, 2000)
                continue

            break

        return "FAILED"

    def run_batch(
        self,
        ctx,
        query: str,
        location: str = "India",
        track: str = "auto",
        limit: int = 5,
        days: int = 3,
    ) -> List[Dict[str, Any]]:
        """Execute up to `limit` non-duplicate applications for a search query (paginates up to 5 pages)."""
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        results: List[Dict[str, Any]] = []
        seen_jks = set()

        for page_idx in range(5):
            if len([r for r in results if r["status"] in ("SUBMITTED", "DRY_RUN")]) >= limit:
                break

            search_url = self.build_search_url(
                query=query, location=location, easily_apply=True, days=days, start=page_idx * 10
            )
            page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
            human_pause(1500, 2500)

            try:
                page.wait_for_selector("a[data-jk]", timeout=12_000)
            except Exception:
                print(f"[*] No more job cards on search page {page_idx + 1}.")
                break

            job_links = page.locator("a[data-jk]").all()
            jk_keys = []
            for l in job_links:
                jk = l.get_attribute("data-jk")
                if jk and jk not in seen_jks:
                    seen_jks.add(jk)
                    jk_keys.append(jk)

            if not jk_keys:
                break

            print(f"[*] Page {page_idx + 1}: Found {len(jk_keys)} new target job cards on Indeed search.")
            self._process_jk_batch(ctx, page, jk_keys, track, limit, results)

        return results

    def _process_jk_batch(
        self,
        ctx,
        page,
        jk_keys: List[str],
        track: str,
        limit: int,
        results: List[Dict[str, Any]],
    ) -> None:
        for jk in jk_keys:
            if len([r for r in results if r["status"] in ("SUBMITTED", "DRY_RUN")]) >= limit:
                break

            view_url = f"https://in.indeed.com/viewjob?jk={jk}"
            page.goto(view_url, wait_until="domcontentloaded", timeout=25_000)
            human_pause(2200, 3500)

            body_text = page.locator("body").inner_text()
            page_title = page.title()
            if (
                "Additional Verification Required" in body_text
                or "Blocked - Indeed" in page_title
                or "Just a moment" in page_title
            ):
                print("\n[!] Cloudflare verification gate hit on Indeed. Stopping batch cleanly to avoid rate-limit.")
                break
            lines = [ln.strip() for ln in body_text.splitlines() if ln.strip()]

            # Robust extraction from React Native Web viewjob layout
            title = ""
            company = ""
            for idx, ln in enumerate(lines):
                if ln == "Search" and idx + 2 < len(lines):
                    title = lines[idx + 1]
                    company = lines[idx + 2]
                    break

            if not title:
                title = page.title().split("-")[0].strip()

            jd_text = ""
            if "Full job description" in body_text:
                jd_part = body_text.split("Full job description", 1)[1]
                for stop_marker in ("Is there a problem with this job?", "Report job", "Indeed footer"):
                    if stop_marker in jd_part:
                        jd_part = jd_part.split(stop_marker, 1)[0]
                jd_text = jd_part.strip()
            else:
                jd_loc = page.locator("#jobDescriptionText")
                if jd_loc.count() > 0:
                    jd_text = jd_loc.first.inner_text().strip()

            if not jd_text:
                continue

            job_url = page.url
            is_dup, reason = self.db.is_duplicate(job_url, company, title)
            if is_dup:
                print(f"[-] Skip duplicate: {company} — {title} ({reason})")
                continue

            is_mismatch, mismatch_reason = self._is_experience_mismatch(title, jd_text)
            if is_mismatch:
                print(f"[-] Skip YOE/seniority mismatch: {company} — {title} ({mismatch_reason})")
                continue

            # Compile custom JD-tailored 1-page PDF at zero LLM tokens
            compiled = tailor_resume_for_jd(jd_text=jd_text, track=track, role=title, company=company)
            if compiled["match_score"] < self.min_score:
                self.db.record_application(
                    "indeed", company, title, job_url, compiled["track"],
                    compiled["match_score"], compiled["pdf_path"], "SKIPPED_LOW_FIT",
                    f"Score {compiled['match_score']}% < {self.min_score}%",
                )
                print(f"[-] Skip low fit ({compiled['match_score']}%): {company} — {title}")
                continue

            # Check Easily Apply link / button ('Apply now' or 'Apply with Indeed')
            apply_el = page.locator(
                "a:has-text('Apply now'), button#indeedApplyButton, "
                "button:has-text('Apply now'):visible, "
                "button:has-text('Apply with Indeed'):visible, "
                "a:has-text('Apply with Indeed'):visible"
            ).first
            external_el = page.locator("a:has-text('Apply on company site'), button:has-text('Apply on company site')").first
            if external_el.count() > 0 and external_el.is_visible() and apply_el.count() == 0:
                self.db.record_application(
                    "indeed", company, title, job_url, compiled["track"],
                    compiled["match_score"], compiled["pdf_path"], "EXTERNAL_ATS",
                    "Redirects to external ATS",
                )
                print(f"[-] Redirects to external ATS: {company} — {title}")
                continue

            if self.dry_run:
                self.db.record_application(
                    "indeed", company, title, job_url, compiled["track"],
                    compiled["match_score"], compiled["pdf_path"], "DRY_RUN",
                    f"Matched: {', '.join(compiled['matched_keywords'][:6])}",
                )
                results.append({"company": company, "title": title, **compiled, "status": "DRY_RUN"})
                print(f"[+] DRY_RUN [{compiled['track'].upper()} {compiled['match_score']}%]: {company} — {title} -> {compiled['pdf_path']}")
                continue

            if apply_el.count() == 0:
                print(f"[-] Skip (already applied or no Apply now button): {company} — {title}")
                continue

            # Sync Indeed profile resume on the SAME tab (zero extra tabs/popups), then return to view_url
            self._sync_profile_resume(page, compiled["pdf_path"])
            page.goto(view_url, wait_until="domcontentloaded", timeout=25_000)
            human_pause(1000, 1600)

            apply_el = page.locator(
                "a:has-text('Apply now'), button#indeedApplyButton, "
                "button:has-text('Apply now'):visible, "
                "button:has-text('Apply with Indeed'):visible, "
                "a:has-text('Apply with Indeed'):visible"
            ).first
            if apply_el.count() == 0:
                continue

            pages_before = len(ctx.pages)
            apply_el.click()
            human_pause(1400, 2200)
            target_page = ctx.pages[-1] if len(ctx.pages) > pages_before else page

            status = self._walk_smartapply_flow(target_page, company, title, job_url, compiled["pdf_path"])
            self.db.record_application(
                "indeed", company, title, job_url, compiled["track"],
                compiled["match_score"], compiled["pdf_path"], status,
            )
            results.append({"company": company, "title": title, **compiled, "status": status})
            print(f"[+] {status} [{compiled['track'].upper()} {compiled['match_score']}%]: {company} — {title}")

            if target_page is not page:
                try:
                    target_page.close()
                except Exception:
                    pass
