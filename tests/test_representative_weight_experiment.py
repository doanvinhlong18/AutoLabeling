import importlib.util
from pathlib import Path

import numpy as np

from entity_matching.representatives.contracts import RepresentativeConfig
from entity_matching.representatives.inputs import database, fingerprint, signals
from entity_matching.representatives.selection import _score, select

SCRIPT = Path(__file__).parents[1] / "scripts" / "evaluate_representative_weights.py"
spec = importlib.util.spec_from_file_location("weight_experiment", SCRIPT)
experiment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(experiment)


def test_cached_greedy_matches_production_and_rescaling(tmp_path):
    import hashlib
    import json

    config = RepresentativeConfig(
        budget=5,
        cluster_count=1,
        candidate_pool_size=16,
        embedding_weight=0.5,
        lexical_weight=0.25,
        numeric_weight=0.15,
        code_weight=0.1,
        ngram_weight=0.1,
        unit_weight=0.1,
    )
    random = np.random.default_rng(9)
    records = []
    for index, name in enumerate(
        (
            "Bolt AB-120 5 mm",
            "Bolt AB-121 6 mm",
            "Steel panel 20 kg",
            "Oil 500 ml",
            "Part",
            "Copper wire 20 m",
            "Cable X12 3 m",
            "A" * 520,
        )
    ):
        vector = random.normal(size=8).astype(np.float32)
        vector /= np.linalg.norm(vector)
        blob = vector.astype("<f4").tobytes()
        records.append(
            {
                "key": f"{index:064d}",
                "name": name,
                "features": json.dumps(signals(name, "piece")),
                "distance": 0.2 + index / 10,
                "vector": blob,
                "sha256": hashlib.sha256(blob).hexdigest(),
                "frequency": index + 1,
                "priority": fingerprint([config.seed, index]),
                "scope": "fabricated",
            }
        )
    pool = experiment.choose_pool(records, config.budget, config)
    pairs = experiment.PairwiseDistances(experiment.candidates_from_pool(pool, 8))
    assert experiment.check_score_equivalence(pool, pairs, config) <= 1e-14
    variants = experiment.variants(config)
    baseline = experiment.greedy(pool, pairs, config.budget, config, **variants["sum_1.2"])
    control = experiment.greedy(
        pool, pairs, config.budget, config, **variants["sum_1.0_all_terms_scaled"]
    )
    assert control == baseline
    db = database(tmp_path / "fixture.sqlite3")
    for row in records:
        db.execute(
            "INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                row["key"],
                "fabricated",
                row["key"],
                int(row["key"]),
                row["name"],
                row["name"],
                "piece",
                row["features"],
                row["frequency"],
                row["priority"],
            ),
        )
        db.execute("INSERT INTO vectors VALUES (?,?,?)", (row["key"], row["vector"], row["sha256"]))
        db.execute("INSERT INTO assignments VALUES (?,?,?)", (row["key"], 0, row["distance"]))
    db.commit()
    select(db, None, [{"cluster": 0, "size": len(records), "dispersion": 0.2}], config, 8)
    expected = [row[0] for row in db.execute("SELECT input_key FROM selected ORDER BY rank")]
    assert [pool[index]["key"] for index in baseline] == expected
    # A full selected-set call also has the same max-min decomposition.
    chosen = [pairs.candidates[index] for index in baseline[:3]]
    score = _score(pairs.candidates[baseline[3]], chosen, config)
    assert np.isfinite(score)
    db.close()


def test_name_group_split_and_empty_signal_distance():
    assert experiment.held_out("fabricated item") == experiment.held_out("fabricated item")
    assert experiment.group_hash("fabricated item") != experiment.group_hash("other")
    matrix = experiment.jaccard_matrix([set(), {"x"}, {"x", "y"}])
    np.testing.assert_allclose(matrix, [[0, 1, 1], [1, 0, 0.5], [1, 0.5, 0]])


def test_paired_bootstrap_identical_arrays():
    distance = np.asarray([0.1, 0.2, 0.3, 0.4])
    coverage = np.asarray([[1, -1], [0.5, 1], [0, -1], [1, 0.5]])
    result = experiment.bootstrap_comparison(
        np.asarray([0, 0, 1, 1]), (distance, coverage), (distance, coverage), repetitions=50
    )
    assert result["primary_difference_95_ci"] == [0, 0]
    assert result["mean_cosine_distance_difference_95_ci"] == [0, 0]
