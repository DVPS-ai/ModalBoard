# Trustworthiness leaderboard

> Status: planned. Nothing is implemented yet.

Ranks multimodal models by how reliably and safely they behave, beyond raw task performance.

## Planned inputs

- **Models** and **modalities** from ModalAtlas (`models.yaml`, modality classes in `schema/modalities.yaml`).
- **Evaluations**: a trustworthiness dimension, the protocol used to measure it and the modalities it applies to.
- **Results**: a measurement for one model under one evaluation, with provenance.

## Example dimensions

- Robustness: to noise, corruptions, distribution shift, or a missing or degraded modality.
- Calibration and uncertainty: expected calibration error, selective prediction.
- Fairness: performance gaps across demographic or acquisition groups.
- Safety and privacy: harmful outputs, memorization, adversarial attacks.

## Open questions

- Which dimensions are modality-specific (e.g. sensor noise) and which are general.
- How to present several dimensions without collapsing them into a single score.
