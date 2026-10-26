"""Load the ModalAtlas knowledge graph and check what the schema alone cannot check.

The checks run either as a linkml-validate plugin (`AtlasSemanticsPlugin`, configured in
`linkml-validate.yaml`) or standalone:

Usage: python -m modalatlas.validate [atlas_dir]
   or: python validate.py [atlas_dir]  (from the downloaded archive)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from linkml.validator.plugins import ValidationPlugin
from linkml.validator.report import Severity, ValidationResult
from linkml.validator.validation_context import ValidationContext
from linkml_runtime.utils.schemaview import SchemaView

ATLAS_DIR = Path(__file__).resolve().parent

LINKML_FILES = ("schema.yaml", "descriptors.yaml", "modalities.yaml", "models.yaml")

DATATYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    # bool is a subclass of int in Python.
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "float": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
}

Kind = Literal["descriptor", "modality", "model"]

CONTAINER_KINDS: dict[str, Kind] = {
    "DescriptorsContainer": "descriptor",
    "ModalitiesContainer": "modality",
    "ModelsContainer": "model",
}


class AtlasError(Exception):
    pass


@dataclass(frozen=True)
class Problem:
    kind: Kind
    entity: str
    message: str

    def __str__(self) -> str:
        return f"{self.kind} '{self.entity}': {self.message}"


@dataclass
class Atlas:
    sv: SchemaView
    atlas_dir: Path
    descriptors: dict[str, dict]
    modalities: dict[str, dict]
    models: dict[str, dict]
    ancestors: dict[str, list[str]] = field(default_factory=dict)
    children: dict[str, list[str]] = field(default_factory=dict)
    descendants: dict[str, set[str]] = field(default_factory=dict)


# ================================ Loading ====================================== #


def load_entities(
    path: Path, key: str, kind: Kind
) -> tuple[dict[str, dict], list[Problem]]:
    with path.open() as f:
        data = yaml.safe_load(f) or {}
    entities: dict[str, dict] = {}
    problems = []
    for i, entity in enumerate(data.get(key) or []):
        eid = entity.get("id") if isinstance(entity, dict) else None
        if eid is None:
            problems.append(
                Problem(kind, f"#{i}", f"entry {i} of {path.name} has no id")
            )
        elif eid in entities:
            problems.append(Problem(kind, eid, f"duplicate id in {path.name}"))
        else:
            entities[eid] = entity
    return entities, problems


def analyze_atlas(atlas_dir: Path = ATLAS_DIR) -> tuple[Atlas, list[Problem]]:
    """Load the atlas and run every check, without raising on problems."""
    descriptors, problems = load_entities(
        atlas_dir / "descriptors.yaml", "descriptors", "descriptor"
    )
    modalities, more = load_entities(
        atlas_dir / "modalities.yaml", "modalities", "modality"
    )
    problems += more
    models, more = load_entities(
        atlas_dir / "models.yaml", "multimodal_models", "model"
    )
    problems += more
    atlas = Atlas(
        sv=SchemaView(str(atlas_dir / "schema.yaml")),
        atlas_dir=atlas_dir,
        descriptors=descriptors,
        modalities=modalities,
        models=models,
    )
    problems += compute_hierarchy(atlas)
    for check in CHECKS:
        problems += check(atlas)
    return atlas, problems


def collect_problems(atlas_dir: Path = ATLAS_DIR) -> list[Problem]:
    return analyze_atlas(atlas_dir)[1]


def load_atlas(atlas_dir: Path = ATLAS_DIR) -> Atlas:
    atlas, problems = analyze_atlas(atlas_dir)
    if problems:
        raise AtlasError("invalid atlas:\n  " + "\n  ".join(map(str, problems)))
    return atlas


def compute_hierarchy(atlas: Atlas) -> list[Problem]:
    """Derive ancestors, children and descendants; report cycles in broader chains."""
    problems = []
    for mid in atlas.modalities:
        chain: list[str] = []
        current = atlas.modalities[mid].get("broader")
        while current in atlas.modalities:
            if current == mid or current in chain:
                problems.append(Problem("modality", mid, "cycle in broader chain"))
                break
            chain.append(current)
            current = atlas.modalities[current].get("broader")
        atlas.ancestors[mid] = chain
        atlas.children.setdefault(mid, [])
        atlas.descendants.setdefault(mid, set())
    for mid, m in atlas.modalities.items():
        if m.get("broader") in atlas.children:
            atlas.children[m["broader"]].append(mid)
        for anc in atlas.ancestors[mid]:
            atlas.descendants[anc].add(mid)
    return problems


# ================================ Checks ======================================= #


def check_references(atlas: Atlas) -> list[Problem]:
    problems = []
    for mid, m in atlas.modalities.items():
        broader = m.get("broader")
        if broader and broader not in atlas.modalities:
            problems.append(
                Problem("modality", mid, f"unknown broader modality '{broader}'")
            )
        for form in m.get("alternate_forms") or []:
            if form not in atlas.modalities:
                problems.append(
                    Problem(
                        "modality", mid, f"unknown modality '{form}' in alternate_forms"
                    )
                )
        for did in m.get("descriptors") or []:
            if did not in atlas.descriptors:
                problems.append(Problem("modality", mid, f"unknown descriptor '{did}'"))
        for dv in m.get("descriptor_values") or []:
            did = dv.get("descriptor") if isinstance(dv, dict) else None
            if did not in atlas.descriptors:
                problems.append(
                    Problem(
                        "modality",
                        mid,
                        f"unknown descriptor '{did}' in descriptor_values",
                    )
                )
    for model_id, model in atlas.models.items():
        for slot in ("input_modalities", "output_modalities"):
            for mid in model.get(slot) or []:
                if mid not in atlas.modalities:
                    problems.append(
                        Problem(
                            "model", model_id, f"unknown modality '{mid}' in {slot}"
                        )
                    )
    return problems


def check_value(d: dict, v: object) -> str | None:
    if isinstance(v, (dict, list)):
        return f"value {v!r} is not a scalar"
    datatype = d.get("datatype")
    check = DATATYPE_CHECKS.get(datatype)
    if check and not check(v):
        return f"value {v!r} is not of datatype '{datatype}'"
    allowed = d.get("allowed_values")
    if allowed and v not in allowed:
        return f"value {v!r} is not one of the allowed values {allowed}"
    return None


def check_descriptor_values(atlas: Atlas) -> list[Problem]:
    """Fixed values must match their descriptor and cannot be fixed twice in a lineage."""
    problems = []
    for mid, m in atlas.modalities.items():
        lineage = [mid, *atlas.ancestors[mid]]
        available = {
            did
            for lid in lineage
            for did in atlas.modalities[lid].get("descriptors") or []
        }
        fixed_by_ancestor = {
            dv.get("descriptor"): anc
            for anc in atlas.ancestors[mid]
            for dv in atlas.modalities[anc].get("descriptor_values") or []
            if isinstance(dv, dict)
        }
        seen: set[str] = set()
        for dv in m.get("descriptor_values") or []:
            if (
                not isinstance(dv, dict)
                or dv.get("descriptor") not in atlas.descriptors
            ):
                continue  # reported by check_references
            did = dv["descriptor"]
            messages = []
            if did in seen:
                messages.append("fixed more than once")
            elif did not in available:
                messages.append(
                    "not declared by the modality or its broader modalities"
                )
            elif ("value" in dv) == ("multivalues" in dv):
                messages.append("set exactly one of 'value' or 'multivalues'")
            else:
                if did in fixed_by_ancestor:
                    messages.append(
                        f"already fixed by broader modality '{fixed_by_ancestor[did]}'"
                    )
                d = atlas.descriptors[did]
                if d.get("multivalued") and "value" in dv:
                    messages.append("multivalued descriptor, use 'multivalues'")
                elif not d.get("multivalued") and "multivalues" in dv:
                    messages.append("single-valued descriptor, use 'value'")
                values = dv["multivalues"] if "multivalues" in dv else [dv["value"]]
                if not isinstance(values, list) or not values:
                    messages.append("'multivalues' must be a non-empty list")
                else:
                    messages += filter(None, (check_value(d, v) for v in values))
            seen.add(did)
            problems += [
                Problem("modality", mid, f"descriptor '{did}': {msg}")
                for msg in messages
            ]
    return problems


def check_alternate_forms(atlas: Atlas) -> list[Problem]:
    """Alternate forms lie outside the modality's lineage and are listed only once in it."""
    problems = []
    for mid, m in atlas.modalities.items():
        lineage = {mid, *atlas.ancestors[mid], *atlas.descendants[mid]}
        listed_by_ancestor = {
            form: anc
            for anc in reversed(atlas.ancestors[mid])
            for form in atlas.modalities[anc].get("alternate_forms") or []
        }
        seen: set[str] = set()
        for form in m.get("alternate_forms") or []:
            if form not in atlas.modalities:
                continue  # reported by check_references
            if form in seen:
                message = "listed more than once"
            elif form in lineage:
                message = "is the modality itself or one of its broader or narrower modalities"
            elif form in listed_by_ancestor:
                message = f"already an alternate form of broader modality '{listed_by_ancestor[form]}'"
            else:
                message = None
            seen.add(form)
            if message:
                problems.append(
                    Problem("modality", mid, f"alternate form '{form}': {message}")
                )
    return problems


