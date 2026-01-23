import networkx as nx
import folium 
from pathlib import Path


def load_graph(graph_path: str) -> nx.Graph:
    """Load a GraphML file."""
    graph_path = Path(graph_path)
    if not graph_path.exists():
        raise FileNotFoundError(f"File not found: {graph_path}")
    print(f"Loading graph from {graph_path} ...")
    G = nx.read_graphml(graph_path)
    print(f"Loaded graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges.")
    return G


def get_lat_lon_from_node_attrs(attrs: dict):
    """
    Try to extract (lat, lon) from typical attribute names.
    Works for graphs created by OSMnx: x=lon, y=lat.
    """
    lat = attrs.get("y") or attrs.get("lat")
    lon = attrs.get("x") or attrs.get("lon")
    return lat, lon


def compute_graph_center(G: nx.Graph):
    """Compute approximate center (lat, lon) of the graph."""
    lats = []
    lons = []
    for _, data in G.nodes(data=True):
        lat, lon = get_lat_lon_from_node_attrs(data)
        if lat is not None and lon is not None:
            lats.append(float(lat))
            lons.append(float(lon))

    if not lats or not lons:
        raise ValueError("No latitude/longitude information found in graph nodes.")

    center_lat = sum(lats) / len(lats)
    center_lon = sum(lons) / len(lons)
    return center_lat, center_lon


def add_graph_to_map(G: nx.Graph, fmap: folium.Map, color: str, tooltip_prefix: str = ""):
    """Draw graph edges on a Folium map."""
    print(f"Adding graph to map ({tooltip_prefix}) ...")
    for u, v, data in G.edges(data=True):
        node_u = G.nodes[u]
        node_v = G.nodes[v]
        lat_u, lon_u = get_lat_lon_from_node_attrs(node_u)
        lat_v, lon_v = get_lat_lon_from_node_attrs(node_v)

        if None in (lat_u, lon_u, lat_v, lon_v):
            continue  # skip edges with missing coordinates

        locations = [(lat_u, lon_u), (lat_v, lon_v)]
        folium.PolyLine(
            locations=locations,
            weight=2,
            opacity=0.8,
            color=color,
            tooltip=f"{tooltip_prefix} edge {u} → {v}",
        ).add_to(fmap)


def main():
    # 👉 Change these filenames if your files have different names
    drive_file = "hwaseong_drive.graphml"
    # walk_file = "hwaseong_walk.graphml"

    # Load graphs
    G_drive = load_graph(drive_file)
    # G_walk = load_graph(walk_file)

    # Use drive graph to compute the map center
    center_lat, center_lon = compute_graph_center(G_drive)

    # Create base map
    m = folium.Map(location=[center_lat, center_lon], zoom_start=14, tiles="OpenStreetMap")

    # Add both networks to the map
    add_graph_to_map(G_drive, m, color="blue", tooltip_prefix="Drive")
    # add_graph_to_map(G_walk, m, color="green", tooltip_prefix="Walk")

    # Save to HTML file
    output_file = "hwaseong_networks.html"
    m.save(output_file)
    print(f"Map saved to {output_file}. Open this file in your browser to see the result.")


if __name__ == "__main__":
    main()
