# Leaderboards

> Status: planned. This directory only contains design notes; nothing is implemented yet.

Leaderboards is one tab of the ModalBoard website. The landing page (`site/index.html`) is empty. Performance and trustworthiness are two families of rankings within that tab, not separate website components:

- [Performance](performance/README.md): how well models solve tasks.
- [Trustworthiness](trustworthiness/README.md): how reliably and safely models behave.

## Shared conventions

- **ModalAtlas as the reference.** Leaderboard entries identify models and modalities by their [ModalAtlas](../modalatlas/) identifiers. A model or modality missing from ModalAtlas has to be added there first.
- **Modality-aware slicing.** Results can be filtered by input and output modality. Because ModalAtlas defines the `broader` hierarchy, a result on a narrower modality (e.g. a specific medical imaging modality) also shows up under its broader one.
- **Links to ModalAtlas.** A result names ModalAtlas model and modality ids and will point at `modalatlas/models/<name>.html` and `modalatlas/modalities/<name>.html`. Those links are not built yet.
- **Outputs.** The Leaderboards tab is the site root (`site/index.html`). ModalAtlas is the other tab, at `site/modalatlas/`.

## Open questions

- Whether leaderboard results are encoded in LinkML (extending the ModalAtlas schema) or in a separate format.
- How benchmarks and datasets are described, and whether they become ModalAtlas entities.
- How results are submitted, verified and versioned.
