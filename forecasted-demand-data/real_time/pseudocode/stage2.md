PROCEDURE STAGE2_EDGE_OVERLAP(
    SCENARIO,
    STAGE1_TRIPS_TABLE,      // output of Stage 1
    GRAPH_FILE,              // e.g. "hwaseong_drive.graphml"
    VEH_CAPACITY,
    MIN_PLATOON_VEH,         // e.g. 2
    MIN_TRIPS_ON_EDGE,       // e.g. 2
    USE_KDTREE               // boolean flag: FALSE by default
):

    // -----------------------
    // 1. LOAD ROAD NETWORK
    // -----------------------
    G ← READ_GRAPHML(GRAPH_FILE)

    // -----------------------
    // 2. PREP NODE COORDS
    // -----------------------
    node_ids ← EMPTY_LIST
    xs       ← EMPTY_LIST   // longitudes
    ys       ← EMPTY_LIST   // latitudes

    FOR EACH (node_id, data) IN G.NODES(data = TRUE):
        IF "x" IN data AND "y" IN data:
            APPEND(node_ids, node_id)
            APPEND(xs, FLOAT(data["x"]))
            APPEND(ys, FLOAT(data["y"]))
        END IF
    END FOR

    node_ids ← AS_ARRAY(node_ids)
    xs       ← AS_ARRAY(xs)
    ys       ← AS_ARRAY(ys)

    // ---- OPTIONAL: build KD-tree for large networks (speed-up) ----
    IF USE_KDTREE == TRUE:
        // Conceptual: index over (xs, ys)
        KD_TREE ← BUILD_KD_TREE_FROM_POINTS(xs, ys)
    ELSE:
        KD_TREE ← NULL
    END IF

    // -----------------------
    // 3. NEAREST-NODE FUNCTION
    // -----------------------
    FUNCTION FIND_NEAREST_NODE(lon, lat):

        IF KD_TREE IS NOT NULL:
            // Fast search using KD-tree
            idx_min ← KD_QUERY_NEAREST(KD_TREE, lon, lat)
        ELSE:
            // Default: vectorized brute-force (your current method)
            dx     ← xs - lon
            dy     ← ys - lat
            dist2  ← dx*dx + dy*dy
            idx_min ← ARGMIN(dist2)
        END IF

        RETURN node_ids[idx_min]

    END FUNCTION

    // -----------------------
    // 4. PREP EDGE COUNTERS
    // -----------------------
    edge_passenger_counts ← EMPTY_DICTIONARY    // key = (departure_slot, u, v)
    PARSE_DATETIME_COLUMN(STAGE1_TRIPS_TABLE, "departure_slot")

    // -----------------------
    // 5. PROCESS EACH STAGE-1 TRIP
    // -----------------------
    FOR EACH trip IN STAGE1_TRIPS_TABLE:

        slot ← trip["departure_slot"]

        o_lon ← trip["o_x"]
        o_lat ← trip["o_y"]
        d_lon ← trip["d_x"]
        d_lat ← trip["d_y"]

        // 5.1 snap to nearest graph nodes
        origin_node ← FIND_NEAREST_NODE(o_lon, o_lat)
        dest_node   ← FIND_NEAREST_NODE(d_lon, d_lat)

        // 5.2 shortest path in graph
        IF EDGE_ATTRIBUTE_EXISTS(G, "length"):
            weight_attr ← "length"
        ELSE:
            weight_attr ← NONE
        END IF

        TRY:
            node_path ← SHORTEST_PATH(G, origin_node, dest_node, weight = weight_attr)
        CATCH ERROR:
            CONTINUE   // skip this trip if routing fails
        END TRY

        // 5.3 add 1 passenger to each edge on the path
        FOR i FROM 0 TO LENGTH(node_path) - 2:
            u ← node_path[i]
            v ← node_path[i + 1]

            key ← (slot, u, v)

            IF key NOT IN edge_passenger_counts:
                edge_passenger_counts[key] ← 0
            END IF

            edge_passenger_counts[key] ← edge_passenger_counts[key] + 1
        END FOR

    END FOR

    // -----------------------
    // 6. BUILD EDGE-LEVEL TABLE
    // -----------------------
    edges_table ← EMPTY_TABLE()

    FOR EACH (slot, u, v), passenger_count IN edge_passenger_counts:

        IF passenger_count < MIN_TRIPS_ON_EDGE:
            CONTINUE    // too few overlapping trips, ignore
        END IF

        u_data ← G.NODE_ATTRIBUTES(u)
        v_data ← G.NODE_ATTRIBUTES(v)

        u_x ← FLOAT(u_data["x"])
        u_y ← FLOAT(u_data["y"])
        v_x ← FLOAT(v_data["x"])
        v_y ← FLOAT(v_data["y"])

        veh_required_edge ← CEIL(passenger_count / VEH_CAPACITY)

        overlap_2plus_trips ← (passenger_count   ≥ MIN_TRIPS_ON_EDGE)
        need_2plus_vehicles ← (veh_required_edge ≥ MIN_PLATOON_VEH)

        APPEND_ROW(edges_table, {
            "departure_slot"      : slot,
            "u"                   : u,
            "v"                   : v,
            "u_x"                 : u_x,
            "u_y"                 : u_y,
            "v_x"                 : v_x,
            "v_y"                 : v_y,
            "passengers_on_edge"  : passenger_count,
            "veh_required_edge"   : veh_required_edge,
            "overlap_2plus_trips" : overlap_2plus_trips,
            "need_2plus_vehicles" : need_2plus_vehicles
        })

    END FOR

    // -----------------------
    // 7. SAVE RESULT
    // -----------------------
    OUTPUT_FILE ← "platoon_segments_stage2_edge_load_" + SCENARIO + ".csv"
    WRITE_CSV(edges_table, OUTPUT_FILE)

    RETURN edges_table

END PROCEDURE
