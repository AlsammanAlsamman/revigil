"""The `revigil` command.

    revigil                         the tray icon + dashboard (falls back to `serve` without a desktop)
    revigil serve [--port N]        the dashboard server and mail watcher, no tray
    revigil check <id> [what]       integrity | references | authors | ai | all
    revigil prepare <id> [--round N] [--raw FOLDER]
    revigil ai status | models | pull [MODEL] | install
    revigil demo <folder>           invented data for trying Revigil out
    revigil install-shortcuts | uninstall-shortcuts      Start menu, Desktop and sign-in shortcuts (Windows)

Global: --workspace FOLDER (where articles/ lives; also REVIGIL_WORKSPACE or Settings).
"""
import argparse
import json
import os
import sys


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main(argv=None) -> int:
    _utf8()
    ap = argparse.ArgumentParser(prog="revigil", description="Revigil: keep watch over your peer reviews.")
    ap.add_argument("--workspace", help="folder that holds articles/ (default: Documents/Revigil)")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--background", action="store_true", help="tray only, no window (used at sign-in)")
    sub = ap.add_subparsers(dest="cmd")
    sp = sub.add_parser("serve", help="dashboard server and mail watcher")
    sp.add_argument("--port", type=int)
    sp.add_argument("--no-watch", action="store_true", help="do not poll mailboxes")
    sub.add_parser("tray", help="tray icon (starts the server too)")
    c = sub.add_parser("check", help="run checks on an article")
    c.add_argument("article")
    c.add_argument("what", nargs="?", default="all", choices=["integrity", "references", "authors", "ai", "all"])
    c.add_argument("--round", type=int)
    pr = sub.add_parser("prepare", help="move files into the round folder and extract text")
    pr.add_argument("article")
    pr.add_argument("--round", type=int)
    pr.add_argument("--raw", help="folder with the downloaded files (default: the round's inbox/)")
    a = sub.add_parser("ai", help="local AI models")
    a.add_argument("action", choices=["status", "models", "pull", "install"])
    a.add_argument("model", nargs="?")
    d = sub.add_parser("demo", help="write invented demo data")
    d.add_argument("folder", nargs="?", default="revigil-demo")
    sub.add_parser("install-shortcuts")
    sub.add_parser("uninstall-shortcuts")
    args = ap.parse_args(argv)

    if args.workspace:                      # before config is imported anywhere
        os.environ["REVIGIL_WORKSPACE"] = os.path.abspath(args.workspace)
    if args.background:
        os.environ["REVIGIL_BACKGROUND"] = "1"
    from . import __version__
    if args.version:
        print(f"revigil {__version__}")
        return 0
    if args.cmd in (None, "tray"):
        from . import tray
        return tray.main(require=args.cmd == "tray")
    if args.cmd == "serve":
        from . import server
        from .config import PORT
        return server.main(args.port or PORT, watch=not args.no_watch)
    if args.cmd == "demo":
        from . import demo
        demo.build(__import__("pathlib").Path(args.folder))
        print(f"demo data written to {args.folder}. Try it:\n  revigil --workspace {args.folder} serve --no-watch")
        return 0
    if args.cmd in ("install-shortcuts", "uninstall-shortcuts"):
        from . import shortcuts
        return shortcuts.install() if args.cmd == "install-shortcuts" else shortcuts.uninstall()

    from .config import load_settings
    if args.cmd == "ai":
        from . import ai
        if args.action == "status":
            st = ai.status(load_settings())
            print(json.dumps({k: st[k] for k in ("ollama_installed", "running", "model", "recommended", "installed")}, indent=1))
        elif args.action == "models":
            for m in ai.catalog():
                print(f"{'*' if m['recommended'] else ' '} {m['tag']:<14} {m['size_gb']:>4} GB  score {m['score'] or '-':>5}  "
                      f"{m['license']}  ({m['maker']})")
        elif args.action == "install":
            print(ai.install_ollama())
        else:
            tag = args.model or ai.recommended()
            print(ai.pull(tag, lambda i, n: print(f"\r  {tag}: {i}%", end="", flush=True)))
        return 0
    if not _agreed():
        return 2
    from . import store
    if args.cmd == "prepare":
        from .prepare import prepare
        prepare(args.article, args.round, args.raw)
        return 0
    rd = store.round_dir(args.article, args.round)
    if not rd or not (rd / "prepared").exists():
        sys.exit(f"{args.article}: unknown article or no prepared text (run `revigil prepare {args.article}` first)")
    prog = lambda i, n: print(f"  {i}/{n}", end="\r", flush=True)
    if args.what in ("integrity", "all"):
        from . import integrity
        print("integrity:", json.dumps(integrity.run(rd)["summary"]))
    if args.what in ("references", "all"):
        from . import refcheck
        print("references:", json.dumps(refcheck.run(rd, progress=prog)["summary"]))
    if args.what in ("authors", "all"):
        from . import authorcheck
        print("authors:", json.dumps(authorcheck.run(store.load_article(store.article_dir(args.article)), rd)["summary"]))
    if args.what in ("ai", "all"):
        from . import aicheck
        try:
            print("ai:", json.dumps(aicheck.run(rd, progress=prog)["summary"]))
        except RuntimeError as e:
            print("ai: skipped:", e)
    print(f"results: {rd / 'checks'}")
    return 0


def _agreed() -> bool:
    """The terminal version of the first-run agreement."""
    from pathlib import Path

    from .config import AGREEMENT_VERSION, load_settings, save_settings
    s = load_settings()
    if (s.get("agreement") or {}).get("version") == AGREEMENT_VERSION:
        return True
    print((Path(__file__).parent / "data" / "AGREEMENT.md").read_text(encoding="utf-8"))
    if not sys.stdin or not sys.stdin.isatty():
        print("\nAccept the agreement first: run this command in a terminal, or open the dashboard.")
        return False
    if input("\nType 'I agree' to accept: ").strip().lower() != "i agree":
        print("Not accepted: nothing was run.")
        return False
    import datetime
    s["agreement"] = {"version": AGREEMENT_VERSION, "accepted_at": datetime.datetime.now().isoformat(timespec="seconds")}
    save_settings(s)
    return True


if __name__ == "__main__":
    sys.exit(main())
