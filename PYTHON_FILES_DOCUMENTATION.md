# Python Files Documentation

## Overview
This document provides detailed notes on each Python file in the project, describing what each file does and its objectives.

---

## **Stage 1: Origin-Based Platoon Identification**

### 1. `platoon_stage1_origin.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Identify trips that can be grouped into platoons based on **common origin location and time window**
- Determine which time-origin combinations have sufficient demand to justify platoon formation
- Filter trips that meet platoon feasibility criteria

**What it does:**
1. Loads trip data from `base_real_time.csv` with trip demand information
2. Rounds trip times to 15-minute departure slots (e.g., 07:00-07:15 → slot 07:15)
3. Groups trips by `(departure_slot, origin_hex)` to find clusters of passengers leaving from the same origin at the same time
4. Calculates vehicles required for each group using vehicle capacity (8 passengers/vehicle)
5. Identifies "platoon-possible" groups where `veh_required >= 2` (indicating multiple vehicles needed)
6. Filters out infeasible groups (more than 3 vehicles required, which exceeds current fleet)
7. Outputs two CSV files:
   - **Summary:** Group-level statistics (slots, origins, vehicle needs)
   - **Trips:** Individual trips that belong to platoon-feasible groups

**Key Parameters:**
- Vehicle capacity: 8 passengers per vehicle
- Minimum platoon vehicles: 2 (needs at least 2 vehicles to form a platoon)
- Maximum vehicles on-site: 3 (current fleet constraint)
- Time window: 15 minutes

**Output Files:**
- `platoon_origin_stage1_summary.csv` – One row per (departure_slot, origin)
- `platoon_origin_stage1_trips.csv` – Individual trips in platoon-feasible groups

---

### 2. `platoon_stage1_originS1.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Same as `platoon_stage1_origin.py` but specific to **Scenario S1**
- Scenario-specific variant for sensitivity analysis

**What it does:**
- Identical logic to `platoon_stage1_origin.py` but operates on `S1_real_time.csv`
- All 15-minute window grouping, vehicle calculation, and filtering is the same
- Outputs scenario-specific files with `_S1` suffix

**Output Files:**
- `platoon_origin_stage1_summary_S1.csv`
- `platoon_origin_stage1_trips_S1.csv`

**Key Difference:**
- Uses Scenario S1 data instead of base scenario
- Allows comparison of platoon potential across different demand scenarios

---

## **Stage 2: Edge-Level Platoon Analysis**

### 3. `platoon_stage2_edge_load.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Analyze **road segment (edge) utilization** for trips identified in Stage 1
- Determine which road segments have overlapping trip demand that could benefit from shared vehicles
- Quantify passenger load and vehicle requirements at the road segment level

**What it does:**
1. Loads origin-based platoon trips from `platoon_origin_stage1_trips.csv`
2. Loads the Hwaseong drive network graph (`hwaseong_drive.graphml`)
3. Maps each trip's origin/destination coordinates to nearest network nodes
4. Computes shortest paths for all trips through the road network
5. Counts overlapping passengers on each edge and time slot
6. Filters edges with >= 2 overlapping trips (minimum overlap threshold)
7. Calculates vehicles required per edge based on passenger load
8. Creates a dataset of "platoon segments" with location coordinates and passenger/vehicle info

**Key Logic:**
- For each trip: route from origin → destination through road network
- Counts passengers per (edge, time_slot) combination
- Filters to show only edges with meaningful overlap (>=2 trips)
- Calculates: `vehicles_required = ceil(passengers_on_edge / 8)`

**Output Files:**
- `platoon_segments_stage2_edge_load.csv` – One row per edge-time combination with overlap

**Columns in Output:**
- `departure_slot`: 15-minute time window
- `u`, `v`: Edge from node u to node v
- `u_x`, `u_y`, `v_x`, `v_y`: Coordinates for map visualization
- `passengers_on_edge`: Number of overlapping trips on this edge
- `veh_required_edge`: Vehicles needed (capacity = 8 passengers)
- `overlap_2plus_trips`: Boolean flag for >=2 trip overlap
- `need_2plus_vehicles`: Boolean flag for >=9 passengers (needs 2+ vehicles)

---

### 4. `platoon_stage2_edge_loadS1.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Same as `platoon_stage2_edge_load.py` but for **Scenario S1**
- Analyzes edge-level platoon potential specific to S1 demand

**What it does:**
- Identical to `platoon_stage2_edge_load.py` but uses `platoon_origin_stage1_trips_S1.csv` as input
- Routes trips through network and identifies overlapping segments
- **Key difference in filtering:** Only filters edges with >= 2 overlapping trips

