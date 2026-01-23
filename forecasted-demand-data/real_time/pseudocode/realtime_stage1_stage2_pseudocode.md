# Real-Time Stage 1 & Stage 2 for DRT + Platooning

This pseudocode replaces the **offline (CSV-based) Stage 1 and Stage 2** with
real-time (streaming) versions that are compatible with your existing Stage 3.

It assumes:
- Requests arrive online as a stream.
- Time is advanced in simulation or real-world clock.
- Stage 3 is called when a (departure_slot, origin_zone) group is ready to plan.

----------------------------------------------------------------------
0. GLOBAL PARAMETERS AND TYPES
----------------------------------------------------------------------

CONSTANTS:
    TIME_WINDOW_MIN   7.5min     // e.g. 15
    VEH_CAPACITY       8    // e.g. 8
    MIN_PLATOON_VEH    2    // e.g. 2
    MAX_VEH_ON_SITE    3    // e.g. 3
    WAIT_TIME_MAX_MIN   20   // e.g. 20 (global system constraint)
    PLANNING_LEAD_TIME_MIN  // e.g. 5  (start planning this many minutes before departure_slot)

TYPES:

    TYPE Request:
        id
        request_time          // timestamp when request arrives
        origin_lon, origin_lat
        dest_lon,   dest_lat
        origin_zone_h3
        dest_zone_h3
        departure_slot        // computed by Stage 1
        n_passengers          // usually 1 for your data

    TYPE GroupState:
        n_trips
        n_veh_required
        platoon_possible_demand   // TRUE/FALSE
        platoon_feasible_now      // TRUE/FALSE, respects MAX_VEH_ON_SITE
        earliest_request_time
        request_ids               // list of Request.id in this group
        finalized                 // TRUE once sent to Stage 3

    TYPE EdgeState:
        passengers_on_edge
        veh_required_edge
        overlap_2plus_trips       // TRUE if passengers_on_edge ≥ MIN_TRIPS_ON_EDGE
        need_2plus_vehicles       // TRUE if veh_required_edge ≥ MIN_PLATOON_VEH
        u_lon, u_lat              // node u coordinate
        v_lon, v_lat              // node v coordinate

GLOBAL STATE:

    STAGE1_GROUPS : map (departure_slot, origin_zone_h3) → GroupState
    GRAPH         : road network (from GRAPH_FILE)
    NODE_COORDS   : map node_id → (lon, lat)
    KD_TREE       : optional spatial index over NODE_COORDS
    EDGE_TABLE    : map (departure_slot, edge_u, edge_v) → EdgeState

----------------------------------------------------------------------
1. REAL-TIME STAGE 1 : ORIGIN + TIME FILTER (STREAMING)
----------------------------------------------------------------------

PROCEDURE STAGE1_INIT(
    TIME_WINDOW_MIN,
    VEH_CAPACITY,
    MIN_PLATOON_VEH,
    MAX_VEH_ON_SITE,
    WAIT_TIME_MAX_MIN,
    PLANNING_LEAD_TIME_MIN
):
    STAGE1_GROUPS ← empty map
    STORE all parameters as GLOBAL_CONSTANTS
END PROCEDURE


FUNCTION FLOOR_TO_MINUTE_WINDOW(t, WINDOW_MIN):
    // Returns t rounded down to nearest multiple of WINDOW_MIN
    return t truncated to WINDOW_MIN-minute buckets
END FUNCTION


FUNCTION COMPUTE_DEPARTURE_SLOT(request_time):
    t_floor        ← FLOOR_TO_MINUTE_WINDOW(request_time, TIME_WINDOW_MIN)
    departure_slot ← t_floor + TIME_WINDOW_MIN    // round UP to next window
    RETURN departure_slot
END FUNCTION


