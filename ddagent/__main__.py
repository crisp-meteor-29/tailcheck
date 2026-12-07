"""Command-line interface for TailCheck.

Usage:
    python -m ddagent BONK                  # memo for a ticker
    python -m ddagent --mint <address>      # memo for a mint address
    python -m ddagent BONK --out memos      # write memo.md / memo.html / report.json
    python -m ddagent BONK --format md      # print only Markdown to stdout
    python -m ddagent serve --port 8000     # web UI at http://127.0.0.1:8000
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from . import __version__
from .agent import DiligenceAgent
from .render import to_html, to_markdown


def _progress(msg):
    print("  … %s" % msg, file=sys.stderr)


def cmd_diligence(args):
    from .http import HttpError

    agent = DiligenceAgent(progress=_progress)
    query = args.mint or args.query
    try:
        report = agent.run(query)
    except HttpError as exc:
        print("TailCheck failed: %s" % exc, file=sys.stderr)
        print("The data sources are live APIs; a timeout usually clears on retry.",
              file=sys.stderr)
        return 1
    token = report["token"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    slug = (token.get("symbol") or token.get("name") or "token").lower()
    outdir = os.path.join(args.out, "%s-%s" % (slug, stamp))
    os.makedirs(outdir, exist_ok=True)
    md = to_markdown(report)
    html_doc = to_html(report)
    with open(os.path.join(outdir, "memo.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    with open(os.path.join(outdir, "memo.html"), "w", encoding="utf-8") as fh:
        fh.write(html_doc)
    with open(os.path.join(outdir, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)

    if args.format == "md":
        print(md)
    elif args.format == "html":
        print(html_doc)
    elif args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("TailCheck %s — %s (%s)" % (__version__, token.get("name"), token.get("symbol")))
        print("Verdict: %s — %d/100" % (report["score"]["band"], report["score"]["value"]))
        if report["score"]["deductions"]:
            for d in report["score"]["deductions"]:
                print("  %d  %s" % (d["points"], d["reason"]))
        if report.get("gaps"):
            print("Data gaps:")
            for gap in report["gaps"]:
                print("  - %s" % gap)
        print("Wrote %s" % outdir)
        print("  memo.md / memo.html / report.json")
    return 0


def cmd_serve(args):
    from .server import serve

    print("TailCheck web UI at http://%s:%d  (Ctrl-C to stop)" % (args.host, args.port))
    serve(host=args.host, port=args.port)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Allow `python -m ddagent BONK` as shorthand for `python -m ddagent run BONK`.
    if argv and argv[0] not in ("run", "serve", "-h", "--help", "--version") \
            and not argv[0].startswith("-"):
        argv = ["run"] + argv
    parser = argparse.ArgumentParser(
        prog="ddagent",
        description="Token due-diligence agent for Solana (CoinGecko data at its core).",
    )
    parser.add_argument("--version", action="version", version="TailCheck %s" % __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="build a diligence memo")
    p_run.add_argument("query", nargs="?", help="ticker (e.g. BONK) or mint address")
    p_run.add_argument("--mint", help="Solana mint address")
    p_run.add_argument("--out", default="memos", help="output directory (default: memos)")
    p_run.add_argument("--format", choices=["all", "md", "html", "json"], default="all")
    p_run.set_defaults(func=cmd_diligence)

    p_serve = sub.add_parser("serve", help="start the web UI")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    if args.command == "run" and not getattr(args, "query", None) \
            and not getattr(args, "mint", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
