"""Knowledge base CLI: kernelagent ingest (or python -m kernelagent.kb {ingest,status,search})."""
from __future__ import annotations

import argparse
import sys

from ..config import load_settings
from .ingest import ingest
from .store import KnowledgeBase


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kernelagent-kb", description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    p_ingest = commands.add_parser("ingest", help="download and index the official SUSE documentation")
    p_ingest.add_argument("--only", nargs="*", help="source keys to (re)index")
    commands.add_parser("status", help="show what is indexed")
    p_search = commands.add_parser("search", help="query the index")
    p_search.add_argument("query")
    p_search.add_argument("--product")
    args = parser.parse_args(argv)

    kb = KnowledgeBase(load_settings().kb_path)
    if args.cmd == "ingest":
        print("Indexing official SUSE documentation from documentation.suse.com ...")
        stats = ingest(kb, args.only)
        print(f"Done: {stats['ok']} documents, {stats['chunks']} sections, {stats['failed']} failed.")
        return 1 if stats["failed"] and not stats["ok"] else 0
    if args.cmd == "status":
        status = kb.status()
        print(f"{status['chunks']} sections indexed")
        for s in status["sources"]:
            print(f"  {s['product']:<9} {s['key']:<28} {s['chunks']:>5}  {s['status']}")
        return 0
    for hit in kb.search(args.query, args.product):
        print(f"\n#{hit['id']} [{hit['product']}] {hit['doc_title']} :: {hit['section']}\n  {hit['url']}\n  {hit['snippet']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
