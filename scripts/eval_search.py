#!/usr/bin/env python3
"""Search benchmark for scribe: scores `scripts/scribe.py search` against a
checked-in synthetic fixture of notes and a labeled query set.

  python3 scripts/eval_search.py [--out report.json]

The fixture (evals/search/fixture/) is copied nowhere: scribe.py only reads it, so
the script points --project at evals/search/fixture/project and SCRIBE_SHARED_DIR at
evals/search/fixture/shared. Each query in evals/search/queries.json is the list of
search words a caller would pass (the /scribe-search skill turns a topic into
several spelling variants). Output is ranked by name, description, body lines
and MAP.md pointer lines; the rank of the expected note gives R@1, R@3 and MRR.
Negative queries (expect: null) check how often unrelated words still return
a note (false-positive rate).

Standard library only, like the rest of scribe. Not part of the hook tests.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ROOT / "evals" / "search" / "queries.json"
PROJECT = ROOT / "evals" / "search" / "fixture" / "project"
SHARED = ROOT / "evals" / "search" / "fixture" / "shared"
SCRIBE = ROOT / "scripts" / "scribe.py"

TOP = 3
RANKED_LINE = re.compile(r"^(\d+)\. (.+?) — (shared|project), updated ")


def run_search(terms, top=TOP):
    """Return (ranked note names, raw stdout, no_match flag)."""
    env = dict(os.environ, SCRIBE_SHARED_DIR=str(SHARED), PYTHONIOENCODING="utf-8")
    env.pop("CLAUDE_PROJECT_DIR", None)
    proc = subprocess.run(
        [sys.executable, str(SCRIBE), "--project", str(PROJECT), "search",
         "--top", str(top), *terms],
        env=env, capture_output=True, text=True, encoding="utf-8", check=True,
    )
    out = proc.stdout
    names = [m.group(2) for m in (RANKED_LINE.match(line) for line in out.splitlines()) if m]
    return names, out, out.startswith("No note matches")


def pct(hits, total):
    return "n/a" if total == 0 else f"{100.0 * hits / total:.1f}%"


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"queries": 0, "r_at_1": 0.0, "r_at_3": 0.0, "mrr": 0.0}
    r1 = sum(1 for r in rows if r["rank"] == 1) / n
    r3 = sum(1 for r in rows if r["rank"] is not None and r["rank"] <= TOP) / n
    mrr = sum((1.0 / r["rank"]) if r["rank"] else 0.0 for r in rows) / n
    return {"queries": n, "r_at_1": r1, "r_at_3": r3, "mrr": mrr}


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="scribe search benchmark")
    ap.add_argument("--out", help="write a JSON report to this path")
    args = ap.parse_args(argv)

    spec = json.loads(QUERIES.read_text(encoding="utf-8"))
    queries = spec["queries"]

    project_notes = sorted(p.name for p in (PROJECT / ".scribe" / "knowledge").glob("*.md")
                           if p.name.upper() != "MAP.MD")
    shared_notes = sorted(p.name for p in SHARED.glob("*.md"))
    has_map = (PROJECT / ".scribe" / "knowledge" / "MAP.md").is_file()

    print("scribe search benchmark")
    print(f"  fixture : {len(project_notes)} project notes + {len(shared_notes)} shared notes"
          f"{' + MAP.md' if has_map else ''} (evals/search/fixture/)")
    print(f"  queries : {len(queries)} (top-{TOP})")
    print("")

    results = []
    for q in queries:
        names, raw, no_match = run_search(q["terms"])
        expect = q.get("expect")
        if expect is None:
            results.append({**q, "ranked": names, "rank": None, "no_match": no_match,
                            "false_positive": bool(names)})
            continue
        rank = names.index(expect) + 1 if expect in names else None
        results.append({**q, "ranked": names, "rank": rank, "no_match": no_match,
                        "false_positive": False})

    for r in results:
        if r.get("expect") is None:
            verdict = "ok (no match)" if not r["false_positive"] else f"FALSE POSITIVE: {', '.join(r['ranked'])}"
        elif r["rank"] == 1:
            verdict = "#1"
        elif r["rank"] is not None:
            verdict = f"#{r['rank']} (top: {r['ranked'][0]})"
        else:
            top = r["ranked"][0] if r["ranked"] else "no match"
            verdict = f"MISS (top: {top})"
        print(f"  {r['id']:<10} {r['category']:<10} {verdict}  [{' '.join(r['terms'])}]")

    print("")

    positives = [r for r in results if r.get("expect") is not None]
    negatives = [r for r in results if r.get("expect") is None]
    core = [r for r in positives if r["category"] != "edge"]
    edge = [r for r in positives if r["category"] == "edge"]

    categories = []
    for cat in spec["categories"]:
        rows = [r for r in positives if r["category"] == cat]
        if rows:
            categories.append((cat, summarize(rows)))

    print("| category        | queries |   R@1  |   R@3  |   MRR  |")
    print("|-----------------|---------|--------|--------|--------|")
    for cat, s in categories:
        print(f"| {cat:<15} | {s['queries']:>7} | {pct(s['r_at_1'] * s['queries'], s['queries']):>6} | "
              f"{pct(s['r_at_3'] * s['queries'], s['queries']):>6} | {s['mrr']:>6.3f} |")
    core_s = summarize(core)
    all_s = summarize(positives)
    print(f"| {'core (no edge)':<15} | {core_s['queries']:>7} | "
          f"{pct(core_s['r_at_1'] * core_s['queries'], core_s['queries']):>6} | "
          f"{pct(core_s['r_at_3'] * core_s['queries'], core_s['queries']):>6} | {core_s['mrr']:>6.3f} |")
    print(f"| {'all positive':<15} | {all_s['queries']:>7} | "
          f"{pct(all_s['r_at_1'] * all_s['queries'], all_s['queries']):>6} | "
          f"{pct(all_s['r_at_3'] * all_s['queries'], all_s['queries']):>6} | {all_s['mrr']:>6.3f} |")

    fp = [r for r in negatives if r["false_positive"]]
    print("")
    print(f"R@1 {pct(all_s['r_at_1'] * all_s['queries'], all_s['queries'])}  "
          f"R@3 {pct(all_s['r_at_3'] * all_s['queries'], all_s['queries'])}  "
          f"MRR {all_s['mrr']:.3f}  (all positive queries, edge cases included)")
    print(f"edge cases (typo/synonym): {sum(1 for r in edge if r['rank'] == 1)}/{len(edge)} at rank 1, "
          f"R@3 {sum(1 for r in edge if r['rank'] is not None and r['rank'] <= TOP)}/{len(edge)}")
    print(f"negative false positives : {len(fp)}/{len(negatives)} "
          f"({pct(len(fp), len(negatives))})")

    if args.out:
        report = {
            "notes": {"project": len(project_notes), "shared": len(shared_notes), "map": has_map},
            "top": TOP,
            "categories": {cat: s for cat, s in categories},
            "positive_excl_edge": core_s,
            "all_positive": all_s,
            "edge_at_rank1": sum(1 for r in edge if r["rank"] == 1),
            "edge_queries": len(edge),
            "negative_false_positives": len(fp),
            "negative_queries": len(negatives),
            "queries": [
                {"id": r["id"], "category": r["category"], "terms": r["terms"],
                 "expect": r.get("expect"), "rank": r["rank"], "ranked": r["ranked"]}
                for r in results
            ],
        }
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
        print(f"\nreport written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
