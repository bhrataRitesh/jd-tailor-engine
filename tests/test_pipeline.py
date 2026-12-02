"""
End-to-end automated verification suite for JD-Tailor & Zero-Token Auto-Apply Engine.
Tests resume compilation integrity (all 3 tracks), deterministic question solver,
SQLite SHA-256 deduplication & Q&A cache, local bridge HTTP endpoints, and bookmarklet JS validity.
"""

import json
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from pypdf import PdfReader

from src.adapters.wellfound import WellfoundAdapter
from src.ledger_db import LedgerDB
from src.local_bridge import TailorBridgeHandler
from src.question_solver import DeterministicQuestionSolver
from src.tailor import REPO_ROOT, detect_track, tailor_resume_for_jd


class TestZeroTokenPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_apps.db"
        self.db = LedgerDB(db_path=self.db_path)
        self.solver = DeterministicQuestionSolver(db=self.db)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_track_detection_and_isolation(self):
        self.assertEqual(detect_track("Senior React, TypeScript, Next.js, Node.js, MongoDB developer"), "mern")
        self.assertEqual(detect_track("Backend PHP 8 Developer with Laravel 12, OpenCart, CS-Cart & MySQL"), "php")
        self.assertEqual(detect_track("Python 3 Engineer with FastAPI, Django REST Framework, Pinecone RAG"), "python")

    def test_resume_compilation_non_blank_single_page_all_tracks(self):
        cases = [
            ("mern", "Node.js, Express.js, React.js, MongoDB, Redis, Docker, REST APIs", ["TypeScript", "Node.js"], ["Laravel", "Django"]),
            ("php", "PHP 8, Laravel, OpenCart, CS-Cart, MySQL, Razorpay, RabbitMQ", ["Laravel", "OpenCart", "CS-Cart"], ["Django", "Next.js"]),
            ("python", "Python 3, Django, FastAPI, OpenAI API, Pinecone RAG, Docker", ["Django", "FastAPI", "Pinecone"], ["Laravel", "OpenCart"]),
        ]
        for track, jd, must_contain, must_avoid in cases:
            out_file = Path(self.tmp_dir.name) / f"test_{track}.pdf"
            res = tailor_resume_for_jd(jd_text=jd, track=track, company="TestCorp", output_path=str(out_file))
            self.assertEqual(res["track"], track)
            self.assertEqual(res["pages"], 1, f"{track} track spilled over 1 page")
            self.assertGreater(res["size_bytes"], 50_000, f"{track} PDF suspiciously small")

            raw_text = "\n".join(p.extract_text() or "" for p in PdfReader(str(out_file)).pages)
            text = re.sub(r"\s+", " ", raw_text).strip()
            self.assertIn("Ritesh Yadav", text)
            self.assertIn("Master of Computer Applications", text)
            self.assertIn("Webkul Software", text)
            for token in must_contain:
                self.assertIn(token, text)
            for forbidden in must_avoid:
                self.assertNotIn(forbidden, text)

    def test_deterministic_question_solver(self):
        cases = [
            ("What is your current CTC in LPA?", "number", None, "4"),
            ("What is your expected CTC (in LPA)?", "number", None, "9"),
            ("Current annual salary in INR", "number", None, "400000"),
            ("Expected monthly salary", "number", None, "75000"),
            ("What is your notice period in days?", "number", None, "0"),
            ("How soon can you join?", "radio", ["Immediate", "15 days", "30 days"], "Immediate"),
            ("How many years of total work experience do you have?", "number", None, "2"),
            ("How many years of React.js experience do you have?", "radio", ["0-1 years", "1-3 years", "3+ years"], "1-3 years"),
            ("How many years of Rust experience do you have?", "number", None, "0"),
            ("Do you have work experience in Node.js?", "radio", ["Yes", "No"], "Yes"),
            ("Do you have experience with Salesforce Apex?", "radio", ["Yes", "No"], "No"),
            ("Have you completed a Master's degree (MCA)?", "radio", ["Yes", "No"], "Yes"),
            ("Are you comfortable commuting to Noida Sector 62?", "radio", ["Yes", "No"], "Yes"),
            ("Will you now or in the future require visa sponsorship?", "radio", ["Yes", "No"], "No"),
            ("What is your LinkedIn profile URL?", "text", None, "https://www.linkedin.com/in/riteshyadav16/"),
        ]
        for q, ftype, opts, expected in cases:
            ans, src = self.solver.solve(q, ftype, opts)
            self.assertEqual(ans, expected, f"Failed on question: {q} (got {ans}, expected {expected})")
            self.assertEqual(src, "rule")

    def test_ledger_dedup_and_qa_cache_learning(self):
        # Empty initially
        is_dup, _ = self.db.is_duplicate("https://in.indeed.com/viewjob?jk=abc123", "Dextrous Pvt. Ltd.", "Backend Developer")
        self.assertFalse(is_dup)

        # Dry run should NOT block real run later
        self.db.record_application("indeed", "Dextrous Pvt. Ltd.", "Backend Developer", "https://in.indeed.com/viewjob?jk=abc123", "mern", 88.5, "/tmp/a.pdf", "DRY_RUN")
        is_dup, _ = self.db.is_duplicate("https://in.indeed.com/viewjob?jk=abc123", "Dextrous Pvt Ltd", "Backend Developer!")
        self.assertFalse(is_dup)

        # Submitted DOES block fuzzy punctuation duplicate
        self.db.record_application("indeed", "Dextrous Pvt. Ltd.", "Backend Developer", "https://in.indeed.com/viewjob?jk=abc123", "mern", 88.5, "/tmp/a.pdf", "SUBMITTED")
        is_dup, _ = self.db.is_duplicate("https://in.indeed.com/viewjob?jk=different", "Dextrous Pvt Ltd", "Backend Developer")
        self.assertTrue(is_dup)

        # Unseen question logging + teaching
        unseen = "Are you open to working from our Gurugram office 3 days a week?"
        ans, src = self.solver.solve(unseen, "radio", ["Yes", "No"])
        self.assertIsNone(ans)
        self.assertEqual(src, "unknown")

        self.db.log_unknown_question("indeed", "Acme", "SDE", "https://in.indeed.com/1", unseen, "radio", ["Yes", "No"])
        self.assertEqual(len(self.db.get_pending_unknowns()), 1)

        self.db.cache_answer(unseen, "Yes", "radio", "human")
        self.assertEqual(len(self.db.get_pending_unknowns()), 0)

        ans2, src2 = self.solver.solve(unseen, "radio", ["Yes", "No"])
        self.assertEqual(ans2, "Yes")
        self.assertEqual(src2, "cache")

    def test_local_bridge_server_and_bookmarklet_syntax(self):
        TailorBridgeHandler.db = self.db
        TailorBridgeHandler.solver = self.solver
        server = ThreadingHTTPServer(("127.0.0.1", 0), TailorBridgeHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        try:
            # 1. Health check
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health") as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode())
                self.assertEqual(health["status"], "ok")

            # 2. Tailor endpoint
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/tailor",
                data=json.dumps({
                    "jd": "Hiring Python FastAPI Engineer with Pinecone Vector DB and Docker experience",
                    "company": "BridgeTestCorp",
                    "copy_clipboard": False,
                }).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode())
                self.assertEqual(data["track"], "python")
                self.assertEqual(data["pages"], 1)
                self.assertTrue(Path(data["pdf_path"]).exists())
                # Clean generated test artifact from repo output/tailored
                Path(data["pdf_path"]).unlink(missing_ok=True)

            # 3. Path traversal protection on /reveal
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/reveal?path=/etc/passwd")
            self.assertEqual(ctx.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()

        # 4. Validate Bookmarklet JS compiles cleanly in Node.js
        bm_src = (REPO_ROOT / "extension" / "bookmarklet.js").read_text(encoding="utf-8")
        cleaned = re.sub(r"/\*[\s\S]*?\*/", "", bm_src)
        lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip() and not ln.strip().startswith("//")]
        js_code = " ".join(lines)
        js_tmp = Path(self.tmp_dir.name) / "bm_check.js"
        js_tmp.write_text(js_code, encoding="utf-8")
        proc = subprocess.run(["node", "--check", str(js_tmp)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"Bookmarklet JS syntax check failed: {proc.stderr}")

    def test_wellfound_adapter_helpers(self):
        wf = WellfoundAdapter(db=self.db, solver=self.solver, max_exp_years=3)
        self.assertEqual(wf.build_search_url("Full Stack Developer", "India"), "https://wellfound.com/role/l/full-stack-developer/india")
        self.assertEqual(wf.build_search_url("Node.js Developer", "Remote"), "https://wellfound.com/role/r/node-js-developer")

        # Experience & seniority guard
        bad_title, _ = wf._is_experience_mismatch("Senior Backend Engineer", "Node.js TypeScript")
        self.assertTrue(bad_title)
        bad_jd, _ = wf._is_experience_mismatch("Backend Engineer", "Requires 5+ years of experience in Node.js")
        self.assertTrue(bad_jd)
        ok_job, _ = wf._is_experience_mismatch("Software Engineer", "1-3 years of experience with React and Node.js")
        self.assertFalse(ok_job)

        # Zero-token pitch generation
        pitch = wf.build_founder_pitch("Acme AI", "Full Stack Engineer", ["Node.js", "TypeScript", "React.js"])
        self.assertIn("Acme AI", pitch)
        self.assertIn("Immediate Joiner", pitch)
        self.assertIn("shramik-two.vercel.app", pitch)


if __name__ == "__main__":
    unittest.main()
