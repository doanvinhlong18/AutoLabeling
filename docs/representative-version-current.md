# Representative pipeline specification

The implementation in `src/entity_matching/representatives` is limited to selecting a diverse, traceable set of real catalog records.

- `inputs.py` normalizes names, extracts selection signals, ingests immutable records and caches local embeddings.
- `selection.py` fits bounded spherical k-means, assigns clusters, allocates quotas and chooses representative rows.
- `pipeline.py` performs preflight, checkpointing, export, verification and atomic publication.
- `snapshot.py`, `index.py` and `model.py` validate source/model artifacts needed by that pipeline.
- `commands.py` exposes only preflight, build and verify commands.

The output is a representative catalog for downstream review. Similarity, repeated names and cluster membership never become category or match labels automatically.