# Run in order after compute_hierarchy; each check returns the problems it finds.
CHECKS: list[Callable[[Atlas], list[Problem]]] = [
    check_references,
    check_descriptor_values,
    check_alternate_forms,
]


# ================================ linkml-validate plugin ======================= #


class AtlasSemanticsPlugin(ValidationPlugin):
    """Report the atlas problems that belong to the container being validated."""

    def __init__(self, atlas_dir: str | Path = ATLAS_DIR) -> None:
        self.atlas_dir = Path(atlas_dir)
        self.problems: list[Problem] = []

    def pre_process(self, context: ValidationContext) -> None:
        self.problems = collect_problems(self.atlas_dir)

    def process(
        self, instance: dict, context: ValidationContext
    ) -> Iterator[ValidationResult]:
        kind = CONTAINER_KINDS.get(context.target_class)
        for p in self.problems:
            if p.kind == kind:
                yield ValidationResult(
                    type="modalatlas-semantics",
                    severity=Severity.ERROR,
                    message=str(p),
                    instantiates=context.target_class,
                )


# ================================ CLI ========================================== #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("atlas_dir", type=Path, nargs="?", default=ATLAS_DIR)
    args = parser.parse_args(argv)
    try:
        atlas = load_atlas(args.atlas_dir)
    except AtlasError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(
        f"ModalAtlas is valid: {len(atlas.descriptors)} descriptors, "
        f"{len(atlas.modalities)} modalities, {len(atlas.models)} models"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
