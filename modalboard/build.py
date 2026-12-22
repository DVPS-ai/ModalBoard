"""Generate the ModalBoard static website.

Usage: python -m modalboard.build --out site
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from modalatlas.validate import ATLAS_DIR, AtlasError, load_atlas
from modalboard.leaderboards import build as leaderboards_site
from modalboard.leaderboards.results import (
    RESULTS_DIR,
    ResultsError,
    flat_rows,
    load_config,
    load_submissions,
)
from modalboard.modalatlas import build as atlas_site

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent
LICENSE_FILE = REPO_DIR / "LICENSE"
TEMPLATES_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"


def make_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(
            [atlas_site.TEMPLATES_DIR, leaderboards_site.TEMPLATES_DIR, TEMPLATES_DIR]
        ),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["billions"] = atlas_site.format_billions
    env.filters["descriptor_value"] = atlas_site.format_descriptor_value
    return env


def asset_version(out: Path, path: str) -> str:
    """Short content hash of a built asset, appended to its URL so browsers refetch it on change."""
    return hashlib.sha256((out / path).read_bytes()).hexdigest()[:10]


def build_site(
    atlas_dir: Path,
    out: Path,
    license_file: Path = LICENSE_FILE,
    results_dir: Path = RESULTS_DIR,
) -> None:
    atlas = load_atlas(atlas_dir)
    config = load_config(atlas)
    submissions = load_submissions(atlas, results_dir)
    rows = flat_rows(config, submissions)
    env = make_env()

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(STATIC_DIR, out / "static")
    env.globals["asset_version"] = lambda path: asset_version(out, path)

    leaderboards_site.build_leaderboard_pages(atlas, config, submissions, rows, out, env)
    atlas_site.build_atlas_pages(
        atlas,
        out / "modalatlas",
        env,
        license_file,
        leaderboards_site.benchmarks_by_modality(atlas, config),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--atlas-dir", type=Path, default=ATLAS_DIR)
    parser.add_argument("--license", type=Path, default=LICENSE_FILE)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        build_site(args.atlas_dir, args.out, args.license, args.results_dir)
    except (AtlasError, ResultsError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"ModalBoard site written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
