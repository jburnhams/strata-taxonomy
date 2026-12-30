"""Command line. From strata-python: `doctor` (versions and imports), `set` (a setting), `serve` (the web server) and
`openapi` (the schema file the web app's types are generated from). The app's own: `import` and `export` (a checkout of
the taxonomies repository), `import-words` (learning-research's ranked words), `find` (an everyday word),
`set-exported` (what an export includes), `domains` and `lookup`, `outside` (the published
sources a term is checked against) and `check-terms` (a second, blind reader for the match tables, on strata-agent)."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from strata_python import cli as shared
from strata_python.assets.names import clean_name
from strata_python.clients import agent
from strata_python.http import HttpError

from taxonomy import (
    __version__,
    categories,
    checkout,
    colouring,
    concepts,
    db,
    fill,
    game_worlds,
    master,
    materials,
    outside,
    pronunciation,
    reading,
    settings,
    understanding,
    vocabulary,
    wordlists,
    words,
    world,
)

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
    """A command whose refusals (ValueError, KeyError) are its last line rather than a traceback, as the API says them,
    and the same for a service or a site that did not answer."""

    def run(args: argparse.Namespace) -> int:
        try:
            return fn(args)
        except (ValueError, KeyError) as e:
            sys.exit(str(e.args[0]))
        except (agent.Unavailable, agent.Rejected, HttpError, TimeoutError) as e:
            sys.exit(str(e))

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


def cmd_import_words(args: argparse.Namespace) -> int:
    with db.session() as s:
        r = checkout.import_ranked_words(s, args.folder)
    print(f"  {r.path}: {r.entries} words, {r.added} added, {r.changed} changed, {r.removed} removed")
    return 0


def cmd_find(args: argparse.Namespace) -> int:
    with db.session() as s:
        f = wordlists.find(s, " ".join(args.words))
    if args.json:
        print(f.model_dump_json(indent=1))
    else:
        for p in f.pictures:
            print(f"  picture: {p.name}  [by {p.by}]")
        for w in f.words:
            print(f"  on the list {w.list}: {w.label}")
        for m in f.meanings:
            print(f"  {m.part_of_speech}: {m.definition}  [{m.id}{', ' + m.use if m.use else ''}]")
    if not (f.pictures or f.words or f.meanings):
        print("  (nothing found)", file=sys.stderr)
        return 1
    return 0


def cmd_embed(args: argparse.Namespace) -> int:
    with db.session() as s:
        r = understanding.embed(s, everything=args.all)
    print(f"embedded {r.embedded} concepts with {r.model}, {r.up_to_date} already up to date")
    return 0


def cmd_categorise(args: argparse.Namespace) -> int:
    with db.session() as s:
        if args.check:
            differ = categories.agreement(s, model=args.model)
            for name, wordnet, model in differ:
                print(f"{name}: WordNet says {wordnet}, the model {model}")
            print(f"{len(differ)} placed differently")
            return 0
        r = categories.place(s, everything=args.all, model=args.model, apply=not args.dry_run)
    print(f"placed {r.wordnet} by WordNet, {r.rule} by rule, {r.model} by model; {r.unplaced} not placed")
    return 0


def cmd_words(args: argparse.Namespace) -> int:
    with db.session() as s:
        page = words.search(
            s,
            sound=args.sound,
            where=args.where,
            rhymes_with=args.rhymes_with,
            starts_like=args.starts_like,
            ends_like=args.ends_like,
            spelling=args.spelling,
            syllables=args.syllables,
            listed=args.list,
            level=args.level,
            phase=args.phase,
            max_age=args.max_age,
            pictured=True if args.pictured else None,
            american=args.american,
            limit=args.limit,
        )
    if args.json:
        print(page.model_dump_json(indent=1))
    else:
        for w in page.items:
            print(f"  {w.word}" + (f"  /{w.ipa}/" if w.ipa else ""))
    if not page.items:
        print("  (nothing found)", file=sys.stderr)
        return 1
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


def cmd_outside(args: argparse.Namespace) -> int:
    if args.do == "fetch":
        for source, n in outside.fetch():
            print(f"  {source.name}: {n} items, {source.title} ({source.version})")
        return 0
    words = " ".join(args.words)
    found = (
        outside.wikidata_search(words) if args.source == outside.WIKIDATA else outside.search(words, only=args.source)
    )
    for i in found:
        print(f"  {i.label}  [{i.id}]" + (f"\n      {i.text}" if i.text else ""))
    if not found:
        print("  (nothing found)")
    return 0 if found else 1


def cmd_seed_materials(args: argparse.Namespace) -> int:
    with db.session() as s:
        report = materials.seed(s)
    print(f"Added {report.added} materials ({report.created} new concepts); already there: {len(report.skipped)}.")
    return 0


def cmd_seed_colours(args: argparse.Namespace) -> int:
    with db.session() as s:
        report = colouring.seed(s)
    print(f"Recorded colours for {report.added} things; {len(report.skipped)} missing or already recorded.")
    return 0


def cmd_seed_buildings(args: argparse.Namespace) -> int:
    with db.session() as s:
        report = world.seed_buildings(s, create_missing=not args.no_create, source=args.source)
    print(
        f"seeded buildings: {report.matched} matched, {report.updated} updated, "
        f"{report.parts_added} parts added, {len(report.skipped)} skipped"
    )
    return 0


def cmd_seed_streetscape(args: argparse.Namespace) -> int:
    with db.session() as s:
        report = world.seed_streetscape(s, create_missing=not args.no_create, source=args.source)
    print(
        f"seeded streetscape: {report.matched} matched, {report.updated} updated, "
        f"{report.parts_added} parts added, {len(report.skipped)} skipped"
    )
    return 0


def cmd_seed_cargo(args: argparse.Namespace) -> int:
    with db.session() as s:
        report = world.seed_cargo(s, create_missing=not args.no_create, source=args.source)
    print(
        f"seeded cargo: {report.matched} matched, {report.updated} updated, "
        f"{report.parts_added} parts added, {len(report.skipped)} skipped"
    )
    return 0


def cmd_game_world(args: argparse.Namespace) -> int:
    with db.session() as s:
        if args.do == "list":
            for w in game_worlds.summaries(s):
                newest = f"revision {w.revision}" if w.revision else "never published"
                print(
                    f"{w.slug}: {w.name}, {w.things} things, {newest}{', draft has changed' if w.revision and w.unpublished else ''}"
                )
            return 0
        if args.do == "import":
            kept = game_worlds.keep(s, json.loads(Path(args.file).read_text(encoding="utf-8")))
            s.commit()
            print(
                f"{kept.slug}: {kept.added} added, {kept.changed} changed, {kept.removed} removed, {kept.same} the same"
            )
            if kept.no_concept:
                print(f"  not concepts here yet: {', '.join(kept.no_concept)}")
            return 0
        if args.do == "publish":
            number = game_worlds.publish(s, args.slug)
            s.commit()
            print(f"{args.slug}: revision {number}")
            return 0
        if args.do == "export":
            if args.draft:
                world_ = game_worlds.draft(s, args.slug)
            else:
                world_ = game_worlds.graph(s, args.slug, args.revision).world
            sys.stdout.write(game_worlds.text(world_))
            return 0
        g = game_worlds.graph(s, args.slug, args.revision)
        if args.do == "where":
            print(g.where(args.thing).sentence)
        elif args.do == "contents":
            found = g.contents(args.thing)
            print(f"{found.thing.name or found.thing.id}: {found.status}")
            for item in found.items:
                print(f"  {item.name or item.id}")
        else:
            route = g.route(args.start, args.end, args.mode)
            print(route.sentence)
            return 0 if route.found else 1
        return 0


def cmd_fill(args: argparse.Namespace) -> int:
    path = Path(args.readings)
    client = agent.AgentClient(app="strata-taxonomy")
    with db.session() as s:
        names = {clean_name(n): "" for n in args.name}
        if args.world:
            names |= game_worlds.unnamed(s, args.world)
        if not names:
            print("Every kind of thing there has a concept.")
            return 0
        asked = fill.ask(s, client, path, names, args.model)
        if args.no_wait:
            print(f"queued on {client.url()}; run this again to collect")
            return 0
        fill.collect(client, path, asked, timeout=args.timeout)
        left = 0
        for name in names:
            found = fill.settle(name, asked[name], args.model)
            if found.wikidata:
                found = fill.settle(name, asked[name], args.model, held=fill.wikidata_materials(found.wikidata))
            size = f"{found.measure} {found.size_m:g} m" if found.size_m else "no size"
            mass = f"{found.mass_kg:g} kg" if found.mass_kg is not None else "no weight"
            what = f"{found.meaning or '-'} {found.wikidata or '-'}, {size}, {mass}, {', '.join(found.typical_materials) or 'no materials'}"
            wrote = [] if args.dry_run else fill.keep(s, found)
            print(f"{name}: {what if found.identified else 'not identified'}")
            print(f"    from {found.origins}" + (f"; wrote {', '.join(wrote)}" if wrote else ""))
            for d in found.disputes:
                print(f"    ? {d}")
            left += not found.identified
        if args.world and not args.dry_run:
            still = game_worlds.relink(s, args.world)
            s.commit()
            if still:
                print(f"still not concepts: {', '.join(still)}")
    return 1 if left else 0


def cmd_world(args: argparse.Namespace) -> int:
    with db.session() as s:
        if args.do == "seed-sizes":
            text = Path(args.file).read_text(encoding="utf-8")
            report = world.seed_sizes(s, text, source=args.source, create_missing=args.create_missing)
            print(
                f"seeded sizes: {report.matched} matched, {report.created} created, "
                f"{report.updated} updated, {len(report.skipped)} skipped"
            )
            return 0
        if args.do == "seed-basics":
            report = world.seed_basics(s, source=args.source, create_missing=args.create_missing)
            print(
                f"seeded basics: {report.matched} matched, {report.updated} updated, "
                f"{report.parts_added} parts added, {len(report.skipped)} skipped"
            )
            return 0
        if args.do == "import":
            report = world.import_world(
                s,
                folder(args),
                create_missing=args.create_missing,
                overwrite_measured=args.overwrite_measured,
            )
            print(
                f"imported world: {report.physical} physical, {report.parts} parts, "
                f"{report.created} created, {report.updated} updated, {len(report.skipped)} skipped"
            )
            return 0
        if args.do == "check":
            report = world.gaps(s, word_list=args.list, require=args.require or ["size_m", "mass_kg"])
            if args.json:
                print(report.model_dump_json(indent=1))
            else:
                print(
                    f"checked {report.checked}: {report.complete} complete, "
                    f"{len(report.gaps)} gaps (required: {', '.join(report.required)})"
                )
                for g in report.gaps:
                    who = f"concept {g.concept_id}" if g.concept_id else "no concept"
                    print(f"  {g.name} [{who}]: missing {', '.join(g.missing)}")
            return 1 if args.strict and report.gaps else 0
        physical, parts = world.export_world(s, folder(args))
    print(f"exported {physical} physical records and {parts} part links")
    return 0


def cmd_pronunciations(args: argparse.Namespace) -> int:
    if args.do == "fetch":
        pronunciation.fetch()
        with db.session() as s:
            concepts.reload(s)
            s.commit()
        print("the dictionaries are here")
        return 0
    if args.do == "say":
        said = pronunciation.say(
            " ".join(args.words), meaning=args.meaning, pos=pronunciation.part_of_speech(args.meaning)
        )
        print(said.ipa or said.status)
        for w in said.words:
            print(f"  {w.word}: {w.ipa or ', '.join(f'{v.ipa} ({v.gloss})' for v in w.variants) or 'nothing'}")
        return 0 if said.ipa else 1
    with db.session() as s:
        if args.do == "export":
            n = pronunciation.export(Path(folder(args)), pronunciation.held(s, public=True))
            print(f"{n} rows written")
            return 0
        pronunciation.dictionaries()
        found = pronunciation.gaps(s)
    for status in ("ambiguous", "missing"):
        texts = sorted({g.text for g in found if g.status == status})
        print(f"{status}: {len(texts)}")
        if args.all:
            for t in texts:
                print(f"  {t}")
    return 0


def cmd_switch(args: argparse.Namespace) -> int:
    with db.session() as s:
        path = master.switch(s, args.list, not args.back, force=args.force)
    print(f"{path} is now written {'in the taxonomies repository' if args.back else 'here'}")
    return 0


def cmd_import_provenance(args: argparse.Namespace) -> int:
    with db.session() as s:
        for name, n in master.import_provenance(s, args.folder, replace=args.replace).items():
            print(f"{name}: {n} words filled in")
    return 0


def cmd_word(args: argparse.Namespace) -> int:
    with db.session() as s:
        if args.do == "changes":
            for c in master.changes(s, args.list, args.limit):
                what = "added" if c.before is None else "changed"
                print(f"{c.batch}  {c.at:%Y-%m-%d}  {c.id} {what} by {c.who}: {c.why}")
            return 0
        version = wordlists.read(s, args.list).version
        if args.do == "set":
            if bad := [f for f in args.fields if "=" not in f]:
                raise ValueError(f"Give each field as column=value, not {bad[0]!r}.")
            word = master.WordEdit(id=args.id, fields=dict(f.split("=", 1) for f in args.fields))
            edit = master.Edit(version=version, who=args.who, why=args.why, words=[word])
            done = master.edit(s, args.list, edit)
        else:
            undone = master.Undo(version=version, who=args.who, why=args.why)
            done = master.undo(s, args.list, args.batch, undone)
    print(f"edit {done.batch}: {', '.join(done.words)}" if done.batch else "nothing to change")
    return 0


def cmd_check_terms(args: argparse.Namespace) -> int:
    path = Path(args.readings)
    client = agent.AgentClient(app="strata-taxonomy")
    outside.fetch()  # before any run is queued: the runs search these files, and the ids they answer are looked up here
    with db.session() as s:
        first = reading.first_reader(s, Path(folder(args)), args.domain)
        if unknown := [t for t in args.term if t not in first]:
            raise ValueError(f"The match table has no {', '.join(unknown)}.")
        terms = args.term or list(first)
        new = reading.ask(s, client, path, args.domain, terms, model=args.model, mcp_url=args.mcp_url)
    print(f"{new} runs queued on {client.url()}")
    if args.no_wait:
        return 0
    reading.collect(client, path, timeout=args.timeout)
    asked = reading.load(path)
    rows = reading.compare(first, asked)
    for r in rows:
        if r.first != r.second or r.first_category != r.second_category:
            print(f"  {r.term}: {r.first}, {r.first_category} | {r.second}, {r.second_category}")
            print(f"      first: {', '.join(r.first_ids) or 'nothing'}")
            print(f"      second: {', '.join(r.second_ids) or 'nothing'}")
    for key, a in asked.items():
        if a.problem:
            print(f"  {key}: no reading (run {a.run}). {a.problem}")
    for what, pairs in (
        ("outcome", [(r.first, r.second) for r in rows]),
        ("category", [(r.first_category or "none", r.second_category) for r in rows]),
    ):
        k = reading.kappa(pairs)
        same = sum(a == b for a, b in pairs)
        print(f"same {what}: {same} of {len(pairs)}" + (f", kappa {k:.2f}" if k is not None else ""))
    return 0 if len(rows) == len(asked) else 1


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
    w = sub.add_parser("import-words", help="read learning-research's ranked words; they are never exported")
    w.add_argument("folder", help="folder of a learning-research checkout")
    w.set_defaults(fn=said(cmd_import_words))
    sw = sub.add_parser("switch", help="write a word list here from now on, not in the taxonomies repository")
    sw.add_argument("list", help="such as picture-words")
    sw.add_argument("--back", action="store_true", help="give it back to the repository's file")
    sw.add_argument("--force", action="store_true", help="with --back, even if edits are not published")
    sw.set_defaults(fn=said(cmd_switch))
    ip = sub.add_parser("import-provenance", help="take in the words' sources and skills from learning-research")
    ip.add_argument("folder", help="folder of a learning-research checkout")
    ip.add_argument("--replace", action="store_true", help="overwrite what is held")
    ip.set_defaults(fn=said(cmd_import_provenance))
    wd_ = sub.add_parser("word", help="add, change and undo words of a list written here")
    wacts_ = wd_.add_subparsers(dest="do", required=True)
    ws_ = wacts_.add_parser("set", help="add or change one word")
    ws_.add_argument("list")
    ws_.add_argument("id")
    ws_.add_argument("fields", nargs="+", help="column=value")
    wu = wacts_.add_parser("undo", help="put back what an edit changed")
    wu.add_argument("list")
    wu.add_argument("batch", type=int)
    wc_ = wacts_.add_parser("changes", help="what was changed, newest first")
    wc_.add_argument("list")
    wc_.add_argument("--limit", type=int, default=30)
    for part in (ws_, wu):
        part.add_argument("--who", required=True)
        part.add_argument("--why", required=True)
    wd_.set_defaults(fn=said(cmd_word))
    n = sub.add_parser("find", help="an everyday word: its meanings, its pictures and the lists it is on")
    n.add_argument("words", nargs="+")
    n.add_argument("--json", action="store_true")
    n.set_defaults(fn=said(cmd_find))
    q = sub.add_parser("words", help="words by sound, rhyme, spelling or level; exit 1 when none meets all of it")
    q.add_argument("--sound", default="", help="sounds in IPA, such as ʃ (sh, ch, zh and ng can be typed)")
    q.add_argument("--where", default="any", choices=words.WHERE, help="where in the word the sound is")
    q.add_argument("--rhymes-with", default="", help="a word on a list")
    q.add_argument("--starts-like", default="", help="a word on a list: the same first sound")
    q.add_argument("--ends-like", default="", help="a word on a list: the same last sound")
    q.add_argument("--spelling", default="", help="letters that spell one of its sounds, such as ai")
    q.add_argument("--syllables", type=int)
    q.add_argument("--list", help="only this word list")
    q.add_argument("--level", type=int, help="highest level, with --list picture-words or key-concepts")
    q.add_argument("--phase", help="Letters and Sounds phase of the ranked words")
    q.add_argument("--max-age", type=float, help="highest age the word is usually learnt at")
    q.add_argument("--pictured", action="store_true", help="only words that have a picture")
    q.add_argument("--american", action="store_true", help="also American words, which are otherwise left out")
    q.add_argument("--limit", type=int, default=30)
    q.add_argument("--json", action="store_true")
    q.set_defaults(fn=said(cmd_words))
    m = sub.add_parser("embed", help="bring the vectors that find a concept by meaning up to the concepts")
    m.add_argument("--all", action="store_true", help="embed every concept again, which adopts a new default model")
    m.set_defaults(fn=said(cmd_embed))
    c = sub.add_parser("categorise", help="put concepts in the browsing tree (categories.toml)")
    c.add_argument("--all", action="store_true", help="place every concept again, except where a person did")
    c.add_argument("--model", default=categories.GROUP, help="the model or group for what WordNet cannot place")
    c.add_argument(
        "--dry-run", action="store_true", help="count what WordNet and rules place; ask no model, keep nothing"
    )
    c.add_argument(
        "--check", action="store_true", help="ask the model about concepts WordNet placed, and list differences"
    )
    c.set_defaults(fn=said(cmd_categorise))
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
    o = sub.add_parser("outside", help="the published sources our terms are checked against")
    actions = o.add_subparsers(dest="do", required=True)
    actions.add_parser("fetch", help="download the pinned files (once; again when a pin changes)")
    find = actions.add_parser("find", help="search them; exit 1 when nothing is found")
    find.add_argument("words", nargs="+")
    find.add_argument(
        "--source", help=f"only this one: {', '.join(x.name for x in outside.SOURCES)}, {outside.WIKIDATA}"
    )
    o.set_defaults(fn=said(cmd_outside))
    t = sub.add_parser(
        "check-terms", help="have strata-agent read the terms of a match table again, blind, and compare"
    )
    t.add_argument("domain")
    t.add_argument(
        "--model", required=True, help="a strata-agent model or group, of another family than the first reader"
    )
    t.add_argument("--readings", required=True, help="JSON file to keep the readings in; the same file carries on")
    t.add_argument("--term", action="append", default=[], help="only this term (repeat for more)")
    t.add_argument("--checkout", help="folder of the taxonomies checkout (default: the checkout setting)")
    t.add_argument("--mcp-url", default="http://127.0.0.1:8378/mcp/blind", help="this app, as strata-agent reaches it")
    t.add_argument("--timeout", type=float, default=1800, help="seconds to wait for each run")
    t.add_argument("--no-wait", action="store_true", help="queue the runs and stop; run the command again to collect")
    t.set_defaults(fn=said(cmd_check_terms))
    r = sub.add_parser("pronunciations", help="how our words are said in British English")
    acts = r.add_subparsers(dest="do", required=True)
    acts.add_parser("fetch", help="download the pinned dictionaries")
    one = acts.add_parser("say", help="one word or phrase; exit 1 when it cannot be said for certain")
    one.add_argument("words", nargs="+")
    one.add_argument("--meaning", default="", help="a WordNet id, to choose between ways of saying a spelling")
    gap = acts.add_parser("check", help="count what of ours has no pronunciation")
    gap.add_argument("--all", action="store_true", help="and list them")
    out = acts.add_parser("export", help="write data/pronunciations into a taxonomies checkout")
    out.add_argument("checkout", nargs="?")
    r.set_defaults(fn=said(cmd_pronunciations))
    mat = sub.add_parser("seed-materials", help="add the basic materials (oak, steel, leather...) that are missing")
    mat.set_defaults(fn=said(cmd_seed_materials))
    col = sub.add_parser("seed-colours", help="record the usual colours of things that only come in some")
    col.set_defaults(fn=said(cmd_seed_colours))
    sb = sub.add_parser("seed-buildings", help="seed architectural part and building type world facts")
    sb.add_argument("--no-create", action="store_true", help="only update concepts that already exist")
    sb.add_argument("--source", default="curated buildings", help="provenance label stored on seeded rows")
    sb.set_defaults(fn=said(cmd_seed_buildings))
    ss = sub.add_parser("seed-streetscape", help="seed street furniture, signs, kerbstones and civic world facts")
    ss.add_argument("--no-create", action="store_true", help="only update concepts that already exist")
    ss.add_argument("--source", default="curated streetscape", help="provenance label stored on seeded rows")
    ss.set_defaults(fn=said(cmd_seed_streetscape))
    sc = sub.add_parser("seed-cargo", help="seed the furniture, cases and instruments a removal firm carries")
    sc.add_argument("--no-create", action="store_true", help="only update concepts that already exist")
    sc.add_argument("--source", default="curated cargo", help="provenance label stored on seeded rows")
    sc.set_defaults(fn=said(cmd_seed_cargo))
    wd = sub.add_parser("world", help="seed or export concept-level physical and behavioural world facts")
    wacts = wd.add_subparsers(dest="do", required=True)
    ws = wacts.add_parser("seed-sizes", help="seed dimensions and masses from a sizes.txt file")
    ws.add_argument("file", help="path to sizes.txt")
    ws.add_argument("--source", default="sizes.txt", help="provenance label stored on seeded rows")
    ws.add_argument("--create-missing", action="store_true", help="create concepts that do not exist yet")
    wb = wacts.add_parser("seed-basics", help="seed curated affordances, wear slots, actions, sounds and parts")
    wb.add_argument("--source", default="curated basics", help="provenance label for newly created rows")
    wb.add_argument("--create-missing", action="store_true", help="create concepts that do not exist yet")
    we = wacts.add_parser("export", help="write data/world/physical.csv and parts.csv into a taxonomies checkout")
    we.add_argument("checkout", nargs="?", help="folder of the taxonomies checkout (default: the checkout setting)")
    wi = wacts.add_parser("import", help="read data/world/physical.csv and parts.csv from a taxonomies checkout")
    wi.add_argument("checkout", nargs="?", help="folder of the taxonomies checkout (default: the checkout setting)")
    wi.add_argument("--create-missing", action="store_true", help="create concepts that do not exist yet")
    wi.add_argument("--overwrite-measured", action="store_true", help="replace measured world records from CSV")
    wc = wacts.add_parser("check", help="report concepts or word-list items missing world facts")
    wc.add_argument("--list", help="check items on this word list (e.g. key-concepts or picture-words)")
    wc.add_argument("--require", action="append", default=[], help="field to require (repeatable)")
    wc.add_argument("--strict", action="store_true", help="exit 1 when any gap is found")
    wc.add_argument("--json", action="store_true")
    wd.set_defaults(fn=said(cmd_world))
    fl = sub.add_parser("fill", help="make concepts, and fill their blanks, from outside sources and two readers")
    fl.add_argument("name", nargs="*", help="everyday words, such as ladle")
    fl.add_argument("--world", help="also what this game world's draft names and there is no concept of")
    fl.add_argument(
        "--model", action="append", required=True, help="a strata-agent model or group; give two, of two families"
    )
    fl.add_argument("--readings", required=True, help="JSON file to keep the readings in; the same file carries on")
    fl.add_argument("--dry-run", action="store_true", help="say what was found and write nothing here")
    fl.add_argument("--timeout", type=float, default=900, help="seconds to wait for each run")
    fl.add_argument("--no-wait", action="store_true", help="queue the runs and stop; run it again to collect")
    fl.set_defaults(fn=said(cmd_fill))
    gw = sub.add_parser("game-world", help="the made-up worlds games are built from, and questions about them")
    gacts = gw.add_subparsers(dest="do", required=True)
    gacts.add_parser("list", help="the worlds kept here")
    gi = gacts.add_parser("import", help="make a JSON-LD document the draft of its world")
    gi.add_argument("file")
    asked: dict[str, tuple[str, list[str]]] = {
        "publish": ("fix the draft as the next revision, which is what games read", []),
        "export": ("write a world as JSON-LD, to standard output", []),
        "where": ("what a thing is in, on or part of", ["thing"]),
        "contents": ("what is inside a thing", ["thing"]),
        "route": ("the way from one place to another; exit 1 when there is none", ["start", "end"]),
    }
    for name, (about, words_) in asked.items():
        ga = gacts.add_parser(name, help=about)
        ga.add_argument("slug", help="the world, such as market-town")
        for w in words_:
            ga.add_argument(w, help="an id, a name or an address")
        if name != "publish":
            ga.add_argument("--revision", type=int, help="this one rather than the newest")
        if name == "export":
            ga.add_argument("--draft", action="store_true", help="the draft rather than a published revision")
        if name == "route":
            ga.add_argument("--mode", choices=["walking", "driving"], default="walking")
    gw.set_defaults(fn=said(cmd_game_world))
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8378)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    return a.fn(a)
