# Platoon Pipeline Documentation

This document describes the four scripts and the pipeline connecting them so you can write clear pseudocode algorithms: `platoon_stage1_originS1.py`, `platoon_stage2_edge_loadS1.py`, `visualize_platoon_S1.py`, and `filter_2_veh.py`.

Overview
- Purpose: These scripts form a small pipeline to detect platooning opportunities (grouped passenger trips) by origin/time window, map trips to network edges, compute overlapping passenger loads per road segment and timeslot, filter segments needing >=2 vehicles, and visualize results on a map or per-time CSV slices.
- Files documented: `platoon_stage1_originS1.py`, `platoon_stage2_edge_loadS1.py`, `visualize_platoon_S1.py`, `filter_2_veh.py`.
- High-level flow:
  1. Stage 1 groups trips by origin + 15-min departure slot → compute vehicles required per origin-slot (origin-based platoon potential).
  2. Stage 2 routes each trip through the network → accumulate passengers on each edge per departure slot → compute vehicles needed per edge and flags for overlap and need for >=2 vehicles.
  3. Visualization: draw segments (edges) on a folium map, color/width by passengers/need.
  4. `filter_2_veh.py`: extract rows where `need_2plus_vehicles == True` and write one CSV per timeslot.

--------------------------------------------------------------------------------

## `platoon_stage1_originS1.py`

Purpose:
- Identify groups of trips that depart around the same time from the same origin hex (o_h3).
- Compute how many trips per origin/time-slot require how many vehicles (given capacity).
- Flag origin/time groups that suggest platooning (vehicles required >= MIN_PLATOON_VEH).
- Save summary and the associated trips for later stages.

Inputs:
- CSV file: `CSV_FILE = f"{SCENARIO}_real_time.csv"` (e.g., `S5_real_time.csv`).
- Expected columns (minimum):
  - `time` (datetime string), `o_h3` (origin hex id), plus origin/destination coordinates for stage2: `o_x`, `o_y`, `d_x`, `d_y`.

Parameters (script constants):
- `SCENARIO` (string)
- `TIME_WINDOW_MIN` (15)
- `VEH_CAPACITY` (8)
- `MIN_PLATOON_VEH` (2)
- `MAX_VEH_ON_SITE` (3)

Outputs:
- `platoon_origin_stage1_summary_{SCENARIO}.csv` with columns: `departure_slot`, `o_h3`, `n_trips`, `veh_required`, `platoon_possible_demand`, `platoon_feasible_now`.
- `platoon_origin_stage1_trips_{SCENARIO}.csv`: trip-level rows that belong to groups with `platoon_possible_demand == True`.

Logic (step-by-step):
1. Load CSV, parse `time` as datetime.
2. Compute rounding/slot: `time_floor_15 = floor(time, 15min)` and `departure_slot = time_floor_15 + 15min` (round-up rule used by script).
3. Group by `departure_slot` and `o_h3` and count trips → `n_trips`.
4. Compute `veh_required = ceil(n_trips / VEH_CAPACITY)`.
5. Flags:
   - `platoon_possible_demand = veh_required >= MIN_PLATOON_VEH`.
   - `platoon_feasible_now = platoon_possible_demand and veh_required <= MAX_VEH_ON_SITE`.
6. Merge group stats back to trip-level `df`.
7. Filter trips with `platoon_possible_demand == True` into `df_platoon_trips`.
8. Save `group_stats` and `df_platoon_trips`.

Data shapes & types:
- Input rows: ~N trips.
- `group_stats`: distinct counts of (departure_slot, o_h3).
- `departure_slot`: Timestamp; `o_h3`: string; `n_trips`: int.

Pseudocode:
- Read CSV into `trips`.
- Parse `time` column.
- For each trip: compute `departure_slot`.
- `group_stats = aggregate trips by (departure_slot, o_h3) -> count`.
- For each group: compute `veh_required` and flags.
- Merge `group_stats` into `trips`.
- `df_platoon_trips = trips where platoon_possible_demand == True`.
- Write CSVs.

Edge cases & assumptions:
- `time` parse errors will crash; validate format.
- Missing `o_h3` creates NaN groups—validate or drop.
- Assumes constant vehicle capacity and on-site fleet parameters.
- Rounding rule: trips in interval (t - window, t] are assigned to `t`.

Suggested improvements for pseudocode:
- Validate columns early.
- Parameterize window size.

--------------------------------------------------------------------------------

## `platoon_stage2_edge_loadS1.py`

Purpose:
- For trips flagged by stage 1, route each trip on a graph and compute passenger counts on every traversed edge per departure slot.
- Compute vehicles required per edge and flags for overlap and need for >=2 vehicles.

