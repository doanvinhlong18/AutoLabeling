# Experimental run report (not yet executed at full scale)

Reference branch: `experiment/cluster-aware-pair-generation` from
`337ca38c3f61c877b67efd805e051e3e46c93e1c`; `master` is untouched and
was not benchmarked. No complete or `target_unmet` run against the 2,224,014
record source exists. Do **not** interpret the fabricated-fixture 3-pair tests
or the feasibility sample as an actual 500K candidate run.

The measured sample study consists of two runs with 8,192 quantized index
vectors, 64 centroid clusters and fixed seed. For 2 probes, 246/311 sampled
ANN neighbors were covered (79.1%); for 8 probes, 297/311 (95.5%). These
counts exclude global ANN neighbors not in the sample. They measure neither
true pair relevance nor full-catalog recall. The study artifacts are ignored
under `data/experiments/cluster_feasibility_v1/`. The versioned configurations
are in `configs/experiments/`.

**Full run blocker:** the workstation reported roughly 3.4 GiB of free RAM
when assessed, despite 32 GiB installed, and had intermittent out-of-memory
errors during lightweight checks. Building 64 full-catalog local indexes,
query-encoder loading and a 500K-pair export without a resource profile would
risk exhausting memory or disrupting other running processes. The
production-scale run was deliberately **not started**. To complete this plan,
free sufficient memory, perform a bounded resource-profile run, then use the
opt-in command in `cluster-experiment-runbook.md` with a fresh run ID. Verify
`metrics.json` against pair and bundle counts and report actual measured
runtime and resource values only after the run completes. The `target_unmet`
status is not success.
