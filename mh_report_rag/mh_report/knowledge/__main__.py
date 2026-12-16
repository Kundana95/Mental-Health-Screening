"""python -m mh_report.knowledge  status | build | show SOURCE_ID | register
                                 index | search "QUERY"   (add -h for options)"""
import sys

from .build import build
from .register import KNOWLEDGE_DIR, load_register


def register_table() -> str:
    """A readable copy of sources.toml."""
    out = ["# Source register", "",
           "Generated from `sources.toml`. Edit that file, not this one.", "",
           "| ID | Title and author | Date | Evidence type | Topics | Use | Verification | Limitations |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in load_register().values():
        title = f"[{r.title}]({r.url})" if r.url else r.title
        out.append(f"| {r.id} | {title}, {r.authors} | {r.published or 'not found'} "
                   f"| {r.evidence_type} | {', '.join(r.topics)} | {r.use} "
                   f"| {r.verification} | {r.limitations} |")
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    # Passages can contain characters cp1252 cannot print (Windows pipes).
    sys.stdout.reconfigure(encoding="utf-8")
    command = argv[0] if argv else ""
    if command in ("index", "search"):
        from .search_cli import run
        return run(command, argv[1:])
    if command == "audit":
        from .audit import write_audit
        write_audit()
        print("Wrote knowledge/EVIDENCE_AUDIT.md")
        return 0
    if command == "register":
        (KNOWLEDGE_DIR / "SOURCE_REGISTER.md").write_text(register_table(),
                                                          encoding="utf-8")
        print("Wrote knowledge/SOURCE_REGISTER.md")
        return 0
    if command in ("status", "build"):
        records = load_register()
        chunks, manifest = build(write=command == "build")
        missing = [records[i] for i, s in manifest["sources"].items()
                   if s["status"] == "document missing"]
        problems = {i: s["status"] for i, s in manifest["sources"].items()
                    if s["status"] not in ("ok", "not indexed", "document missing")}
        print(f"Registered sources: {len(records)}")
        print(f"Passages: {manifest['total_chunks']}"
              + (" (written to knowledge/build/)" if command == "build" else ""))
        if missing:
            print(f"\nStill to download ({len(missing)}), save into knowledge/documents/:")
            for r in missing:
                print(f"  {r.file:26} {r.url}")
        for source, status in problems.items():
            print(f"PROBLEM {source}: {status}")
        for name in manifest["ignored_files"]:
            print(f"IGNORED (not in the register): {name}")
        for source in manifest["overdue_for_review"]:
            print(f"OVERDUE for review: {source}")
        return 1 if problems else 0
    if command == "show" and len(argv) == 2:
        found = [c for c in build(write=False)[0] if c.source_id == argv[1]]
        for c in found:
            print(f"\n[{c.chunk_id}] {c.citation()}\n## {c.section}\n{c.text}")
        print(f"\n{len(found)} passages")
        return 0 if found else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
