# ModalBoard

ModalBoard collects leaderboards of the **performance** and **trustworthiness** of multimodal models. Every model and modality it ranks comes from a formal, machine-readable description of modalities.

## Website

`modalboard/` builds one website with two tabs:

| Tab | Output | Status |
| --- | --- | --- |
| ModalAtlas | `site/modalatlas/` | Implemented |
| Leaderboards | `site/index.html`, `site/leaderboards/` | Performance, from the DVPS-FM-v1 model card |

- **ModalAtlas** is a knowledge graph, written in [LinkML](https://linkml.io), with its schema. It describes domain-specific modalities, the descriptors that characterize them, and the models that consume or produce them. It also ships a small Python API (`modalatlas/validate.py`) to load and validate the data, and OWL/TTL exports.
- **Leaderboards** rank models on benchmarks, either by score (performance) or by robustness, fairness, calibration and safety (trustworthiness). Performance and trustworthiness are design notes in [`leaderboards/performance/`](leaderboards/performance/) and [`leaderboards/trustworthiness/`](leaderboards/trustworthiness/). See [`leaderboards/README.md`](leaderboards/README.md).

> Status: ModalAtlas and the performance leaderboards are implemented. Results are transcribed from the DVPS-FM-v1 model card until the DVPSBench result files are available; trustworthiness is a design note.

Results live in `results/<model>/<submission>/`: the summary JSONs written by DVPSBench and a `modalboard.yaml` manifest. Benchmarks, their domains and display labels are configured in `modalboard/leaderboards/benchmarks.yaml`, along with each benchmark's data split, input modalities (linked to ModalAtlas), task types for the benchmark search, and links to the paper and pages that introduce it.

## Usage

Commands are defined in the [`justfile`](justfile) and run inside the `.venv` virtual environment (`pip install -e .`):

- `just validate-atlas`: validate the ModalAtlas data files against the schema.
- `just site`: build the ModalBoard website into `site/`.
- `just serve [port]`: build and serve the website locally.
- `just card-to-summary <README.md>`: transcribe the DVPS-FM-v1 model card tables into `results/`.
- `just build-atlas-ttl`: generate OWL/TTL files into `modalatlas/ttl/`.
- `just clean`: remove `build/` and `site/`.

## License

Apache-2.0, see [`LICENSE`](LICENSE).
