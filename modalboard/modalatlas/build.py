"""Render the ModalAtlas sub-site of the ModalBoard website."""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment
from linkml_runtime.utils.schemaview import SchemaView

from modalatlas import validate
from modalatlas.validate import LINKML_FILES, Atlas, AtlasError

PACKAGE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"

HF_CHECKPOINT_RE = re.compile(r"^[\w.-]+/[\w.-]+$")

DOWNLOADS_DIR = "downloads"
VALIDATE_CONFIG = "linkml-validate.yaml"
# Fixed timestamp so that rebuilding unchanged sources yields a byte-identical archive.
ARCHIVE_DATE = (1980, 1, 1, 0, 0, 0)


# ================================ Queries ====================================== #


@dataclass
class DescriptorAssignment:
    id: str
    source: str | None  # modality declaring it, None if declared here
    value: Any = None  # fixed value (scalar or list), None if not fixed
    fixed_by: str | None = None  # modality fixing it, None if fixed here


def effective_descriptors(atlas: Atlas, mid: str) -> list[DescriptorAssignment]:
    """Descriptors of a modality, declared or inherited, with their fixed values."""
    result: dict[str, DescriptorAssignment] = {}
    for lid in validate.lineage(atlas, mid):
        for slot_name in atlas.modalities[lid]["slots"]:
            did = validate.slot_id(atlas.sv, slot_name)
            result.setdefault(
                did, DescriptorAssignment(did, None if lid == mid else lid)
            )
    for lid in validate.lineage(atlas, mid):
        for slot_name, mechanisms in validate.local_fixes(atlas, lid).items():
            assignment = result.get(validate.slot_id(atlas.sv, slot_name))
            if assignment is None or assignment.value is not None or not mechanisms:
                continue
            assignment.value = next(iter(mechanisms.values()))
            assignment.fixed_by = None if lid == mid else lid
    return list(result.values())


def effective_alternate_forms(atlas: Atlas, mid: str) -> list[tuple[str, str | None]]:
    """Alternate forms of a modality, with the broader modality listing them (None if here)."""
    result: dict[str, str | None] = {}
    for lid in validate.lineage(atlas, mid):
        for form in atlas.modalities[lid].get("alternate_forms") or []:
            resolved = validate.resolve_modality(atlas, form)
            if resolved is None:
                continue
            result.setdefault(resolved, None if lid == mid else lid)
    return list(result.items())


def model_realizations(atlas: Atlas, model: dict, direction: str) -> list[dict]:
    """Realizations of a model input or output: modality id plus any open slot values."""
    rows = []
    for realization in model.get(f"{direction}Modalities") or []:
        if not isinstance(realization, dict):
            continue
        token = realization.get("type")
        mid = (
            validate.resolve_modality(atlas, token) if isinstance(token, str) else None
        )
        if mid is None:
            continue
        rows.append(
            {
                "modality": mid,
                "values": {
                    key: value for key, value in realization.items() if key != "type"
                },
            }
        )
    return rows


def declared_modalities(atlas: Atlas, model: dict, direction: str) -> list[str]:
    return [row["modality"] for row in model_realizations(atlas, model, direction)]


def models_for_modality(atlas: Atlas, mid: str) -> list[dict]:
    """Models operating on a modality, directly or via one of its broader modalities."""
    lineage_ids = validate.lineage(atlas, mid)
    rows = []
    for model_id, model in atlas.models.items():
        row = {"model": model_id}
        for direction in ("input", "output"):
            listed = declared_modalities(atlas, model, direction)
            match = next((m for m in lineage_ids if m in listed), None)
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
        if not m.get("parent"):
            visit(mid, 0)
    return order


def modality_graph(atlas: Atlas, urls: dict[str, str]) -> dict:
    """Nodes and declared broader / alternate_forms edges for the graph page."""
    nodes = []
    for mid, m in atlas.modalities.items():
        descriptors = []
        for assignment in effective_descriptors(atlas, mid):
            descriptor = atlas.descriptors[assignment.id]
            source = assignment.source
            fixed_by = assignment.fixed_by
            descriptors.append(
                {
                    "id": assignment.id,
                    "name": descriptor.get("name", assignment.id),
                    "url": urls[assignment.id],
                    "range": descriptor.get("range") or "",
                    "multivalued": bool(descriptor.get("multivalued")),
                    "unit": descriptor.get("unit") or "",
                    "value": (
                        None
                        if assignment.value is None
                        else format_descriptor_value(assignment.value)
                    ),
                    "source": (
                        None
                        if source is None
                        else atlas.modalities[source].get("name", source)
                    ),
                    "fixed_by": (
                        None
                        if fixed_by is None
                        else atlas.modalities[fixed_by].get("name", fixed_by)
                    ),
                }
            )
        nodes.append(
            {
                "id": mid,
                "name": m.get("name", mid),
                "description": m.get("description", ""),
                "url": urls[mid],
                "descriptors": descriptors,
            }
        )
    edges = []
    for mid, m in atlas.modalities.items():
        parent = m.get("parent")
        if parent:
            edges.append({"source": mid, "target": parent, "kind": "broader"})
        for form in m.get("alternate_forms") or []:
            resolved = validate.resolve_modality(atlas, form)
            if resolved is None:
                continue
            edges.append({"source": mid, "target": resolved, "kind": "alternate_forms"})
    return {"nodes": nodes, "edges": edges}


