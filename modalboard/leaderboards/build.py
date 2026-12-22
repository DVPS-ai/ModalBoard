"""Render the Leaderboards tab of the ModalBoard website.

The landing page searches benchmark tasks by modality and task type and lists
the application domains, a domain page lists its benchmarks, and a benchmark
page shows every task and metric for every model.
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
from modalboard.modalatlas.build import modality_tree, page_paths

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


def benchmarks_by_modality(atlas: Atlas, config: Config) -> dict[str, list[dict]]:
    """Benchmarks on each modality, directly or via one of its narrower modalities."""
    result: dict[str, list[dict]] = {}
    for mid in atlas.modalities:
        closure = [mid, *sorted(atlas.descendants[mid])]
        for bench in config.benchmarks.values():
            match = next((m for m in closure if m in bench.modalities), None)
            if match is None:
                continue
            result.setdefault(mid, []).append(
                {
                    "name": bench.name,
                    "url": benchmark_path(bench.id),
                    "domain": config.domains[bench.domain].name,
                    "task_types": list(
                        dict.fromkeys(
                            config.task_types[bench.task_types[t]]["name"]
                            for t in bench.tasks()
                        )
                    ),
                    "via": None if match == mid else match,
                }
            )
    return result


def best_result(bench: Benchmark, task: str, rows: list[dict]) -> dict | None:
    """Best score on the first listed metric of a task that has results."""
    for m in bench.metrics:
        if m["task"] != task:
            continue
        scored = [
            r for r in rows
            if (r["task"], r["metric"]) == (task, m["metric"]) and r["score"] is not None
        ]
        if not scored:
            continue
        pick = max if higher_is_better(m["metric"]) else min
        best = pick(scored, key=lambda r: r["score"])
        return {
            "model": best["model"],
            "score": best["score"],
            "label": m["label"],
            "higher_is_better": higher_is_better(m["metric"]),
            "models": len({r["model"] for r in scored}),
        }
    return None


def search_index(
    atlas: Atlas,
    config: Config,
    by_benchmark: dict[str, list[dict]],
    model_urls: dict[str, str],
    modality_urls: dict[str, str],
) -> list[dict]:
    """One entry per benchmark task, for the benchmark search on the overview page."""
    def name(mid: str) -> str:
        return atlas.modalities[mid].get("name", mid)

    index = []
    for bench in config.benchmarks.values():
        domain = config.domains[bench.domain]
        lineage = list(
            dict.fromkeys(m for mid in bench.modalities for m in [mid, *atlas.ancestors[mid]])
        )
        rows = by_benchmark.get(bench.id, [])
        for task in bench.tasks():
            ttype = config.task_types[bench.task_types[task]]
            best = best_result(bench, task, rows)
            if best:
                best["model_name"] = atlas.models[best["model"]].get("name", best["model"])
                best["model_url"] = model_urls[best["model"]]
            index.append(
                {
                    "benchmark": bench.name,
                    "url": benchmark_path(bench.id),
                    "domain": domain.name,
                    "task": task,
                    "task_type": ttype["name"],
                    "modalities": [
                        {"name": name(m), "url": modality_urls[m]} for m in bench.modalities
                    ],
                    "best": best,
                    "words": " ".join(
                        [bench.name, bench.id, domain.name, task, ttype["name"], *ttype["keywords"]]
                        + [name(m) for m in lineage]
                    ).lower(),
                    "facets": {
                        "modality": lineage,
                        "task_type": [bench.task_types[task]],
                        "domain": [domain.id],
                    },
                }
            )
    return index


def modality_options(atlas: Atlas, index: list[dict]) -> list[tuple[str, int]]:
    """Modalities some benchmark is on, in atlas tree order with their depth."""
    used = {m for entry in index for m in entry["facets"]["modality"]}
    return [(mid, depth) for mid, depth in modality_tree(atlas) if mid in used]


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
    modality_urls = {
        mid: f"modalatlas/{path}"
        for mid, path in page_paths(atlas.modalities, "modalities").items()
    }
    by_benchmark: dict[str, list[dict]] = {}
    for r in rows:
        by_benchmark.setdefault(r["benchmark"], []).append(r)
    index = search_index(atlas, config, by_benchmark, model_urls, modality_urls)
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
    (target / "search-index.js").write_text(
        "window.LB_INDEX = " + json.dumps(index, ensure_ascii=False, indent=1) + ";\n"
    )

    globals_ = {
        "component": "leaderboards",
        "atlas": atlas,
        "lb_domains": domains,
        "lb_task_types": config.task_types,
        "model_urls": model_urls,
        "modality_urls": modality_urls,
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

    render(
        "leaderboards.html",
        "index.html",
        section="overview",
        modality_options=modality_options(atlas, index),
    )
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
