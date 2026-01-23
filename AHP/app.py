# app.py
# Streamlit UI for AHP with MANY experts (geometric mean aggregation) + main criteria + sub-criteria
#
# Run:
#   pip install streamlit numpy pandas
#   streamlit run app.py
#
# Notes:
# - For each pairwise matrix: fill ONLY the UPPER triangle (above diagonal).
#   The app will auto-build the full reciprocal matrix and force diagonal = 1.
# - Aggregation across experts uses element-wise GEOMETRIC MEAN.
# - We compute weights (priorities) using the principal eigenvector method (default),
#   and we also show the geometric-mean weights as a check.
# - Consistency Ratio (CR) uses Saaty RI table.

import math
import numpy as np
import pandas as pd
import streamlit as st


# -----------------------------
# AHP core math
# -----------------------------
RI_TABLE = {
    1: 0.00,
    2: 0.00,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49,
    11: 1.51,
    12: 1.48,
    13: 1.56,
    14: 1.57,
    15: 1.59,
}


def build_reciprocal_from_upper(upper_matrix: np.ndarray) -> np.ndarray:
    """
    Takes an n x n matrix where user filled upper triangle (i<j), and builds
    a reciprocal matrix:
      a_ii = 1
      a_ji = 1/a_ij
    """
    A = np.array(upper_matrix, dtype=float)
    n = A.shape[0]
    # Force diagonal
    for i in range(n):
        A[i, i] = 1.0

    # Use upper triangle as source of truth
    for i in range(n):
        for j in range(i + 1, n):
            val = float(A[i, j])
            if not np.isfinite(val) or val <= 0:
                raise ValueError(f"All pairwise values must be positive numbers. Bad value at ({i},{j}) = {A[i,j]}")
            A[j, i] = 1.0 / val

    return A

