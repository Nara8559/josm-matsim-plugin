from pathlib import Path

import folium
import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
TIme = "7_15pm"  # "7_15am", "7_30am", "7_45am",  "8_15am", "10_00am", "10_15am", "12_30pm", "3_15pm", "3_30pm", "3_45pm","5_15pm", "5_30pm", "6_00pm", "6_30pm"
CSV_FILE = f"stage_2_{TIme}.csv"
OUTPUT_HTML = f"platoon_segments_{TIme}.html"

# -----------------------
# 1. LOAD DATA
# -----------------------
csv_path = Path(CSV_FILE)
if not csv_path.exists():
    raise FileNotFoundError(f"Cannot find {csv_path.resolve()}")

df = pd.read_csv(csv_path)

# If departure_slot is needed later:
df["departure_slot"] = pd.to_datetime(df["departure_slot"])

print(f"Loaded {len(df)} segments for TIme {TIme}")

if df.empty:
    raise ValueError("No segments to plot – check your CSV or filters.")

# -----------------------
# 2. CREATE BASE MAP
# -----------------------
# center map on average of all node coordinates
center_lat = (df["u_y"].mean() + df["v_y"].mean()) / 2
center_lon = (df["u_x"].mean() + df["v_x"].mean()) / 2

m = folium.Map(location=[center_lat, center_lon], zoom_start=13, tiles="OpenStreetMap")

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

    # thicker lines if more passengers
    weight = 1 + pax * 0.6  # feel free to tweak

    # -----------------------
    # COLOR LOGIC (UPDATED)
    # -----------------------
    if pax < 2:
        # Blue: <2 passengers (light overlap)
        color = "dark black"
    elif 2 <= pax <= 8:
        # Yellow: 2–8 passengers (moderate overlap)
        color = "blue"
    else:
        # Red: >8 passengers (strong platoon candidate, needs 2+ vehicles)
        color = "red"

    tooltip = (
        f"u:{row['u']} <br>"
        f"v:{row['v']} <br>"
        f"u_x: ({row['u_x']} )<br>"
        f"u_y: ({row['u_y']} )<br>"
        f"v_x: ({row['v_x']} )<br>"
        f"v_y: ({row['v_y']} )<br>"
        f"Slot: {row['departure_slot']}<br>"
        f"Passengers on edge: {pax}<br>"
        f"Vehicles required (cap=8): {veh}<br>"
        f"Need >=2 vehicles? {strong}"
    )

    folium.PolyLine(
        locations=[(lat1, lon1), (lat2, lon2)],
        weight=weight,
        opacity=0.7,
        color=color,
        tooltip=tooltip,
    ).add_to(m)

# -----------------------
# 4. SAVE MAP
# -----------------------
m.save(OUTPUT_HTML)
print(f"Map saved to {OUTPUT_HTML}")
print("Open this file in your browser to explore the platooning segments.")