**Output Files:**
- `platoon_segments_stage2_edge_load_S1.csv`

**Note:** This version maintains consistent filtering thresholds across scenarios for comparison

---

### 5. `platoon_stage2_edge_loadS1V2.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Refined version of `platoon_stage2_edge_loadS1.py` with improved filtering logic
- Captures ALL edges with passenger traffic (>=1 passenger), not just overlapping edges
- Provides more comprehensive edge-level analysis

**What it does:**
1. Same routing and passenger load calculation as S1 version
2. **Key difference:** Keeps ALL edges with >=1 passenger (not filtered to >=2 trips)
3. Provides a more complete view of road network utilization
4. Still flags which edges have overlap (>=2 trips) and which need 2+ vehicles (9+ pax)

**Output Files:**
- `platoon_segments_stage2_edge_load_S1.csv`

**Improvements over V1:**
- More comprehensive edge coverage (includes single-passenger edges)
- Better for understanding network-wide demand distribution
- Clearer distinction between edges with overlap vs. without overlap

---

## **Visualization: Edge-Level Platooning Segments**

### 6. `visualize_platoon_S1.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Create an interactive map visualization of platooning segments for **Scenario S1**
- Show which road segments have platoon potential with passenger load intensity

**What it does:**
1. Loads edge-level platoon data from `platoon_segments_stage2_edge_load_S1.csv`
2. Creates a base Folium map centered on the average of all segments
3. Draws each road segment as a colored polyline based on passenger load:
   - **Dark Black:** <2 passengers (light overlap)
   - **Blue:** 2-8 passengers (moderate overlap)
   - **Red:** >8 passengers (strong platoon candidate, needs 2+ vehicles)
4. Line thickness proportional to passenger count (more passengers = thicker line)
5. Interactive tooltips show time slot, passenger count, and vehicle requirement
6. Saves as interactive HTML file for web browser exploration

**Visual Encoding:**
- **Color:** Passenger load intensity (blue → yellow → red)
- **Thickness:** Passenger count (linear scale)
- **Tooltip:** Detailed info on hover (time, passengers, vehicles)

**Output Files:**
- `platoon_segments_S1.html` – Interactive map visualization

**Use Cases:**
- Identify high-demand corridors for vehicle deployment
- Visual confirmation of platoon segments
- Network hotspot analysis

---

### 7. `visualize_platoon_S1V2.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Enhanced visualization variant with improved color coding
- Emphasize segments that genuinely need multiple vehicles (strong platoon candidates)

**What it does:**
1. Loads edge-level platoon data (all edges with >=1 passenger)
2. Creates base map same as V1
3. **Key difference in color scheme:**
   - **Red:** Segments needing >=2 vehicles (9+ passengers) — strong platoon candidates
   - **Blue:** Segments with overlap but <9 passengers — mild overlap
4. Line thickness still based on passenger count
5. Tooltips include flag: "Need >=2 vehicles? Yes/No"
6. Better visual distinction between true platoon candidates and mild overlaps

**Output Files:**
- `platoon_segments_S2.html` – Interactive map with binary categorization

**Advantage over V1:**
- Clearer identification of priority segments for platoon deployment
- Simpler color scheme (red = take action, blue = monitor)
- Better for decision-making and fleet planning

---

## **Visualization: Origin-Destination Networks**

### 8. `visualize_od_all_scenarios.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- Visualize **Origin-Destination (OD) flow patterns** for selected scenarios
- Show both the underlying road network and raw demand flows
- Compare OD patterns across different demand scenarios

**What it does:**
1. Loads road network from `hwaseong_drive.graphml`
2. Creates a base Folium map centered on the network
3. Draws road network in **black** with low opacity (background)
4. For each scenario (configurable):
   - Loads scenario-specific OD data (e.g., `S3_real_time.csv`)
   - Creates a feature group (layer) for that scenario
   - Draws straight-line OD connections in **blue** with transparency
   - Allows toggling scenario layers on/off in map interface
5. Saves as interactive multi-layer HTML map

**Map Layers:**
- Base layer: Road network (black)
- Feature groups: OD flows for each scenario (blue, toggleable)

**Output Files:**
- `network_od_all_scenarios.html` – Interactive multi-scenario OD network map

**Use Cases:**
- High-level demand pattern visualization
- Scenario comparison (which OD pairs matter most?)
- Baseline for understanding before edge-level analysis

**Note:** 
- Current config has `SCENARIOS = ["S3"]` but can be extended to multiple scenarios
- Straight-line OD flows are approximate (actual routing through network is in Stage 2)