# ================================ Page helpers ================================= #


def local_name(curie: str) -> str:
    return curie.split(":", 1)[-1]


def page_paths(entities: dict[str, dict], folder: str) -> dict[str, str]:
    paths: dict[str, str] = {}
    seen: dict[str, str] = {}
    for eid in entities:
        name = re.sub(r"[^\w.-]", "_", local_name(eid))
        if name in seen:
            raise AtlasError(f"ids '{seen[name]}' and '{eid}' map to the same page")
        seen[name] = eid
        paths[eid] = f"{folder}/{name}.html"
    return paths


def format_billions(n: float | None) -> str:
    if n is None:
        return ""
    return f"{n:.2f}".rstrip("0").rstrip(".") + "B"


def format_descriptor_value(value: Any) -> str:
    values = value if isinstance(value, list) else [value]
    return ", ".join(json.dumps(v) if isinstance(v, bool) else str(v) for v in values)


def checkpoint_url(checkpoint: str | None) -> str | None:
    if checkpoint and HF_CHECKPOINT_RE.match(checkpoint):
        return f"https://huggingface.co/{checkpoint}"
    return None


# ================================ Schema views ================================= #


def schema_views(sv: SchemaView) -> dict:
    classes = list(sv.all_classes(imports=True))
    slots = list(sv.all_slots(imports=True))
    enums = list(sv.all_enums(imports=True))
    urls = {
        **{c: f"schema/classes/{c}.html" for c in classes},
        **{s: f"schema/slots/{s}.html" for s in slots},
        **{e: f"schema/enums/{e}.html" for e in enums},
    }

    def range_ref(rng: str | None) -> dict:
        rng = rng or sv.schema.default_range
        kind = "class" if rng in classes else "enum" if rng in enums else "type"
        return {"name": rng, "url": urls.get(rng), "kind": kind}

    def expand(curie: str | None) -> str | None:
        return sv.expand_curie(curie) if curie else None

    class_views = {}
    for cname in classes:
        cls = sv.get_class(cname)
        own = set(cls.slots or []) | set((cls.attributes or {}).keys())
        induced = []
        for s in sv.class_induced_slots(cname):
            induced.append(
                {
                    "name": s.name,
                    "url": urls.get(s.name),
                    "range": range_ref(s.range),
                    "multivalued": bool(s.multivalued),
                    "required": bool(s.required),
                    "identifier": bool(s.identifier),
                    "description": s.description or "",
                    "inherited": s.name not in own,
                }
            )
        class_views[cname] = {
            "name": cname,
            "description": cls.description or "",
            "uri": sv.get_uri(cname, expand=True),
            "is_a": cls.is_a,
            "children": sv.class_children(cname, imports=True),
            "ancestors": sv.class_ancestors(cname, reflexive=False),
            "abstract": bool(cls.abstract),
            "tree_root": bool(cls.tree_root),
            "slots": induced,
        }

    slot_views = {}
    for sname in slots:
        slot = sv.get_slot(sname)
        used_by = [
            c
            for c in classes
            if sname in sv.class_slots(c) and not validate.is_modality_class(sv, c)
        ]
        slot_views[sname] = {
            "name": sname,
            "description": slot.description or "",
            "uri": expand(slot.slot_uri) or sv.get_uri(slot, expand=True),
            "range": range_ref(slot.range),
            "multivalued": bool(slot.multivalued),
            "identifier": bool(slot.identifier),
            "inlined": slot.inlined,
            "used_by": used_by,
        }

    enum_views = {}
    for ename in enums:
        enum = sv.get_enum(ename)
        enum_views[ename] = {
            "name": ename,
            "description": enum.description or "",
            "uri": sv.get_uri(enum, expand=True),
            "permissible_values": [
                {
                    "text": text,
                    "description": pv.description or "",
                    "meaning": pv.meaning,
                    "meaning_uri": expand(pv.meaning),
                }
                for text, pv in enum.permissible_values.items()
            ],
            "used_by": [
                s for s, v in slot_views.items() if v["range"]["name"] == ename
            ],
        }

    return {
        "name": sv.schema.name,
        "title": sv.schema.title,
        "description": sv.schema.description,
        "version": sv.schema.version,
        "license": sv.schema.license,
        "id": sv.schema.id,
        "urls": urls,
        "classes": class_views,
        "slots": slot_views,
        "enums": enum_views,
        "expand": expand,
    }


