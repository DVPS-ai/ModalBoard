# Leaderboards

> Status: planned. This directory only contains design notes; nothing is implemented yet.

ModalBoard will host two families of leaderboards for multimodal models:

- [Performance](performance/README.md): how well models solve tasks.
- [Trustworthiness](trustworthiness/README.md): how reliably and safely models behave.

## Shared conventions

- **ModalAtlas as the reference.** Leaderboard entries identify models and modalities by their [ModalAtlas](../modalatlas/) identifiers. A model or modality missing from ModalAtlas has to be added there first.
- **Modality-aware slicing.** Results can be filtered by input and output modality. Because ModalAtlas defines the `broader` hierarchy, a result on a narrower modality (e.g. a specific medical imaging modality) also shows up under its broader one.
- **Outputs.** Like ModalAtlas, leaderboard pages will be added to the website as `modalboard/leaderboards/`, rendered into `site/leaderboards/` next to `site/modalatlas/`, with exports in `build/leaderboards/`.

## Open questions

- Whether leaderboard results are encoded in LinkML (extending the ModalAtlas schema) or in a separate format.
- How benchmarks and datasets are described, and whether they become ModalAtlas entities.
- How results are submitted, verified and versioned.