PROCEDURE STAGE1_ON_NEW_REQUEST(request):
    // Called every time a new request arrives in real time

    // 1) Compute its departure_slot
    request.departure_slot ← COMPUTE_DEPARTURE_SLOT(request.request_time)

    key ← (request.departure_slot, request.origin_zone_h3)

    // 2) Get or create GroupState
    IF key NOT IN STAGE1_GROUPS:
        group ← NEW GroupState
        group.n_trips              ← 0
        group.veh_required         ← 0
        group.platoon_possible_demand ← FALSE
        group.platoon_feasible_now ← FALSE
        group.earliest_request_time ← request.request_time
        group.request_ids          ← empty list
        group.finalized            ← FALSE
        STAGE1_GROUPS[key]         ← group
    ELSE:
        group ← STAGE1_GROUPS[key]
    END IF

    // 3) Update group with this request
    group.n_trips      ← group.n_trips + request.n_passengers   // = +1 for your data
    group.veh_required ← CEIL(group.n_trips / VEH_CAPACITY)

    group.earliest_request_time ← MIN(group.earliest_request_time,
                                      request.request_time)
    APPEND(group.request_ids, request.id)

    // 4) Evaluate platoon potential
    group.platoon_possible_demand ← (group.veh_required ≥ MIN_PLATOON_VEH)

    IF MAX_VEH_ON_SITE IS NOT NULL:
        group.platoon_feasible_now ← (group.platoon_possible_demand AND
                                      group.veh_required ≤ MAX_VEH_ON_SITE)
    ELSE:
        group.platoon_feasible_now ← group.platoon_possible_demand
    END IF

    // 5) Safety: check that no one in this group will exceed WAIT_TIME_MAX_MIN
    max_wait_if_hold ← (request.departure_slot - group.earliest_request_time) in minutes

    IF max_wait_if_hold > WAIT_TIME_MAX_MIN:
        // This group can NOT be held until departure_slot without violating
        // the constraint. Options:
        //   - trigger early dispatch (Stage 3) for a subset of requests
        //   - or mark group as non-platoon for this slot.
        //
        // Here we simply mark as not feasible for platoon and leave
        // the final decision to Stage 3.
        group.platoon_feasible_now ← FALSE
    END IF

END PROCEDURE


FUNCTION STAGE1_GET_GROUP_SUMMARY(key):
    // Returns group stats needed by Stage 3 (same role as old CSV summary)
    IF key NOT IN STAGE1_GROUPS:
        RETURN NULL
    END IF

    group ← STAGE1_GROUPS[key]

    RETURN {
        "n_trips"                 : group.n_trips,
        "veh_required"            : group.veh_required,
        "platoon_possible_demand" : group.platoon_possible_demand,
        "platoon_feasible_now"    : group.platoon_feasible_now
    }
END FUNCTION


FUNCTION STAGE1_GET_GROUPS_READY_FOR_PLANNING(current_time):
    // Returns a list of (departure_slot, origin_zone_h3) pairs whose
    // planning horizon has started, but that have not yet been finalized.

    ready_keys ← empty list

    FOR EACH key = (departure_slot, o_h3) IN STAGE1_GROUPS:
        group ← STAGE1_GROUPS[key]

        IF group.finalized == TRUE:
            CONTINUE
        END IF

        // Planning horizon starts PLANNING_LEAD_TIME_MIN before departure_slot
        minutes_until_slot ← (departure_slot - current_time) in minutes

        IF minutes_until_slot ≤ PLANNING_LEAD_TIME_MIN:
            APPEND(ready_keys, key)
        END IF
    END FOR

    RETURN ready_keys
END FUNCTION


PROCEDURE STAGE1_MARK_GROUP_FINALIZED(key):
    // Called after Stage 3 has made decisions for this group
    IF key IN STAGE1_GROUPS:
        STAGE1_GROUPS[key].finalized ← TRUE
    END IF
END PROCEDURE

----------------------------------------------------------------------
2. REAL-TIME STAGE 2 : EDGE-LEVEL OVERLAP (STREAMING)
----------------------------------------------------------------------

PROCEDURE STAGE2_INIT(
    GRAPH_FILE,
    USE_KDTREE,
    VEH_CAPACITY,
    MIN_PLATOON_VEH,
    MIN_TRIPS_ON_EDGE
):

    // 1) Load graph only once at startup
    GRAPH ← READ_GRAPHML(GRAPH_FILE)

    // 2) Precompute node coordinates
    NODE_COORDS ← EMPTY_MAP()
    xs ← empty list
    ys ← empty list

    FOR EACH node u IN GRAPH:
        lon, lat ← GET_NODE_COORDS(GRAPH, u)
        NODE_COORDS[u] ← (lon, lat)
        APPEND(xs, lon)
        APPEND(ys, lat)
    END FOR

    // 3) Optional KD-tree for nearest-node snapping
    IF USE_KDTREE == TRUE:
        KD_TREE ← BUILD_KD_TREE(xs, ys)
    ELSE:
        KD_TREE ← NULL
    END IF

    // 4) Initialize edge table
    EDGE_TABLE ← empty map

    STORE VEH_CAPACITY, MIN_PLATOON_VEH, MIN_TRIPS_ON_EDGE as globals