# ================================ Rendering ==================================== #


def build_search_index(atlas: Atlas, urls: dict[str, str]) -> list[dict]:
    index = []
    for did, d in atlas.descriptors.items():
        index.append(
            {
                "type": "descriptor",
                "id": did,
                "name": d.get("name", did),
                "description": d.get("description", ""),
                "url": urls[did],
                "facets": {
                    "range": [d.get("range") or ""],
                    "unit": [d.get("unit") or "none"],
                    "multivalued": ["yes" if d.get("multivalued") else "no"],
                },
            }
        )
    for mid, m in atlas.modalities.items():
        assignments = effective_descriptors(atlas, mid)
        descs = [a.id for a in assignments]
        index.append(
            {
                "type": "modality",
                "id": mid,
                "name": m.get("name", mid),
                "description": m.get("description", ""),
                "url": urls[mid],
                "keywords": [atlas.descriptors[did].get("name", did) for did in descs]
                + [atlas.modalities[a].get("name", a) for a in atlas.ancestors[mid]]
                + [
                    atlas.modalities[form].get("name", form)
                    for form, _ in effective_alternate_forms(atlas, mid)
                ]
                + [
                    format_descriptor_value(a.value)
                    for a in assignments
                    if a.value is not None
                ],
                "facets": {
                    "descriptor": descs,
                    "broader": [mid, *atlas.ancestors[mid]],
                    "alternate_forms": [
                        form for form, _ in effective_alternate_forms(atlas, mid)
                    ],
                },
            }
        )
    for model_id, model in atlas.models.items():
        realizations = [
            row
            for direction in ("input", "output")
            for row in model_realizations(atlas, model, direction)
        ]
        inputs = declared_modalities(atlas, model, "input")
        outputs = declared_modalities(atlas, model, "output")
        index.append(
            {
                "type": "model",
                "id": model_id,
                "name": model.get("name", model_id),
                "description": model.get("description", ""),
                "url": urls[model_id],
                "keywords": [
                    model.get("checkpoint") or "",
                    model.get("licence") or "",
                    model.get("modelType") or "",
                ]
                + [
                    atlas.modalities[mid].get("name", mid)
                    for mid in dict.fromkeys(inputs + outputs)
                ]
                + [
                    format_descriptor_value(value)
                    for row in realizations
                    for value in row["values"].values()
                ],
                "facets": {
                    "input": modality_closure(atlas, inputs),
                    "output": modality_closure(atlas, outputs),
                    "input_declared": inputs,
                    "output_declared": outputs,
                    "precision": [model.get("precision") or ""],
                    "licence": [model.get("licence") or ""],
                    "model_type": [model.get("modelType") or ""],
                },
            }
        )
    return index


def archive_validate_config(atlas_dir: Path) -> bytes:
    """The linkml-validate config, adapted to run from the root of the extracted archive."""
    config = yaml.safe_load((atlas_dir / VALIDATE_CONFIG).read_text())
    plugin = validate.AtlasSemanticsPlugin.__name__
    plugins = {}
    for name, args in config["plugins"].items():
        if name == f"{validate.__name__}.{plugin}":
            name, args = f"validate.{plugin}", {**(args or {}), "atlas_dir": "."}
        plugins[name] = args
    header = "# Run from this folder: PYTHONPATH=. linkml-validate --config linkml-validate.yaml ...\n"
    return (
        header + yaml.safe_dump({**config, "plugins": plugins}, sort_keys=False)
    ).encode()


