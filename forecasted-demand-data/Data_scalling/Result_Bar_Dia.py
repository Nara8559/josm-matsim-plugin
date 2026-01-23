# ================================
# VISUALIZATIONS FOR PLATOON OD
# ================================

import pandas as pd
import matplotlib.pyplot as plt
import networkx as nx

# ------------- SETTINGS -------------
SCENARIO = "S4"  # "base", "S1", "S2", "S3", "S4"

INPUT_FILE = f"platoon_origin_stage1_trips_7.5min_{SCENARIO}.csv"

# how many origins to show in the tree diagram (to keep it readable)
N_ORIGS_FOR_TREE = 5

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
# 1) BAR CHART: departure_slot (x) vs. origin o_h3
#    (stacked bars: color = origin, height = # trips)
# =====================================================

# aggregate trips per (departure_slot, origin)
agg = (
    df.groupby(["departure_slot", "o_h3"])
      .size()
      .reset_index(name="n_trips")
)

# stringify departure_slot for nicer x-axis labels
agg["slot_label"] = agg["departure_slot"].dt.strftime("%Y-%m-%d %H:%M")

# pivot to wide format: index = slot, columns = origins, values = trip counts
pivot = agg.pivot(index="slot_label", columns="o_h3", values="n_trips").fillna(0)

# make stacked bar chart
plt.figure(figsize=(14, 6))
pivot.plot(kind="bar", stacked=True, ax=plt.gca())

plt.xlabel("Departure slot")
plt.ylabel("Number of trips")
plt.title("Trips per departure slot and origin hex (o_h3)")
plt.xticks(rotation=45, ha="right")
plt.tight_layout()
plt.show()

# =====================================================
# 2) TREE DIAGRAM: o_h3 → d_h3, edges labeled by slots
# =====================================================

# pick top N origins by total number of trips
top_origs = df["o_h3"].value_counts().head(N_ORIGS_FOR_TREE).index
sub = df[df["o_h3"].isin(top_origs)].copy()

# for each (origin, destination) pair, collect unique departure slots
edges = (
    sub.groupby(["o_h3", "d_h3"])["departure_slot"]
       .apply(lambda x: ",\n".join(sorted(x.dt.strftime("%Y-%m-%d %H:%M").unique())))
       .reset_index(name="slots_label")
)

# build a directed graph
G = nx.DiGraph()
edge_labels = {}

for _, row in edges.iterrows():
    o = row["o_h3"]
    d = row["d_h3"]
    G.add_edge(o, d)
    edge_labels[(o, d)] = row["slots_label"]

# lay out: origins on the left (x=0), destinations on the right (x=1)
orig_nodes = list(top_origs)
dest_nodes = list(set(edges["d_h3"]) - set(orig_nodes))

pos = {}
pos.update((n, (0, i)) for i, n in enumerate(orig_nodes))
pos.update((n, (1, i)) for i, n in enumerate(dest_nodes))

plt.figure(figsize=(12, 8))
nx.draw(
    G,
    pos,
    with_labels=True,
    node_size=1600,
    node_color="lightgray",
    arrows=True,
    font_size=8,
)
nx.draw_networkx_edge_labels(G, pos, edge_labels=edge_labels, font_size=7)

plt.title("Origin–Destination tree with departure slots")
plt.axis("off")
plt.tight_layout()
plt.show()