END PROCEDURE


FUNCTION FIND_NEAREST_NODE(lon, lat):
    IF KD_TREE IS NOT NULL:
        idx_min ← KD_QUERY_NEAREST(KD_TREE, lon, lat)
        u       ← NODE_ID_AT_INDEX(idx_min)
    ELSE:
        // Brute-force search
        best_dist2 ← +∞
        best_node  ← NULL
        FOR EACH node u IN NODE_COORDS:
            (x, y) ← NODE_COORDS[u]
            dx ← x - lon
            dy ← y - lat
            dist2 ← dx*dx + dy*dy      // (it is squared Euclidean distance)
            IF dist2 < best_dist2:
                best_dist2 ← dist2
                best_node  ← u
        END FOR
        u ← best_node
    END IF
    RETURN u
END FUNCTION


PROCEDURE STAGE2_ON_NEW_STAGE1_TRIP(request):
    // Called for every request that is considered in Stage 1
    // (You may choose to call this only when its group has
    //  platoon_possible_demand == TRUE to save computation.)

    slot ← request.departure_slot

    // 1) Snap O/D to graph nodes
    o_node ← FIND_NEAREST_NODE(request.origin_lon, request.origin_lat)
    d_node ← FIND_NEAREST_NODE(request.dest_lon,   request.dest_lat)

    // 2) Shortest path in the road graph
    path_nodes ← SHORTEST_PATH(GRAPH, o_node, d_node, WEIGHT="travel_time_or_length")

    // 3) For each consecutive edge (u, v) in this path, update counts
    FOR i FROM 0 TO LENGTH(path_nodes) - 2:
        u ← path_nodes[i]
        v ← path_nodes[i+1]
        key ← (slot, u, v)

        IF key NOT IN EDGE_TABLE:
            edge_state ← NEW EdgeState
            edge_state.passengers_on_edge  ← 0
            edge_state.veh_required_edge   ← 0
            edge_state.overlap_2plus_trips ← FALSE
            edge_state.need_2plus_vehicles ← FALSE

            (u_lon, u_lat) ← NODE_COORDS[u]
            (v_lon, v_lat) ← NODE_COORDS[v]
            edge_state.u_lon ← u_lon
            edge_state.u_lat ← u_lat
            edge_state.v_lon ← v_lon
            edge_state.v_lat ← v_lat

            EDGE_TABLE[key] ← edge_state
        ELSE:
            edge_state ← EDGE_TABLE[key]
        END IF

        // 4) Increment passenger count for this edge and slot
        edge_state.passengers_on_edge ← edge_state.passengers_on_edge + request.n_passengers

        // 5) Update derived fields
        edge_state.veh_required_edge   ← CEIL(edge_state.passengers_on_edge / VEH_CAPACITY)
        edge_state.overlap_2plus_trips ← (edge_state.passengers_on_edge ≥ MIN_TRIPS_ON_EDGE)
        edge_state.need_2plus_vehicles ← (edge_state.veh_required_edge  ≥ MIN_PLATOON_VEH)

    END FOR
END PROCEDURE


FUNCTION STAGE2_GET_CANDIDATE_EDGES_FOR_GROUP(departure_slot, origin_zone_h3):
    // Returns a filtered list of edges that are:
    //  - in the correct departure_slot
    //  - have enough overlapping trips AND need ≥ 2 vehicles
    //  - are spatially relevant to the origin_zone_h3

    candidate_edges ← empty list

    FOR EACH key = (slot, u, v) IN EDGE_TABLE:
        IF slot ≠ departure_slot:
            CONTINUE
        END IF

        edge_state ← EDGE_TABLE[key]

        IF NOT(edge_state.overlap_2plus_trips AND edge_state.need_2plus_vehicles):
            CONTINUE
        END IF

        // Optional: spatial filter to keep only edges near the origin zone
        // e.g., compute H3 index of u or its nearest H3, or use a bounding box.

        (u_lon, u_lat) ← (edge_state.u_lon, edge_state.u_lat)
        origin_is_near_edge ← IS_EDGE_NEAR_ORIGIN_ZONE(
                                   origin_zone_h3,
                                   u_lon, u_lat
                               )

        IF origin_is_near_edge == FALSE:
            CONTINUE
        END IF

        APPEND(candidate_edges, {
            "departure_slot"      : slot,
            "u"                   : u,
            "v"                   : v,
            "passengers_on_edge"  : edge_state.passengers_on_edge,
            "veh_required_edge"   : edge_state.veh_required_edge,
            "u_lon"               : edge_state.u_lon,
            "u_lat"               : edge_state.u_lat,
            "v_lon"               : edge_state.v_lon,
            "v_lat"               : edge_state.v_lat
        })
    END FOR

    RETURN candidate_edges
