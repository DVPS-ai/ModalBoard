"""Read the leaderboard config and the DVPSBench results under `results/`.

A submission is a folder `results/<model>/<submission>/` with a `modalboard.yaml`
manifest and the summary files it lists, in the shape DVPSBench writes
(`{"model": label, "datasets": {name: payload}}`). Everything is flattened into
one row per model x benchmark x task x metric.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from modalatlas.validate import Atlas, resolve_modality

PACKAGE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = PACKAGE_DIR / "benchmarks.yaml"
RESULTS_DIR = PACKAGE_DIR.parent.parent / "results"
MANIFEST = "modalboard.yaml"

HARNESSES = ("dvpsbench", "lm-eval-harness")
SOURCES = ("model-card", "dvpsbench", "lm-eval-harness")
# Base metric names (before `@options`) where a lower score is better.
LOWER_IS_BETTER = {"wer", "cer", "hamming-loss"}
# Metric names written by older DVPSBench versions.
METRIC_ALIASES = {"acc@0.5": "grounding-accuracy@0.5"}

ROW_FIELDS = (
    "model",
    "benchmark",
    "dataset",
    "task",
    "metric",
    "label",
    "score",
    "raw",
    "n",
    "higher_is_better",
    "primary",
    "note",
    "source",
    "harness",
    "submission",
    "fingerprint",
)


class ResultsError(Exception):
    pass


def higher_is_better(metric: str) -> bool:
    return metric.split("@", 1)[0] not in LOWER_IS_BETTER


# ================================ Config ======================================= #


@dataclass
class Domain:
    id: str
    name: str
    description: str = ""
    reference_model: str | None = None
    benchmarks: list[Benchmark] = field(default_factory=list)


@dataclass
class Benchmark:
    id: str
    name: str
    domain: str
    description: str
    harness: str
    held_out: bool
    datasets: list[dict]
    metrics: list[dict]
    baselines: list[dict]
    card: list[dict]
    modalities: list[str]
    task_types: dict[str, str]
    links: list[dict]

    def tasks(self) -> list[str]:
        return list(dict.fromkeys(m["task"] for m in self.metrics))

    def dataset(self, name: str) -> dict:
        return next(d for d in self.datasets if d["name"] == name)

    def label(self, task: str, metric: str) -> str | None:
        for m in self.metrics:
            if (m["task"], m["metric"]) == (task, metric):
                return m["label"]
        return None

    def baseline(self, task: str, metric: str) -> float | None:
        for b in self.baselines:
            if (b["task"], b["metric"]) == (task, metric):
                return b["score"]
        return None


@dataclass
class Config:
    task_types: dict[str, dict]  # id -> {name, keywords}
    domains: dict[str, Domain]
    benchmarks: dict[str, Benchmark]
    by_dataset: dict[tuple[str, str], Benchmark]  # (harness, dataset) -> benchmark


def _require(entry: dict, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if entry.get(k) in (None, "")]
    if missing:
        raise ResultsError(f"{where}: missing {', '.join(missing)}")


def load_config(atlas: Atlas, path: Path = CONFIG_FILE) -> Config:
    data = yaml.safe_load(path.read_text())
    task_types: dict[str, dict] = {}
    for tid, entry in (data.get("task_types") or {}).items():
        _require(entry, ("name",), f"{path.name}: task type '{tid}'")
        keywords = entry.get("keywords") or []
        if not all(isinstance(k, str) for k in keywords):
            raise ResultsError(f"{path.name}: task type '{tid}': keywords must be strings (quote yes / no)")
        task_types[tid] = {"name": entry["name"], "keywords": keywords}

    domains: dict[str, Domain] = {}
    for entry in data.get("domains") or []:
        _require(entry, ("id", "name"), f"{path.name}: domain")
        if entry["id"] in domains:
            raise ResultsError(f"{path.name}: duplicate domain '{entry['id']}'")
        ref = entry.get("reference_model")
        if ref and ref not in atlas.models:
            raise ResultsError(f"{path.name}: domain '{entry['id']}': unknown model '{ref}'")
        domains[entry["id"]] = Domain(
            entry["id"], entry["name"], entry.get("description", ""), ref
        )

    benchmarks: dict[str, Benchmark] = {}
    by_dataset: dict[tuple[str, str], Benchmark] = {}
    for entry in data.get("benchmarks") or []:
        where = f"{path.name}: benchmark '{entry.get('id')}'"
        _require(entry, ("id", "name", "domain", "datasets", "metrics", "modalities"), where)
        if entry["id"] in benchmarks:
            raise ResultsError(f"{where}: duplicate id")
        if entry["domain"] not in domains:
            raise ResultsError(f"{where}: unknown domain '{entry['domain']}'")
        harness = entry.get("harness", "dvpsbench")
        if harness not in HARNESSES:
            raise ResultsError(f"{where}: unknown harness '{harness}'")
        for m in entry["metrics"]:
            _require(m, ("task", "metric", "label"), f"{where}: metric")
        keys = [(m["task"], m["metric"]) for m in entry["metrics"]]
        if len(set(keys)) != len(keys):
            raise ResultsError(f"{where}: a task and metric is listed twice")
        for b in entry.get("baselines") or []:
            if (b.get("task"), b.get("metric")) not in keys:
                raise ResultsError(f"{where}: baseline for an unlisted metric {b}")
        modalities = []
        for token in entry["modalities"]:
            mid = resolve_modality(atlas, token)
            if mid is None:
                raise ResultsError(f"{where}: unknown modality '{token}'")
            modalities.append(mid)
        types = entry.get("task_types") or {}
        for task in dict.fromkeys(task for task, _ in keys):
            if task not in types:
                raise ResultsError(f"{where}: task '{task}' has no task type")
        for task, tid in types.items():
            if task not in {t for t, _ in keys}:
                raise ResultsError(f"{where}: task type for an unlisted task '{task}'")
            if tid not in task_types:
                raise ResultsError(f"{where}: task '{task}': unknown task type '{tid}'")
        links = entry.get("links") or []
        for link in links:
            _require(link, ("label", "url"), f"{where}: link")
            if not link["url"].startswith(("https://", "http://")):
                raise ResultsError(f"{where}: link '{link['url']}' is not a web URL")
        card = entry.get("card") or []
        card = [card] if isinstance(card, dict) else card
        bench = Benchmark(
            id=entry["id"],
            name=entry["name"],
            domain=entry["domain"],
            description=entry.get("description", ""),
            harness=harness,
            held_out=entry.get("held_out", True),
            datasets=entry["datasets"],
            metrics=entry["metrics"],
            baselines=entry.get("baselines") or [],
            card=card,
            modalities=modalities,
            task_types=types,
            links=links,
        )
        for d in bench.datasets:
            _require(d, ("name",), f"{where}: dataset")
            key = (harness, d["name"])
            if key in by_dataset:
                raise ResultsError(
                    f"{where}: dataset '{d['name']}' already belongs to '{by_dataset[key].id}'"
                )
            by_dataset[key] = bench
        names = {d["name"] for d in bench.datasets}
        for row in bench.card:
            _require(row, ("row",), f"{where}: card")
            if row.get("dataset", bench.datasets[0]["name"]) not in names:
                raise ResultsError(f"{where}: card: '{row['dataset']}' is not one of its datasets")
            for model, dataset in (row.get("datasets") or {}).items():
                if model not in atlas.models:
                    raise ResultsError(f"{where}: card: unknown model '{model}'")
                if dataset not in names:
                    raise ResultsError(f"{where}: card: '{dataset}' is not one of its datasets")
        benchmarks[bench.id] = bench
        domains[bench.domain].benchmarks.append(bench)
    return Config(task_types, domains, benchmarks, by_dataset)


# ================================ Submissions ================================== #


@dataclass
class Submission:
    id: str  # "<model folder>/<submission folder>"
    path: Path
    manifest: dict


def load_submissions(atlas: Atlas, results_dir: Path = RESULTS_DIR) -> list[Submission]:
    submissions = []
    for manifest_path in sorted(results_dir.glob(f"*/*/{MANIFEST}")):
        folder = manifest_path.parent
        sid = f"{folder.parent.name}/{folder.name}"
        manifest = yaml.safe_load(manifest_path.read_text()) or {}
        where = f"results/{sid}/{MANIFEST}"
        _require(manifest, ("model", "source", "files"), where)
        if manifest["model"] not in atlas.models:
            raise ResultsError(f"{where}: model '{manifest['model']}' is not in ModalAtlas")
        if manifest["source"] not in SOURCES:
            raise ResultsError(f"{where}: unknown source '{manifest['source']}'")
        for f in manifest["files"]:
            _require(f, ("path", "harness"), f"{where}: file")
            if f["harness"] not in HARNESSES:
                raise ResultsError(f"{where}: unknown harness '{f['harness']}'")
            if not (folder / f["path"]).is_file():
                raise ResultsError(f"{where}: file not found: {f['path']}")
        submissions.append(Submission(sid, folder, manifest))
    return submissions


def _number(value: Any, where: str) -> float | None:
    if value is None or isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    raise ResultsError(f"{where}: expected a number or null, got {value!r}")


def summary_rows(
    config: Config, submission: Submission, file: dict
) -> list[dict[str, Any]]:
    """Rows of one DVPSBench-shaped summary file."""
    where = f"results/{submission.id}/{file['path']}"
    summary = json.loads((submission.path / file["path"]).read_text())
    if not isinstance(summary, dict) or "datasets" not in summary or "model" not in summary:
        raise ResultsError(
            f"{where}: not a DVPSBench summary (needs top-level 'model' and 'datasets'; "
            "files from DVPSBench before the `dvpsbench/` refactor are not supported)"
        )
    harness = file["harness"]
    rows = []
    for dataset, payload in summary["datasets"].items():
        bench = config.by_dataset.get((harness, dataset))
        if bench is None:
            raise ResultsError(
                f"{where}: dataset '{dataset}' ({harness}) is not in any benchmark of "
                f"{CONFIG_FILE.name}"
            )
        main = bench.datasets[0]["name"]
        note = None if dataset == main else bench.dataset(dataset).get("note")
        for task, task_payload in (payload.get("tasks") or {}).items():
            for metric, result in (task_payload.get("metrics") or {}).items():
                metric = METRIC_ALIASES.get(metric, metric)
                cell = f"{where}: {dataset} / {task} / {metric}"
                label = bench.label(task, metric)
                rows.append(
                    {
                        "model": submission.manifest["model"],
                        "benchmark": bench.id,
                        "dataset": dataset,
                        "task": task,
                        "metric": metric,
                        "label": label or f"{task} · {metric}",
                        "score": _number(result.get("score"), cell),
                        "raw": _number(result.get("raw"), cell),
                        "n": _number(result.get("n"), cell),
                        "higher_is_better": higher_is_better(metric),
                        "primary": label is not None,
                        "note": note,
                        "source": submission.manifest["source"],
                        "harness": harness,
                        "submission": submission.id,
                        "fingerprint": None,
                    }
                )
    return rows


def flat_rows(config: Config, submissions: list[Submission]) -> list[dict[str, Any]]:
    """All rows. The same model, dataset, task and metric may appear once."""
    seen: dict[tuple, dict] = {}
    for submission in submissions:
        for file in submission.manifest["files"]:
            for row in summary_rows(config, submission, file):
                key = (row["model"], row["dataset"], row["task"], row["metric"])
                other = seen.get(key)
                if other is None:
                    seen[key] = row
                elif other["score"] != row["score"]:
                    raise ResultsError(
                        f"conflicting scores for {' / '.join(key)}: {other['score']} in "
                        f"{other['submission']}, {row['score']} in {row['submission']}"
                    )
    return list(seen.values())


def rows_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=ROW_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()
