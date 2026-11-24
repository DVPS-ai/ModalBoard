"""Load the ModalAtlas schema and models and check what the schema alone cannot check.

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
from typing import Any, Literal

import yaml
from linkml.validator.plugins import ValidationPlugin
from linkml.validator.report import Severity, ValidationResult
from linkml.validator.validation_context import ValidationContext
from linkml_runtime.utils.schemaview import SchemaView

ATLAS_DIR = Path(__file__).resolve().parent

LINKML_FILES = (
    "schema.yaml",
    "schema/enums.yaml",
    "schema/slots.yaml",
    "schema/modalities.yaml",
    "schema/models.yaml",
    "models.yaml",
)

MODALITY_ROOT = "Modality"
REALIZATION_SLOTS = ("inputModalities", "outputModalities")

# bool is a subclass of int in Python.
RANGE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "float": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "double": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "decimal": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
}

Kind = Literal["descriptor", "modality", "model"]

CONTAINER_KINDS: dict[str, Kind] = {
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
    by_uri: dict[str, str] = field(default_factory=dict)
    ancestors: dict[str, list[str]] = field(default_factory=dict)
    children: dict[str, list[str]] = field(default_factory=dict)
    descendants: dict[str, set[str]] = field(default_factory=dict)


# ================================ Loading ====================================== #


def annotation_map(element: Any) -> dict[str, Any]:
    annotations = getattr(element, "annotations", None)
    if not annotations:
        return {}
    try:
        pairs = annotations.items()
    except AttributeError:
        return {}
    return {str(key): getattr(value, "value", value) for key, value in pairs}


def slot_id(sv: SchemaView, slot_name: str) -> str:
    slot = sv.get_slot(slot_name)
    return str(slot.slot_uri or sv.get_uri(slot, expand=False, native=False))


def class_curie(sv: SchemaView, class_name: str) -> str:
    cls = sv.get_class(class_name)
    return str(sv.get_uri(cls, expand=False, native=False))


def is_modality_class(sv: SchemaView, class_name: str) -> bool:
    if class_name == MODALITY_ROOT:
        return False
    cls = sv.get_class(class_name)
    if cls is None or cls.abstract:
        return False
    return MODALITY_ROOT in sv.class_ancestors(class_name, reflexive=False)


def load_models(path: Path) -> tuple[dict[str, dict], list[Problem]]:
    with path.open() as handle:
        data = yaml.safe_load(handle) or {}
    models: dict[str, dict] = {}
    problems = []
    for i, model in enumerate(data.get("models") or []):
        mid = model.get("id") if isinstance(model, dict) else None
        if mid is None:
            problems.append(
                Problem("model", f"#{i}", f"entry {i} of {path.name} has no id")
            )
        elif mid in models:
            problems.append(Problem("model", mid, f"duplicate id in {path.name}"))
        else:
            models[mid] = model
    return models, problems


def load_schema_entities(
    sv: SchemaView,
) -> tuple[dict[str, dict], dict[str, dict], dict[str, str], list[Problem]]:
    """Modalities and descriptor slots defined by the schema."""
    problems: list[Problem] = []
    modalities: dict[str, dict] = {}
    by_uri: dict[str, str] = {}
    names: list[str] = []
    for class_name in sv.all_classes(imports=True):
        if not is_modality_class(sv, class_name):
            continue
        cls = sv.get_class(class_name)
        curie = class_curie(sv, class_name)
        expanded = str(sv.get_uri(cls, expand=True, native=False))
        if curie in modalities:
            problems.append(
                Problem("modality", curie, f"duplicate id on '{class_name}'")
            )
            continue
        parent_name = cls.is_a
        parent = (
            None
            if parent_name in (None, MODALITY_ROOT)
            else class_curie(sv, parent_name)
        )
        modalities[curie] = {
            "id": curie,
            "name": cls.title or class_name,
            "description": cls.description or "",
            "class_name": class_name,
            "parent": parent,
            "slots": [str(slot) for slot in (cls.slots or [])],
            "alternate_forms": annotation_map(cls).get("alternate_forms"),
        }
        by_uri[curie] = curie
        by_uri[expanded] = curie
        names.append(class_name)

    descriptors: dict[str, dict] = {}
    for modality in modalities.values():
        for slot_name in modality["slots"]:
            slot = sv.get_slot(slot_name)
            if slot is None:
                problems.append(
                    Problem(
                        "modality",
                        modality["id"],
                        f"unknown slot '{slot_name}'",
                    )
                )
                continue
            did = slot_id(sv, slot_name)
            annotations = annotation_map(slot)
            descriptors[did] = {
                "id": did,
                "name": slot.title or slot_name,
                "slot": slot_name,
                "description": slot.description or "",
                "range": slot.range,
                "multivalued": bool(slot.multivalued),
                "allowed_values": list(slot.equals_string_in or []),
                "unit": annotations.get("unit"),
            }
    return descriptors, modalities, by_uri, problems


def analyze_atlas(atlas_dir: Path = ATLAS_DIR) -> tuple[Atlas, list[Problem]]:
    """Load the atlas and run every check, without raising on problems."""
    sv = SchemaView(str(atlas_dir / "schema.yaml"))
    descriptors, modalities, by_uri, problems = load_schema_entities(sv)
    models, more = load_models(atlas_dir / "models.yaml")
    problems += more
    atlas = Atlas(
        sv=sv,
        atlas_dir=atlas_dir,
        descriptors=descriptors,
        modalities=modalities,
        models=models,
        by_uri=by_uri,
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
    """Derive ancestors, children and descendants from is_a, ignoring the abstract root."""
    problems = []
    parent = {mid: m.get("parent") for mid, m in atlas.modalities.items()}
    for mid in atlas.modalities:
        chain: list[str] = []
        seen = {mid}
        current = parent[mid]
        while current:
            if current not in atlas.modalities:
                problems.append(
                    Problem("modality", mid, f"unknown parent modality '{current}'")
                )
                break
            if current in seen:
                problems.append(Problem("modality", mid, "cycle in is_a"))
                break
            seen.add(current)
            chain.append(current)
            current = parent.get(current)
        atlas.ancestors[mid] = chain
        atlas.children.setdefault(mid, [])
        atlas.descendants.setdefault(mid, set())
    for mid, m in atlas.modalities.items():
        if m.get("parent") in atlas.children:
            atlas.children[m["parent"]].append(mid)
        for anc in atlas.ancestors[mid]:
            atlas.descendants[anc].add(mid)
    return problems


def resolve_modality(atlas: Atlas, token: str) -> str | None:
    return atlas.by_uri.get(token)


def lineage(atlas: Atlas, mid: str) -> list[str]:
    return [mid, *atlas.ancestors[mid]]


def declared_slots(atlas: Atlas, mid: str) -> list[str]:
    slots: list[str] = []
    for lid in lineage(atlas, mid):
        for slot in atlas.modalities[lid]["slots"]:
            if slot not in slots:
                slots.append(slot)
    return slots


def fix_mechanisms(usage: Any) -> dict[str, Any]:
    mechanisms = {}
    if usage.equals_string is not None:
        mechanisms["equals_string"] = usage.equals_string
    if usage.equals_number is not None:
        mechanisms["equals_number"] = usage.equals_number
    if "fixed_values" in annotation_map(usage):
        mechanisms["fixed_values"] = annotation_map(usage)["fixed_values"]
    return mechanisms


def local_fixes(atlas: Atlas, mid: str) -> dict[str, dict[str, Any]]:
    usage = atlas.sv.get_class(atlas.modalities[mid]["class_name"]).slot_usage or {}
    fixes = {}
    for slot_name, spec in usage.items():
        mechanisms = fix_mechanisms(spec)
        if mechanisms:
            fixes[str(slot_name)] = mechanisms
    return fixes


def induced_slot(atlas: Atlas, mid: str, slot_name: str):
    for slot in atlas.sv.class_induced_slots(atlas.modalities[mid]["class_name"]):
        if slot.name == slot_name:
            return slot
    return atlas.sv.get_slot(slot_name)


def value_messages(atlas: Atlas, slot, value: Any) -> list[str]:
    messages = []
    if slot.range in atlas.sv.all_enums():
        allowed = list(atlas.sv.get_enum(slot.range).permissible_values)
        if value not in allowed:
            messages.append(f"value {value!r} is not one of {allowed}")
    else:
        check = RANGE_CHECKS.get(slot.range)
        if check and not check(value):
            messages.append(f"value {value!r} is not of range '{slot.range}'")
    allowed = list(slot.equals_string_in or [])
    if allowed and value not in allowed:
        messages.append(f"value {value!r} is not one of the allowed values {allowed}")
    return messages


# ================================ Checks ======================================= #


def check_units(atlas: Atlas) -> list[Problem]:
    allowed = set(atlas.sv.get_enum("UnitEnum").permissible_values)
    problems = []
    for did, descriptor in atlas.descriptors.items():
        unit = descriptor.get("unit")
        if unit is not None and unit not in allowed:
            problems.append(Problem("descriptor", did, f"unknown unit '{unit}'"))
    return problems


def check_fixes(atlas: Atlas) -> list[Problem]:
    """A class fixes a declared slot once, with a constant its range accepts."""
    problems = []
    fixed_by: dict[str, dict[str, str]] = {}
    for mid in atlas.modalities:
        fixed_by[mid] = {}
        for slot_name in local_fixes(atlas, mid):
            source = next(
                (
                    anc
                    for anc in reversed(atlas.ancestors[mid])
                    if slot_name in local_fixes(atlas, anc)
                ),
                None,
            )
            if source:
                fixed_by[mid][slot_name] = source
    for mid in atlas.modalities:
        declared = set(declared_slots(atlas, mid))
        for slot_name, mechanisms in local_fixes(atlas, mid).items():
            slot = induced_slot(atlas, mid, slot_name)
            did = slot_id(atlas.sv, slot_name) if slot is not None else slot_name
            messages = []
            if slot is None or slot_name not in declared:
                messages.append("not declared by the modality or its parent classes")
            elif len(mechanisms) != 1:
                messages.append(
                    "set exactly one of 'equals_string', 'equals_number', or 'fixed_values'"
                )
            elif slot_name in fixed_by[mid]:
                messages.append(f"already fixed by '{fixed_by[mid][slot_name]}'")
            else:
                kind, value = next(iter(mechanisms.items()))
                multivalued = bool(slot.multivalued)
                if kind == "fixed_values":
                    if not multivalued:
                        messages.append(
                            "single-valued slot, use 'equals_string' or 'equals_number'"
                        )
                    elif not isinstance(value, list) or not value:
                        messages.append("'fixed_values' must be a non-empty list")
                    else:
                        messages += [
                            msg
                            for item in value
                            for msg in value_messages(atlas, slot, item)
                        ]
                elif multivalued:
                    messages.append("multivalued slot, use 'fixed_values'")
                else:
                    messages += value_messages(atlas, slot, value)
            problems += [
                Problem("modality", mid, f"slot '{did}': {msg}") for msg in messages
            ]
    return problems


def check_alternate_forms(atlas: Atlas) -> list[Problem]:
    """Alternate forms lie outside the modality's lineage and are listed only once in it."""
    problems = []
    for mid, modality in atlas.modalities.items():
        raw = modality.get("alternate_forms")
        if raw is None:
            continue
        if not isinstance(raw, list):
            problems.append(
                Problem(
                    "modality", mid, "'alternate_forms' must be a list of modality ids"
                )
            )
            continue
        lineage_ids = {mid, *atlas.ancestors[mid], *atlas.descendants[mid]}
        listed_by_ancestor = {}
        for anc in reversed(atlas.ancestors[mid]):
            ancestor_forms = atlas.modalities[anc].get("alternate_forms")
            if not isinstance(ancestor_forms, list):
                continue
            for form in ancestor_forms:
                resolved = resolve_modality(atlas, form) or form
                listed_by_ancestor.setdefault(resolved, anc)
        seen: set[str] = set()
        for form in raw:
            resolved = resolve_modality(atlas, form)
            if resolved is None:
                problems.append(
                    Problem(
                        "modality", mid, f"unknown modality '{form}' in alternate_forms"
                    )
                )
                continue
            if resolved in seen:
                message = "listed more than once"
            elif resolved in lineage_ids:
                message = (
                    "is the modality itself or one of its parent or child modalities"
                )
            elif resolved in listed_by_ancestor:
                message = (
                    f"already an alternate form of '{listed_by_ancestor[resolved]}'"
                )
            else:
                message = None
            seen.add(resolved)
            if message:
                problems.append(
                    Problem("modality", mid, f"alternate form '{resolved}': {message}")
                )
    return problems


