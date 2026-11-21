"""Top-k indices equivalent to a full stable ascending sort."""


def stable_smallest_indices(distances, k):
    import numpy as np

    if distances.ndim != 1 or k < 0:
        raise ValueError("Expected one-dimensional distances and a nonnegative limit")
    if k == 0:
        return np.empty(0, dtype=np.intp)
    if k >= distances.size:
        return np.argsort(distances, kind="stable")[:k]
    if distances[0] == distances[-1] and np.all(distances == distances[0]):
        return np.arange(k, dtype=np.intp)
    threshold = np.partition(distances, k - 1)[k - 1]
    if np.isnan(threshold):
        return np.argsort(distances, kind="stable")[:k]
    candidates = np.flatnonzero(distances <= threshold)
    return candidates[np.argsort(distances[candidates], kind="stable")][:k]
