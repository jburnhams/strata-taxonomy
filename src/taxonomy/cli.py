"""Command line. From strata-python: `doctor` (versions and imports), `set` (a setting), `serve` (the web server) and
`openapi` (the schema file the web app's types are generated from). The app's own: `import` and `export` (a checkout of
the taxonomies repository), `set-exported` (what an export includes), `domains` and `lookup`."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from strata_python import cli as shared

from taxonomy import __version__, checkout, db, settings, vocabulary

if TYPE_CHECKING:
    from fastapi import FastAPI

STATES = {
    "same": "same",
    "differs": "differs from the database",
    "edited": "changed in the checkout since the last import",
}


def run_server(host: str, port: int) -> None:
    from taxonomy.server import app as server_app  # here, so the other commands do not import FastAPI's routes

    server_app.main(["--host", host, "--port", str(port)])


def create_app() -> "FastAPI":
    from taxonomy.server.app import create_app as create  # only when `openapi` runs

    return create()


def said(fn: Callable[[argparse.Namespace], int]) -> Callable[[argparse.Namespace], int]:
    """A command whose refusals (ValueError, KeyError) are its last line rather than a traceback, as the API says them."""

    def run(args: argparse.Namespace) -> int:
        try:
            return fn(args)
        except (ValueError, KeyError) as e:
            sys.exit(str(e.args[0]))

    return run


def folder(args: argparse.Namespace) -> str:
    chosen = args.checkout or settings.checkout()
    if not chosen:
        raise ValueError(
            "Which checkout of the taxonomies repository? Give its folder, or set it: taxonomy set checkout FOLDER"
        )
    return chosen


def cmd_import(args: argparse.Namespace) -> int:
    with db.session() as s:
        reports = checkout.import_checkout(s, folder(args), args.domain)
    for r in reports:
        print(f"  {r.path}: {r.entries} entries, {r.added} added, {r.changed} changed, {r.removed} removed")
    print(f"imported {sum(r.entries for r in reports)} entries from {len(reports)} files")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    with db.session() as s:
        reports = checkout.export_checkout(s, folder(args), args.domain, check=args.check, force=args.force)
    moved = [r for r in reports if r.state != "same"]
    for r in moved:
        print(f"  {r.path}: {STATES[r.state] if args.check else 'written'}")
    same = len(reports) - len(moved)
    print(f"{same} of {len(reports)} files {'match' if args.check else 'already matched'}")
    return 1 if args.check and moved else 0


def cmd_set_exported(args: argparse.Namespace) -> int:
    with db.session() as s:
        for path in checkout.set_exported(s, args.name, args.exported == "yes"):
            print(f"  {path}: {'exported' if args.exported == 'yes' else 'kept in the database only'}")
    return 0


def cmd_domains(args: argparse.Namespace) -> int:
    with db.session() as s:
        items = vocabulary.domains(s)
    if args.json:
        print(json.dumps([d.model_dump(mode="json") for d in items], indent=1))
        return 0
    if not items:
        print("  (nothing imported yet: taxonomy import FOLDER)")
    for d in items:
        print(f"  {d.name}: {d.terms} terms ({d.approved} approved), {d.facets} facets")
        for f in d.files:
            print(f"    {f.path}: {f.entries} entries{'' if f.exported else ', not exported'}")
    return 0


def cmd_lookup(args: argparse.Namespace) -> int:
    with db.session() as s:
        hits = vocabulary.search(s, " ".join(args.words), domain=args.domain, limit=args.limit).items
    if args.json:
        print(json.dumps([h.model_dump(mode="json") for h in hits], indent=1))
    for h in [] if args.json else hits:
        found = f" ({'keyword' if h.found_by.kind == 'keyword' else 'for'} “{h.found_by.text}”)" if h.found_by else ""
        print(f"  {h.label}{found}  [{h.domain} {h.kind}{', ' + h.status if h.status else ''}]")
        if h.description:
            print(f"      {h.description}")
    if not hits and not args.json:
        print("  (nothing found)")
    return 0 if hits else 1


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="taxonomy")
    sub = p.add_subparsers(dest="cmd", required=True)
    shared.add_doctor(sub, "taxonomy", __version__, ("fastapi", "uvicorn", "pydantic", "sqlalchemy", "strata_python"))

    def files_command(name: str, text: str, fn: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=text)
        c.add_argument("checkout", nargs="?", help="folder of the taxonomies checkout (default: the checkout setting)")
        c.add_argument("--domain", action="append", default=[], help="only this domain (repeat for more)")
        c.set_defaults(fn=said(fn))
        return c

    files_command("import", "read the taxonomies files into the database", cmd_import)
    e = files_command("export", "write the exported files back into a checkout", cmd_export)
    e.add_argument("--check", action="store_true", help="write nothing; exit 1 when a file differs")
    e.add_argument("--force", action="store_true", help="replace files edited in the checkout since the last import")
    x = sub.add_parser("set-exported", help="choose whether a domain or a file is part of the export")
    x.add_argument("name", help="a domain, or a file's path such as domains/pictures/concepts.csv")
    x.add_argument("exported", choices=("yes", "no"))
    x.set_defaults(fn=said(cmd_set_exported))
    d = sub.add_parser("domains", help="list the domains and their files")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_domains)
    k = sub.add_parser("lookup", help="which word to use: search every domain; exit 1 when nothing is found")
    k.add_argument("words", nargs="+")
    k.add_argument("--domain", help="only this domain")
    k.add_argument("--limit", type=int, default=10)
    k.add_argument("--json", action="store_true")
    k.set_defaults(fn=cmd_lookup)
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8378)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    return a.fn(a)
