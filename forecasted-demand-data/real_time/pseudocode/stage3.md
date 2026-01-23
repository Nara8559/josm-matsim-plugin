########################################################################
# STAGE 3 : REAL-TIME STOP SELECTION AND PLATOON DECISION MAKING
# (Runs only when Stage 1 AND Stage 2 indicate platoon potential)
########################################################################

PROCEDURE STAGE3_MAIN(all_requests, all_vehicles, all_stops,
                      stage1_flags, edges_table, params):

    # Loop over all (departure_slot, origin_zone) pairs known from Stage 1
    FOR EACH (departure_slot, o_h3) IN stage1_flags:

        # --- Stage 1 condition: enough demand in this zone+slot ---
        IF stage1_flags[(departure_slot, o_h3)].platoon_possible_demand == FALSE:
            CONTINUE
        END IF

        # --- Stage 2 condition: there must be at least one platoon candidate edge
        candidate_edges <- GET_CANDIDATE_EDGES_FOR_ZONE_SLOT(departure_slot, o_h3,
                                                             edges_table, params)

        IF candidate_edges IS EMPTY:
            CONTINUE           # Passed Stage 1 but NOT Stage 2 → skip Stage 3
        END IF

        # --- Passed Stage 1 AND Stage 2 → run Stage 3 for this (slot, zone)
        STAGE3_FOR_ZONE_SLOT(departure_slot, o_h3, candidate_edges,
                             all_requests, all_vehicles,
                             all_stops, edges_table, params)

    END FOR

END PROCEDURE



PROCEDURE STAGE3_FOR_ZONE_SLOT(departure_slot, o_h3, candidate_edges,
                               all_requests, all_vehicles,
                               all_stops, edges_table, params):

    # 1) Select requests that belong to this origin zone and time slot
    Z <- { r IN all_requests :
           r.departure_slot  == departure_slot AND
           r.origin_zone_h3 == o_h3 }

    IF |Z| == 0:
        RETURN    # nothing to do for this (slot, zone)
    END IF

    # ----------------------------------------------------------
    # 2) STOP PAIR SELECTION FOR REQUESTS IN THIS (SLOT, ZONE)
    # ----------------------------------------------------------
    FOR EACH r IN Z:

        (best_origin_stop, best_dest_stop, best_score) <-
            SELECT_STOP_PAIR_FOR_REQUEST(r, o_h3, all_stops,
                                         all_vehicles, edges_table, params)

        # If a feasible stop pair was found, update the request
        IF best_origin_stop != NULL AND best_dest_stop != NULL:
            r.origin_stop_id <- best_origin_stop
            r.dest_stop_id   <- best_dest_stop
        END IF

    END FOR

    # Optionally update Stage 2 edge loads for this (slot, zone)
    UPDATE_EDGE_LOADS_FOR_ZONE_SLOT(Z, departure_slot, edges_table)

    # ----------------------------------------------------------
    # 3) PLATOON FORMATION DECISION FOR THIS (SLOT, ZONE)
    # ----------------------------------------------------------
    PLATOON_DECISION_FOR_ZONE_SLOT(departure_slot, o_h3, candidate_edges,
                                   all_requests, all_vehicles,
                                   edges_table, params)

END PROCEDURE



PROCEDURE SELECT_STOP_PAIR_FOR_REQUEST(r, o_h3, all_stops,
                                       all_vehicles, edges_table, params):

    # Input:
    #   r       = one request (stop-to-stop service)
    #   o_h3    = origin H3 zone of r (from Stage 1)
    #   all_stops = list of virtual stops (77 candidates)
    # Output:
    #   best_origin_stop, best_dest_stop, best_score
    #   (NULLs if no feasible pair)

    # 1) Candidate origin H3 zones (origin + neighbors)
    origin_zone_candidates <- { o_h3 } UNION
                              NEIGHBOR_ZONES(o_h3, params.max_zone_ring)

    # 2) Candidate origin stops by zone
    S_o_zone <- {}
    FOR EACH s IN all_stops:
        IF s.zone_h3 IN origin_zone_candidates:
            S_o_zone <- S_o_zone UNION { s }
        END IF
    END FOR

    # 3) Candidate destination H3 zones (dest zone + neighbors)
    d_h3 <- r.dest_zone_h3
    dest_zone_candidates <- { d_h3 } UNION
                            NEIGHBOR_ZONES(d_h3, params.max_zone_ring)

    # 4) Candidate destination stops by zone
    S_d_zone <- {}
    FOR EACH s IN all_stops:
        IF s.zone_h3 IN dest_zone_candidates:
            S_d_zone <- S_d_zone UNION { s }
        END IF
    END FOR

    # 5) Filter origin stops by walking time ≤ WALK_TIME_MAX (e.g. 10 min)
    S_o <- {}
    FOR EACH s_o IN S_o_zone:
        walk_time_origin <- ESTIMATE_WALK_TIME(r.true_origin_coord, s_o.coord)
        IF walk_time_origin <= params.WALK_TIME_MAX:
            S_o <- S_o UNION { (s_o, walk_time_origin) }
        END IF
    END FOR

    # 6) Filter destination stops by walking time ≤ WALK_TIME_MAX
    S_d <- {}
    FOR EACH s_d IN S_d_zone:
        walk_time_dest <- ESTIMATE_WALK_TIME(r.true_dest_coord, s_d.coord)
        IF walk_time_dest <= params.WALK_TIME_MAX:
            S_d <- S_d UNION { (s_d, walk_time_dest) }
        END IF
    END FOR

    IF |S_o| == 0 OR |S_d| == 0:
        RETURN (NULL, NULL, -INF)    # no feasible stop pair → keep original
    END IF

    best_score       <- -INF
    best_origin_stop <- NULL
    best_dest_stop   <- NULL

    # 7) Evaluate all feasible stop pairs (s_o, s_d)
    FOR EACH (s_o, walk_time_origin) IN S_o:
        FOR EACH (s_d, walk_time_dest) IN S_d:

            total_walk_time <- walk_time_origin + walk_time_dest

            IF total_walk_time > params.WALK_TIME_MAX_TOTAL:
                CONTINUE                 # discard this pair
            END IF

            # 7.1 Passenger-side metrics from DRT dispatcher
            (wait_time, in_vehicle_time, detour_ratio) <-
                ESTIMATE_PASSENGER_METRICS(r, s_o, s_d,
                                           all_vehicles, params)

            # Global hard limits (consistent with DRT):
            #   wait_time ≤ WAIT_TIME_MAX (e.g. 20 min)
            #   detour_ratio ≤ DETOUR_RATIO_MAX
            IF wait_time > params.WAIT_TIME_MAX:
                CONTINUE
            END IF

            IF detour_ratio > params.DETOUR_RATIO_MAX:
                CONTINUE
            END IF

            # 7.2 Extra cost vs baseline (Stage 3-specific limits)