def check_realizations(atlas: Atlas) -> list[Problem]:
    """An instance sets only slots its class left open."""
    problems = []
    for model_id, model in atlas.models.items():
        for slot in REALIZATION_SLOTS:
            if slot not in model:
                continue
            realizations = model[slot]
            if not isinstance(realizations, list):
                problems.append(
                    Problem(
                        "model", model_id, f"'{slot}' must be a list of realizations"
                    )
                )
                continue
            for i, realization in enumerate(realizations):
                where = f"{slot}[{i}]"
                if not isinstance(realization, dict):
                    problems.append(
                        Problem("model", model_id, f"{where} is not a realization")
                    )
                    continue
                token = realization.get("type")
                mid = resolve_modality(atlas, token) if isinstance(token, str) else None
                if mid is None:
                    problems.append(
                        Problem(
                            "model",
                            model_id,
                            f"{where} has unknown modality type '{token}'",
                        )
                    )
                    continue
                declared = set(declared_slots(atlas, mid))
                fixed_source = {}
                for lid in [*reversed(atlas.ancestors[mid]), mid]:
                    for slot_name in local_fixes(atlas, lid):
                        fixed_source.setdefault(slot_name, lid)
                for key in realization:
                    if key == "type":
                        continue
                    if key in fixed_source:
                        problems.append(
                            Problem(
                                "model",
                                model_id,
                                f"{where} sets '{key}', already fixed by '{fixed_source[key]}'",
                            )
                        )
                    elif key not in declared:
                        problems.append(
                            Problem(
                                "model",
                                model_id,
                                f"{where} sets '{key}', which '{mid}' does not have",
                            )
                        )
    return problems


# Run in order after compute_hierarchy; each check returns the problems it finds.
CHECKS: list[Callable[[Atlas], list[Problem]]] = [
    check_units,
    check_fixes,
    check_alternate_forms,
    check_realizations,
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
        if kind is None:
            return
        for p in self.problems:
            # models.yaml is the only data file, so its validation also reports
            # problems in the modality classes and descriptor slots.
            if kind == "model" or p.kind == kind:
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
