# ModalAtlas

ModalAtlas is the ModalBoard knowledge graph of modalities and of the models that use them. It is written in [LinkML](https://linkml.io): a YAML schema defines the classes and their properties, and YAML data files hold the instances.

| File | Content |
| --- | --- |
| [`schema.yaml`](schema.yaml) | The data model: classes, slots (properties) and enumerations |
| [`descriptors.yaml`](descriptors.yaml) | Descriptors, the attributes that characterize modalities |
| [`modalities.yaml`](modalities.yaml) | Modalities, organized in a hierarchy |
| [`models.yaml`](models.yaml) | Models and the modalities they consume and produce |
| [`validate.py`](validate.py) | Python API to load the data, and the semantic checks the schema cannot express, also as a `linkml-validate` plugin |
| [`linkml-validate.yaml`](linkml-validate.yaml) | `linkml-validate` configuration enabling the schema checks and the semantic-checks plugin |

## Data model

Every entity is a `NamedThing` with three slots:

- `id`: a CURIE in the `dvps:` namespace, e.g. `dvps:rgb_image`, which expands to `https://dvps-ai.github.io/modalboard/atlas/rgb_image`. Use lowercase `snake_case` after the prefix.
- `name`: a human-readable name.
- `description`: a one-sentence description.

There are three kinds of entities:

- **`Descriptor`**: an attribute that instances of a modality can have, e.g. the height of an image or the sample rate of audio.
  - `datatype` (always set it): one of `string`, `integer`, `float`, `boolean`.
  - `multivalued`: `true` if the descriptor holds an ordered list of values, e.g. channel names.
  - `allowed_values`: the values the descriptor is restricted to, if any.
  - `unit`: a unit of measurement from `UnitEnum` (`Hz`, `fps`), if any.
- **`Modality`**: a way of representing real-world information, e.g. text, image or audio.
  - `broader`: the more general modality this one specializes (`skos:broader`). For example, `dvps:xray_image` is narrower than `dvps:grayscale_image`, which is narrower than `dvps:image`.
  - `alternate_forms`: other modalities in which instances of the modality can also be represented. For example, `dvps:ecg` is a time series that can also be rendered as a `dvps:rgb_image`, and a `dvps:bounding_box` can also be written as `dvps:text`. An alternate form cannot be the modality itself or one of its broader or narrower modalities.
  - `descriptors`: the descriptors the modality declares.
  - `descriptor_values`: descriptors the modality fixes to a constant value, each a `DescriptorValue` with:
    - `descriptor`: a descriptor declared by the modality or by one of its broader modalities;
    - `value`: the value of a single-valued descriptor, e.g. `value: 16000`; or
    - `multivalues`: the ordered values of a multivalued descriptor, e.g. `multivalues: [Red, Green, Blue]`.

    Set exactly one of `value` and `multivalues`. Values are plain YAML strings, integers, floats or booleans, and must match the descriptor's `datatype` and `allowed_values`.
- **`Model`**: a machine learning model.
  - `model_type`: one of `multimodal_model`, `tokenizer`, `encoder`.
  - `input_modalities`, `output_modalities`: the modalities it consumes and produces.
  - `checkpoint`: a path or HuggingFace id. Ids of the form `org/name` are linked to HuggingFace on the website.
  - `parameter_count`: a float, in billions of parameters, e.g. `35.0` for 35B or `0.5` for 500M.
  - `precision`: one of `FP32`, `FP16`, `BF16`, `FP8`, `FP4`.
  - `licence`: an SPDX identifier from `LicenceEnum`, e.g. `Apache-2.0`.

The hierarchy of modalities carries four inheritance rules:

- A modality **inherits the descriptors** of all its broader modalities, so `descriptors` should list only the descriptors that are new at that level. For example, `dvps:multi_channel_image` declares `channels` and inherits `height` and `width` from `dvps:image`.
- A modality **inherits the fixed values** of its broader modalities, and cannot fix again a descriptor that a broader modality already fixed. For example, `dvps:rgb_image` is narrower than `dvps:multi_channel_image` and fixes `channels`:

  ```yaml
    - id: dvps:rgb_image
      broader: dvps:multi_channel_image
      descriptor_values:
        - descriptor: dvps:channels
          multivalues: [Red, Green, Blue]
  ```
- A modality **inherits the alternate forms** of its broader modalities, so `alternate_forms` should list only the forms that are new at that level. For example, a narrower modality of `dvps:ecg` can also be represented as `dvps:rgb_image` without listing it again.
- A model declared on a modality **also operates on its narrower modalities**. A model with `dvps:image` as input also accepts `dvps:rgb_image` and `dvps:xray_image`. Declare the most general modality the model supports.

References between files (`broader`, `alternate_forms`, `descriptors`, `descriptor`, `input_modalities`, `output_modalities`) are ids of entities defined in the other files.

## Adding entries

Append the entry to the list in the matching file and keep entries grouped as they are, since the website shows them in file order.

### A descriptor

In [`descriptors.yaml`](descriptors.yaml), under `descriptors:`:

```yaml
  - id: dvps:bit_depth
    name: Bit Depth
    description: The number of bits per sample of the audio.
    datatype: integer
```

Add a `unit` only if it exists in `UnitEnum`. Otherwise add it to the enum in [`schema.yaml`](schema.yaml) first, with its [QUDT](https://qudt.org/vocab/unit/) `meaning`.

### A modality

In [`modalities.yaml`](modalities.yaml), under `modalities:`, place it in the section of its broader modality:

```yaml
  - id: dvps:depth_image
    name: Depth Image
    description: An image whose pixels encode the distance to the camera.
    broader: dvps:grayscale_image
```

Set `broader` to the most specific existing modality it specializes, and list in `descriptors` only descriptors that are not already inherited. Add any new descriptor to `descriptors.yaml` first. If the modality is a broader modality with some descriptors set to constants, fix them in `descriptor_values` instead of declaring new descriptors.

### A model

In [`models.yaml`](models.yaml), under `models:`:

```yaml
  - id: dvps:my_model_7b_instruct
    name: My Model 7B Instruct
    description: My Model 7B Instruct is a 7B parameter vision-language model.
    model_type: multimodal_model
    checkpoint: my-org/My-Model-7B-Instruct
    precision: BF16
    licence: MIT
    parameter_count: 7.0
    input_modalities: [dvps:text, dvps:image]
    output_modalities: [dvps:text]
```

If a model type, licence, or precision is missing from its enumeration, add it to [`schema.yaml`](schema.yaml) first (licences with their SPDX `meaning`).

## Checking your changes

From the repository root, inside `.venv`:

- `just validate-atlas` runs `linkml-validate --config linkml-validate.yaml` on each data file. In one pass, it checks the file against the schema (slot names, datatypes and enumeration values), and runs the `AtlasSemanticsPlugin` from `validate.py`, which fails on:
  - duplicate ids;
  - references to undefined entities;
  - cycles in `broader`;
  - `descriptor_values` that fix a descriptor the modality does not have, use the wrong one of `value` and `multivalues`, do not match the descriptor's `datatype` or `allowed_values`, or fix again a descriptor already fixed by a broader modality;
  - `alternate_forms` that list the modality itself or one of its broader or narrower modalities, list a form more than once, or list again a form already listed by a broader modality.

  Both kinds of errors are reported in the same format, e.g. `[ERROR] [modalatlas/modalities.yaml/0] modality 'dvps:rgb_image': ...`. Each problem is reported for the file of the entity it concerns. `python -m modalatlas.validate` runs only the semantic checks, on all files at once.
- `just site` validates, then rebuilds the website. It also fails on ids that map to the same web page.
- `just serve` builds and serves the website; the atlas is at `http://localhost:8000/modalatlas/`.

### From the downloaded archive

The zip from the website contains the files in the table above and `LICENSE`. With `linkml` installed, validate each data file from the extracted folder:

```sh
PYTHONPATH=. linkml-validate --config linkml-validate.yaml -s schema.yaml -C ModalitiesContainer modalities.yaml
```

Use `DescriptorsContainer` with `descriptors.yaml` and `ModelsContainer` with `models.yaml`. `python validate.py` runs only the semantic checks, on all files at once.

## Adding a semantic check

In [`validate.py`](validate.py), write a function that takes the `Atlas` and returns a list of `Problem(kind, entity, message)`, where `kind` is `"descriptor"`, `"modality"` or `"model"`, and `entity` is the id of the entry at fault. Then append it to `CHECKS`. The checks run after `compute_hierarchy`, so `atlas.ancestors`, `atlas.children` and `atlas.descendants` are available. The data may still contain other errors, so do not assume that references resolve. The plugin, `python -m modalatlas.validate` and the website build all pick up the new check.
