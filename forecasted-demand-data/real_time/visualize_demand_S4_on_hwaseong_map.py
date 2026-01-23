"""
visualize_demand_S4_on_hwaseong_map.py

Usage:
 - By default this script loads the S4 demand CSV and hwaseong network graph and creates an HTML map file
   that overlays the network and draws a CircleMarker for each origin aggregated by number of trips.

 - Example (run from the `forecasted-demand-data/real_time/` folder):
   python visualize_demand_S4_on_hwaseong_map.py --scenario S4 --mode origins --out S4_demand_on_hwaseong_map.html

Notes:
 - The script expects the S4 demand file to be located in `../../networks/{SCENARIO}_real_time.csv` by default.
 - The network graph file is `../../networks/hwaseong_drive.graphml` by default; that file is drawn as a base layer.
 - If `o_x/o_y` coordinates are missing, the script will attempt `o_lon/o_lat` or `origin_x/origin_y`.

"""

import argparse
from pathlib import Path
import math
import sys

import pandas as pd
import folium
import networkx as nx

# ----------------------------------
# PARAMETERS and helpers
# ----------------------------------

def make_arg_parser():
    p = argparse.ArgumentParser(
        description="Plot S4 demand as circle markers on the Hwaseong network map"
    )
    p.add_argument("--scenario", default="S4", help="Scenario (eg 'S4')")
    p.add_argument("--csv", default=None, help="Path to scenario CSV file (overrides default)")
    p.add_argument("--graph", default=None, help="Path to network graph (.graphml) (overrides default)")
    p.add_argument("--out", default=None, help="Output HTML file name")
    p.add_argument("--mode", choices=["origins", "destinations", "both"], default="origins",
                   help="Which points to plot: origins or destinations (or both)")
    p.add_argument("--top", type=int, default=0, help="If > 0, only show the top-N locations by demand")
    return p


# color selection by count
def color_for_count(count):
    if count >= 9:
        return "#d73027"  # red
    if count >= 2:
        return "#fee08b"  # yellowish
    return "#4575b4"      # blue


def radius_for_count(count, scale=3):
    # radius in pixels for folium CircleMarker; grow slowly with count
    return max(3, int(min(60, scale * math.sqrt(count))))


# ----------------------------------
# MAIN
# ----------------------------------

