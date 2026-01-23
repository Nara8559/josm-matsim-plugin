import pandas as pd
import networkx as nx
import folium

# ---------- FILE NAMES (must be in same folder as this script) ----------
CANDIDATE_CSV = "hwaseong_candidate_stops.csv"
DRIVE_GRAPHML = "hwaseong_drive.graphml"
WALK_GRAPHML = "hwaseong_walk.graphml"
GEPHI_FILE = "drve network.gephi"   # exact name you gave


# ---------- 1. LOAD CANDIDATE STOPS ----------
# Assumes columns:
#   x = longitude, y = latitude
candidates = pd.read_csv(CANDIDATE_CSV)

# Make sure x, y are numeric
candidates["x"] = candidates["x"].astype(float)
candidates["y"] = candidates["y"].astype(float)

# ---------- 2. LOAD NETWORKS ----------
print("Loading drive network...")
G_drive = nx.read_graphml(DRIVE_GRAPHML)

print("Loading walk network...")
G_walk = nx.read_graphml(WALK_GRAPHML)

# Try to load the Gephi network (as GEXF). If it fails, just skip it.
try:
    print("Loading Gephi network...")
    G_gephi = nx.read_gexf(GEPHI_FILE)
except Exception as e:
    print("WARNING: Could not read Gephi file:", e)
    G_gephi = None


# ---------- 3. CREATE BASE MAP ----------
# Center map on the mean of candidate stop coordinates
center_lat = candidates["y"].mean()
center_lon = candidates["x"].mean()

m = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=13,
    tiles="OpenStreetMap"
)


# ---------- 4. HELPER: DRAW A NETWORK ON THE MAP ----------
def add_graph_edges_to_map(G, parent_layer, **style):
    """
    Draw each edge of graph G as a straight line between node coordinates.
    Assumes node attributes 'x' (lon) and 'y' (lat).
    """
    if G is None:
        return

    for u, v in G.edges():
        try:
            y1 = float(G.nodes[u]["y"])
            x1 = float(G.nodes[u]["x"])
            y2 = float(G.nodes[v]["y"])
            x2 = float(G.nodes[v]["x"])
        except KeyError:
            # Skip edges if nodes don't have x/y
            continue

        folium.PolyLine(
            locations=[(y1, x1), (y2, x2)],
            **style
        ).add_to(parent_layer)


# ---------- 5. ADD DRIVE NETWORK ----------
drive_layer = folium.FeatureGroup(name="Drive network")
add_graph_edges_to_map(
    G_drive,
    drive_layer,
    weight=2,
    opacity=0.6,
)
drive_layer.add_to(m)


# ---------- 6. ADD WALK NETWORK ----------
walk_layer = folium.FeatureGroup(name="Walk network")
add_graph_edges_to_map(
    G_walk,
    walk_layer,
    weight=1,
    opacity=0.4,
)
walk_layer.add_to(m)


# ---------- 7. ADD GEPHI NETWORK (IF LOADED) ----------
if G_gephi is not None:
    gephi_layer = folium.FeatureGroup(name="Gephi network")
    add_graph_edges_to_map(
        G_gephi,
        gephi_layer,
        weight=1.5,
        opacity=0.5,
    )
    gephi_layer.add_to(m)


# ---------- 8. ADD CANDIDATE STOPS AS BULLET POINTS ----------
stops_layer = folium.FeatureGroup(name="Candidate stops")

for _, row in candidates.iterrows():
    lat = float(row["y"])
    lon = float(row["x"])

    # Popup: show all columns for this row
    popup_html = "<br>".join(
        f"<b>{col}</b>: {row[col]}" for col in candidates.columns
    )

    # Small circle marker = bullet point
    folium.CircleMarker(
        location=[lat, lon],
        radius=4,          # bullet size
        weight=1,
        color="black",
        fill=True,
        fill_opacity=0.9,
        popup=folium.Popup(popup_html, max_width=300),
    ).add_to(stops_layer)

stops_layer.add_to(m)


# ---------- 9. LAYER CONTROL + SAVE ----------
folium.LayerControl().add_to(m)

output_html = "hwaseong_full_network_and_candidates_map.html"
m.save(output_html)
print(f"Saved interactive map to: {output_html}")
print("Open that file in your web browser to view the map.")
