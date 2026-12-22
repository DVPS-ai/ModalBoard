"""Render the Leaderboards tab of the ModalBoard website.

The landing page lists the application domains, a domain page lists its
benchmarks, and a benchmark page shows every task and metric for every model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment

from modalatlas.validate import Atlas
from modalboard.leaderboards.results import (
    Benchmark,
    Config,
    Submission,
    higher_is_better,
    rows_csv,
)
from modalboard.modalatlas.build import page_paths

PACKAGE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"

NOTE_MARKS = "abcdefghijklmnopqrstuvwxyz"


def domain_path(domain_id: str) -> str:
    return f"leaderboards/{domain_id}.html"


def benchmark_path(benchmark_id: str) -> str:
    return f"leaderboards/benchmarks/{benchmark_id}.html"


def model_order(atlas: Atlas, rows: list[dict]) -> list[str]:
    present = {r["model"] for r in rows}
    return [m for m in atlas.models if m in present]


def benchmark_table(
    bench: Benchmark, rows: list[dict], models: list[str], reference: str | None
) -> dict[str, Any]:
    """One row per model and dataset, one column per listed task and metric.

    Metrics a run computed but the benchmark does not list stay in the
    downloadable results and are left off the page.
    """
    listed = [(m["task"], m["metric"]) for m in bench.metrics]
    found = {(r["task"], r["metric"]) for r in rows}
    keys = [k for k in listed if k in found]
    task_order = list(dict.fromkeys(task for task, _ in keys))
    keys.sort(key=lambda k: task_order.index(k[0]))
    columns = [
        {
            "task": task,
            "metric": metric,
            "label": bench.label(task, metric) or metric,
            "listed": (task, metric) in listed,
            "higher_is_better": higher_is_better(metric),
            "baseline": bench.baseline(task, metric),
        }
        for task, metric in keys
    ]
    groups: list[list] = []  # [task, colspan] for consecutive columns of one task
    for column in columns:
        if groups and groups[-1][0] == column["task"]:
            groups[-1][1] += 1
        else:
            groups.append([column["task"], 1])

    results: dict[tuple[str, str], dict[tuple[str, str], dict]] = {}
    for r in rows:
        results.setdefault((r["model"], r["dataset"]), {})[(r["task"], r["metric"])] = r
    entries = [
        (model, d)
        for model in models
        for d in bench.datasets
        if (model, d["name"]) in results
    ]
    best = {}
    for key, column in zip(keys, columns):
        scores = [
            s
            for model, d in entries
            if (s := results[(model, d["name"])].get(key, {}).get("score")) is not None
        ]
        if len(scores) > 1:
            best[key] = (max if column["higher_is_better"] else min)(scores)

    notes = list(dict.fromkeys(d["note"] for _, d in entries if d.get("note")))
    table_rows = []
    for model, d in entries:
        own = results[(model, d["name"])]
        ref = results.get((reference, d["name"]), {}) if model != reference else {}
        cells = []
        for key, column in zip(keys, columns):
            score = own.get(key, {}).get("score")
            ref_score = ref.get(key, {}).get("score")
            delta = None
            if score is not None and ref_score is not None:
                delta = round(score - ref_score, 2)
            cells.append(
                {
                    "score": score,
                    "best": score is not None and score == best.get(key),
                    "delta": delta,
                    "delta_better": bool(delta) and (delta > 0) == column["higher_is_better"],
                }
            )
        table_rows.append(
            {
                "model": model,
                "dataset": d["name"],
                "note": NOTE_MARKS[notes.index(d["note"])] if d.get("note") else None,
                "note_text": d.get("note"),
                "cells": cells,
            }
        )
    return {
        "columns": columns,
        "groups": groups,
        "rows": table_rows,
        "notes": [(NOTE_MARKS[i], text) for i, text in enumerate(notes)],
        "show_dataset": len({d["name"] for _, d in entries}) > 1,
        "has_best": bool(best),
        "baselines": any(c["baseline"] is not None for c in columns),
    }


def build_leaderboard_pages(
    atlas: Atlas,
    config: Config,
    submissions: list[Submission],
    rows: list[dict],
    out: Path,
    env: Environment,
) -> None:
    """Render `index.html` at the site root `out` and the other pages under `leaderboards/`."""
    model_urls = {
        mid: f"modalatlas/{path}" for mid, path in page_paths(atlas.models, "models").items()
    }
    by_benchmark: dict[str, list[dict]] = {}
    for r in rows:
        by_benchmark.setdefault(r["benchmark"], []).append(r)
    submissions_by_id = {s.id: s for s in submissions}

    def benchmark_summary(bench: Benchmark) -> dict[str, Any]:
        brows = by_benchmark.get(bench.id, [])
        return {
            "bench": bench,
            "url": benchmark_path(bench.id),
            "models": model_order(atlas, brows),
            "metrics": len({(r["task"], r["metric"]) for r in brows}),
        }

    domains = []
    for domain in config.domains.values():
        summaries = [benchmark_summary(b) for b in domain.benchmarks]
        domains.append(
            {
                "domain": domain,
                "url": domain_path(domain.id),
                "benchmarks": summaries,
                "models": model_order(
                    atlas, [r for b in domain.benchmarks for r in by_benchmark.get(b.id, [])]
                ),
            }
        )

    target = out / "leaderboards"
    target.mkdir(parents=True, exist_ok=True)
    (target / "results.json").write_text(json.dumps(rows, indent=1) + "\n")
    (target / "results.csv").write_text(rows_csv(rows))

    globals_ = {
        "component": "leaderboards",
        "atlas": atlas,
        "lb_domains": domains,
        "model_urls": model_urls,
        "lb_models": model_order(atlas, rows),
        "lb_submissions": submissions,
    }

    def render(template: str, path: str, **context) -> None:
        dest = out / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        site_root = "../" * path.count("/")
        html = env.get_template(template, globals=globals_).render(
            root=site_root, site_root=site_root, path=path, **context
        )
        dest.write_text(html)

    render("leaderboards.html", "index.html", section="overview")
    for entry in domains:
        domain = entry["domain"]
        render("lb_domain.html", entry["url"], section=domain.id, entry=entry)
        for summary in entry["benchmarks"]:
            bench = summary["bench"]
            brows = by_benchmark.get(bench.id, [])
            render(
                "lb_benchmark.html",
                summary["url"],
                section=domain.id,
                domain=domain,
                bench=bench,
                models=summary["models"],
                reference=domain.reference_model,
                table=benchmark_table(
                    bench, brows, summary["models"], domain.reference_model
                ),
                submissions=[
                    submissions_by_id[s]
                    for s in dict.fromkeys(r["submission"] for r in brows)
                ],
                datasets_used={r["dataset"] for r in brows},
            )
