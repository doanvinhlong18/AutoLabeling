import json
import math

import numpy as np

from entity_matching.representatives.contracts import RepresentativeError
from entity_matching.representatives.inputs import decode_vector, fingerprint, get_state, set_state


def _matrix(rows, dimension):
    return np.stack([decode_vector(blob, digest, dimension) for _, blob, digest in rows])


def centers_and_assignments(db, config, dimension, progress=None):
    sample = db.execute("""SELECT i.input_key,v.vector,v.sha256 FROM inputs i
        JOIN vectors v USING(input_key) ORDER BY i.priority,i.input_key LIMIT ?""",
                        (config.fit_sample_size,)).fetchall()
    if not sample:
        raise RepresentativeError("No eligible inputs")
    matrix = _matrix(sample, dimension)
    count = min(config.cluster_count, len(sample))
    random = np.random.default_rng(config.seed)
    centers = matrix[random.choice(len(sample), count, replace=False)].copy()
    for _ in range(config.iterations):
        assignment = (matrix @ centers.T).argmax(axis=1)
        sums = np.zeros_like(centers)
        np.add.at(sums, assignment, matrix)
        sizes = np.bincount(assignment, minlength=count)
        nonempty = sizes > 0
        sums[nonempty] /= sizes[nonempty, None]
        norms = np.linalg.norm(sums[nonempty], axis=1, keepdims=True)
        centers[nonempty] = sums[nonempty] / np.maximum(norms, 1e-12)
    binding = fingerprint([config.seed, count, config.iterations,
                           [key for key, *_ in sample], centers.tobytes().hex()])
    state = get_state(db, "centers")
    if state is None:
        with db:
            set_state(db, "centers", binding)
    elif state != binding:
        raise RepresentativeError("Cluster center checkpoint differs from source")
    last_key = get_state(db, "last_assignment") or ""
    while True:
        rows = db.execute("""SELECT i.input_key,v.vector,v.sha256 FROM inputs i
            JOIN vectors v USING(input_key) WHERE i.input_key>? ORDER BY i.input_key LIMIT ?""",
                          (last_key, config.batch_size)).fetchall()
        if not rows:
            break
        vectors = _matrix(rows, dimension)
        scores = vectors @ centers.T
        choices = scores.argmax(axis=1)
        with db:
            for position, (key, _, _) in enumerate(rows):
                cluster = int(choices[position])
                db.execute("INSERT INTO assignments VALUES (?,?,?)",
                           (key, cluster, max(0.0, float(1 - scores[position, cluster]))))
            last_key = rows[-1][0]
            set_state(db, "last_assignment", last_key)
        if progress:
            progress("assignment", db.execute("SELECT count(*) FROM assignments").fetchone()[0])
    clusters = [{"cluster": cluster, "size": size, "dispersion": total / size}
                for cluster, size, total in db.execute("""SELECT cluster,count(*),sum(distance)
                    FROM assignments GROUP BY cluster ORDER BY cluster""")]
    return centers, clusters


def quotas(clusters, budget, config):
    capacity = {row["cluster"]: row["size"] for row in clusters}
    total = min(budget, sum(capacity.values()))
    allocated = {cluster: 0 for cluster in capacity}
    if total < len(clusters):
        weights = {row["cluster"]: row["size"] ** config.size_exponent
                   * (config.dispersion_floor + min(row["dispersion"], 1))
                   ** config.dispersion_exponent for row in clusters}
        random = np.random.default_rng(config.seed)
        ranked = sorted(weights, key=lambda cluster: (
            math.log(max(random.random(), 1e-12)) / weights[cluster], cluster),
            reverse=True)
        for cluster in ranked[:total]:
            allocated[cluster] = 1
    else:
        allocated = dict.fromkeys(capacity, 1)
        remaining = total - len(clusters)
        weights = {row["cluster"]: row["size"] ** config.size_exponent
                   * (config.dispersion_floor + min(row["dispersion"], 1))
                   ** config.dispersion_exponent for row in clusters}
        while remaining:
            eligible = [key for key in capacity if allocated[key] < capacity[key]]
            if not eligible:
                break
            denominator = sum(weights[key] for key in eligible)
            fractions = {key: remaining * weights[key] / denominator for key in eligible}
            floors = {key: min(capacity[key] - allocated[key], math.floor(fractions[key]))
                      for key in eligible}
            used = sum(floors.values())
            for key, value in floors.items():
                allocated[key] += value
            remaining -= used
            if remaining:
                ranked = sorted(eligible,
                                key=lambda key: (-(fractions[key] - math.floor(fractions[key])),
                                                 fingerprint([config.seed, key])))
                for key in ranked:
                    if allocated[key] < capacity[key]:
                        allocated[key] += 1
                        remaining -= 1
                        break
    return allocated


