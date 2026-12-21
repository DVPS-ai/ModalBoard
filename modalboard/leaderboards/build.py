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
    """One line per task and metric: the listed metrics first, then any others found."""
    notes: list[str] = []
    for r in rows:
        if r["note"] and r["note"] not in notes:
            notes.append(r["note"])
    listed = [(m["task"], m["metric"]) for m in bench.metrics]
    others = sorted({(r["task"], r["metric"]) for r in rows} - set(listed))
    lines = []
    for task, metric in listed + others:
        by_model = {
            r["model"]: r for r in rows if (r["task"], r["metric"]) == (task, metric)
        }
        hib = higher_is_better(metric)
        scores = [r["score"] for r in by_model.values() if r["score"] is not None]
        best = (max if hib else min)(scores) if len(scores) > 1 else None
        ref = by_model.get(reference, {}).get("score") if reference else None
        cells = []
        for model in models:
            r = by_model.get(model)
            score = r["score"] if r else None
            delta = None
            if score is not None and ref is not None and model != reference:
                delta = round(score - ref, 2)
            cells.append(
                {
                    "score": score,
                    "best": score is not None and score == best,
                    "note": NOTE_MARKS[notes.index(r["note"])] if r and r["note"] else None,
                    "note_text": r["note"] if r else None,
                    "delta": delta,
                    "delta_better": delta is not None and (delta > 0) == hib and delta != 0,
                }
            )
        lines.append(
            {
                "task": task,
                "metric": metric,
                "label": bench.label(task, metric) or metric,
                "listed": (task, metric) in listed,
                "higher_is_better": hib,
                "baseline": bench.baseline(task, metric),
                "cells": cells,
            }
        )
    return {
        "lines": lines,
        "notes": [(NOTE_MARKS[i], text) for i, text in enumerate(notes)],
        "has_baselines": any(line["baseline"] is not None for line in lines),
        "has_others": bool(others),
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