Inputs:
- `TRIPS_FILE = f"platoon_origin_stage1_trips_{SCENARIO}.csv"` (from stage 1).
- `GRAPH_FILE`, e.g., `..\\..\\networks\\hwaseong_drive.graphml`.
- Graph must have node attributes `x`, `y` (coordinates). Edge `length` attribute optional.

Parameters:
- `VEH_CAPACITY` (8)
- `MIN_PLATOON_VEH` (2)
- `MIN_TRIPS_ON_EDGE` (2)

Outputs:
- `platoon_segments_stage2_edge_load_{SCENARIO}.csv` with columns:
  - `departure_slot`, `u`, `v`, `u_x`, `u_y`, `v_x`, `v_y`, `passengers_on_edge`, `veh_required_edge`, `overlap_2plus_trips`, `need_2plus_vehicles`.

Logic (step-by-step):
1. Read trips; parse `departure_slot` as datetime.
2. Load graph `G = nx.read_graphml(GRAPH_FILE)`.
3. Build arrays of nodes and coordinates for nearest-node lookup.
4. Define `find_nearest_node(lon, lat)` using simple min squared Euclidean distance.
5. For each trip:
   - Map origin/destination coords to nearest nodes.
   - Compute `shortest_path` (weight by `length` if available).
   - Convert node path to edge list and increment `edge_passenger_counts[(departure_slot, u, v)]` for each edge.
   - On routing failure, log and skip.
6. After trips processed, for each counted edge:
   - Skip edges with `passenger_count < MIN_TRIPS_ON_EDGE`.
   - Compute `veh_required_edge = ceil(passenger_count / VEH_CAPACITY)` and flags.
   - Add record with node coords and flags.
7. Save results to CSV.

Pseudocode:
- Load trips & graph.
- Build nearest-node index (KD-tree recommended).
- For each trip: get node path; for each edge increment counter.
- Build records from counts where count >= MIN_TRIPS_ON_EDGE.
- Write `df_edges` to CSV.

Edge cases & assumptions:
- Nodes missing `x`/`y` are ignored by nearest-node precomputation.
- `nx.shortest_path` may fail for disconnected nodes; script logs and continues.
- Coordinates assumed same projection as graph.
- Graph node ids may be strings; scripts preserve them.

Performance notes & improvements:
- Nearest-node linear search is slow; use KDTree (scipy.spatial) to accelerate.
- Cache repeated shortest paths for repeated origin-destination pairs.

--------------------------------------------------------------------------------

## `visualize_platoon_S1.py`

Purpose:
- Create an interactive folium map showing segments (edges) with visual cues: color & width reflect passenger counts and whether 2+ vehicles are needed.

Inputs:
- `CSV_FILE = f"platoon_segments_stage2_edge_load_{SCENARIO}.csv"` (from stage 2).
- Columns used: `u_x`, `u_y`, `v_x`, `v_y`, `passengers_on_edge`, `veh_required_edge`, `departure_slot`.

Parameters:
- `SCENARIO` used to select input and output names.
- `OUTPUT_HTML = f"platoon_segments_{SCENARIO}.html"`.

Logic (step-by-step):
1. Read CSV, parse `departure_slot` as datetime (optional formatting).
2. Compute center location as mean of all node coordinates for map initialization.
3. Create folium.Map at center.
4. Iterate rows:
   - Extract lat/lon endpoints, passenger count, vehicles required.
   - Compute `weight = 1 + pax * 0.6` (cap as desired).
   - Determine color by passenger bracket: e.g., `pax < 2 -> black`, `2 <= pax <= 8 -> blue`, `>8 -> red`.
   - Create tooltip with metadata and add `folium.PolyLine`.
5. Save map to HTML.

Pseudocode:
- Read CSV and parse dates.
- Compute center and create folium map.
- For each row: compute style and add PolyLine with tooltip.
- Save HTML.

Edge cases & notes:
- Replace non-standard color names (e.g., `"dark black"`) with valid colors (e.g., `"black"` or hex).
- Confirm `u_x/u_y` ordering: script uses `u_y` as lat and `u_x` as lon.
- Cap line widths to avoid overpowering the map.

Suggested visualization improvements:
- Add legend or layer control.
- Allow filtering by `departure_slot` or `need_2plus_vehicles`.

--------------------------------------------------------------------------------

## `filter_2_veh.py`

Purpose:
- Read a stage2 CSV and keep only rows where `need_2plus_vehicles == True`.
- For each `departure_slot`, write a per-slot CSV `Stage_2_{time}.csv` with only the rows for that slot.
- Useful for generating per-slot visualizations.

Inputs:
- `platoon_segments_stage2_edge_load_S4.csv` (hard-coded in the provided script).
- Expected `departure_slot` column and `need_2plus_vehicles` boolean-like values.

