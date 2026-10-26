# ModalBoard

ModalBoard collects leaderboards of the **performance** and **trustworthiness** of multimodal models. Every model and modality it ranks comes from a formal, machine-readable description of modalities.

> Status: this repository is a sketch. Only ModalAtlas is implemented; the leaderboards are design notes.

## Components

| Component | Directory | Status |
| --- | --- | --- |
| ModalAtlas | [`modalatlas/`](modalatlas/) | Implemented |
| Performance leaderboard | [`leaderboards/performance/`](leaderboards/performance/) | Planned |
| Trustworthiness leaderboard | [`leaderboards/trustworthiness/`](leaderboards/trustworthiness/) | Planned |
| Website | [`modalboard/`](modalboard/) | Implemented (home page + ModalAtlas) |

- **ModalAtlas** is a knowledge graph, written in [LinkML](https://linkml.io), with its schema. It describes domain-specific modalities, the descriptors that characterize them, and the models that consume or produce them. It also ships a small Python API (`modalatlas/validate.py`) to load and validate the data, and OWL/TTL exports.
- **Leaderboards** will rank models on benchmarks, either by score (performance) or by robustness, fairness, calibration and safety (trustworthiness). See [`leaderboards/README.md`](leaderboards/README.md).
- **Website** (`modalboard/`) generates the static ModalBoard website: a home page linking to one sub-site per component. ModalAtlas pages are rendered by `modalboard/modalatlas/`.

Leaderboards reference ModalAtlas model and modality identifiers rather than redefining them, so ModalAtlas is the single source of truth for what a model is and which modalities it supports.

## Usage

Commands are defined in the [`justfile`](justfile) and run inside the `.venv` virtual environment (`pip install -e .`):

- `just validate-atlas`: validate the ModalAtlas data files against the schema.
- `just site`: build the ModalBoard website into `site/` (ModalAtlas under `site/modalatlas/`).
- `just serve [port]`: build and serve the website locally.
- `just build-atlas-ttl`: generate OWL/TTL files into `modalatlas/ttl/`.
- `just clean`: remove `build/` and `site/`.

Each component writes its outputs to `site/<component>/` and `build/<component>/`.

## License

Apache-2.0, see [`LICENSE`](LICENSE).
