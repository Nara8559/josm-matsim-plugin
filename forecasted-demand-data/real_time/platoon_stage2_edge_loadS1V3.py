from collections import defaultdict
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
SCENARIO = "S2"  # "base", "S1", "S2", "S3", "S4"

# Use your trips file here (same format as base_real_time.csv)
TRIPS_FILE = f"platoon_origin_stage1_trips_{SCENARIO}.csv"  # or "base_real_time.csv"
GRAPH_FILE = r"..\..\networks\hwaseong_drive.graphml"

VEH_CAPACITY = 8        # seats per vehicle
MIN_PLATOON_VEH = 2     # at least this many vehicles to call it a platoon
MIN_TRIPS_ON_EDGE = 2   # ignore edges with < 2 trips (no overlap)
PASSENGERS_COL = "passengers"


# -----------------------
# 1. LOAD DATA
# -----------------------
trips_path = Path(TRIPS_FILE)
graph_path = Path(GRAPH_FILE)

if not trips_path.exists():
    raise FileNotFoundError(f"Cannot find {trips_path.resolve()}")
if not graph_path.exists():
    raise FileNotFoundError(f"Cannot find {graph_path.resolve()}")

df = pd.read_csv(trips_path)

# --- passengers column: add if not present (1 passenger per row) ---
if PASSENGERS_COL not in df.columns:
    df[PASSENGERS_COL] = 1
df[PASSENGERS_COL] = df[PASSENGERS_COL].fillna(1).astype(int)

# --- build departure_slot (15-min time bin) ---
if "departure_slot" in df.columns:
    df["departure_slot"] = pd.to_datetime(df["departure_slot"])
elif "time" in df.columns:
    df["time"] = pd.to_datetime(df["time"])
    df["departure_slot"] = df["time"].dt.floor("15min")
else:
    raise ValueError("Need either 'departure_slot' or 'time' column in trips file.")

print("Loaded trips:", len(df))
print("Total passengers in input:", df[PASSENGERS_COL].sum())

print("Loading road network...")
G = nx.read_graphml(graph_path)
print("Graph nodes:", G.number_of_nodes(), "edges:", G.number_of_edges())


# -----------------------
# 2. PREP NEAREST-NODE SEARCH
# -----------------------
node_ids = []
xs = []
ys = []
for nid, data in G.nodes(data=True):
    if "x" in data and "y" in data:
        node_ids.append(nid)
        xs.append(float(data["x"]))
        ys.append(float(data["y"]))

node_ids = np.array(node_ids)
xs = np.array(xs)
ys = np.array(ys)


def find_nearest_node(lon, lat):
    """Return id of nearest graph node to (lon, lat)."""
    dx = xs - lon
    dy = ys - lat
    dist2 = dx * dx + dy * dy
    idx_min = dist2.argmin()
    return node_ids[idx_min]


def get_trip_nodes(row):
    """
    Map a trip's origin/destination coordinates to nearest graph nodes.
    Returns (origin_node, destination_node).
    """
    o_lon, o_lat = row["o_x"], row["o_y"]
    d_lon, d_lat = row["d_x"], row["d_y"]

    o_node = find_nearest_node(o_lon, o_lat)
    d_node = find_nearest_node(d_lon, d_lat)
    return o_node, d_node


def get_trip_edge_path(o_node, d_node):
    """
    Return sequence of (u, v) edges for this passenger trip
    between nodes o_node and d_node.
    """
    try:
        weight_attr = "length" if nx.get_edge_attributes(G, "length") else None
        node_path = nx.shortest_path(G, source=o_node, target=d_node, weight=weight_attr)
        edge_path = list(zip(node_path[:-1], node_path[1:]))
        return edge_path
    except Exception as e:
        print(f"Routing failed for o_node={o_node}, d_node={d_node}: {e}")
        return []


# -----------------------
# 3. BUILD PASSENGER LOAD PER EDGE & NODE / DEPARTURE SLOT
# -----------------------
edge_passenger_counts = defaultdict(int)   # (slot, u, v) -> passengers
node_board_counts = defaultdict(int)       # (slot, node) -> passengers boarding
node_alight_counts = defaultdict(int)      # (slot, node) -> passengers alighting

print("Computing edge usage and passenger load, plus node boardings/alightings...")

