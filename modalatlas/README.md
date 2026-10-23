# ModalAtlas

ModalAtlas is the ModalBoard knowledge graph of modalities and of the multimodal models that use them. It is written in [LinkML](https://linkml.io): a YAML schema defines the classes and their properties, and YAML data files hold the instances.

| File | Content |
| --- | --- |
| [`schema.yaml`](schema.yaml) | The data model: classes, slots (properties) and enumerations |
| [`descriptors.yaml`](descriptors.yaml) | Descriptors, the attributes that characterize modalities |
| [`modalities.yaml`](modalities.yaml) | Modalities, organized in a hierarchy |
| [`models.yaml`](models.yaml) | Multimodal models and the modalities they consume and produce |
| [`atlas.py`](atlas.py) | Python API to load, validate and query the data |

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
  - `has_descriptor`: the descriptors the modality declares.
- **`MultimodalModel`**: a machine learning model.
  - `input_modalities`, `output_modalities`: the modalities it consumes and produces.
  - `checkpoint`: a path or HuggingFace id. Ids of the form `org/name` are linked to HuggingFace on the website.
  - `parameter_count`: a float, in billions of parameters, e.g. `35.0` for 35B or `0.5` for 500M.
  - `precision`: one of `FP32`, `FP16`, `BF16`, `FP8`, `FP4`.
  - `licence`: an SPDX identifier from `LicenceEnum`, e.g. `Apache-2.0`.

The hierarchy of modalities carries two inheritance rules:

- A modality **inherits the descriptors** of all its broader modalities, so `has_descriptor` should list only the descriptors that are new at that level. For example, `dvps:rgb_image` declares nothing and inherits `height` and `width` from `dvps:image`.
- A model declared on a modality **also operates on its narrower modalities**. A model with `dvps:image` as input also accepts `dvps:rgb_image` and `dvps:xray_image`. Declare the most general modality the model supports.

References between files (`broader`, `has_descriptor`, `input_modalities`, `output_modalities`) are ids of entities defined in the other files.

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

Set `broader` to the most specific existing modality it specializes, and list in `has_descriptor` only descriptors that are not already inherited. Add any new descriptor to `descriptors.yaml` first.

### A model

In [`models.yaml`](models.yaml), under `multimodal_models:`:

```yaml
  - id: dvps:my_model_7b_instruct
    name: My Model 7B Instruct
    description: My Model 7B Instruct is a 7B parameter vision-language model.
    checkpoint: my-org/My-Model-7B-Instruct
    precision: BF16
    licence: MIT
    parameter_count: 7.0
    input_modalities: [dvps:text, dvps:image]
    output_modalities: [dvps:text]
```

If a licence or precision is missing from its enumeration, add it to [`schema.yaml`](schema.yaml) first (licences with their SPDX `meaning`).

## Checking your changes

From the repository root, inside `.venv`:

- `just validate-atlas` checks each data file against the schema: slot names, datatypes and enumeration values.
- `just site` also loads the atlas through `atlas.py` and rebuilds the website. It fails on:
  - duplicate ids;
  - references to undefined entities;
  - cycles in `broader`;
  - ids that map to the same web page.
- `just serve` builds and serves the website; the atlas is at `http://localhost:8000/modalatlas/`.
