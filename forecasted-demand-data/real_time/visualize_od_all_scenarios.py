from pathlib import Path

import folium
import networkx as nx
import pandas as pd

# -----------------------
# PATHS / PARAMETERS
# -----------------------
# script is assumed to be in: .../forecasted-demand-data/real_time/
GRAPH_FILE = r"..\..\networks\hwaseong_drive.graphml"

SCENARIOS = ["S3"]  # use base_real_time.csv, S1_real_time.csv, etc.
OUTPUT_HTML = "network_od_all_scenarios.html"

# -----------------------
# 1. LOAD ROAD NETWORK
# -----------------------
graph_path = Path(GRAPH_FILE)
if not graph_path.exists():
    raise FileNotFoundError(f"Cannot find {graph_path.resolve()}")

print("Loading road network...")
G = nx.read_graphml(graph_path)
print("Graph nodes:", G.number_of_nodes(), "edges:", G.number_of_edges())

# get center of graph for map
xs = [float(d["x"]) for _, d in G.nodes(data=True) if "x" in d]
ys = [float(d["y"]) for _, d in G.nodes(data=True) if "y" in d]
center_lon = sum(xs) / len(xs)
center_lat = sum(ys) / len(ys)

# -----------------------
# 2. CREATE BASE MAP
# -----------------------
m = folium.Map(location=[center_lat, center_lon], zoom_start=13, tiles="OpenStreetMap")

# -----------------------
# 3. ADD ROAD NETWORK IN BLACK
# -----------------------
print("Drawing road network (black)...")

for u, v in G.edges():
    u_data = G.nodes[u]
    v_data = G.nodes[v]
    if "x" not in u_data or "y" not in u_data or "x" not in v_data or "y" not in v_data:
        continue

    lat1, lon1 = float(u_data["y"]), float(u_data["x"])
    lat2, lon2 = float(v_data["y"]), float(v_data["x"])

    folium.PolyLine(
        locations=[(lat1, lon1), (lat2, lon2)],
        color="black",
        weight=1,
        opacity=0.5,
    ).add_to(m)

# -----------------------
# 4. ADD OD LINES (BLUE) FOR EACH SCENARIO
# -----------------------
for scenario in SCENARIOS:
    if scenario == "base":
        csv_name = "base_real_time.csv"
    else:
        csv_name = f"{scenario}_real_time.csv"

    csv_path = Path(csv_name)
    if not csv_path.exists():
        print(f"WARNING: cannot find {csv_path.resolve()}, skipping scenario {scenario}")
        continue

    print(f"Loading OD data for scenario {scenario} from {csv_name}...")
    df = pd.read_csv(csv_path)

    # make sure columns exist
    required_cols = {"o_x", "o_y", "d_x", "d_y"}
    if not required_cols.issubset(df.columns):
        raise ValueError(f"{csv_name} is missing one of {required_cols}")

    # feature group so you can toggle each scenario on/off
    fg = folium.FeatureGroup(name=f"OD {scenario}")

    # draw straight OD lines (origin -> destination) in blue
    # (if it becomes too heavy, you can sample rows here)
    for _, row in df.iterrows():
        o_lon, o_lat = row["o_x"], row["o_y"]
        d_lon, d_lat = row["d_x"], row["d_y"]

        folium.PolyLine(
            locations=[(o_y := o_lat, o_x := o_lon), (d_y := d_lat, d_x := d_lon)],
            color="blue",
            weight=1,
            opacity=0.3,
        ).add_to(fg)

    fg.add_to(m)
    print(f"Added OD layer for scenario {scenario}.")

# -----------------------
# 5. LAYER CONTROL + SAVE
# -----------------------
folium.LayerControl().add_to(m)

m.save(OUTPUT_HTML)
print(f"\nMap saved to {OUTPUT_HTML}")
print("Open this file in your browser. Use the layer control (top-right) to toggle scenarios.")
