import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

# -----------------------
# SETTINGS
# -----------------------
SCENARIO = "S4"   # <-- change to "S1", "S2", ... if needed
EDGE_LOAD_FILE = f"platoon_segments_stage2_edge_load_10min_{SCENARIO}.csv"

VEH_THRESHOLD = 2   # "more than 2" vehicles = 3+ vehicles

# -----------------------
# LOAD EDGE DATA
# -----------------------
path = Path(EDGE_LOAD_FILE)
if not path.exists():
    raise FileNotFoundError(f"Cannot find {path.resolve()}")

df_edges = pd.read_csv(path)

# make sure departure_slot is datetime (for nicer x-axis)
df_edges["departure_slot"] = pd.to_datetime(df_edges["departure_slot"])

# -----------------------
# FILTER: EDGES NEEDING > 2 VEHICLES
# -----------------------
df_plot = df_edges[df_edges["veh_required_edge"] > VEH_THRESHOLD].copy()

if df_plot.empty:
    print(f"No edges need more than {VEH_THRESHOLD} vehicles. Nothing to plot.")
else:
    # Label each edge as "u → v"
    df_plot["edge_label"] = df_plot["u"].astype(str) + " → " + df_plot["v"].astype(str)

    # Pivot: rows = time, columns = edge, values = passengers_on_edge
    pivot = (
        df_plot
        .pivot_table(
            index="departure_slot",
            columns="edge_label",
            values="passengers_on_edge",
            aggfunc="sum",
            fill_value=0
        )
        .sort_index()
    )

    # -----------------------
    # PLOT GROUPED BAR CHART
    # -----------------------
    ax = pivot.plot(kind="bar", figsize=(14, 6))

    ax.set_xlabel("Departure time slot")
    ax.set_ylabel("Passengers on edge")
    ax.set_title("Passengers on edges (u→v) needing more than 2 vehicles")

    plt.xticks(rotation=45, ha="right")  # make time labels readable
    plt.tight_layout()
    plt.show()