def _dissimilarity(first, second):
    return 1 - len(first & second) / len(first | second) if first or second else 0.0


def _score(candidate, selected, config):
    vector, features, distance, frequency = candidate
    diversity = min(
        config.embedding_weight * (1 - float(vector @ other[0])) / 2
        + config.lexical_weight * _dissimilarity(set(features["tokens"]),
                                                  set(other[1]["tokens"]))
        + config.numeric_weight * _dissimilarity(
            set(features["numbers"]) | set(features["number_units"]),
            set(other[1]["numbers"]) | set(other[1]["number_units"]))
        + config.code_weight * _dissimilarity(set(features["codes"]),
                                               set(other[1]["codes"]))
        + config.ngram_weight * _dissimilarity(set(features["ngrams"]),
                                                set(other[1]["ngrams"]))
        + config.unit_weight * _dissimilarity(
            {features["unit"]} if features["unit"] else set(),
            {other[1]["unit"]} if other[1]["unit"] else set())
        for other in selected
    )
    return (diversity - config.outlier_penalty * max(0, distance - config.outlier_distance)
            - config.completeness_penalty * (
                int(features["token_count"] < config.minimum_tokens)
                + int(features["length"] > config.long_name_characters))
            + config.frequency_weight * frequency / (frequency + 10))


def select(db, centers, clusters, config, dimension, progress=None):
    allocation = quotas(clusters, config.budget, config)
    if get_state(db, "selection_complete"):
        return allocation
    with db:
        db.execute("DELETE FROM selected")
    for row in clusters:
        cluster = row["cluster"]
        target = allocation[cluster]
        if not target:
            continue
        pool_size = max(config.candidate_pool_size, min(target, config.candidate_pool_size * 4))
        cursor = db.execute("""SELECT i.input_key,i.features,a.distance,v.vector,v.sha256,i.duplicate_count
            FROM assignments a JOIN inputs i USING(input_key) JOIN vectors v USING(input_key)
            WHERE a.cluster=? ORDER BY a.distance,i.input_key LIMIT ?""",
                            (cluster, pool_size))
        primary = cursor.fetchall()
        if row["size"] > pool_size:
            additional = db.execute("""SELECT i.input_key,i.features,a.distance,v.vector,v.sha256,i.duplicate_count
                FROM assignments a JOIN inputs i USING(input_key) JOIN vectors v USING(input_key)
                WHERE a.cluster=? ORDER BY i.priority,i.input_key LIMIT ?""",
                                    (cluster, pool_size)).fetchall()
            primary.extend(additional)
            far = db.execute("""SELECT i.input_key,i.features,a.distance,v.vector,v.sha256,i.duplicate_count
                FROM assignments a JOIN inputs i USING(input_key) JOIN vectors v USING(input_key)
                WHERE a.cluster=? ORDER BY a.distance DESC,i.input_key LIMIT ?""",
                             (cluster, min(64, pool_size))).fetchall()
            primary.extend(far)
        unique = {item[0]: item for item in primary}
        candidates = {key: (decode_vector(item[3], item[4], dimension),
                            json.loads(item[1]), item[2], item[5]) for key, item in unique.items()}
        selected_vectors = []
        best_distances = {}
        for rank in range(1, target + 1):
            if not candidates:
                extra = db.execute("""SELECT i.input_key,i.features,a.distance,v.vector,v.sha256,i.duplicate_count
                    FROM assignments a JOIN inputs i USING(input_key) JOIN vectors v USING(input_key)
                    WHERE a.cluster=? AND i.input_key NOT IN
                    (SELECT input_key FROM selected WHERE cluster=?)
                    ORDER BY a.distance,i.input_key LIMIT ?""",
                                   (cluster, cluster, pool_size)).fetchall()
                for item in extra:
                    candidates[item[0]] = (decode_vector(item[3], item[4], dimension),
                                           json.loads(item[1]), item[2], item[5])
                best_distances = {key: min(_score(candidate, [other], config)
                                           for other in selected_vectors)
                                  for key, candidate in candidates.items()}
            if not candidates:
                raise RepresentativeError("Representative allocation cannot be fulfilled")
            if not selected_vectors:
                key = min(candidates, key=lambda item: (
                    candidates[item][2] + config.completeness_penalty * (
                        candidates[item][1]["token_count"] < config.minimum_tokens
                        or candidates[item][1]["length"] > config.long_name_characters),
                    item))
            else:
                key = max(candidates, key=lambda item: (best_distances[item],
                                                        fingerprint([config.seed, item])))
            entry = candidates.pop(key)
            best_distances.pop(key, None)
            selected_vectors.append(entry)
            for item, candidate in candidates.items():
                score = _score(candidate, [entry], config)
                best_distances[item] = min(best_distances.get(item, score), score)
            with db:
                db.execute("INSERT INTO selected VALUES (?,?,?,?)",
                           (key, cluster, rank, "medoid_proxy" if rank == 1 else "diversity"))
        if progress:
            progress("selection", db.execute("SELECT count(*) FROM selected").fetchone()[0])
    with db:
        set_state(db, "selection_complete", True)
    return allocation