def write_downloads(atlas: Atlas, out: Path, license_file: Path) -> dict:
    readme_file = atlas.atlas_dir / "README.md"
    for path, label in ((license_file, "licence"), (readme_file, "readme")):
        if not path.is_file():
            raise AtlasError(f"{label} file not found: {path}")
    target = out / DOWNLOADS_DIR
    target.mkdir(parents=True)
    stem = f"modalatlas-{atlas.sv.schema.version}"
    archive = target / f"{stem}.zip"
    members = [((atlas.atlas_dir / name).read_bytes(), name) for name in LINKML_FILES]
    members.append((Path(validate.__file__).read_bytes(), "validate.py"))
    members.append((archive_validate_config(atlas.atlas_dir), VALIDATE_CONFIG))
    members.append((readme_file.read_bytes(), "README.md"))
    members.append((license_file.read_bytes(), "LICENSE"))
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for data, name in members:
            if name in LINKML_FILES:
                dest = target / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            info = zipfile.ZipInfo(f"{stem}/{name}", date_time=ARCHIVE_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return {
        "archive": f"{DOWNLOADS_DIR}/{archive.name}",
        "archive_size": archive.stat().st_size,
        "files": [f"{DOWNLOADS_DIR}/{name}" for name in LINKML_FILES],
    }


def build_atlas_pages(
    atlas: Atlas,
    out: Path,
    env: Environment,
    license_file: Path,
    benchmarks: dict[str, list[dict]] | None = None,
) -> None:
    """Render the atlas into `out`, which must be a direct subdirectory of the site root.

    `benchmarks` maps a modality to the leaderboard benchmarks on it, with URLs
    relative to the site root; without it modality pages have no benchmark section.
    """
    schema = schema_views(atlas.sv)
    modality_classes = {m["class_name"] for m in atlas.modalities.values()}
    descriptor_slots = {d["slot"] for d in atlas.descriptors.values()}
    schema["catalog_classes"] = {
        name: view
        for name, view in schema["classes"].items()
        if name not in modality_classes
    }
    schema["catalog_slots"] = {
        name: view
        for name, view in schema["slots"].items()
        if name not in descriptor_slots
    }
    for name in modality_classes | descriptor_slots:
        schema["urls"].pop(name, None)
    urls = {
        **page_paths(atlas.descriptors, "descriptors"),
        **page_paths(atlas.modalities, "modalities"),
        **page_paths(atlas.models, "models"),
    }

    out.mkdir(parents=True)
    shutil.copytree(STATIC_DIR, out / "static")
    globals_ = {
        "component": "modalatlas",
        "atlas": atlas,
        "urls": urls,
        "schema": schema,
        "expand": schema["expand"],
        "checkpoint_url": checkpoint_url,
        "effective_descriptors": lambda mid: effective_descriptors(atlas, mid),
        "model_realizations": lambda model, direction: model_realizations(
            atlas, model, direction
        ),
        "modality_by_class": {
            m["class_name"]: mid for mid, m in atlas.modalities.items()
        },
        "descriptor_by_slot": {d["slot"]: did for did, d in atlas.descriptors.items()},
        "downloads": write_downloads(atlas, out, license_file),
    }

    def render(template: str, path: str, **context) -> None:
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        root = "../" * path.count("/")
        html = env.get_template(template, globals=globals_).render(
            root=root, site_root=root + "../", path=path, **context
        )
        target.write_text(html)

    index = build_search_index(atlas, urls)
    (out / "search-index.js").write_text(
        "window.ATLAS_INDEX = "
        + json.dumps(index, ensure_ascii=False, indent=1)
        + ";\n"
    )

    render("index.html", "index.html", section="overview")
    render("list_descriptors.html", "descriptors.html", section="descriptors")
    render(
        "list_modalities.html",
        "modalities.html",
        section="modalities",
        tree=modality_tree(atlas),
    )
    render(
        "graph.html",
        "graph.html",
        section="graph",
        graph=modality_graph(atlas, urls),
    )
    render("list_models.html", "models.html", section="models")
    render("list_schema.html", "schema.html", section="schema")
    render("about.html", "about.html", section="about")

    for did, d in atlas.descriptors.items():
        slot = d["slot"]
        declared = [mid for mid, m in atlas.modalities.items() if slot in m["slots"]]
        inherited = [
            (mid, a.source)
            for mid in atlas.modalities
            for a in effective_descriptors(atlas, mid)
            if a.id == did and a.source is not None
        ]
        render(
            "descriptor.html",
            urls[did],
            section="descriptors",
            d=d,
            declared=declared,
            inherited=inherited,
        )

    for mid, m in atlas.modalities.items():
        render(
            "modality.html",
            urls[mid],
            section="modalities",
            m=m,
            ancestors=atlas.ancestors[mid],
            children=atlas.children[mid],
            alternate_forms=effective_alternate_forms(atlas, mid),
            descriptors=effective_descriptors(atlas, mid),
            models=models_for_modality(atlas, mid),
            benchmarks=None if benchmarks is None else benchmarks.get(mid, []),
        )

    for model_id, model in atlas.models.items():
        render(
            "model.html",
            urls[model_id],
            section="models",
            model=model,
        )

    for name, view in schema["catalog_classes"].items():
        render("schema_class.html", schema["urls"][name], section="schema", c=view)
    for name, view in schema["catalog_slots"].items():
        render("schema_slot.html", schema["urls"][name], section="schema", s=view)
    for name, view in schema["enums"].items():
        render("schema_enum.html", schema["urls"][name], section="schema", e=view)