def enforce_reciprocity_from_changes(prev_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
    """
    If user edits any off-diagonal cell (i,j), automatically set (j,i) = 1/(i,j).
    Diagonal is forced to 1.
    If multiple cells changed at once, apply all changes.
    """
    df = new_df.copy()
    n = df.shape[0]

    # Force diagonal
    for i in range(n):
        df.iat[i, i] = 1.0

    # Find changed cells (compared to previous)
    # Note: Streamlit may return objects; convert safely
    prev = prev_df.to_numpy(dtype=float)
    cur = df.to_numpy(dtype=float)

    changed_positions = []
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            a = prev[i, j]
            b = cur[i, j]

            # if b is NaN/None, ignore the edit and revert
            if not np.isfinite(b) or b <= 0:
                cur[i, j] = a
                continue

            # detect change with tolerance
            if not np.isfinite(a) or abs(a - b) > 1e-12:
                changed_positions.append((i, j))

    # Apply reciprocity for every changed cell
    for (i, j) in changed_positions:
        val = cur[i, j]
        if val <= 0 or not np.isfinite(val):
            continue
        cur[j, i] = 1.0 / val

    # Force diagonal again (just in case)
    for i in range(n):
        cur[i, i] = 1.0

    return pd.DataFrame(cur, index=df.index, columns=df.columns)


def geometric_mean_aggregate(matrices: list[np.ndarray]) -> np.ndarray:
    """Element-wise geometric mean across experts."""
    if len(matrices) == 1:
        return matrices[0].copy()

    stack = np.stack(matrices, axis=0)  # (E, n, n)
    if np.any(stack <= 0) or not np.all(np.isfinite(stack)):
        raise ValueError("Matrices contain non-positive or invalid values; cannot geometric-mean aggregate.")
    # gm = exp(mean(log(x)))
    gm = np.exp(np.mean(np.log(stack), axis=0))
    # enforce reciprocity for numerical stability
    gm = build_reciprocal_from_upper(np.triu(gm, k=0))
    return gm


def weights_eigenvector(A: np.ndarray) -> tuple[np.ndarray, float]:
    """
    Principal eigenvector weights and lambda_max.
    Returns (w, lambda_max)
    """
    vals, vecs = np.linalg.eig(A)
    # principal eigenvalue is max real part
    idx = np.argmax(vals.real)
    lambda_max = float(vals[idx].real)
    w = vecs[:, idx].real
    w = np.abs(w)  # just in case sign flips
    w = w / w.sum()
    return w, lambda_max


def weights_geometric_mean(A: np.ndarray) -> np.ndarray:
    """Row geometric mean method (also common in AHP)."""
    row_gm = np.exp(np.mean(np.log(A), axis=1))
    return row_gm / row_gm.sum()


def consistency_ratio(A: np.ndarray) -> tuple[float, float, float]:
    """
    Returns (CI, CR, lambda_max)
    CI = (lambda_max - n)/(n-1)
    CR = CI/RI(n)
    """
    n = A.shape[0]
    if n <= 2:
        return 0.0, 0.0, float(n)

    w, lambda_max = weights_eigenvector(A)
    ci = (lambda_max - n) / (n - 1)
    ri = RI_TABLE.get(n, None)
    if ri is None or ri == 0:
        cr = float("nan")
    else:
        cr = ci / ri
    return float(ci), float(cr), float(lambda_max)


def ensure_square_df(df: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
    """Ensure df is n x n with correct labels."""
    n = len(labels)
    if df is None or df.shape != (n, n):
        return pd.DataFrame(np.ones((n, n)), index=labels, columns=labels)
    # Reindex to labels in case
    df = df.copy()
    df.index = labels
    df.columns = labels
    return df


# -----------------------------
# Streamlit UI helpers
# -----------------------------
def init_session_defaults():
    if "num_experts" not in st.session_state:
        st.session_state.num_experts = 3
    if "main_criteria" not in st.session_state:
        st.session_state.main_criteria = ["C1", "C2", "C3"]
    if "subcriteria" not in st.session_state:
        st.session_state.subcriteria = {"C1": ["C1-1", "C1-2"], "C2": ["C2-1", "C2-2"], "C3": ["C3-1", "C3-2"]}

    # Matrix storage:
    # main_mats[expert] = df
    # sub_mats[expert][criterion] = df
    if "main_mats" not in st.session_state:
        st.session_state.main_mats = {}
    if "sub_mats" not in st.session_state:
        st.session_state.sub_mats = {}


def matrix_editor(key: str, labels: list[str], help_text: str) -> pd.DataFrame:
    """
    Matrix editor where user can type ANYWHERE (above/below diagonal).
    App will auto-update reciprocal cells.
    """
    n = len(labels)

    # Initialize if missing or wrong shape
    if key not in st.session_state or st.session_state[key].shape != (n, n):
        st.session_state[key] = pd.DataFrame(np.ones((n, n)), index=labels, columns=labels)
    else:
        # ensure labels match
        st.session_state[key] = ensure_square_df(st.session_state[key], labels)

    st.caption(help_text)

    prev_df = st.session_state[key].copy()

    edited = st.data_editor(
        st.session_state[key],
        key=f"editor_{key}",
        use_container_width=True,
        num_rows="fixed",
    )

    edited = ensure_square_df(edited, labels)

    # Auto-reciprocal based on what changed
    fixed = enforce_reciprocity_from_changes(prev_df, edited)

    # Save back to session
    st.session_state[key] = fixed
    return fixed



def df_to_reciprocal_matrix(df: pd.DataFrame) -> np.ndarray:
    return df.to_numpy(dtype=float)


def nice_weight_table(labels: list[str], w_eig: np.ndarray, w_gm: np.ndarray) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            "Item": labels,
            "Weight (Eigenvector)": w_eig,
            "Weight (Row Geometric Mean)": w_gm,
        }
    )
    out["Weight (Eigenvector)"] = out["Weight (Eigenvector)"].astype(float)
    out["Weight (Row Geometric Mean)"] = out["Weight (Row Geometric Mean)"].astype(float)
    out = out.sort_values("Weight (Eigenvector)", ascending=False).reset_index(drop=True)
    return out


# -----------------------------
# App
# -----------------------------
st.set_page_config(page_title="AHP (Many Experts) – Geometric Mean", layout="wide")
init_session_defaults()

st.title("AHP (Many Experts) with Geometric Mean Aggregation")
st.write(
    """
This app lets you input **pairwise comparison matrices** for **multiple experts**, then aggregates them using the **geometric mean**.
It supports **Main Criteria** and **Sub-Criteria (under each main criterion)**.
"""
)

