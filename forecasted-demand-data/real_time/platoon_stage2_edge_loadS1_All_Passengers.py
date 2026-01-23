# it should not be use because it will consider all passengers on the edge all time so the OD on the route would be wrong if we plot it
from collections import defaultdict
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
SCENARIO = "base"  # "base", "S1", "S2", "S3", "S4"

TRIPS_FILE = f"platoon_origin_stage1_trips_{SCENARIO}_all_Passenger.csv"
GRAPH_FILE = r"..\..\networks\hwaseong_drive.graphml"
VEH_CAPACITY = 8
MIN_PLATOON_VEH = 2
MIN_TRIPS_ON_EDGE = 2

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
df["departure_slot"] = pd.to_datetime(df["departure_slot"])

print("Loaded trips in origin-based platoon groups:", len(df))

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
    dx = xs - lon
    dy = ys - lat
    dist2 = dx * dx + dy * dy
    idx_min = dist2.argmin()
    return node_ids[idx_min]

# -----------------------
# 3. FUNCTION: GET EDGE PATH FOR ONE PASSENGER TRIP
# -----------------------
def get_trip_edge_path(row):
    """Return sequence of (u,v) edges for this passenger trip."""
    o_lon, o_lat = row["o_x"], row["o_y"]
    d_lon, d_lat = row["d_x"], row["d_y"]

    try:
        o_node = find_nearest_node(o_lon, o_lat)
        d_node = find_nearest_node(d_lon, d_lat)

        weight_attr = "length" if nx.get_edge_attributes(G, "length") else None
        node_path = nx.shortest_path(G, source=o_node, target=d_node, weight=weight_attr)
        edge_path = list(zip(node_path[:-1], node_path[1:]))
        return edge_path
    except Exception as e:
        print(f"Routing failed for trip idx={row.get('idx', None)}: {e}")
        return []

# -----------------------
# 4. BUILD PASSENGER LOAD PER EDGE & DEPARTURE SLOT
# -----------------------
# key: (departure_slot, edge_u, edge_v)
edge_passenger_counts = defaultdict(int)

print("Computing edge usage and passenger load...")

for _, row in df.iterrows():
    dep_slot = row["departure_slot"]
    edge_path = get_trip_edge_path(row)  # each trip contributes 1 passenger per edge

    for (u, v) in edge_path:
        edge_passenger_counts[(dep_slot, u, v)] += 1

print("Finished computing passenger load on edges.")

# -----------------------
# 5. CREATE DATAFRAME WITH OVERLAP & VEHICLE NEED
# -----------------------
records = []
for (dep_slot, u, v), passenger_count in edge_passenger_counts.items():
    # ignore edges used by only 1 trip – no overlap, no platoon
    if passenger_count < MIN_TRIPS_ON_EDGE:
        continue

    u_data = G.nodes[u]
    v_data = G.nodes[v]

    # how many vehicles are needed given capacity 8?
    veh_required_edge = int(np.ceil(passenger_count / VEH_CAPACITY))

    records.append({
        "departure_slot": dep_slot,
        "u": u,
        "v": v,
        "u_x": float(u_data.get("x", 0.0)),
        "u_y": float(u_data.get("y", 0.0)),
        "v_x": float(v_data.get("x", 0.0)),
        "v_y": float(v_data.get("y", 0.0)),
        "passengers_on_edge": passenger_count,
        "veh_required_edge": veh_required_edge,
        # flags:
        "overlap_2plus_trips": passenger_count >= MIN_TRIPS_ON_EDGE,
        "need_2plus_vehicles": veh_required_edge >= MIN_PLATOON_VEH,
    })

df_edges = pd.DataFrame(records)

print("\nSegments with >=2 trips on edge:", len(df_edges))
if not df_edges.empty:
    print("Passengers on edge: min =", df_edges["passengers_on_edge"].min(),
          "max =", df_edges["passengers_on_edge"].max())
    print("Vehicles required on edge: min =", df_edges["veh_required_edge"].min(),
          "max =", df_edges["veh_required_edge"].max())
    print("Segments where we *need* >=2 vehicles (9+ pax):",
          (df_edges["need_2plus_vehicles"]).sum())

# -----------------------
# 6. SAVE RESULTS
# -----------------------
df_edges.to_csv(f"platoon_segments_stage2_edge_load_all_people_{SCENARIO}.csv", index=False)
print("\nSaved:")
print(f" - platoon_segments_stage2_edge_load__all_people_{SCENARIO}.csv")
print("   Each row = road segment in a 15-min slot with:")
print("     * passengers_on_edge = overlapping trips")
print("     * veh_required_edge  = ceil(passengers_on_edge / 8)")
print("     * need_2plus_vehicles = True when passengers_on_edge >= 9")
