#!/usr/bin/env python3
"""
Unified Zero-Token Auto-Apply & JD-Tailor CLI.
Commands:
  login          Launch persistent Chrome profile once to sign in across job portals
  tailor         Compile custom 1-page tailored resume (delegates to tailor.py)
  apply          Run deterministic zero-token Playwright applications on Indeed
  solve          Test deterministic solver or teach new Q&A rules into SQLite cache
  status         Display SQLite ledger stats, applied jobs & pending unknown questions
  export-unknown Export unseen questions as compact JSON for 1-shot batch resolution
  serve          Start localhost:8765 1-click Tailor Bridge server for Bookmarklet
  bookmarklet    Output ready-to-bookmark javascript: URL for browser toolbar
"""

import argparse
import json
import sys
import urllib.parse
from pathlib import Path

from .adapters.indeed import IndeedAdapter
from .adapters.wellfound import WellfoundAdapter
from .browser_session import get_platform_profile_dir, open_browser_context
from .ledger_db import LedgerDB
from .local_bridge import run_bridge_server
from .question_solver import DeterministicQuestionSolver
from .tailor import REPO_ROOT, tailor_resume_for_jd


def cmd_login(args: argparse.Namespace) -> None:
    print("[*] Launching persistent Chrome profile (~/.autoapply-chrome-profile)...")
    print("[*] Sign into Indeed, Naukri, LinkedIn, Cutshort & Instahyre, then close the browser window when finished.")
    urls = [
        "https://in.indeed.com/",
        "https://www.naukri.com/nlogin/login",
        "https://www.linkedin.com/login",
        "https://cutshort.io/",
    ]
    with open_browser_context(headless=False, cdp_url=args.cdp_url) as (_, ctx):
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(urls[0], wait_until="domcontentloaded")
        for u in urls[1:]:
            p = ctx.new_page()
            p.goto(u, wait_until="domcontentloaded")
        input("[*] Press Enter here AFTER logging in and reviewing sessions to close cleanly...")


def cmd_tailor(args: argparse.Namespace) -> None:
    jd_text = Path(args.jd).read_text(encoding="utf-8") if args.jd and Path(args.jd).exists() else args.jd
    res = tailor_resume_for_jd(jd_text=jd_text, track=args.track, role=args.role, company=args.company, output_path=args.output or None)
    print(json.dumps(res, indent=2))


def cmd_apply(args: argparse.Namespace) -> None:
    db = LedgerDB()
    solver = DeterministicQuestionSolver(db=db)

    if args.platform == "indeed":
        adapter = IndeedAdapter(
            db=db,
            solver=solver,
            min_score=args.min_score,
            captcha_wait_sec=args.captcha_wait,
            dry_run=args.dry_run,
            pause_on_unknown=args.interactive,
            max_exp_years=args.max_yoe,
        )
    elif args.platform == "wellfound":
        adapter = WellfoundAdapter(
            db=db,
            solver=solver,
            min_score=args.min_score,
            captcha_wait_sec=args.captcha_wait,
            dry_run=args.dry_run,
            pause_on_unknown=args.interactive,
            max_exp_years=args.max_yoe,
            cooldown_sec=args.cooldown,
        )
    else:
        print(f"[!] Unsupported platform: {args.platform}")
        sys.exit(1)

    queries = [q.strip() for q in args.query.split(",") if q.strip()]
    tracks = [t.strip().lower() for t in args.track.split(",") if t.strip()]
    valid_tracks = {"auto", "mern", "php", "python"}
    for t in tracks:
        if t not in valid_tracks:
            print(f"[!] Invalid track '{t}'. Valid choices: auto, mern, php, python")
            sys.exit(1)

    if len(tracks) == 1 and len(queries) > 1:
        tracks = tracks * len(queries)
    elif len(tracks) != len(queries):
        print("[!] When passing comma-separated --query and --track, their counts must match (or pass one --track).")
        sys.exit(1)

    all_results = []
    profile_dir = get_platform_profile_dir(args.platform)
    with open_browser_context(
        headless=args.headless,
        profile_dir=profile_dir,
        cdp_url=args.cdp_url,
        background=args.background,
    ) as (_, ctx):
        for idx, (q, t) in enumerate(zip(queries, tracks), start=1):
            if len(queries) > 1:
                print(f"\n=== [{idx}/{len(queries)}] Running {args.platform.upper()} | Query: '{q}' | Track: {t.upper()} ===")
            res = adapter.run_batch(
                ctx=ctx,
                query=q,
                location=args.location,
                track=t,
                limit=args.limit,
                days=args.days,
            )
            all_results.extend(res)

    print(f"\n[*] Batch complete. Processed {len(all_results)} jobs in a single Chrome session (Zero LLM tokens consumed).")


def cmd_solve(args: argparse.Namespace) -> None:
    db = LedgerDB()
    solver = DeterministicQuestionSolver(db=db)
    if args.teach:
        db.cache_answer(args.question, args.teach, field_type=args.field_type, source="human")
        print(f"[*] Cached answer for '{args.question}' -> '{args.teach}'")
        return

    options = [o.strip() for o in args.options.split("|")] if args.options else None
    ans, source = solver.solve(args.question, args.field_type, options)
    print(json.dumps({"question": args.question, "answer": ans, "source": source}, indent=2))


