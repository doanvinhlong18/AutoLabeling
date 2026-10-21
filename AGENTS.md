# EntityMatchingLab agent instructions

- Investigate existing evidence before editing; state scope and expected behavior.
- Implement one logical step at a time, verify expected versus observed behavior, then proceed.
- Keep the initial scope at data contracts and read-only ingestion preflight. Normalization, extraction, splits, snapshots, labeling, training and serving are separate implementation steps.
- Use fabricated fixtures in tests. Do not copy business raw data, credentials, model artifacts or generated datasets into Git.
- Raw input is immutable. Keep record identity, tenant scope and evidence; do not infer match labels from similarity or repeated names.
- Never use held-out gold to choose rules, prompts, thresholds or checkpoints.
- Validation errors and CLI output must not expose raw rows, company identifiers, invoice identifiers, prices or contacts.
- Keep configuration and domain policies versioned. Do not silently default missing tenant scope.
- Run focused tests and formatting/lint checks for changed Python code. Use `uv sync --locked`, `uv run --locked pytest` and `uv run --locked ruff check .` once dependencies are installed.
- No Git commits, remotes, pushes or additional branches unless requested.

