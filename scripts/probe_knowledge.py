"""Probe the real knowledge base. Scores only, unless an answer flag is given.

Run from the backend folder:
    python ../scripts/probe_knowledge.py
    python ../scripts/probe_knowledge.py --answer                          # one question per category (Groq)
    python ../scripts/probe_knowledge.py --answer-all --category uncovered
    python ../scripts/probe_knowledge.py --answer-all --category covered --limit 6
"""
import argparse
import asyncio
import logging
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import get_settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.database.mongodb import close_mongo_connection, connect_to_mongo  # noqa: E402
from app.knowledge.embedding_service import embed_query  # noqa: E402
from app.knowledge.knowledge_manifest import load_manifest  # noqa: E402
from app.knowledge.knowledge_retrieval import search_knowledge  # noqa: E402
from app.knowledge.knowledge_store import MongoKnowledgeBackend  # noqa: E402
from app.orchestration.router import route  # noqa: E402
from app.orchestration.state import WorkflowRequest, WorkflowState  # noqa: E402
from app.orchestration.workflow import run_workflow  # noqa: E402

DEFAULT_QUERIES = Path(__file__).resolve().parent / "probe_queries.txt"
CATEGORIES = ("covered", "uncovered", "offtopic")
FLOORS = (0.76, 0.78, 0.80, 0.82, 0.84, 0.86, 0.88)


def parse(path: Path) -> list[tuple[str, str | None, str]]:
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        label, _, query = line.partition("|")
        category, _, expected = label.strip().partition(":")
        query = query.strip()
        if category not in CATEGORIES or not query or (category == "covered") != bool(expected):
            raise SystemExit(f"bad line in {path.name}: {raw[:80]}")
        rows.append((category, expected or None, query))
    return rows


async def score_phase(rows, manifest, backend) -> None:
    top: dict[str, list[float]] = {c: [] for c in CATEGORIES}
    wrong_source = 0
    for category, expected, query in rows:
        res = await search_knowledge(query, manifest, backend, embed_query, top_k=4)
        if not res.hits:
            print(f"[{category:9}] no hits | {query[:70]}")
            continue
        hit = res.hits[0]
        top[category].append(hit.score)
        note = ""
        if expected and hit.source_id != expected:
            note, wrong_source = f"  <-- expected {expected}", wrong_source + 1
        print(f"[{category:9}] {hit.score:.3f} {hit.source_id[:12]:12} {query[:68]}{note}")

    print("\ntop-1 score by category")
    for category, scores in top.items():
        if scores:
            print(f"  {category:9} n={len(scores)} min={min(scores):.3f} "
                  f"median={statistics.median(scores):.3f} max={max(scores):.3f}")
    covered, other = top["covered"], top["uncovered"] + top["offtopic"]
    print("\nfloor | covered questions lost | uncovered or off-topic questions that still pass")
    for floor in FLOORS:
        print(f"  {floor:.2f} | {sum(1 for s in covered if s < floor)}/{len(covered)} | "
              f"{sum(1 for s in other if s >= floor)}/{len(other)}")
    if wrong_source:
        print(f"\n{wrong_source} covered question(s) ranked a different Act first")


async def answer_phase(rows, args) -> None:
    selected, seen = [], Counter()
    for category, expected, query in rows:
        if args.category and category != args.category:
            continue
        cap = args.limit or (10**6 if args.answer_all else 1)
        if seen[category] >= cap:
            continue
        seen[category] += 1
        selected.append((category, query))

    totals: Counter = Counter()
    tokens = 0
    for category, query in selected:
        req = WorkflowRequest(question=query)
        state = await run_workflow(WorkflowState.start(req, route(req)))
        a = state.legal_answer
        status = a.status if a else f"job {state.status} {state.failed_step or ''}".strip()
        totals[(category, status)] += 1
        tokens += state.total_tokens
        print(f"\n[{category}] {query}")
        print(f"  {status} | tokens={state.total_tokens} | {state.duration_ms / 1000:.1f}s | "
              f"rejected={a.rejected_reason if a else None}")
        if a and a.status == "answered":
            print("  citations:", [(c.label, c.source_id, c.page_number) for c in a.citations])
            if category != "covered":
                print("  CHECK THIS ANSWER (the question is not covered):", a.answer[:300])

    print("\nanswer outcomes")
    for (category, status), n in sorted(totals.items()):
        print(f"  {category:9} {status:16} {n}")
    print(f"  total tokens: {tokens}")


async def main(args) -> int:
    setup_logging()
    logging.getLogger("app.knowledge.knowledge_retrieval").setLevel(logging.WARNING)
    rows = parse(args.queries)
    settings = get_settings()
    configured_floor = settings.knowledge_min_score
    manifest = load_manifest(Path(settings.knowledge_dir))
    await connect_to_mongo()
    try:
        settings.knowledge_min_score = 0.0  # raw scores for the table
        await score_phase(rows, manifest, MongoKnowledgeBackend())
        settings.knowledge_min_score = configured_floor  # answers see the real floor
        if args.answer or args.answer_all:
            print(f"\n== answers (KNOWLEDGE_MIN_SCORE={configured_floor}) ==")
            await answer_phase(rows, args)
        return 0
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES)
    parser.add_argument("--answer", action="store_true")
    parser.add_argument("--answer-all", action="store_true")
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--limit", type=int)
    raise SystemExit(asyncio.run(main(parser.parse_args())))