for _, row in df.iterrows():
    dep_slot = row["departure_slot"]
    pax = int(row[PASSENGERS_COL])

    try:
        # origin and destination nodes
        o_node, d_node = get_trip_nodes(row)

        # node-level counts
        node_board_counts[(dep_slot, o_node)] += pax
        node_alight_counts[(dep_slot, d_node)] += pax

        # edge-level counts along path
        edge_path = get_trip_edge_path(o_node, d_node)
        for (u, v) in edge_path:
            edge_passenger_counts[(dep_slot, u, v)] += pax

    except Exception as e:
        print(f"Processing failed for trip idx={row.get('idx', None)}: {e}")
        continue

print("Finished computing passenger load on edges and nodes.")


# -----------------------
# 4. CREATE DATAFRAME: EDGE OVERLAP & VEHICLE NEED
# -----------------------
records_edges = []

for (dep_slot, u, v), passenger_count in edge_passenger_counts.items():
    if passenger_count < MIN_TRIPS_ON_EDGE:
        continue

    u_data = G.nodes[u]
    v_data = G.nodes[v]

    veh_required_edge = int(np.ceil(passenger_count / VEH_CAPACITY))

    records_edges.append({
        "departure_slot": dep_slot,
        "u": u,
        "v": v,
        "u_x": float(u_data.get("x", 0.0)),
        "u_y": float(u_data.get("y", 0.0)),
        "v_x": float(v_data.get("x", 0.0)),
        "v_y": float(v_data.get("y", 0.0)),
        "passengers_on_edge": passenger_count,
        "veh_required_edge": veh_required_edge,
        "overlap_2plus_trips": passenger_count >= MIN_TRIPS_ON_EDGE,
        "need_2plus_vehicles": veh_required_edge >= MIN_PLATOON_VEH,
    })

df_edges = pd.DataFrame(records_edges)

print("\nSegments with >=2 trips on edge:", len(df_edges))
if not df_edges.empty:
    print("Passengers on edge: min =", df_edges["passengers_on_edge"].min(),
          "max =", df_edges["passengers_on_edge"].max())
    print("Vehicles required on edge: min =", df_edges["veh_required_edge"].min(),
          "max =", df_edges["veh_required_edge"].max())
    print("Segments where we *need* >=2 vehicles (9+ pax):",
          (df_edges["need_2plus_vehicles"]).sum())


# -----------------------
# 5. CREATE DATAFRAME: NODE BOARDINGS & ALIGHTINGS
# -----------------------
node_records = []
all_node_keys = set(node_board_counts.keys()) | set(node_alight_counts.keys())

for (dep_slot, node_id) in all_node_keys:
    boards = node_board_counts.get((dep_slot, node_id), 0)
    alights = node_alight_counts.get((dep_slot, node_id), 0)
    node_data = G.nodes[node_id]

    node_records.append({
        "departure_slot": dep_slot,
        "node": node_id,
        "x": float(node_data.get("x", 0.0)),
        "y": float(node_data.get("y", 0.0)),
        "boardings": boards,
        "alightings": alights,
        "net_change": boards - alights,
    })

df_nodes = pd.DataFrame(node_records)

print("\nNodes with any boardings/alightings:", len(df_nodes))
if not df_nodes.empty:
    print("Boardings per node: min =", df_nodes["boardings"].min(),
          "max =", df_nodes["boardings"].max())
    print("Alightings per node: min =", df_nodes["alightings"].min(),
          "max =", df_nodes["alightings"].max())

print("Total boardings counted:", df_nodes["boardings"].sum())
print("Total alightings counted:", df_nodes["alightings"].sum())


# -----------------------
# 6. SAVE RESULTS
# -----------------------
edges_out = f"platoon_segments_stage2_edge_load_{SCENARIO}.csv"
nodes_out = f"platoon_stage2_node_board_alight_{SCENARIO}.csv"

df_edges.to_csv(edges_out, index=False)
df_nodes.to_csv(nodes_out, index=False)

print("\nSaved:")
print(f" - {edges_out}")
print("   Each row = road segment in a 15-min slot with:")
print("     * passengers_on_edge = overlapping passengers")
print("     * veh_required_edge  = ceil(passengers_on_edge / VEH_CAPACITY)")
print("     * need_2plus_vehicles = True when veh_required_edge >=", MIN_PLATOON_VEH)

print(f" - {nodes_out}")
print("   Each row = node in a 15-min slot with:")
print("     * boardings   = passengers getting ON at this node")
print("     * alightings  = passengers getting OFF at this node")
print("     * net_change  = boardings - alightings")