with st.sidebar:
    st.header("Setup")

    num_experts = st.number_input("Number of experts", min_value=1, max_value=50, value=int(st.session_state.num_experts), step=1)
    st.session_state.num_experts = int(num_experts)

    st.divider()
    st.subheader("Main Criteria")

    main_text = st.text_area(
        "Enter main criteria names (one per line)",
        value="\n".join(st.session_state.main_criteria),
        height=120,
        help="Example: Cost\nSafety\nComfort",
    )
    main_criteria = [x.strip() for x in main_text.splitlines() if x.strip()]
    if len(main_criteria) < 1:
        st.warning("You must have at least 1 main criterion.")
    st.session_state.main_criteria = main_criteria

    st.divider()
    st.subheader("Sub-Criteria")
    st.caption("For each main criterion, enter sub-criteria (one per line).")

    new_sub = {}
    for c in st.session_state.main_criteria:
        default_list = st.session_state.subcriteria.get(c, [f"{c}-1", f"{c}-2"])
        sub_text = st.text_area(
            f"Sub-criteria under {c}",
            value="\n".join(default_list),
            height=100,
            key=f"subtext_{c}",
        )
        sub_list = [x.strip() for x in sub_text.splitlines() if x.strip()]
        # allow empty sub-criteria list (means no sub-level under that criterion)
        new_sub[c] = sub_list

    st.session_state.subcriteria = new_sub

    st.divider()
    st.info(
        "Input tip: use **Saaty scale** values (1, 3, 5, 7, 9 and 2/4/6/8), "
        "or any positive real number.\n\n"
        "Fill only the **upper triangle**; the app builds the reciprocal matrix automatically."
    )


# --- Input matrices ---
tabs = st.tabs([f"Expert {i+1}" for i in range(st.session_state.num_experts)])

for e_idx in range(st.session_state.num_experts):
    with tabs[e_idx]:
        st.header(f"Expert {e_idx + 1}")

        # MAIN matrix
        st.subheader("Main criteria pairwise matrix")
        main_key = f"main_e{e_idx}"

        # initialize stored df if missing or wrong size
        labels_main = st.session_state.main_criteria
        if len(labels_main) >= 1:
            if main_key not in st.session_state.main_mats or st.session_state.main_mats[main_key].shape != (len(labels_main), len(labels_main)):
                st.session_state.main_mats[main_key] = pd.DataFrame(np.ones((len(labels_main), len(labels_main))), index=labels_main, columns=labels_main)

            df_main = matrix_editor(
                key=f"main_mats_{main_key}",
                labels=labels_main,
                help_text="Fill only cells above the diagonal (upper triangle). Diagonal will be 1, lower triangle auto-reciprocal.",
            )
            st.session_state.main_mats[main_key] = df_main
        else:
            st.warning("No main criteria defined.")

        st.divider()

        # SUB matrices per main criterion
        st.subheader("Sub-criteria pairwise matrices (under each main criterion)")
        for c in st.session_state.main_criteria:
            subs = st.session_state.subcriteria.get(c, [])
            with st.expander(f"Sub-criteria under {c} ({len(subs)} items)", expanded=False):
                if len(subs) <= 1:
                    st.write("No pairwise matrix needed (0 or 1 sub-criterion).")
                    continue

                sub_key = f"sub_e{e_idx}_{c}"
                if e_idx not in st.session_state.sub_mats:
                    st.session_state.sub_mats[e_idx] = {}
                if c not in st.session_state.sub_mats[e_idx] or st.session_state.sub_mats[e_idx][c].shape != (len(subs), len(subs)):
                    st.session_state.sub_mats[e_idx][c] = pd.DataFrame(np.ones((len(subs), len(subs))), index=subs, columns=subs)

                df_sub = matrix_editor(
                    key=f"sub_mats_{sub_key}",
                    labels=subs,
                    help_text="Fill out the matrix (anywhere). The app builds the reciprocal matrix automatically.",
                )
                st.session_state.sub_mats[e_idx][c] = df_sub


st.divider()
compute = st.button("Compute AHP (Aggregate Experts → Weights → Consistency)", type="primary")