Logic (step-by-step):
1. Read stage2 CSV into DataFrame.
2. Filter rows where `need_2plus_vehicles == True` (script uses boolean comparison; strings may require coercion).
3. Parse `departure_slot` as datetime.
4. Group rows by `departure_slot` and for each group format time string and write `Stage_2_{time_str}.csv`.

Pseudocode:
- df = read CSV
- df = df[df['need_2plus_vehicles'] == True]
- df['departure_slot'] = to_datetime(df['departure_slot'])
- for dep_slot, group in df.groupby('departure_slot'):
    time_str = dep_slot.strftime('%I_%M%p').lower().lstrip('0')
    write group to `Stage_2_{time_str}.csv`

Robustness notes:
- If `need_2plus_vehicles` stores strings like "True", coerce to boolean via `str.lower().isin(['true', '1'])`.
- When formatting filenames on Windows, avoid `:`; the script already uses underscores.

--------------------------------------------------------------------------------

## Integration & Data Flow
- `platoon_stage1_originS1.py` -> produces `platoon_origin_stage1_trips_{SCENARIO}.csv`.
- `platoon_stage2_edge_loadS1.py` consumes that file and produces `platoon_segments_stage2_edge_load_{SCENARIO}.csv`.
- `visualize_platoon_S1.py` and `bar_graph_PLTrue.py` read the stage2 CSV to create maps and charts.
- `filter_2_veh.py` reads stage2 CSV and writes per-slot CSVs for further per-slot analysis or visualization.

--------------------------------------------------------------------------------

## Combined Pseudocode (pipeline)
1. Stage 1: group trips by origin and 15-min slot, compute vehicle needs, save trip-level flagged rows.
2. Stage 2: route each flagged trip on the graph; count passengers per edge per slot; compute vehicle needs per edge; save edge-level CSV.
3. Filter: select edges where `need_2plus_vehicles` and write per-slot CSV files.
4. Visualize: draw edge segments on a folium map using coordinates and style by passenger counts/flags.

--------------------------------------------------------------------------------

## Column Reference (expected at each stage)
- After Stage 1 (`platoon_origin_stage1_trips_{SCENARIO}.csv`):
  - `idx` (optional), `time`, `time_floor_15`, `departure_slot`, `o_x`, `o_y`, `d_x`, `d_y`, `o_h3`, `d_h3`, `n_trips`, `veh_required`, `platoon_possible_demand`, `platoon_feasible_now`.
- After Stage 2 (`platoon_segments_stage2_edge_load_{SCENARIO}.csv`):
  - `departure_slot`, `u`, `v`, `u_x`, `u_y`, `v_x`, `v_y`, `passengers_on_edge`, `veh_required_edge`, `overlap_2plus_trips`, `need_2plus_vehicles`.

--------------------------------------------------------------------------------

## Implementation tips (for turning into real pseudocode or making scripts robust)
- Validate required columns early and fail with clear error messages.
- Coerce boolean-like CSV columns safely: `df['need_2plus_vehicles'] = df['need_2plus_vehicles'].astype(str).str.lower().isin(['true','1','t'])`.
- Use KDTree (scipy) for nearest-node queries and cache repeated shortest-path calculations.
- Cap map stroke widths and use valid color names.
- Parameterize scenario and file paths at the top of each script.

--------------------------------------------------------------------------------

## Example pseudocode snippets
Stage 1 snippet:
- Read trips CSV
- Parse `time`
- Compute `departure_slot` for each trip
- `group_stats = aggregate by (departure_slot, o_h3)`
- `veh_required = ceil(n_trips / VEH_CAPACITY)`
- `platoon_possible_demand = veh_required >= MIN_PLATOON_VEH`
- Merge and write outputs

Stage 2 snippet:
- Read `df_platoon_trips` and `G`
- Build KDTree from node coords
- For each trip:
    o_node = KDTree.query(o_x,o_y)
    d_node = KDTree.query(d_x,d_y)
    path = shortest_path(G,o_node,d_node,weight='length' if present)
    for (u,v) in pairwise(path): increment edge counter for (departure_slot,u,v)
- For each edge counter >= MIN_TRIPS_ON_EDGE: compute veh_required_edge and flags; write CSV

Filter snippet:
- Read stage2 CSV
- Coerce `need_2plus_vehicles` to boolean
- Filter True rows, group by `departure_slot`
- For each group: format filename and write CSV

Visualize snippet:
- Read stage2 CSV
- For each row: compute color and weight; add `folium.PolyLine`
- Save map HTML

--------------------------------------------------------------------------------

## Next steps I can do for you (pick one):
- (A) Save this document (done) and also split into four separate files (one per script).
- (B) Convert any of the pseudocode snippets into a clean, language-agnostic pseudocode file.
- (C) Patch any of the scripts to improve robustness (KDTree, boolean coercion, color fix).

If you want patches or separate files, tell me which option and which script to start with.

----

(End of documentation)
