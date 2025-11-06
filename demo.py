import numpy as np
from scipy.linalg import lu

# def lu_cs210(A):
#     """
#     Simple LU decomposition without pivoting
#     Equivalent to the MATLAB code in the question.
#     """
#     A = np.array(A, dtype=float)  # Ensure dtype is float
#     n = A.shape[0]
#     L = np.zeros_like(A)
#     U = np.zeros_like(A)
#     A2 = A.copy()
#
#     for k in range(n):
#         if A2[k, k] == 0:
#             print("Encountered 0 pivot. Stopping.")
#             return None, None
#
#         # Fill L and U
#         for i in range(n):
#             L[i, k] = A2[i, k] / A2[k, k]
#             U[k, i] = A2[k, i]
#
#         # Update A2
#         for i in range(n):
#             for j in range(n):
#                 A2[i, j] = A2[i, j] - L[i, k] * U[k, j]
#
#     return L, U
#
#
#
# def lu_test(A):
#     A = np.array([[1e-20, 1],
#                   [1,     1]], dtype=float)
#
#     P, L, U = lu(A)
#
#     print("P =\n", P)
#     print("L =\n", L)
#     print("U =\n", U)
#     print("Check: P @ A ≈ L @ U →", np.allclose(P @ A, L @ U))
#
#
# def lu_partial(A):
#     """
#     LU decomposition with partial (row) pivoting.
#     Produces P, L, U such that P @ A = L @ U.
#     """
#     A = np.array(A, dtype=float)
#     n = A.shape[0]
#     L = np.zeros_like(A)
#     U = A.copy()
#     P = np.eye(n)
#
#     for k in range(n - 1):
#         # --- Step 1: Find the pivot row ---
#         pivot = np.argmax(abs(U[k:, k])) + k
#         if pivot != k:
#             # --- Step 2: Swap rows in U, P, and L ---
#             U[[k, pivot], :] = U[[pivot, k], :]
#             P[[k, pivot], :] = P[[pivot, k], :]
#             L[[k, pivot], :k] = L[[pivot, k], :k]
#
#         # --- Step 3: Elimination below pivot ---
#         for i in range(k + 1, n):
#             L[i, k] = U[i, k] / U[k, k]
#             U[i, :] -= L[i, k] * U[k, :]
#
#     np.fill_diagonal(L, 1)
#     return L, U, P
#
# if __name__ == '__main__':
#     # === Use A2 from the question ===
#     A2 = np.array([
#         [1, 2, 3],
#         [3, 2, 1],
#         [1, -1, 0]
#     ], dtype=float)
#
#     print("\n=== (c) My lu_partial (row pivoting) on A2 ===")
#     L, U, P = lu_partial(A2)
#     print("P =\n", P)
#     print("L =\n", L)
#     print("U =\n", U)
#     print("Check: P @ A2 ≈ L @ U →", np.allclose(P @ A2, L @ U))
#
#     # Compare with MATLAB / SciPy results
#     print("\n=== Compare with SciPy lu(A2) ===")
#     P2, L2, U2 = lu(A2)
#     print("P2 =\n", P2)
#     print("L2 =\n", L2)
#     print("U2 =\n", U2)
#     print("Check: P2 @ A2 ≈ L2 @ U2 →", np.allclose(P2 @ A2, L2 @ U2))

import numpy as np
import matplotlib.pyplot as plt


if __name__ == '__main__':

    # Step 1. Construct the sparse-like matrix
    n = 25
    A = np.diag(np.random.rand(n))  # diagonal matrix (sparse)
    A[0, :] = np.random.rand(n)  # make first row dense
    A[:, 0] = np.random.rand(n)  # make first column dense

    # Step 2. Visualize the sparsity pattern
    plt.figure(figsize=(5, 5))
    rows, cols = np.nonzero(A)  # indices of non-zero elements
    plt.scatter(cols, rows, marker='s', color='black', s=20)
    plt.gca().invert_yaxis()  # match MATLAB's coordinate orientation
    plt.title('Sparsity Pattern of A (cross shape)')
    plt.xlabel('Column index')
    plt.ylabel('Row index')
    plt.grid(False)
    plt.show()

    # Step 3. Optional: Check sparsity ratio
    nz = np.count_nonzero(A)
    density = 100 * nz / (n * n)
    print(f"Number of nonzeros: {nz} ({density:.2f}% density)")
