"""
Zero-Token Deterministic Screening Question Solver.
Resolves ~90% of Indeed, LinkedIn, Naukri, Cutshort, and Instahyre screening
questions via regex rules, verified vault skills, and SQLite Q&A cache (<1ms, 0 LLM tokens).
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .ledger_db import LedgerDB

DEFAULT_PROFILE_PATH = Path(__file__).resolve().parent / "candidate_profile.json"


def load_candidate_profile(profile_path: Optional[Path] = None) -> Dict[str, Any]:
    path = profile_path or DEFAULT_PROFILE_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _clean_question(label: str) -> str:
    text = (label or "").replace("\n", " ").strip()
    text = re.sub(r"\s*\*+\s*$", "", text)
    text = re.sub(r"\((optional|required)\)", "", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def _extract_numeric_from_option(option: str) -> Optional[Tuple[float, float]]:
    """Parse single number or min-max range from choice label like '1-3 years' or '8 - 10 LPA'."""
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", option)]
    if not nums:
        return None
    if len(nums) >= 2:
        return (nums[0], nums[1])
    low = nums[0]
    lower_opt = option.lower()
    if any(tok in lower_opt for tok in ("+", "above", "more than", "over", "greater")):
        return (low, 9999.0)
    if any(tok in lower_opt for tok in ("less than", "under", "upto", "up to", "below")):
        return (0.0, low)
    return (low, low)


def pick_best_option(desired_value: str, options: List[str]) -> Optional[str]:
    """Select closest choice from dropdown or radio group deterministically."""
    if not options:
        return None

    desired_lower = desired_value.strip().lower()
    # 1. Exact case-insensitive match
    for opt in options:
        if opt.strip().lower() == desired_lower:
            return opt

    # 2. Substring match
    for opt in options:
        opt_l = opt.strip().lower()
        if desired_lower in opt_l or (len(opt_l) > 2 and opt_l in desired_lower):
            return opt

    # 3. Numeric range match (handles "1-3 years" for "2", "0-15 days" for "0", "8-12 LPA" for "9")
    desired_nums = re.findall(r"\d+(?:\.\d+)?", desired_value)
    if desired_nums:
        target_num = float(desired_nums[0])
        for opt in options:
            bounds = _extract_numeric_from_option(opt)
            if bounds and bounds[0] <= target_num <= bounds[1]:
                return opt

    return None


class DeterministicQuestionSolver:
    """Solves employer screening questions using rules + verified stack + SQLite cache."""

    def __init__(self, profile: Optional[Dict[str, Any]] = None, db: Optional[LedgerDB] = None):
        self.profile = profile or load_candidate_profile()
        self.db = db
        self.domain_years: Dict[str, int] = self.profile["experience"]["domain_years"]

    def _detect_tech_years(self, q_lower: str) -> Optional[int]:
        """Match technology mentioned in experience question against verified experience map."""
        for tech_key, yrs in sorted(self.domain_years.items(), key=lambda kv: len(kv[0]), reverse=True):
            if tech_key == "default":
                continue
            pattern = r"(?<![a-z0-9])" + re.escape(tech_key.lower()) + r"(?![a-z0-9])"
            if re.search(pattern, q_lower):
                return yrs
        return None

    def _rule_answer(self, question: str, field_type: str, options: Optional[List[str]]) -> Optional[str]:
        q = _clean_question(question).lower()
        ident = self.profile["identity"]
        comp = self.profile["compensation"]
        avail = self.profile["availability"]
        exp = self.profile["experience"]
        edu = self.profile["education"]
        auth = self.profile["work_authorization"]
        links = self.profile["links"]

        # 1. Salary / CTC / Compensation
        if any(w in q for w in ("ctc", "salary", "compensation", "package", "remuneration", "pay expectation")):
            is_expected = any(w in q for w in ("expected", "expecting", "desired", "target", "asking", "expectation"))
            is_current = any(w in q for w in ("current", "present", "last", "previous", "drawn", "existing"))
            is_monthly = "month" in q or "per month" in q
            is_annual_rupees = any(w in q for w in ("per year", "annum", "annual", "inr", "rupees")) and "lpa" not in q and "lakh" not in q

            if is_current and not is_expected:
                if is_monthly:
                    return str(int(comp["current_ctc_annual"] // 12))
                return str(comp["current_ctc_annual"] if is_annual_rupees else comp["current_ctc_lpa"])
            # Default to Expected CTC when asking salary expectation or generic CTC
            if is_monthly:
                return str(int(comp["expected_ctc_annual"] // 12))
            if is_annual_rupees:
                return str(comp["expected_ctc_annual"])
            return str(comp["expected_ctc_lpa"])

        # 2. Notice Period & Immediate Joining
        if any(w in q for w in ("notice period", "serving notice", "join immediately", "immediate joiner", "earliest start", "how soon can you join")):
            if field_type in ("radio", "select") and options:
                for pref in ("immediate", "0 day", "serving", "already served", "less than 15", "yes"):
                    hit = pick_best_option(pref, options)
                    if hit:
                        return hit
            if any(w in q for w in ("are you", "can you", "available immediately", "already served", "negotiable")):
                return "Yes"
            if field_type == "number" or any(w in q for w in ("in days", "days", "weeks", "months")):
                return "0"
            return "Immediate Joiner (0 days notice — already served)"

        # 3. Years of Experience Questions vs Binary Yes/No Skill Confirmation
        yes_no_options = (
            options is not None
            and len(options) >= 2
            and {o.strip().lower() for o in options}.issuperset({"yes", "no"})
        )
        asks_binary_exp = q.startswith(("do you have", "have you worked", "are you proficient", "are you experienced"))
        if (asks_binary_exp or yes_no_options) and any(
            w in q for w in ("experience", "proficient", "worked with", "knowledge of", "familiar with")
        ):
            if any(w in q for w in ("software", "full stack", "backend", "web development", "development")):
                return "Yes"
            matched = self._detect_tech_years(q)
            return "Yes" if matched is not None else "No"

        if any(w in q for w in ("years of experience", "how many years", "work experience", "relevant experience", "total experience", "experience in", "experience with")):
            if any(w in q for w in ("total", "overall", "relevant", "software", "full stack", "fullstack", "backend", "web development")):
                yrs = exp["total_years"]
            else:
                tech_yrs = self._detect_tech_years(q)
                yrs = tech_yrs if tech_yrs is not None else 0

            if field_type in ("radio", "select") and options:
                hit = pick_best_option(str(yrs), options)
                if hit:
                    return hit
            return str(yrs)

        # 4. Education / Degree
        if any(w in q for w in ("master", "mca", "bachelor", "degree", "highest level of education", "highest qualification", "completed")):
            if any(w in q for w in ("have you completed", "do you have", "possess")):
                return "Yes"
            if field_type in ("radio", "select") and options:
                for pref in ("Master", "MCA", "Post Graduate", "Bachelor", "Yes"):
                    hit = pick_best_option(pref, options)
                    if hit:
                        return hit
            if "year" in q or "passout" in q:
                return str(edu["graduation_year"])
            if "cgpa" in q or "percentage" in q:
                return edu["percentage"] if "percentage" in q else edu["cgpa"]
            return edu["highest_degree"]

        # 5. Location / Relocate / Commute / Onsite / Hybrid / Shift / Interest
        if any(w in q for w in ("current city", "current location", "which city", "where are you located")):
            return ident["city"]
        if any(w in q for w in ("commut", "relocat", "onsite", "on-site", "in-person", "work from office", "work-from-office", "hybrid", "shift", "night shift", "rotational")):
            if field_type in ("radio", "select") and options:
                return pick_best_option("Yes", options) or "Yes"
            return "Yes, comfortable and open to relocating immediately." if field_type == "text" else "Yes"
        if any(w in q for w in ("would you be interested", "are you interested", "interested in this")):
            if field_type in ("radio", "select") and options:
                return pick_best_option("Yes", options) or "Yes"
            return "Yes, I am interested and available to join immediately."

        # 5b. Tech Stack / Technologies Worked On
        if any(w in q for w in ("technologies you have worked", "tech stack", "frameworks", "programming languages", "tools you have used")):
            return "Node.js, Express.js, React.js, Next.js, TypeScript, MongoDB, PostgreSQL, Redis, Python, FastAPI, PHP, Laravel, Docker, AWS"

        # 6. Work Authorization / Background Check / Sponsorship
        if any(w in q for w in ("require visa", "sponsorship", "need sponsorship")):
            return "No"
        if any(w in q for w in ("authorized to work", "legally authorized", "background check", "eligible to work")):
            return "Yes" if auth["authorized_india"] else "No"

        # 7. Language Proficiency
        if "english" in q and any(w in q for w in ("speak", "proficiency", "fluent", "level")):
            if options:
                for pref in ("Fluent", "Native", "Professional", "Proficient", "Yes"):
                    hit = pick_best_option(pref, options)
                    if hit:
                        return hit
            return "Yes" if "do you speak" in q else "Fluent"

        # 8. Portfolio / Links / Contact
        if "linkedin" in q:
            return links["linkedin"]
        if "github" in q:
            return links["github"]
        if "portfolio" in q or "website" in q:
            return links["portfolio"]
        if "leetcode" in q:
            return links["leetcode"]
        if "phone" in q or "mobile" in q or "contact number" in q:
            return ident["phone_digits"] if field_type == "number" else ident["phone"]
        if "email" in q:
            return ident["email"]
        if "current company" in q or "last company" in q or "most recent employer" in q:
            return exp["current_or_last_company"]
        if "current job title" in q or "current designation" in q or "current role" in q:
            return exp["current_or_last_title"]

        # 9. Binary skill / interview availability checks
        if q.startswith(("do you have experience", "are you proficient", "have you worked with")):
            matched = self._detect_tech_years(q)
            return "Yes" if matched is not None else "No"
        if "available for" in q and "interview" in q:
            return "Yes — available immediately (weekdays 10 AM - 7 PM IST)."
        if "start date" in q or "when can you start" in q:
            return "Immediately"

        return None

    def solve(
        self,
        question: str,
        field_type: str = "text",
        options: Optional[List[str]] = None,
    ) -> Tuple[Optional[str], str]:
        """
        Resolve question deterministically.
        Returns (answer_or_none, source) where source in {'cache', 'rule', 'unknown'}.
        """
        cleaned = _clean_question(question)
        if not cleaned:
            return None, "unknown"

        # 1. Check learned SQLite cache first (user overrides)
        if self.db:
            cached = self.db.get_cached_answer(cleaned)
            if cached is not None:
                if options:
                    matched_opt = pick_best_option(cached, options)
                    if matched_opt:
                        return matched_opt, "cache"
                else:
                    return cached, "cache"

        # 2. Deterministic regex rule engine
        ans = self._rule_answer(cleaned, field_type, options)
        if ans is not None:
            if options:
                matched_opt = pick_best_option(ans, options)
                if matched_opt:
                    return matched_opt, "rule"
                return None, "unknown"
            return ans, "rule"

        return None, "unknown"
