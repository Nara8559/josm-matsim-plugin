from pathlib import Path
from math import radians, sin, cos, asin, sqrt

import folium
import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
SCENARIO = "S4"  # "base", "S1", "S2", "S3", "S4"
CSV_FILE = f"platoon_segments_stage2_edge_load_{SCENARIO}.csv"
OUTPUT_HTML = f"platoon_segments_{SCENARIO}_with_neighbors.html"

# node you care about
TARGET_NODE_ID = "8930e039d57ffff"
# distance threshold in meters
DIST_THRESHOLD_M = 500.0

# -----------------------
# 1. LOAD DATA
# -----------------------
csv_path = Path(CSV_FILE)
if not csv_path.exists():
    raise FileNotFoundError(f"Cannot find {csv_path.resolve()}")

df = pd.read_csv(csv_path)

required_cols = {
    "u", "u_x", "u_y",
    "v", "v_x", "v_y",
    "passengers_on_edge",
    "veh_required_edge",
    "departure_slot",
}
missing = required_cols - set(df.columns)
if missing:
    raise ValueError(f"Missing columns in CSV: {missing}")

df["departure_slot"] = pd.to_datetime(df["departure_slot"])

print(f"Loaded {len(df)} segments for scenario {SCENARIO}")
if df.empty:
    raise ValueError("No segments to plot – check your CSV or filters.")

# -----------------------
# 2. DISTANCE FUNCTION (HAVERSINE)
# -----------------------
def haversine(lat1, lon1, lat2, lon2):
    """
    Great-circle distance between two points (decimal degrees).
    Returns meters.
    """
    R = 6371000.0  # Earth radius in meters

    phi1 = radians(lat1)
    phi2 = radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)

    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    c = 2 * asin(sqrt(a))
    return R * c

# -----------------------
# 3. COMPUTE EDGE LENGTHS
# -----------------------
df["edge_length_m"] = df.apply(
    lambda r: haversine(r["u_y"], r["u_x"], r["v_y"], r["v_x"]),
    axis=1,
)

print("Example edge lengths:")
print(df[["u", "v", "edge_length_m"]].head())

# -----------------------
# 4. BUILD UNIQUE NODE TABLE
# -----------------------
# make sure node IDs are treated as strings
df["u_str"] = df["u"].astype(str)
df["v_str"] = df["v"].astype(str)

nodes_u = df[["u_str", "u_x", "u_y"]].rename(
    columns={"u_str": "node_id", "u_x": "lon", "u_y": "lat"}
)
nodes_v = df[["v_str", "v_x", "v_y"]].rename(
    columns={"v_str": "node_id", "v_x": "lon", "v_y": "lat"}
)

nodes = pd.concat([nodes_u, nodes_v]).drop_duplicates("node_id").set_index("node_id")
print(f"Total unique nodes: {len(nodes)}")

# -----------------------
# 5. FIND NEIGHBORS WITHIN 500m
# -----------------------
def neighbors_within(node_id: str, max_dist_m: float) -> pd.DataFrame:
    """
    Return a DataFrame of nodes within max_dist_m of node_id,
    sorted by distance (excluding the node itself).
    """
    node_id = str(node_id)

    if node_id not in nodes.index:
        raise ValueError(f"Node {node_id} not found in node table")

    base = nodes.loc[node_id]
    base_lat, base_lon = base["lat"], base["lon"]

    # compute distance to all nodes
    all_nodes = nodes.copy()
    all_nodes["distance_m"] = all_nodes.apply(
        lambda r: haversine(base_lat, base_lon, r["lat"], r["lon"]), axis=1
    )

    # filter and sort
    result = (
        all_nodes
        .query("distance_m > 0")  # drop the node itself
        .query("distance_m <= @max_dist_m")
        .sort_values("distance_m")
        .reset_index()
    )

    return result

nearby = neighbors_within(TARGET_NODE_ID, DIST_THRESHOLD_M)

print(f"\nNodes within {DIST_THRESHOLD_M:.0f} m of node {TARGET_NODE_ID}:")
if nearby.empty:
    print("  (none)")
else:
    for _, row in nearby.iterrows():
        print(f"  {row['node_id']}  ->  {row['distance_m']:.1f} m")

# -----------------------
# 6. CREATE MAP WITH TARGET + NEIGHBORS
# -----------------------
center_lat = (df["u_y"].mean() + df["v_y"].mean()) / 2
center_lon = (df["u_x"].mean() + df["v_x"].mean()) / 2

m = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=13,
    tiles="OpenStreetMap",
)

# draw edges
for _, row in df.iterrows():
    lat1, lon1 = row["u_y"], row["u_x"]
    lat2, lon2 = row["v_y"], row["v_x"]

    pax = int(row["passengers_on_edge"])

    if pax < 2:
        color = "black"
    elif 2 <= pax <= 8:
        color = "blue"
    else:
        color = "red"

    weight = 1 + pax * 0.6

    tooltip = (
        f"Slot: {row['departure_slot']}<br>"
        f"Passengers on edge: {pax}<br>"
        f"Vehicles required (cap=8): {int(row['veh_required_edge'])}<br>"
        f"u: {row['u']} → v: {row['v']}<br>"
        f"Edge length: {row['edge_length_m']:.1f} m"
    )

    folium.PolyLine(
        locations=[(lat1, lon1), (lat2, lon2)],
        weight=weight,
        opacity=0.7,
        color=color,
        tooltip=tooltip,
    ).add_to(m)

# target node marker
t_lat, t_lon = nodes.loc[str(TARGET_NODE_ID)][["lat", "lon"]]

folium.CircleMarker(
    location=[t_lat, t_lon],
    radius=10,
    color="red",
    fill=True,
    fill_opacity=1.0,
    tooltip=f"TARGET node: {TARGET_NODE_ID}",
).add_to(m)

# 500 m radius circle
folium.Circle(
    location=[t_lat, t_lon],
    radius=DIST_THRESHOLD_M,  # meters
    color="red",
    fill=False,
).add_to(m)

# neighbor markers
for _, row in nearby.iterrows():
    nid = row["node_id"]
    lat, lon = row["lat"], row["lon"]
    dist = row["distance_m"]

    folium.CircleMarker(
        location=[lat, lon],
        radius=7,
        color="green",
        fill=True,
        fill_opacity=1.0,
        tooltip=f"{nid} ({dist:.1f} m)",
    ).add_to(m)

    folium.Marker(
        location=[lat, lon],
        z_index_offset=1000,
        icon=folium.DivIcon(
            html=f"""
            <div style="
                font-size: 11px;
                font-weight: bold;
                color: black;
                white-space: nowrap;
                background-color: rgba(255,255,255,0.85);
                padding: 2px 4px;
                border-radius: 3px;
                border: 1px solid #333;
            ">
                {nid}
            </div>
            """
        ),
    ).add_to(m)

# -----------------------
# 7. SAVE MAP
# -----------------------
m.save(OUTPUT_HTML)
print(f"\nMap saved to {OUTPUT_HTML}")
print("Open this file in your browser to see the target node (red),")
print("its 500 m circle, and nearby nodes (green).")
