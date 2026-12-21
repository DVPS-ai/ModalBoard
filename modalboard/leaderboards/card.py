"""Turn the results tables of a Hugging Face model card into ModalBoard submissions.

Each model column of the card becomes `results/<model>/model-card-<revision>/`
with a `modalboard.yaml` manifest and one DVPSBench-shaped summary per harness.
Task and metric keys, and the dataset each card row was run on, come from
`benchmarks.yaml`; everything the card does not
give (raw, n, parsers, ...) is null, and cells without a score are left out.

Usage: python -m modalboard.leaderboards.card README.md --repo dvps/dvps-fm-v1 \\
           --revision <commit> --column "DVPS-FM-v1=dvps:dvpsFmV1" ...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

from modalatlas.validate import ATLAS_DIR, AtlasError, load_atlas
from modalboard.leaderboards.results import (
    MANIFEST,
    RESULTS_DIR,
    Benchmark,
    ResultsError,
    load_config,
)

HARNESS_SUFFIX = {"dvpsbench": "", "lm-eval-harness": "-lm-eval"}
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_tables(text: str) -> tuple[list[str], list[tuple[str, str, list[str]]]]:
    """Model column names and (benchmark, metric, values) rows of the results tables."""
    columns: list[str] | None = None
    rows = []
    benchmark = None
    in_table = False
    for line in text.splitlines():
        if not line.startswith("|"):
            in_table = False
            continue
        row = cells(line)
        if row[:2] == ["Benchmark", "Metric"]:
            header = [c.replace("*", "").strip() for c in row[2:]]
            if columns is not None and header != columns:
                raise ResultsError(f"results tables disagree on columns: {columns} vs {header}")
            columns, in_table, benchmark = header, True, None
            continue
        if not in_table or set(line) <= set("|-: "):
            continue
        if row[0]:
            match = BOLD_RE.search(row[0])
            benchmark = (match.group(1) if match else row[0]).strip()
        metric = row[1].replace("↓", "").strip()
        rows.append((benchmark, metric, row[2:]))
    if columns is None:
        raise ResultsError("no '| Benchmark | Metric | ...' table found")
    return columns, rows


def parse_value(cell: str, part: int | None) -> float | None:
    """A card cell as a number; None for '—', 'pending' and other non-scores."""
    values = [NUMBER_RE.search(p.replace("*", "")) for p in cell.split("/")]
    if part is not None:
        if len(values) <= part:
            return None
        values = [values[part]]
    elif len(values) != 1:
        raise ResultsError(f"cell '{cell}' has several values but the metric has no 'part'")
    return float(values[0].group()) if values[0] else None


def card_index(benchmarks: dict[str, Benchmark]) -> dict[tuple[str, str], list]:
    """(card row, card metric label) -> [(benchmark, metric, card row entry)]."""
    index: dict[tuple[str, str], list] = {}
    for bench in benchmarks.values():
        for row in bench.card:
            for m in bench.metrics:
                key = (row["row"], m.get("card", m["label"]))
                index.setdefault(key, []).append((bench, m, row))
    return index


def payload(dataset: str, label: str, checkpoint: str | None, tasks: dict) -> dict:
    return {
        "dataset": dataset,
        "benchmark": dataset,
        "source": None,
        "data_files": None,
        "n": None,
        "tasks": {
            task: {
                "n": None,
                "parsers": None,
                "invalid_predictions": None,
                "invalid_references": None,
                "metrics": metrics,
            }
            for task, metrics in tasks.items()
        },
        "rows": None,
        "response_format": None,
        "model": {"label": label, "name": checkpoint, "class": None, "uses_adapter": False},
    }


def card_to_summaries(
    card: Path,
    repo: str,
    revision: str,
    column_models: dict[str, str],
    out: Path,
    atlas_dir: Path = ATLAS_DIR,
) -> list[Path]:
    atlas = load_atlas(atlas_dir)
    config = load_config(atlas)
    columns, rows = parse_tables(card.read_text())
    for column in column_models:
        if column not in columns:
            raise ResultsError(f"column '{column}' not in the card (columns: {columns})")

    index = card_index(config.benchmarks)
    found = set()
    # model -> harness -> dataset -> task -> metric -> result
    scores: dict[str, dict] = {model: {} for model in column_models.values()}
    for benchmark, metric, values in rows:
        targets = index.get((benchmark, metric))
        if not targets:
            raise ResultsError(f"card row '{benchmark}' / '{metric}' is not in benchmarks.yaml")
        found.add(benchmark)
        for column, model in column_models.items():
            cell = values[columns.index(column)]
            for bench, m, row in targets:
                score = parse_value(cell, m.get("part"))
                if score is None:
                    continue
                dataset = (row.get("datasets") or {}).get(
                    model, row.get("dataset", bench.datasets[0]["name"])
                )
                tasks = scores[model].setdefault(bench.harness, {}).setdefault(dataset, {})
                tasks.setdefault(m["task"], {})[m["metric"]] = {
                    "score": score,
                    "raw": None,
                    "n": None,
                }
    missing = sorted({row for row, _ in index} - found)
    if missing:
        raise ResultsError(f"benchmarks.yaml card rows not found in the card: {missing}")

    written = []
    for column, model_id in column_models.items():
        model = atlas.models[model_id]
        checkpoint = model.get("checkpoint")
        folder = out / model_id.split(":", 1)[-1] / f"model-card-{revision[:7]}"
        folder.mkdir(parents=True, exist_ok=True)
        files = []
        for harness, datasets in scores[model_id].items():
            name = f"summary-{column}{HARNESS_SUFFIX[harness]}.json"
            summary = {
                "model": column,
                "datasets": {
                    dataset: payload(dataset, column, checkpoint, tasks)
                    for dataset, tasks in datasets.items()
                },
            }
            (folder / name).write_text(json.dumps(summary, indent=2) + "\n")
            files.append({"path": name, "harness": harness})
            written.append(folder / name)
        manifest = {
            "model": model_id,
            "checkpoint": checkpoint,
            # Commit of the evaluated weights, known only when the card is the model's own.
            "revision": revision if checkpoint == repo else None,
            "source": "model-card",
            # The model's own Hugging Face page; the card read is recorded in card_revision.
            "reference": f"https://huggingface.co/{checkpoint}" if checkpoint else None,
            "card_revision": revision,
            "evaluated_on": None,
            "public": True,
            "files": files,
        }
        (folder / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))
        written.append(folder / MANIFEST)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("card", type=Path, help="the model card README.md")
    parser.add_argument("--repo", required=True, help="Hugging Face repo of the card")
    parser.add_argument("--revision", required=True, help="commit of the card")
    parser.add_argument(
        "--column",
        action="append",
        required=True,
        metavar="HEADER=MODEL_ID",
        help="card column header and its ModalAtlas model id",
    )
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    args = parser.parse_args(argv)
    column_models = dict(c.split("=", 1) for c in args.column)
    try:
        written = card_to_summaries(args.card, args.repo, args.revision, column_models, args.out)
    except (AtlasError, ResultsError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
