# ModalAtlas

ModalAtlas is the ModalBoard knowledge graph of modalities and of the models that use them. It is written in [LinkML](https://linkml.io). [`schema.yaml`](schema.yaml) is the schema entry point and imports the modules under [`schema/`](schema/). [`models.yaml`](models.yaml) holds the model instances. [`schema/models.yaml`](schema/models.yaml) is the class module for models, not the instance file.

| File | Content |
| --- | --- |
| [`schema.yaml`](schema.yaml) | Root schema: metadata, prefixes, and imports of the modules below |
| [`schema/enums.yaml`](schema/enums.yaml) | Enumerations for descriptors and models |
| [`schema/slots.yaml`](schema/slots.yaml) | Descriptor slots and model slots |
| [`schema/modalities.yaml`](schema/modalities.yaml) | Modality classes |
| [`schema/models.yaml`](schema/models.yaml) | Model classes (`Container`, `ModelsContainer`, `NamedThing`, `Model`) |
| [`models.yaml`](models.yaml) | Model instances and the modality realizations they consume and produce |
| [`validate.py`](validate.py) | Python API to load the atlas, and the semantic checks the schema cannot express, also as a `linkml-validate` plugin |
| [`linkml-validate.yaml`](linkml-validate.yaml) | `linkml-validate` configuration enabling the schema checks and the semantic-checks plugin |

## Data model

A **model** is a `NamedThing` with three slots:

- `id`: a CURIE in the `dvps:` namespace. A model id is lowerCamelCase, e.g. `dvps:qwen3Vl8bInstruct`, which expands to `https://dvps-ai.github.io/modalboard/atlas/qwen3Vl8bInstruct`.
- `name`: a human-readable name.
- `description`: a one-sentence description.

A **modality** is a class under the abstract `Modality` class, not an instance. Class names are CamelCase, such as `RgbImage`. LinkML assigns the id from that name, so the class is `dvps:RgbImage` and no `class_uri` is set. `is_a` is the specialization hierarchy. The abstract root is not itself a modality, so `Image` is a top-level modality even though its parent class is `Modality`.

- `title`: the human-readable name, e.g. `RGB Image`. The id of the class is `dvps:` plus its CamelCase name, e.g. `dvps:RgbImage`. Realizations refer to this id.
- `description`: a one-sentence description.
- `slots`: the descriptor slots this class declares. A class inherits the slots of its parent classes, so list only the slots that are new here.
- `alternate_forms`: a class annotation listing other modalities in which instances of this one can also be represented, e.g. `Ecg` as `dvps:RgbImage` and `BoundingBox` as `dvps:Text`. An alternate form cannot be the modality itself or one of its parent or child modalities. Narrower classes inherit alternate forms, so list only the forms that are new here.

`Modality` has one slot, `type`, with `designates_type: true`, range `uriorcurie`, and required. A realization is an instance of a concrete modality class, selected by `type`.

A **descriptor** is a slot. Slot names are lowerCamelCase (`sampleRate`); `slot_uri` is the same name in the `dvps:` namespace (`dvps:sampleRate`). The same slot can be used by more than one modality: `height` belongs to `Image` and to `Video`, and `sampleRate` belongs to `Audio` and to `TimeSeries`.

- `range`: `string`, `integer`, `float`, `boolean`, or an enumeration. `channels` ranges over `ChannelEnum`, `boundingBoxFormat` over `BoundingBoxFormatEnum`, and `axisOrder` over `AxisOrderEnum`.
- `multivalued`: `true` when the slot holds an ordered list, as `channels` does.
- `equals_string_in`: the values a string slot is restricted to, if any.
- `annotations.unit`: a unit from `UnitEnum` (`Hz`, `fps`), if any.

A subclass may fix a slot to a constant. The constant is inherited, and a narrower class cannot fix that slot again. A realization omits a fixed slot.

- A single string or number uses `slot_usage` with `equals_string` or `equals_number`. An instance that sets a different value fails schema validation. An instance that omits the slot stays valid.
- An ordered list uses a `fixed_values` annotation on `slot_usage`. LinkML's `equals_string` constrains each list element, so it cannot state an exact sequence such as `[Red, Green, Blue]`. `validate.py` checks that sequence.

```yaml
RgbImage:
  is_a: MultichannelImage
  title: RGB Image
  description: An image with red, green, and blue channels.
  slot_usage:
    channels:
      annotations:
        fixed_values: [Red, Green, Blue]
```

A **model** realization names the modality and may set the slots that class left open:

- `modelType`: one of `MultimodalModel`, `Tokenizer`, `Encoder`.
- `inputModalities`, `outputModalities`: inline realizations. Each has `type` set to the modality id, such as `dvps:RgbImage`, and may set open slots, for example `height` and `width`.
- `checkpoint`: a path or HuggingFace id.
- `parameterCount`: a float, in billions of parameters, e.g. `35.0` for 35B or `0.5` for 500M.
- `precision`: one of `FP32`, `FP16`, `BF16`, `FP8`, `FP4`.
- `licence`: an SPDX identifier from `LicenceEnum`, e.g. `Apache-2.0`.

A model declared on a modality also operates on its narrower modalities. A realization of `dvps:Image` also covers `dvps:RgbImage`. Declare the most general modality the model supports.

```yaml
inputModalities:
  - type: dvps:Text
  - type: dvps:BiomedicalImage
    height: 224
    width: 224
```

## Adding entries

### A descriptor slot

Add the slot to [`schema/slots.yaml`](schema/slots.yaml), then list it under `slots` on the modality class that declares it:

```yaml
bitDepth:
  slot_uri: dvps:bitDepth
  title: Bit Depth
  range: integer
  description: The number of bits per sample of the audio.
```

Add a `unit` annotation only if the unit exists in `UnitEnum`. Otherwise add the unit to that enum in [`schema/enums.yaml`](schema/enums.yaml) first, with its [QUDT](https://qudt.org/vocab/unit/) `meaning`.

### A modality

Add a class to [`schema/modalities.yaml`](schema/modalities.yaml), next to its parent class:

```yaml
DepthImage:
  is_a: GrayscaleImage
  title: Depth Image
  description: An image whose pixels encode the distance to the camera.
```

Set `is_a` to the most specific existing modality it specializes, and list in `slots` only slots that are not already inherited. Add any new descriptor slot first. If the modality fixes a parent slot, use `equals_string` or `equals_number` for a single value, and `fixed_values` for an ordered list.

### A model class

Add a class to [`schema/models.yaml`](schema/models.yaml), next to `Model`. That module is where model classes grow, for example a tokenizer class. It is separate from the instance file below.

### A model

In [`models.yaml`](models.yaml), under `models:`:

```yaml
  - id: dvps:myModel7bInstruct
    name: My Model 7B Instruct
    description: My Model 7B Instruct is a 7B parameter vision-language model.
    modelType: MultimodalModel
    checkpoint: my-org/My-Model-7B-Instruct
    precision: BF16
    licence: MIT
    parameterCount: 7.0
    inputModalities:
      - type: dvps:Text
      - type: dvps:Image
        height: 224
        width: 224
    outputModalities:
      - type: dvps:Text
```

If a model type, licence, or precision is missing from its enumeration, add it to [`schema/enums.yaml`](schema/enums.yaml) first (licences with their SPDX `meaning`).

## Checking and exporting

From the repository root, inside `.venv`:

- `just validate-atlas` runs `linkml-validate --config linkml-validate.yaml -s schema.yaml -C ModelsContainer models.yaml`. It checks the file against the schema (slot names, ranges, the `type` designator, and `equals_string_in`) and runs `AtlasSemanticsPlugin` from `validate.py`, which fails on:
  - duplicate ids;
  - a realization whose `type` is not a modality class;
  - a realization that sets a slot the modality does not have, or a slot a class in its lineage already fixed;
  - a class that fixes a slot it does not declare, fixes a slot again, uses the wrong one of `equals_string`, `equals_number`, and `fixed_values`, or fixes a value outside the slot's range or `equals_string_in`;
  - `alternate_forms` that are not a list of modality ids, list the modality itself or one of its parent or child modalities, list a form more than once, or list again a form already listed by a parent class;
  - a slot `unit` that is not in `UnitEnum`.

  `python -m modalatlas.validate` runs the semantic checks on the schema and `models.yaml` together.
- `just build-atlas-ttl` validates, then writes OWL and Turtle into `modalatlas/ttl/`. `gen-owl` writes the schema, including modality classes, `is_a`, and descriptor slots, to `schema.owl.ttl`. `linkml-convert` writes `models.yaml` to `models.ttl`.

### From the downloaded archive

The zip from the website contains `schema.yaml`, the modules under `schema/` (`enums.yaml`, `slots.yaml`, `modalities.yaml`, and `models.yaml` for the model classes), the instance file `models.yaml`, `validate.py`, `linkml-validate.yaml`, `README.md`, and `LICENSE`. With `linkml` installed, validate the models from the extracted folder:

```sh
PYTHONPATH=. linkml-validate --config linkml-validate.yaml -s schema.yaml -C ModelsContainer models.yaml
```

`python validate.py` runs the semantic checks. Export the schema and the models with `gen-owl schema.yaml` and `linkml-convert -s schema.yaml -C ModelsContainer models.yaml`.

## Adding a semantic check

In [`validate.py`](validate.py), write a function that takes the `Atlas` and returns a list of `Problem(kind, entity, message)`, where `kind` is `"descriptor"`, `"modality"`, or `"model"`, and `entity` is the id of the entry at fault. Then append it to `CHECKS`. The checks run after `compute_hierarchy`, so `atlas.ancestors`, `atlas.children`, and `atlas.descendants` are available. The data may still contain other errors, so do not assume that references resolve. The plugin and `python -m modalatlas.validate` pick up the new check. Because `models.yaml` is the only data file, the plugin reports descriptor and modality problems while validating that file.
