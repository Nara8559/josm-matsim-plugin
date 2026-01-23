# ================================
# VISUALIZATIONS FOR PLATOON OD
# ================================

import pandas as pd
import matplotlib.pyplot as plt
import networkx as nx

# ------------- SETTINGS -------------
SCENARIO = "S4"  # "base", "S1", "S2", "S3", "S4"

INPUT_FILE = f"platoon_origin_stage1_trips_{SCENARIO}.csv"
# how many origins to show in the tree diagram (to keep it readable)
N_ORIGS_FOR_TREE = 1

# ------------- LOAD DATA -------------
# parse the datetime columns so we can format them nicely
df = pd.read_csv(
    INPUT_FILE,
    parse_dates=["time", "time_floor_15", "departure_slot"],
)

# quick check
print("Rows in file:", len(df))
print("Columns:", df.columns.tolist())

# =====================================================
# 2) IMPROVED TREE DIAGRAM: o_h3 → departure_slot → d_h3
# =====================================================

# how many origins to show (to keep graph readable)
N_ORIGS_FOR_TREE = 1      # you can change this
MAX_DEST_PER_ORIGIN = 1010000  # max destinations per origin in the diagram

# ---------- CHOOSE ORIGINS TO PLOT ----------

# Option A: manually specify one or more origins here
# (replace the example hex with the one you want)
SELECTED_ORIGINS = [
     "8930e039d4fffff",  # <- put your o_h3 here
    # you can add more origins if you want, e.g.:
    # "8930e038d7fffff",
]

# Option B: if you leave the list empty, the script falls back
# to "top N origins" based on number of trips
N_ORIGS_FOR_TREE = 5   # used only when SELECTED_ORIGINS = []

if SELECTED_ORIGINS:
    top_origs = SELECTED_ORIGINS
else:
    top_origs = df["o_h3"].value_counts().head(N_ORIGS_FOR_TREE).index

sub = df[df["o_h3"].isin(top_origs)].copy()


# 2) aggregate trips per (origin, slot, destination)
grp = (
    sub.groupby(["o_h3", "departure_slot", "d_h3"])
       .size()
       .reset_index(name="n_trips")
)

# limit number of destinations per origin (optional, for clarity)
def limit_destinations(g):
    return g.sort_values("n_trips", ascending=False).head(MAX_DEST_PER_ORIGIN)

grp = grp.groupby("o_h3", group_keys=True).apply(limit_destinations).reset_index(drop=True)

# 3) build a 3-layer graph: origin (layer 0) → slot (layer 1) → dest (layer 2)
G = nx.DiGraph()

node_labels = {}   # what will be drawn as the label
edge_widths = []   # thickness based on number of trips

# (a) edges origin → slot (aggregate over destinations)
os_counts = (
    grp.groupby(["o_h3", "departure_slot"])["n_trips"]
       .sum()
       .reset_index(name="n_os")
)

for _, row in os_counts.iterrows():
    o = row["o_h3"]
    slot = row["departure_slot"]
    slot_str = slot.strftime("%Y-%m-%d\n%H:%M")   # label on node, 2 lines
    slot_node_id = f"{o}|{slot_str}"             # internal ID (unique per origin+slot)

    # add origin node (layer 0)
    if o not in G:
        G.add_node(o, layer=0)
        node_labels[o] = o

    # add slot node (layer 1)
    if slot_node_id not in G:
        G.add_node(slot_node_id, layer=1)
        node_labels[slot_node_id] = slot_str

    # edge origin → slot
    G.add_edge(o, slot_node_id, weight=row["n_os"])

# (b) edges slot → destination
for _, row in grp.iterrows():
    o = row["o_h3"]
    slot = row["departure_slot"]
    d = row["d_h3"]
    slot_str = slot.strftime("%Y-%m-%d\n%H:%M")
    slot_node_id = f"{o}|{slot_str}"

    # add destination node (layer 2)
    if d not in G:
        G.add_node(d, layer=2)
        node_labels[d] = d

    # edge slot → dest; accumulate weight if edge already exists
    if G.has_edge(slot_node_id, d):
        G[slot_node_id][d]["weight"] += row["n_trips"]
    else:
        G.add_edge(slot_node_id, d, weight=row["n_trips"])

# 4) compute layout (layers left → right)
pos = nx.multipartite_layout(G, subset_key="layer", align="vertical")

# edge widths proportional to number of trips
edge_widths = [0.5 + 0.3 * G[u][v]["weight"] for u, v in G.edges()]

plt.figure(figsize=(14, 8))
nx.draw(
    G,
    pos,
    with_labels=False,
    node_size=2000,
    node_color="lightgray",
    arrows=True,
    width=edge_widths,
)

# draw labels separately (to control text size)
nx.draw_networkx_labels(G, pos, labels=node_labels, font_size=8)

plt.title("Origin → departure slot → destination tree (thicker = more trips)")
plt.axis("off")
plt.tight_layout()
plt.show()
