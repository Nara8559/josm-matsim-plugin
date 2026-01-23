from pathlib import Path

import folium
import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
SCENARIO = "S4"  # "base", "S1", "S2", "S3", "S4"
CSV_FILE = f"platoon_segments_stage2_edge_load_10min_{SCENARIO}.csv"
OUTPUT_HTML = f"platoon_segments_10min_{SCENARIO}_with_nodes.html"

# Node IDs you want to highlight & label
NODE_IDS_TO_LABEL = [
    "8930e039d57ffff",
    # add ~10 more node IDs here:
    # "8930e039d57fffe",
    # "8930e039d57fffd",
    # ...
]

# -----------------------
# 1. LOAD DATA
# -----------------------
csv_path = Path(CSV_FILE)
if not csv_path.exists():
    raise FileNotFoundError(f"Cannot find {csv_path.resolve()}")

df = pd.read_csv(csv_path)

# Make sure these columns exist (adjust if your CSV is different)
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
# 2. CREATE BASE MAP
# -----------------------
center_lat = (df["u_y"].mean() + df["v_y"].mean()) / 2
center_lon = (df["u_x"].mean() + df["v_x"].mean()) / 2

m = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=13,
    tiles="OpenStreetMap",
)

# -----------------------
# 3. DRAW SEGMENTS
# -----------------------
for _, row in df.iterrows():
    lat1, lon1 = row["u_y"], row["u_x"]
    lat2, lon2 = row["v_y"], row["v_x"]

    pax = int(row["passengers_on_edge"])
    veh = int(row["veh_required_edge"])

    # strong platoon candidate: >8 passengers (needs >=2 vehicles with cap=8)
    strong = pax > 8

    # line width based on passengers
    weight = 1 + pax * 0.6

    # COLOR LOGIC
    if pax < 2:
        color = "black"     # <2 passengers
    elif 2 <= pax <= 8:
        color = "blue"      # 2–8 passengers
    else:
        color = "red"       # >8 passengers (strong candidate)

    tooltip = (
        f"Slot: {row['departure_slot']}<br>"
        f"Passengers on edge: {pax}<br>"
        f"Vehicles required (cap=8): {veh}<br>"
        f"Need >=2 vehicles? {strong}<br>"
        f"u: {row['u']} → v: {row['v']}"
    )

    folium.PolyLine(
        locations=[(lat1, lon1), (lat2, lon2)],
        weight=weight,
        opacity=0.7,
        color=color,
        tooltip=tooltip,
    ).add_to(m)

# -----------------------
# 3.5 BUILD NODE COORDINATE LOOKUP
# -----------------------
# Convert node IDs to string once
df["u_str"] = df["u"].astype(str)
df["v_str"] = df["v"].astype(str)

node_coords = {}  # node_id (str) -> (lat, lon)

for _, row in df.iterrows():
    node_coords.setdefault(row["u_str"], (row["u_y"], row["u_x"]))
    node_coords.setdefault(row["v_str"], (row["v_y"], row["v_x"]))

# -----------------------
# 3.6 ADD NODE LABELS
# -----------------------
for node_id in NODE_IDS_TO_LABEL:
    node_id_str = str(node_id)

    if node_id_str not in node_coords:
        print(f"[WARN] node {node_id_str} not found in CSV")
        continue

    lat, lon = node_coords[node_id_str]

    # Big circle marking the node
    folium.CircleMarker(
        location=[lat, lon],
        radius=10,
        color="green",
        fill=True,
        fill_opacity=1.0,
        tooltip=f"node: {node_id_str}",
    ).add_to(m)

    # Always-visible text label
    folium.Marker(
        location=[lat, lon],
        z_index_offset=1000,  # keep above lines
        icon=folium.DivIcon(
            html=f"""
            <div style="
                font-size: 12px;
                font-weight: bold;
                color: black;
                white-space: nowrap;
                background-color: rgba(255,255,255,0.85);
                padding: 2px 4px;
                border-radius: 3px;
                border: 1px solid #333;
            ">
                {node_id_str}
            </div>
            """
        ),
    ).add_to(m)

# -----------------------
# 4. SAVE MAP
# -----------------------
m.save(OUTPUT_HTML)
print(f"Map saved to {OUTPUT_HTML}")
print("Open this file in your browser to explore the platooning segments and node labels.")
