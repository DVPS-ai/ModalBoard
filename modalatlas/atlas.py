"""Load, validate and query the ModalAtlas knowledge graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from linkml_runtime.utils.schemaview import SchemaView

ATLAS_DIR = Path(__file__).resolve().parent

LINKML_FILES = ("schema.yaml", "descriptors.yaml", "modalities.yaml", "models.yaml")


class AtlasError(Exception):
    pass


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


def load_entities(path: Path, key: str) -> dict[str, dict]:
    with path.open() as f:
        data = yaml.safe_load(f) or {}
    entities: dict[str, dict] = {}
    for entity in data.get(key, []):
        eid = entity["id"]
        if eid in entities:
            raise AtlasError(f"{path.name}: duplicate id '{eid}'")
        entities[eid] = entity
    return entities


def check_references(atlas: Atlas) -> None:
    errors = []
    for mid, m in atlas.modalities.items():
        broader = m.get("broader")
        if broader and broader not in atlas.modalities:
            errors.append(f"modality '{mid}': unknown broader modality '{broader}'")
        for did in m.get("has_descriptor", []):
            if did not in atlas.descriptors:
                errors.append(f"modality '{mid}': unknown descriptor '{did}'")
    for model_id, model in atlas.models.items():
        for slot in ("input_modalities", "output_modalities"):
            for mid in model.get(slot, []):
                if mid not in atlas.modalities:
                    errors.append(
                        f"model '{model_id}': unknown modality '{mid}' in {slot}"
                    )
    if errors:
        raise AtlasError("dangling references:\n  " + "\n  ".join(errors))


def compute_hierarchy(atlas: Atlas) -> None:
    for mid in atlas.modalities:
        chain: list[str] = []
        current = atlas.modalities[mid].get("broader")
        while current:
            if current == mid or current in chain:
                raise AtlasError(f"cycle in broader chain of modality '{mid}'")
            chain.append(current)
            current = atlas.modalities[current].get("broader")
        atlas.ancestors[mid] = chain
        atlas.children.setdefault(mid, [])
        atlas.descendants.setdefault(mid, set())
    for mid, m in atlas.modalities.items():
        if m.get("broader"):
            atlas.children[m["broader"]].append(mid)
        for anc in atlas.ancestors[mid]:
            atlas.descendants[anc].add(mid)


def load_atlas(atlas_dir: Path = ATLAS_DIR) -> Atlas:
    atlas = Atlas(
        sv=SchemaView(str(atlas_dir / "schema.yaml")),
        atlas_dir=atlas_dir,
        descriptors=load_entities(atlas_dir / "descriptors.yaml", "descriptors"),
        modalities=load_entities(atlas_dir / "modalities.yaml", "modalities"),
        models=load_entities(atlas_dir / "models.yaml", "multimodal_models"),
    )
    check_references(atlas)
    compute_hierarchy(atlas)
    return atlas


# ================================ Inheritance ================================== #


def effective_descriptors(atlas: Atlas, mid: str) -> list[tuple[str, str | None]]:
    """Descriptors of a modality as (descriptor id, source modality id or None if declared)."""
    result: dict[str, str | None] = {
        did: None for did in atlas.modalities[mid].get("has_descriptor", [])
    }
    for anc in atlas.ancestors[mid]:
        for did in atlas.modalities[anc].get("has_descriptor", []):
            result.setdefault(did, anc)
    return list(result.items())


def models_for_modality(atlas: Atlas, mid: str) -> list[dict]:
    """Models operating on a modality, directly or via one of its broader modalities."""
    lineage = [mid, *atlas.ancestors[mid]]
    rows = []
    for model_id, model in atlas.models.items():
        row = {"model": model_id}
        for direction in ("input", "output"):
            listed = model.get(f"{direction}_modalities", [])
            match = next((m for m in lineage if m in listed), None)
            row[direction] = (
                None if match is None else {"via": None if match == mid else match}
            )
        if row["input"] or row["output"]:
            rows.append(row)
    return rows


def modality_closure(atlas: Atlas, listed: list[str]) -> list[str]:
    """The listed modalities plus all their narrower modalities."""
    closure: list[str] = []
    for mid in listed:
        for m in [mid, *sorted(atlas.descendants[mid])]:
            if m not in closure:
                closure.append(m)
    return closure


def modality_tree(atlas: Atlas) -> list[tuple[str, int]]:
    order: list[tuple[str, int]] = []

    def visit(mid: str, depth: int) -> None:
        order.append((mid, depth))
        for child in atlas.children[mid]:
            visit(child, depth + 1)

    for mid, m in atlas.modalities.items():
        if not m.get("broader"):
            visit(mid, 0)
    return order