if compute:
    try:
        # --- Aggregate main matrices across experts ---
        labels_main = st.session_state.main_criteria
        n_main = len(labels_main)

        if n_main == 0:
            st.error("Define at least one main criterion.")
            st.stop()

        main_mats_np = []
        for e_idx in range(st.session_state.num_experts):
            main_key = f"main_e{e_idx}"
            df = st.session_state.main_mats.get(main_key, pd.DataFrame(np.ones((n_main, n_main)), index=labels_main, columns=labels_main))
            A = df_to_reciprocal_matrix(df)
            main_mats_np.append(A)

        A_main_agg = geometric_mean_aggregate(main_mats_np)
        w_main_eig, lam_main = weights_eigenvector(A_main_agg)
        w_main_gm = weights_geometric_mean(A_main_agg)
        ci_main, cr_main, lam_main2 = consistency_ratio(A_main_agg)

        st.header("Results")
        col1, col2 = st.columns([1, 1])

        with col1:
            st.subheader("Aggregated Main Criteria Matrix (Geometric Mean)")
            st.dataframe(pd.DataFrame(A_main_agg, index=labels_main, columns=labels_main), use_container_width=True)

        with col2:
            st.subheader("Main Criteria Weights + Consistency")
            st.dataframe(nice_weight_table(labels_main, w_main_eig, w_main_gm), use_container_width=True)
            st.write(
                f"**λmax** = {lam_main:.4f}  \n"
                f"**CI** = {ci_main:.4f}  \n"
                f"**CR** = {cr_main:.4f}  \n"
                f"(Rule of thumb: CR < 0.10 is often considered acceptable.)"
            )

        # --- Sub-criteria aggregation and global weights ---
        st.subheader("Sub-Criteria Weights (Local + Global)")
        all_rows = []

        for i, c in enumerate(labels_main):
            subs = st.session_state.subcriteria.get(c, [])
            if len(subs) == 0:
                continue
            if len(subs) == 1:
                # single sub criterion gets weight 1 locally
                local = np.array([1.0])
                ci_sub = 0.0
                cr_sub = 0.0
                A_sub_agg = np.array([[1.0]])
            else:
                mats_sub = []
                for e_idx in range(st.session_state.num_experts):
                    df_sub = st.session_state.sub_mats.get(e_idx, {}).get(c, None)
                    if df_sub is None:
                        # fallback ones
                        df_sub = pd.DataFrame(np.ones((len(subs), len(subs))), index=subs, columns=subs)
                    A_sub = df_to_reciprocal_matrix(df_sub)
                    mats_sub.append(A_sub)

                A_sub_agg = geometric_mean_aggregate(mats_sub)
                local, _ = weights_eigenvector(A_sub_agg)
                ci_sub, cr_sub, _ = consistency_ratio(A_sub_agg)

            global_w = w_main_eig[i] * local
            for s_idx, s_name in enumerate(subs):
                all_rows.append(
                    {
                        "Main criterion": c,
                        "Sub-criterion": s_name,
                        "Local weight (under main)": float(local[s_idx]),
                        "Main weight": float(w_main_eig[i]),
                        "Global weight": float(global_w[s_idx]),
                        "Sub-matrix CR": float(cr_sub) if np.isfinite(cr_sub) else np.nan,
                    }
                )

            with st.expander(f"Details: {c} sub-criteria aggregated matrix + weights", expanded=False):
                st.dataframe(pd.DataFrame(A_sub_agg, index=subs, columns=subs), use_container_width=True)
                w_sub_gm = weights_geometric_mean(A_sub_agg)
                st.dataframe(nice_weight_table(subs, local, w_sub_gm), use_container_width=True)
                st.write(f"**Sub-matrix CR** = {cr_sub:.4f}")

        if len(all_rows) == 0:
            st.info("No sub-criteria were defined (or each main criterion had 0 sub-criteria).")
        else:
            df_all = pd.DataFrame(all_rows)
            df_all = df_all.sort_values("Global weight", ascending=False).reset_index(drop=True)
            st.dataframe(df_all, use_container_width=True)

            # Download
            csv = df_all.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download results as CSV",
                data=csv,
                file_name="ahp_results.csv",
                mime="text/csv",
            )

    except Exception as ex:
        st.error(f"Error while computing AHP: {ex}")
        st.stop()
