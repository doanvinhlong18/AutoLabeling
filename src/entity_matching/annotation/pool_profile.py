"""Read-only candidate graph preflight. Counts/hashes only; no labels or split assignment."""

import hashlib
from collections import Counter
from pathlib import Path

from entity_matching.catalog.contracts import CandidatePair


class PoolProfileError(ValueError):
    pass


def profile_candidate_pool(path: Path):
    """Profile the supplied unlabeled frame; never infer identity from graph edges."""
    parents, sizes, records = {}, {}, {}
    pair_ids, pairs, scopes, queries = set(), set(), set(), set()
    ranks, methods, bindings = Counter(), Counter(), set()
    digest = hashlib.sha256()

    def find(node):
        while parents[node] != node:
            parents[node] = parents[parents[node]]
            node = parents[node]
        return node

    try:
        with path.open("rb") as stream:
            for line in stream:
                digest.update(line)
                if not line.strip() or len(line) > 65536:
                    raise ValueError("Invalid candidate row")
                pair = CandidatePair.model_validate_json(line)
                bindings.add((pair.snapshot_id, pair.policy_version, pair.task))
                if len(bindings) != 1 or pair.pair_id in pair_ids:
                    raise ValueError("Mixed snapshots or repeated pair identity")
                identity = (pair.left_entity_id, pair.right_entity_id)
                if identity in pairs:
                    raise ValueError("Repeated unordered pair")
                pair_ids.add(pair.pair_id)
                pairs.add(identity)
                for node, scope, sha in (
                    (pair.left_entity_id, pair.left_scope_id, pair.left_record_sha256),
                    (pair.right_entity_id, pair.right_scope_id, pair.right_record_sha256),
                ):
                    if records.setdefault(node, (scope, sha)) != (scope, sha):
                        raise ValueError("Record scope/hash changed")
                    scopes.add(scope)
                    if node not in parents:
                        parents[node], sizes[node] = node, 1
                a, b = find(identity[0]), find(identity[1])
                if a != b:
                    if sizes[a] < sizes[b]:
                        a, b = b, a
                    parents[b] = a
                    sizes[a] += sizes.pop(b)
                for hit in pair.retrieval:
                    if isinstance(hit.get("method"), str):
                        # Do not echo arbitrary source strings in aggregate diagnostics.
                        method = hit["method"]
                        methods[
                            method
                            if method
                            in {
                                "bm25",
                                "bm25_name_only",
                                "bm25_dual_channel_rrf",
                                "catalog_lexical_v2",
                            }
                            else "other"
                        ] += 1
                    rank = hit.get("rank")
                    if type(rank) is int and rank > 0:
                        ranks[
                            "1"
                            if rank == 1
                            else "2_10"
                            if rank <= 10
                            else "11_20"
                            if rank <= 20
                            else "21_plus"
                        ] += 1
                    query = hit.get("query_entity_id")
                    if query is not None:
                        if query not in identity:
                            raise ValueError("Retrieval query is outside the pair")
                        queries.add(query)
        component_sizes = sorted(sizes.values(), reverse=True)
        if not component_sizes:
            raise ValueError("Empty pool")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise PoolProfileError("Candidate pool profile failed validation") from None
    return {
        "schema_version": "candidate_pool_profile.v1",
        "source_file_sha256": digest.hexdigest(),
        "source_integrity": "file_hash_only_not_full_handoff_verification",
        "unique_pairs": len(pairs),
        "unique_records": len(records),
        "unique_scopes": len(scopes),
        "queries_with_explicit_retrieval_identity": len(queries),
        "components": len(component_sizes),
        "component_size_histogram": dict(sorted(Counter(component_sizes).items())),
        "largest_component_records": component_sizes[0],
        "largest_component_share": component_sizes[0] / len(records),
        "retrieval_rank_counts": dict(ranks),
        "retrieval_method_counts": dict(methods),
        "population": "supplied_unlabeled_candidate_pool_only",
        "identity_disjointness": "NOT_ESTABLISHED",
        "split_status": "NOT_ASSIGNED",
        "label_yield": "NOT_ESTIMATED",
        "inclusion_probabilities": "NOT_INFERRED_FROM_RETRIEVAL",
    }