def main(argv=None):
    parser = make_arg_parser()
    args = parser.parse_args(argv)

    SCENARIO = args.scenario

    # sensible defaults for file locations relative to this script file, but can be overridden
    script_folder = Path(__file__).resolve().parent
    default_csv = script_folder.joinpath("..", "..", "networks", f"{SCENARIO}_real_time.csv").resolve()
    default_graph = script_folder.joinpath("..", "..", "networks", "hwaseong_drive.graphml").resolve()

    csv_path = Path(args.csv).resolve() if args.csv else default_csv
    graph_path = Path(args.graph).resolve() if args.graph else default_graph
    output_html = args.out if args.out else f"{SCENARIO}_demand_on_hwaseong_map.html"

    # -------------------- read CSV
    if not csv_path.exists():
        print(f"ERROR: Cannot find CSV at {csv_path}")
        sys.exit(1)

    print(f"Loading demand CSV: {csv_path}")
    df = pd.read_csv(csv_path)

    # try to detect coordinate column names for origins/destinations
    origin_x_col = None
    origin_y_col = None
    for x_cands, y_cands in [(["o_x", "o_lon", "origin_x"], ["o_y", "o_lat", "origin_y"])]:
        for x in x_cands:
            for y in y_cands:
                if x in df.columns and y in df.columns:
                    origin_x_col = x
                    origin_y_col = y
                    break
            if origin_x_col:
                break
        if origin_x_col:
            break

    dest_x_col = None
    dest_y_col = None
    for x_cands, y_cands in [(["d_x", "d_lon", "dest_x"], ["d_y", "d_lat", "dest_y"])]:
        for x in x_cands:
            for y in y_cands:
                if x in df.columns and y in df.columns:
                    dest_x_col = x
                    dest_y_col = y
                    break
            if dest_x_col:
                break
        if dest_x_col:
            break

    if args.mode in ("origins", "both") and not origin_x_col:
        print("ERROR: Could not find origin coordinate columns; need `o_x`/`o_y` or similar")
        sys.exit(1)
    if args.mode in ("destinations", "both") and not dest_x_col:
        print("ERROR: Could not find destination coordinate columns; need `d_x`/`d_y` or similar")
        sys.exit(1)

    # -------------------- aggregate counts per location
    points = []  # list of dicts: {lat, lon, count, label}

    if args.mode in ("origins", "both"):
        # group by origin coordinates (count trips per origin)
        g = df.loc[:, [origin_x_col, origin_y_col]].dropna()
        g = g.groupby([origin_x_col, origin_y_col]).size().reset_index(name="n_trips")
        for _, row in g.iterrows():
            points.append({
                "lon": float(row[origin_x_col]),
                "lat": float(row[origin_y_col]),
                "count": int(row["n_trips"]),
                "label": "origin",
            })

    if args.mode in ("destinations", "both"):
        g = df.loc[:, [dest_x_col, dest_y_col]].dropna()
        g = g.groupby([dest_x_col, dest_y_col]).size().reset_index(name="n_trips")
        for _, row in g.iterrows():
            points.append({
                "lon": float(row[dest_x_col]),
                "lat": float(row[dest_y_col]),
                "count": int(row["n_trips"]),
                "label": "destination",
            })

    if len(points) == 0:
        print("No points to plot after aggregation; exiting.")
        sys.exit(1)

    # optional top-N to keep map readable
    if args.top > 0 and args.top < len(points):
        points = sorted(points, key=lambda p: p["count"], reverse=True)[: args.top]

    # -------------------- network base map
    # read graph to draw the streets as background; fall back to centering on points if graph missing
    if graph_path.exists():
        try:
            G = nx.read_graphml(str(graph_path))
            node_coords = []
            for nid, data in G.nodes(data=True):
                if "x" in data and "y" in data:
                    node_coords.append((float(data["y"]) if data.get("y") is not None else float(data.get("lat", 0.0)),
                                         float(data["x"])) if False else (float(data["y"]), float(data["x"])))
            # compute center
            if node_coords:
                xs = [c[1] for c in node_coords]
                ys = [c[0] for c in node_coords]
                center_lat = sum(ys) / len(ys)
                center_lon = sum(xs) / len(xs)
            else:
                center_lat = sum([p["lat"] for p in points]) / len(points)
                center_lon = sum([p["lon"] for p in points]) / len(points)
        except Exception as e:
            print(f"Failed to load graph: {e}; centering on demand points.")
            center_lat = sum([p["lat"] for p in points]) / len(points)
            center_lon = sum([p["lon"] for p in points]) / len(points)
    else:
        print(f"Warning: graph file not found at {graph_path}. Building map without network background.")
        center_lat = sum([p["lat"] for p in points]) / len(points)
        center_lon = sum([p["lon"] for p in points]) / len(points)

    # build the folium map
    m = folium.Map(location=[center_lat, center_lon], zoom_start=13)

    # draw network edges if available
    if graph_path.exists():
        try:
            # draw edges in subdued color
            for u, v, data in G.edges(data=True):
                udata = G.nodes[u]
                vdata = G.nodes[v]
                if "x" in udata and "y" in udata and "x" in vdata and "y" in vdata:
                    lat1 = float(udata["y"])
                    lon1 = float(udata["x"])
                    lat2 = float(vdata["y"])
                    lon2 = float(vdata["x"])
                    folium.PolyLine(locations=[(lat1, lon1), (lat2, lon2)],
                                    color="#888888", weight=1, opacity=0.6).add_to(m)
        except Exception as e:
            print(f"Network draw failed: {e}")

    # add points layer
    demand_layer = folium.FeatureGroup(name=f"{SCENARIO} demand ({args.mode})", show=True)

    for pt in points:
        count = pt["count"]
        color = color_for_count(count)
        radius = radius_for_count(count)
        popup_text = f"{pt['label'].capitalize()} - trips: {count}"

        folium.CircleMarker(location=[pt["lat"], pt["lon"]],
                            radius=radius,
                            color=color,
                            fill=True,
                            fill_opacity=0.7,
                            popup=popup_text).add_to(demand_layer)

    demand_layer.add_to(m)
    folium.LayerControl().add_to(m)

    print(f"Saving map to {output_html}")
    m.save(output_html)
    print("Complete.")


if __name__ == "__main__":
    main()