def coverage(db, config, dimension):
    representatives = []
    clusters_with_representatives = set()
    covered = {field: set() for field in
               ("tokens", "ngrams", "numbers", "number_units", "codes", "unit")}
    for cluster, blob, digest, features in db.execute("""SELECT s.cluster,v.vector,v.sha256,i.features
        FROM selected s JOIN vectors v USING(input_key) JOIN inputs i USING(input_key)
        ORDER BY s.cluster,s.rank"""):
        representatives.append(decode_vector(blob, digest, dimension))
        clusters_with_representatives.add(cluster)
        entry = json.loads(features)
        for field, value in covered.items():
            value.update([entry[field]] if field == "unit" and entry[field] else
                         [] if field == "unit" else entry[field])
    observed = {field: set() for field in covered}
    rows = db.execute("""SELECT a.cluster,v.vector,v.sha256,i.features FROM inputs i
        JOIN assignments a USING(input_key) JOIN vectors v USING(input_key)
        ORDER BY i.priority LIMIT ?""", (config.evaluation_sample_size,)).fetchall()
    matrix = np.stack(representatives)
    distances = []
    unrepresented = 0
    for start in range(0, len(rows), config.batch_size):
        batch = rows[start:start + config.batch_size]
        vectors = np.stack([decode_vector(blob, digest, dimension)
                            for _, blob, digest, _ in batch])
        best = np.full(len(batch), -1.0, dtype=np.float32)
        for offset in range(0, len(matrix), config.batch_size):
            best = np.maximum(best, (vectors @ matrix[offset:offset + config.batch_size].T)
                              .max(axis=1))
        distances.extend(np.maximum(0, 1 - best).tolist())
        for cluster, _, _, features in batch:
            unrepresented += cluster not in clusters_with_representatives
            entry = json.loads(features)
            for field, value in observed.items():
                value.update([entry[field]] if field == "unit" and entry[field] else
                         [] if field == "unit" else entry[field])
    return {"sample_size": len(rows), "sample_method": "seeded_priority_v1",
            "distance_to_nearest_global": {
                str(percentile): float(np.percentile(distances, percentile))
                for percentile in (50, 90, 99)} if distances else None,
            "sample_rows_in_unrepresented_clusters": unrepresented,
            "signal_coverage": {field: len(covered[field] & observed[field]) / len(observed[field])
                                if observed[field] else None for field in observed},
            "note": "Feature-space proxy on fixed sample; not matching accuracy or recall"}