import networkx as nx
import folium
from pathlib import Path
from typing import Optional, Tuple


def load_graph(graph_path: str) -> nx.Graph:
    """
    Load a GraphML file and return a NetworkX graph.
    """
    graph_path = Path(graph_path)
    if not graph_path.exists():
        raise FileNotFoundError(f"File not found: {graph_path}")
    print(f"Loading graph from {graph_path} ...")
    G = nx.read_graphml(graph_path)
    print(f"Loaded graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges.")
    return G


def get_lat_lon_from_node_attrs(attrs: dict) -> Tuple[Optional[float], Optional[float]]:
    """
    Get (lat, lon) from typical attribute names.
    - OSMnx style: x = lon, y = lat
    - Or: lat / lon, latitude / longitude
    """
    lat = attrs.get("y") or attrs.get("lat") or attrs.get("latitude")
    lon = attrs.get("x") or attrs.get("lon") or attrs.get("longitude")

    if lat is None or lon is None:
        return None, None

    try:
        return float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None


def compute_graph_center(G: nx.Graph) -> Tuple[float, float]:
    """
    Compute the approximate center (lat, lon) of the graph.
    """
    lats = []
    lons = []

    for _, data in G.nodes(data=True):
        lat, lon = get_lat_lon_from_node_attrs(data)
        if lat is not None and lon is not None:
            lats.append(lat)
            lons.append(lon)

    if not lats or not lons:
        raise ValueError("No latitude/longitude information found in graph nodes.")

    center_lat = sum(lats) / len(lats)
    center_lon = sum(lons) / len(lons)
    return center_lat, center_lon


def add_graph_to_map(G: nx.Graph, fmap: folium.Map, color: str, tooltip_prefix: str = "") -> None:
    """
    Draw the edges of the graph on the Folium map.
    Each edge can also have a tooltip when you hover over the line.
    """
    print(f"Adding edges to map ({tooltip_prefix}) ...")
    for u, v in G.edges():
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
            tooltip=f"{tooltip_prefix} edge {u} → {v}" if tooltip_prefix else f"edge {u} → {v}",
        ).add_to(fmap)


def add_node_markers(G: nx.Graph, fmap: folium.Map) -> None:
    """
    Add a small circle marker for every node.
    When you move your mouse over a node, it shows the node ID automatically.
    """
    print("Adding node markers with automatic tooltips ...")
    for node_id, attrs in G.nodes(data=True):
        lat, lon = get_lat_lon_from_node_attrs(attrs)
        if lat is None or lon is None:
            continue

        folium.CircleMarker(
            location=(lat, lon),
            radius=3,          # size of the node marker
            weight=1,
            fill=True,
            fill_opacity=0.8,
            tooltip=f"node: {node_id}",  # <-- label appears on hover
        ).add_to(fmap)


def main() -> None:
    # Change these filenames if yours are different
    drive_graph_path = "hwaseong_drive.graphml"
    walk_graph_path = "hwaseong_walk.graphml"  # set to None if you don't want to load it

    # Load the drive graph (required)
    G_drive = load_graph(drive_graph_path)

    # Load the walk graph if it exists, otherwise ignore
    G_walk: Optional[nx.Graph]
    try:
        G_walk = load_graph(walk_graph_path)
    except FileNotFoundError:
        print(f"Walk graph file '{walk_graph_path}' not found. Only drive graph will be shown.")
        G_walk = None

    # Compute map center using the drive graph
    center_lat, center_lon = compute_graph_center(G_drive)

    # Create base map
    m = folium.Map(location=[center_lat, center_lon], zoom_start=14, tiles="OpenStreetMap")

    # Add networks (edges) to the map
    add_graph_to_map(G_drive, m, color="blue", tooltip_prefix="Drive")
    if G_walk is not None:
        add_graph_to_map(G_walk, m, color="green", tooltip_prefix="Walk")

    # Add markers for all nodes with automatic tooltips
    add_node_markers(G_drive, m)
    if G_walk is not None:
        add_node_markers(G_walk, m)

    # Save to HTML file
    output_file = "hwaseong_networks.html"
    m.save(output_file)
    print(f"Map saved to {output_file}. Open this file in your browser to see the result.")


if __name__ == "__main__":
    main()