def cmd_status(args: argparse.Namespace) -> None:
    db = LedgerDB()
    print("=== Application Ledger Summary ===")
    print(json.dumps(db.get_summary_stats(), indent=2))
    print("\n=== Recent Applications ===")
    for row in db.get_recent_applications(limit=args.limit):
        print(
            f"- [{row['status']}] {row['platform'].upper()} | {row['company']} — {row['title']} "
            f"| Track: {row['track']} ({row['match_score']}%) | PDF: {Path(row['pdf_path']).name if row['pdf_path'] else 'N/A'}"
        )


def cmd_export_unknown(_: argparse.Namespace) -> None:
    db = LedgerDB()
    unknowns = db.get_pending_unknowns()
    print(json.dumps(unknowns, indent=2))


def cmd_bookmarklet(_: argparse.Namespace) -> None:
    import re
    bm_path = REPO_ROOT / "extension" / "bookmarklet.js"
    code = bm_path.read_text(encoding="utf-8")
    # Strip /* ... */ block comments and full-line // comments safely (preserving http:// URLs)
    code = re.sub(r"/\*[\s\S]*?\*/", "", code)
    lines = [ln.strip() for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("//")]
    compact = " ".join(lines)
    encoded = "javascript:" + urllib.parse.quote(compact, safe="();:=+{},[]!'\"")
    print("Copy this URL into a new Chrome Bookmark (URL field):\n")
    print(encoded)
    print("\nBefore clicking the bookmark, run: python3 -m src.auto_apply serve")


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-Token JD-Tailor & Auto-Apply CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_login = sub.add_parser("login", help="Open Chrome persistent profile to sign in once")
    p_login.add_argument("--cdp-url", default=None, help="Optional remote debugging URL")
    p_login.set_defaults(func=cmd_login)

    p_tailor = sub.add_parser("tailor", help="Compile custom 1-page JD-tailored resume")
    p_tailor.add_argument("--jd", required=True, help="JD text or file path")
    p_tailor.add_argument("--track", default="auto", choices=["auto", "mern", "php", "python"])
    p_tailor.add_argument("--role", default=None)
    p_tailor.add_argument("--company", default="")
    p_tailor.add_argument("--output", default="")
    p_tailor.set_defaults(func=cmd_tailor)

    p_apply = sub.add_parser("apply", help="Run zero-token auto-apply batch")
    p_apply.add_argument("--platform", default="indeed", choices=["indeed", "wellfound"])
    p_apply.add_argument("--query", required=True, help="Search query (or comma-separated queries e.g. 'MERN Developer,Python Developer')")
    p_apply.add_argument("--location", default="India")
    p_apply.add_argument("--track", default="auto", help="Track(s): auto, mern, php, python (or comma-separated matching --query)")
    p_apply.add_argument("--limit", type=int, default=5)
    p_apply.add_argument("--days", type=int, default=3, help="Only fetch jobs posted in last N days (default: 3; use 1 for last 24h)")
    p_apply.add_argument("--max-yoe", type=int, default=3, help="Skip Senior/Lead roles or JDs requiring >N yrs exp (0 to disable)")
    p_apply.add_argument("--min-score", type=float, default=60.0)
    p_apply.add_argument("--captcha-wait", type=int, default=120)
    p_apply.add_argument("--dry-run", action="store_true", help="Score + compile PDFs without submitting")
    p_apply.add_argument("--headless", action="store_true", help="Run Chrome headless (not recommended for CAPTCHA)")
    p_apply.add_argument("--background", action="store_true", help="Keep Chrome minimized/off-screen so it never steals focus")
    p_apply.add_argument("--cooldown", type=int, default=0, help="Seconds to wait after each submit (e.g. 310 for Wellfound 5-min window)")
    p_apply.add_argument("--interactive", action="store_true", help="Prompt in CLI on unknown questions and cache")
    p_apply.add_argument("--cdp-url", default=None)
    p_apply.set_defaults(func=cmd_apply)

    p_solve = sub.add_parser("solve", help="Test or teach deterministic screening question solver")
    p_solve.add_argument("--question", required=True)
    p_solve.add_argument("--field-type", default="text", choices=["text", "number", "radio", "select"])
    p_solve.add_argument("--options", default="", help="Pipe-separated choices e.g. 'Yes|No'")
    p_solve.add_argument("--teach", default=None, help="Teach exact answer into SQLite cache")
    p_solve.set_defaults(func=cmd_solve)

    p_status = sub.add_parser("status", help="Show SQLite deduplication and application stats")
    p_status.add_argument("--limit", type=int, default=20)
    p_status.set_defaults(func=cmd_status)

    p_exp = sub.add_parser("export-unknown", help="Dump unseen screening questions for 1-batch review")
    p_exp.set_defaults(func=cmd_export_unknown)

    p_srv = sub.add_parser("serve", help="Run localhost:8765 Tailor Bridge for Bookmarklet")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.set_defaults(func=lambda a: run_bridge_server(a.host, a.port))

    p_bm = sub.add_parser("bookmarklet", help="Print Bookmarklet URL for 1-click browser tailoring")
    p_bm.set_defaults(func=cmd_bookmarklet)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
