# Performance leaderboard

> Status: planned. Nothing is implemented yet.

Ranks multimodal models by how well they solve tasks on benchmarks, grouped by the input and output modalities involved.

## Planned inputs

- **Models** and **modalities** from ModalAtlas (`models.yaml`, modality classes in `schema/modalities.yaml`).
- **Benchmarks**: a task, a dataset, the modalities it exercises and its evaluation protocol.
- **Results**: a score for one model on one benchmark, with provenance (paper, code, checkpoint).

## Example metrics

- Task metrics: accuracy, F1, mAP, BLEU, word error rate, Dice score.
- Cost metrics: parameters, inference latency, memory.

## Open questions

- How to compare scores across benchmarks that share a modality but differ in task.
- Whether to aggregate scores per modality, and how.
