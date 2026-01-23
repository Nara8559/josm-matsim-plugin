import numpy as np

# Saaty's Random Index (RI) table (n=1..10)
RI = {
    1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12,
    6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49
}

def ahp_weights_eigen(A: np.ndarray):
    """
    Compute AHP priority vector using principal eigenvector.
    Returns: weights (normalized), lambda_max
    """
    A = np.array(A, dtype=float)
    if A.shape[0] != A.shape[1]:
        raise ValueError("A must be a square matrix.")
    n = A.shape[0]

    # principal eigenvector
    eigvals, eigvecs = np.linalg.eig(A)
    idx = np.argmax(eigvals.real)
    lambda_max = eigvals.real[idx]
    w = eigvecs[:, idx].real
    w = np.abs(w)  # keep positive
    w = w / w.sum()
    return w, lambda_max

def consistency_ratio(A: np.ndarray, lambda_max: float):
    """
    Compute CI and CR for matrix A given lambda_max.
    """
    n = A.shape[0]
    if n <= 2:
        return 0.0, 0.0  # always consistent for n=1..2

    CI = (lambda_max - n) / (n - 1)
    ri = RI.get(n, None)
    if ri is None or ri == 0:
        raise ValueError(f"RI not available for n={n}. Extend RI table if needed.")
    CR = CI / ri
    return CI, CR

def aggregate_aiJ_geometric(matrices, expert_weights=None):
    """
    AIJ: Aggregate individual judgment matrices cell-by-cell using geometric mean.
    matrices: list of (n x n) reciprocal matrices from experts
    expert_weights: optional list of weights summing to 1 (same length as matrices)
    """
    mats = [np.array(M, dtype=float) for M in matrices]
    n = mats[0].shape[0]
    if any(M.shape != (n, n) for M in mats):
        raise ValueError("All matrices must have the same shape.")
    m = len(mats)

    if expert_weights is None:
        expert_weights = np.ones(m) / m
    else:
        expert_weights = np.array(expert_weights, dtype=float)
        expert_weights = expert_weights / expert_weights.sum()

    # Weighted geometric mean: exp(sum(wk * ln(a_ij^k)))
    log_sum = np.zeros((n, n))
    for wk, M in zip(expert_weights, mats):
        log_sum += wk * np.log(M)

    A_group = np.exp(log_sum)

    # enforce exact reciprocity + ones on diagonal (numerical cleanup)
    np.fill_diagonal(A_group, 1.0)
    for i in range(n):
        for j in range(i+1, n):
            A_group[j, i] = 1.0 / A_group[i, j]

    return A_group

# ------------------ Example usage ------------------
if __name__ == "__main__":
    # Example single AHP matrix (3 criteria)
    A = np.array([
        [1,   5,   4, 7],
        [1/5, 1,   1/2, 3],
        [1/4, 2,   1, 3],
        [1/7, 1/3, 1/3, 1]
    ], dtype=float)

    w, lam = ahp_weights_eigen(A)
    CI, CR = consistency_ratio(A, lam)

    print("Weights:", w)
    print("lambda_max:", lam)
    print("CI:", CI, "CR:", CR)

    #Example: AIJ with 2 experts (same size matrices)
    A1 = A
    A2 = np.array([
        [1,   6,   4, 8],
        [1/6, 1,   1/2, 3],
        [1/4, 2,   1, 3],
        [1/8, 1/3, 1/3, 1]
    ], dtype=float)

    A_group = aggregate_aiJ_geometric([A1, A2])
    wg, lamg = ahp_weights_eigen(A_group)
    CIg, CRg = consistency_ratio(A_group, lamg)

    print("\nGroup matrix:\n", A_group)
    print("Group weights:", wg)
    print("Group CR:", CRg)