---

### 9. `visualize_od_local.py`
**Location:** `forecasted-demand-data/real_time/`

**Objective:**
- *(Currently incomplete/template)* - Intended for local/focused OD visualization
- Likely meant for analyzing specific geographic regions or time periods

**Current Status:**
- Contains example code using OSMnx for map visualization
- Not fully integrated with project workflow
- Appears to be a prototype or reference implementation

**Potential Use:**
- Could be adapted for detailed OD analysis in specific zones
- Local area demand visualization

---

## **Supporting File**

### 10. `visualize_map.py`
**Location:** `networks/`

**Objective:**
- Create basic interactive map visualization of the road network
- Used for network validation and exploration

**What it does:**
1. Loads GraphML network file (`hwaseong_drive.graphml`)
2. Extracts node coordinates (longitude from 'x', latitude from 'y')
3. Computes map center as average of all node coordinates
4. Creates a Folium base map
5. Draws all edges as blue polylines
6. Provides optional support for multiple network types (drive, walk)
7. Saves as HTML for browser viewing

**Output Files:**
- `hwaseong_networks.html` – Basic network visualization

**Use Cases:**
- Network validation and inspection
- Baseline for comparing against platooning results

---

## **Data Flow Summary**

```
Base Trip Data (base_real_time.csv, S1_real_time.csv, etc.)
        ↓
    Stage 1: platoon_stage1_origin*.py
    (Group by time + origin)
        ↓
    Origin-based platoon trips & summaries
    (platoon_origin_stage1_trips*.csv)
        ↓
    Stage 2: platoon_stage2_edge_load*.py
    (Route through network, find overlapping edges)
        ↓
    Edge-level platoon segments
    (platoon_segments_stage2_edge_load*.csv)
        ↓
    Visualize: visualize_platoon*.py
    (Create interactive maps)
        ↓
    platoon_segments_*.html (maps for decision-making)
```

---

## **Scenario Configuration**

### Supported Scenarios:
- **base**: Baseline demand scenario
- **S1, S2, S3, S4**: Different demand/policy scenarios

### File Naming Convention:
- `platoon_origin_stage1_summary_<SCENARIO>.csv`
- `platoon_origin_stage1_trips_<SCENARIO>.csv`
- `platoon_segments_stage2_edge_load_<SCENARIO>.csv`
- `platoon_segments_<SCENARIO>.html`

### To Run for Different Scenarios:
1. Change `SCENARIO = "S1"` parameter in script
2. Run the script
3. Output files are automatically generated with scenario suffix

---

## **Key Parameters Across All Files**

| Parameter | Value | Meaning |
|-----------|-------|---------|
| `TIME_WINDOW_MIN` | 15 min | Departure time grouping window |
| `VEH_CAPACITY` | 8 passengers | Passengers per vehicle |
| `MIN_PLATOON_VEH` | 2 | Minimum vehicles for platoon consideration |
| `MAX_VEH_ON_SITE` | 3 | Current available fleet size |
| `MIN_TRIPS_ON_EDGE` | 2 | Minimum overlapping trips to flag edge |

---

## **Dependencies**

All files require:
- `pandas` – Data manipulation
- `networkx` – Graph operations (routing)
- `numpy` – Numerical computations
- `folium` – Interactive map creation
- `pathlib` – File path handling
- `math` – Rounding operations

---

## **Output File Specifications**

### Stage 1 Summary (origin-based):
- `departure_slot`: Time slot
- `o_h3`: Origin hex zone
- `n_trips`: Number of trips in group
- `veh_required`: Vehicles needed
- `platoon_possible_demand`: True if >=2 vehicles
- `platoon_feasible_now`: True if <=3 vehicles (fleet constraint)

### Stage 2 Segments (edge-based):
- `departure_slot`: Time slot
- `u`, `v`: Network edge nodes
- `u_x`, `u_y`, `v_x`, `v_y`: Coordinates
- `passengers_on_edge`: Overlapping trips
- `veh_required_edge`: Vehicles needed
- `overlap_2plus_trips`: >=2 trip overlap flag
- `need_2plus_vehicles`: >=9 passengers flag

---

## **Next Steps & Future Work**

1. **Temporal Analysis**: Identify peak hours and recurring demand patterns
2. **Route Optimization**: Combine multiple passengers with different destinations
3. **Vehicle Scheduling**: Create actual pickup/dropoff sequences from segments
4. **KPI Analysis**: Calculate savings (fuel, emissions, time) from platooning
5. **Feasibility Assessment**: Evaluate implementation constraints