END FUNCTION

----------------------------------------------------------------------
3. HOW THIS CONNECTS TO STAGE 3 (HIGH LEVEL)
----------------------------------------------------------------------

MAIN DISPATCHING LOOP (SIMULATION OR REAL-TIME):

    STAGE1_INIT(...)
    STAGE2_INIT(...)
    STAGE3_INIT(...)   // if needed: stops, bandit, parameters, etc.

    WHILE simulation_is_running:

        current_time ← GET_CURRENT_TIME()

        // 1) Ingest any new requests that arrived since last tick
        new_requests ← GET_NEW_REQUESTS_ARRIVED_SINCE_LAST_CALL()

        FOR EACH request IN new_requests:
            STAGE1_ON_NEW_REQUEST(request)            // grouping into (departure_slot, o_h3)
            STAGE2_ON_NEW_STAGE1_TRIP(request)        // update edge demand for this trip
        END FOR

        // 2) Find groups that are ready for planning
        ready_groups ← STAGE1_GET_GROUPS_READY_FOR_PLANNING(current_time)
        // ready_groups contains keys of the form key = (departure_slot, o_h3)

        FOR EACH key = (departure_slot, o_h3) IN ready_groups:

            stage1_summary ← STAGE1_GET_GROUP_SUMMARY(key)

            //------------------------------------------------------------------
            // CASE A: Stage 1 says NO platoon demand → normal stop-to-stop DRT
            //------------------------------------------------------------------
            IF stage1_summary.platoon_possible_demand == FALSE THEN

                BASELINE_STOP_TO_STOP_DRT_FOR_GROUP(
                    key,              // (departure_slot, o_h3)
                    stage1_summary,
                    current_time
                )

                STAGE1_MARK_GROUP_FINALIZED(key)
                CONTINUE
            END IF

            //------------------------------------------------------------------
            // CASE B: enough demand → check Stage 2 (candidate edges)
            //------------------------------------------------------------------
            candidate_edges ← STAGE2_GET_CANDIDATE_EDGES_FOR_GROUP(
                                   departure_slot, o_h3
                               )

            IF candidate_edges IS EMPTY THEN
                // Passed Stage 1 but Stage 2 found no useful common edges
                // → serve this group with normal stop-to-stop DRT (no platoon)

                BASELINE_STOP_TO_STOP_DRT_FOR_GROUP(
                    key,
                    stage1_summary,
                    current_time
                )

                STAGE1_MARK_GROUP_FINALIZED(key)
                CONTINUE 
            END IF

            //------------------------------------------------------------------
            // CASE C: PASSED STAGE 1 AND STAGE 2 → RUN STAGE 3 (PLATOONING)
            //------------------------------------------------------------------

            // Only now we call Stage 3, because:
            //  (i) platoon_possible_demand = TRUE   (Stage 1)
            //  (ii) candidate_edges is non-empty   (Stage 2)

            STAGE3_FOR_ONE_GROUP(
                departure_slot,
                o_h3,
                stage1_summary,
                candidate_edges,
                ALL_REQUESTS,   // global or shared list of all requests
                ALL_VEHICLES,   // global or shared list of all vehicles
                PARAMS,         // object with WAIT_TIME_MAX_MIN, DETOUR_RATIO_MAX, weights, etc.
                BANDIT_STATE    // the contextual bandit’s internal state
            )

        

            // Mark group as finalized so we do not re-plan this departure_slot,o_h3
            STAGE1_MARK_GROUP_FINALIZED(key)

        END FOR

        ADVANCE_SIMULATION_CLOCK()
    END WHILE


