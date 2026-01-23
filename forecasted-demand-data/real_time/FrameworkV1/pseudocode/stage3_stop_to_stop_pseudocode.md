# Stage 3: Real-Time Stop-to-Stop Platooning Decision Layer

This is a **stop-to-stop only** design. All services use virtual stops from
`hwaseong_candidate_stops.csv`. There is **no door-to-door operation**.

Stage 3 is called for each `(departure_slot, origin_zone_h3)` group that Stage 1
has marked as ready for planning. It uses:

- Stage 1 summary (demand & feasibility flags),
- Stage 2 candidate edges (corridors with overlapping demand),
- The current request and vehicle states,
- The virtual stop set,
- A contextual bandit to choose between:
  - Baseline stop-to-stop DRT (no explicit platoon),
  - Stop-to-stop DRT with coordinated platooning along selected edges.

----------------------------------------------------------------------
0. PARAMETERS, TYPES, AND GLOBALS
----------------------------------------------------------------------

CONSTANTS (key ones):
    WAIT_TIME_MAX_MIN   = 15     // maximum allowed waiting time (minutes)
    DETOUR_RATIO_MAX    = 0.30     // maximum allowed detour ratio
    WALK_TIME_MAX_MIN   = 10.0     // maximum allowed total walking time (minutes)
    WALK_SPEED_MPS      = 1.22     // walking speed
    MAX_PLATOON_EDGES_PER_GROUP =3  // e.g. 2 or 3
    MIN_REQUESTS_FOR_GROUP    2    // optional, e.g. 2 (otherwise ignore group)

    // weights for reward function (tune during experiments)
    W_WAIT              // weight for wait time improvement
    W_detourP               // weight for detourPl time improvement
    W_WALK              // penalty weight for walking time
    W_VEH_KM            // weight for vehicle-km saving
    W_PLATOON_KM        // weight for platoon km

TYPES:

    TYPE Request:
        id
        request_time
        origin_lon, origin_lat
        dest_lon,   dest_lat
        origin_zone_h3
        dest_zone_h3
        departure_slot
        n_passengers
        origin_stop_id       // assigned in Stage 3
        dest_stop_id         // assigned in Stage 3
        baseline_metrics     // optional: per-request baseline metrics

    TYPE Stop:
        id
        lon, lat
        zone_h3              // H3 cell

    TYPE GroupContext:
        departure_slot
        origin_zone_h3
        n_requests
        stage1_veh_required
        stage1_platoon_possible
        stage1_platoon_feasible
        n_candidate_edges
        max_passengers_on_edge
        sum_passengers_on_edges
        baseline_metrics      // aggregated baseline metrics

    TYPE GroupAction:
        id                    // integer index used by bandit
        type                  // "BASELINE_NO_PLATOON" or "PLATOON_ON_EDGE"
        edge_u, edge_v        // only for PLATOON_ON_EDGE
        description

    TYPE GroupPlan:
        // Black box for the result of DRT dispatcher:
        vehicle_routes
        request_assignments
        request_service_times
        platoon_constraints_applied

    TYPE GroupMetrics:
        n_requests
        avg_wait_time
        max_wait_time
        avg_in_vehicle_time
        avg_detour_ratio
        avg_walk_time
        max_walk_time
        total_veh_km
        total_platoon_km

GLOBAL DATA (Stage 3 specific):

    STOPS_TABLE          : list[Stop]         // from hwaseong_candidate_stops.csv
    STOPS_BY_ZONE_H3     : map zone_h3 → list[Stop.id]  // for fast lookup
    WALK_GRAPH           : hwaseong_walk.graphml, loaded once
    BANDIT_STATE         : state of contextual bandit model

----------------------------------------------------------------------
1. INITIALIZATION
----------------------------------------------------------------------

PROCEDURE STAGE3_INIT(stops_csv_file, walk_graph_file):
    STOPS_TABLE      ← READ_STOPS_FROM_CSV(stops_csv_file)
    STOPS_BY_ZONE_H3 ← BUILD_STOPS_BY_ZONE_INDEX(STOPS_TABLE)

    WALK_GRAPH ← READ_GRAPHML(walk_graph_file)

    BANDIT_STATE ← BANDIT_INIT()
END PROCEDURE

FUNCTION READ_STOPS_FROM_CSV(stops_csv_file):
    // Reads hwaseong_candidate_stops.csv
    // Expected columns: stop_id, lon, lat, zone_h3 (or equivalent).
    // Returns list[Stop].
END FUNCTION

FUNCTION BUILD_STOPS_BY_ZONE_INDEX(STOPS_TABLE):
    idx ← empty map
    FOR EACH stop IN STOPS_TABLE:
        z ← stop.zone_h3
        IF z NOT IN idx:
            idx[z] ← empty list
        END IF
        APPEND(idx[z], stop.id)
    END FOR
    RETURN idx
END FUNCTION

----------------------------------------------------------------------
2. MAIN ENTRY: STAGE 3 FOR ONE GROUP
----------------------------------------------------------------------

PROCEDURE STAGE3_FOR_ONE_GROUP(
    departure_slot,
    origin_zone_h3,
    stage1_summary,           // from Stage 1 for this (slot, zone)
    candidate_edges,          // from Stage 2 for this (slot, zone)
    all_requests,
    all_vehicles,
    params,                   // includes constants and reward weights
    bandit_state
):

    // 1) Extract group requests Z
    Z ← []
    FOR EACH r IN all_requests:
        IF r.departure_slot == departure_slot AND
           r.origin_zone_h3 == origin_zone_h3 AND
           NOT REQUEST_ALREADY_PLANNED(r):
            APPEND(Z, r)
        END IF
    END FOR

    IF LENGTH(Z) == 0:
        RETURN  // nothing to do
    END IF

    IF LENGTH(Z) < MIN_REQUESTS_FOR_GROUP:
        // Too few requests to bother with platoon logic; let baseline DRT handle later
        RETURN
    END IF

    // 2) Compute baseline stop-to-stop plan (no explicit platoon)
    baseline_plan, baseline_metrics ← COMPUTE_BASELINE_PLAN(
                                          Z,
                                          all_vehicles,
                                          params
                                      )

    // 3) Build candidate action set (arms)
    actions ← BUILD_ACTIONS_FOR_GROUP(
                   departure_slot,
                   origin_zone_h3,
                   stage1_summary,
                   candidate_edges,
                   params
               )

    IF LENGTH(actions) == 0:
        // Fallback to baseline only
        APPLY_CHOSEN_PLAN(baseline_plan, Z, all_vehicles)
        RETURN
    END IF

    // 4) Extract context for the bandit
    context ← EXTRACT_CONTEXT_FOR_GROUP(
                   departure_slot,
                   origin_zone_h3,
                   stage1_summary,
                   candidate_edges,
                   baseline_metrics,
                   Z
               )

    // 5) Let the bandit choose one action index
    chosen_index ← BANDIT_CHOOSE_ACTION(bandit_state, context, actions)
    chosen_action ← actions[chosen_index]

    // 6) Get plan and metrics for chosen action
    IF chosen_action.type == "BASELINE_NO_PLATOON":
        chosen_plan    ← baseline_plan
        chosen_metrics ← baseline_metrics
    ELSE:
        chosen_plan, chosen_metrics ← SIMULATE_GROUP_ACTION(
                                          chosen_action,
                                          Z,
                                          all_vehicles,
                                          params,
                                          baseline_plan,
                                          baseline_metrics
                                      )
    END IF

    // 7) Check hard constraints (wait, detour, walk)
    feasible ← CHECK_HARD_CONSTRAINTS(chosen_plan, chosen_metrics, params)

    IF NOT feasible:
        // Option 1: fall back to baseline
        chosen_action  ← FIND_BASELINE_ACTION(actions)
        chosen_plan    ← baseline_plan
        chosen_metrics ← baseline_metrics

    // 8) Compute reward vs baseline for bandit update
    reward ← COMPUTE_REWARD(chosen_metrics, baseline_metrics, params)

    // 9) Update bandit with observed reward
    BANDIT_UPDATE(bandit_state, context, chosen_index, reward)

    // 10) Apply the chosen plan to the **real system**
    APPLY_CHOSEN_PLAN(chosen_plan, Z, all_vehicles)

END PROCEDURE

----------------------------------------------------------------------
3. BASELINE STOP-TO-STOP PLAN (NO EXPLICIT PLATOON)
----------------------------------------------------------------------

PROCEDURE COMPUTE_BASELINE_PLAN(
    Z,              // list of requests in group
    all_vehicles,
    params
):
    // 1) Assign stops for each request using default rule
    FOR EACH r IN Z:
        (origin_stop, dest_stop) ← ASSIGN_BASELINE_STOPS_FOR_REQUEST(r, params)
        r.origin_stop_id ← origin_stop.id
        r.dest_stop_id   ← dest_stop.id
    END FOR

    // 2) Run DRT dispatcher in stop-to-stop mode (no platoon constraints)
    plan ← DRT_DISPATCH_STOP_TO_STOP(
                Z,
                all_vehicles,
                platoon_constraints = NULL,
                params = params
            )

    // 3) Compute aggregated metrics and cache per-request baseline metrics
    metrics ← COMPUTE_GROUP_METRICS(plan, Z)

    // Optionally store baseline metrics per request:
    FOR EACH r IN Z:
        r.baseline_metrics ← EXTRACT_PER_REQUEST_METRICS(plan, r.id)
    END FOR

    RETURN plan, metrics
END PROCEDURE


FUNCTION ASSIGN_BASELINE_STOPS_FOR_REQUEST(r, params):
    // Stop-to-stop default assignment:
    //   - Find candidate origin stops near r.origin (within WALK_TIME_MAX_MIN).
    //   - Find candidate destination stops near r.destination.
    //   - Choose the pair that minimizes walking time or generalized cost.

    origin_candidates ← GET_FEASIBLE_STOPS_NEAR_POINT(
                            r.origin_lon, r.origin_lat,
                            r.origin_zone_h3,
                            params
                        )

    dest_candidates ← GET_FEASIBLE_STOPS_NEAR_POINT(
                          r.dest_lon, r.dest_lat,
                          r.dest_zone_h3,
                          params
                      )

    best_pair ← NULL
    best_score ← +∞

    FOR EACH s_o IN origin_candidates:
        FOR EACH s_d IN dest_candidates:
            walk_time_o ← ESTIMATE_WALK_TIME_TO_STOP(
                               r.origin_lon, r.origin_lat,
                               s_o.lon, s_o.lat,
                               WALK_GRAPH,
                               WALK_SPEED_MPS
                           )
            walk_time_d ← ESTIMATE_WALK_TIME_TO_STOP(
                               r.dest_lon, r.dest_lat,
                               s_d.lon, s_d.lat,
                               WALK_GRAPH,
                               WALK_SPEED_MPS
                           )
            total_walk ← walk_time_o + walk_time_d
            
            IF total_walk > WALK_TIME_MAX_MIN:
                CONTINUE    // violates walking constraint
            END IF

            // Simple baseline score: minimize total walking
            score ← total_walk

            IF score < best_score:
                best_score ← score
                best_pair  ← (s_o, s_d)
            END IF
        END FOR
    END FOR

    IF best_pair IS NULL:
        // If no pair satisfies walk constraint, you may:
        //   - relax WALK_TIME_MAX_MIN, or
        //   - mark request as infeasible.
        // For now, choose nearest stops ignoring the constraint.
        best_pair ← CHOOSE_NEAREST_STOPS_FALLBACK(r)
    END IF

    RETURN best_pair.origin_stop, best_pair.dest_stop
END FUNCTION


FUNCTION GET_FEASIBLE_STOPS_NEAR_POINT(lon, lat, zone_h3, params):
    // Use H3 neighborhood of zone_h3 plus distance filter.
    candidate_stops ← []

    neighbor_zones ← GET_H3_NEIGHBORS(zone_h3)
    FOR EACH z IN neighbor_zones ∪ {zone_h3}:
        IF z IN STOPS_BY_ZONE_H3:
            FOR EACH stop_id IN STOPS_BY_ZONE_H3[z]:
                stop ← GET_STOP_BY_ID(stop_id)
                // Optional: quick radius filter using straight-line distance
                IF IS_WITHIN_MAX_RADIUS(lon, lat, stop.lon, stop.lat, params):
                    APPEND(candidate_stops, stop)
                END IF
            END FOR
    END FOR

    RETURN candidate_stops
END FUNCTION


FUNCTION ESTIMATE_WALK_TIME_TO_STOP(lon_from, lat_from, lon_to, lat_to, WALK_GRAPH, walk_speed_mps):
    // Option 1: Use shortest path in WALK_GRAPH between nearest nodes.
    // Option 2: Use straight-line distance / speed as approximation.
    distance_m ← SHORTEST_PATH_DISTANCE_IN_WALK_GRAPH(
                      WALK_GRAPH,
                      lon_from, lat_from,
                      lon_to,   lat_to
                  )
    time_min   ← (distance_m / walk_speed_mps) / 60.0
    RETURN time_min
END FUNCTION

----------------------------------------------------------------------
4. BUILDING ACTIONS (ARMS) FOR THE BANDIT
----------------------------------------------------------------------

FUNCTION BUILD_ACTIONS_FOR_GROUP(
    departure_slot,
    origin_zone_h3,
    stage1_summary,
    candidate_edges,
    params
):

    actions ← empty list
    next_id ← 0

    // A0: Baseline stop-to-stop DRT, no explicit platoon
    a0 ← NEW GroupAction
    a0.id          ← next_id; next_id ← next_id + 1
    a0.type        ← "BASELINE_NO_PLATOON"
    a0.edge_u      ← NULL
    a0.edge_v      ← NULL
    a0.description ← "Baseline stop-to-stop DRT (no explicit platoon)"
    APPEND(actions, a0)

    // Additional actions only if stage1 says platoon is plausible
    IF NOT stage1_summary.platoon_possible_demand:
        RETURN actions  // only baseline action
    END IF

    // Sort candidate edges by passengers_on_edge (descending)
    sorted_edges ← SORT(candidate_edges, key = passengers_on_edge, descending = TRUE)

    // Limit to top MAX_PLATOON_EDGES_PER_GROUP
    count ← 0
    FOR EACH edge IN sorted_edges:
        IF count ≥ MAX_PLATOON_EDGES_PER_GROUP:
            BREAK
        END IF

        a ← NEW GroupAction
        a.id          ← next_id; next_id ← next_id + 1
        a.type        ← "PLATOON_ON_EDGE"
        a.edge_u      ← edge.u
        a.edge_v      ← edge.v
        a.description ← "Platoon on edge (" + edge.u + "," + edge.v + ")"
        APPEND(actions, a)

        count ← count + 1
    END FOR

    RETURN actions
END FUNCTION

----------------------------------------------------------------------
5. SIMULATING A NON-BASELINE ACTION (E.G. PLATOON ON EDGE)
----------------------------------------------------------------------

FUNCTION SIMULATE_GROUP_ACTION(
    action,
    Z,
    all_vehicles,
    params,
    baseline_plan,
    baseline_metrics
):

    // NOTE: Z is a **copy** of the request list for planning.
    //       We will reassign stops for this simulation.

    IF action.type == "PLATOON_ON_EDGE":
        edge_uv ← (action.edge_u, action.edge_v)
        RETURN SIMULATE_PLATOON_ON_EDGE_ACTION(
                   edge_uv,
                   Z,
                   all_vehicles,
                   params,
                   baseline_plan,
                   baseline_metrics
               )
    ELSE:
        // Unknown action type; fall back to baseline
        RETURN baseline_plan, baseline_metrics
    END IF
END FUNCTION


FUNCTION SIMULATE_PLATOON_ON_EDGE_ACTION(
    edge_uv,
    Z,
    all_vehicles,
    params,
    baseline_plan,
    baseline_metrics
):

    (u, v) ← edge_uv

    // 1) Identify subset of requests that are good candidates for this edge
    Z_edge ← SELECT_REQUESTS_ALIGNED_TO_EDGE(Z, u, v, params)

    // 2) Assign stops for each request:
    FOR EACH r IN Z:
        IF r IN Z_edge:
            (s_o, s_d) ← ASSIGN_STOPS_FOR_PLATOON_REQUEST(r, edge_uv, params)
        ELSE:
            (s_o, s_d) ← ASSIGN_BASELINE_STOPS_FOR_REQUEST(r, params)
        END IF

        r.origin_stop_id ← s_o.id
        r.dest_stop_id   ← s_d.id
    END FOR

    // 3) Build platoon constraints for dispatcher
    platoon_constraints ← BUILD_PLATOON_CONSTRAINTS(edge_uv, Z_edge, params)

    // 4) Run DRT dispatcher with platoon constraints
    plan ← DRT_DISPATCH_STOP_TO_STOP(
                Z,
                all_vehicles,
                platoon_constraints,
                params
            )

    // 5) Compute metrics
    metrics ← COMPUTE_GROUP_METRICS(plan, Z)

    RETURN plan, metrics
END FUNCTION


FUNCTION SELECT_REQUESTS_ALIGNED_TO_EDGE(Z, u, v, params):
    // Uses Stage 2 information if available (e.g., per-request paths),
    // or approximates by spatial proximity to edge (u, v).
    aligned ← []
    FOR EACH r IN Z:
        IF REQUEST_PATH_INCLUDES_EDGE(r, u, v):
            APPEND(aligned, r)
        ELSE:
            // Optional: check if origin/dest is near this edge
            IF REQUEST_IS_NEAR_EDGE(r, u, v, params):
                APPEND(aligned, r)
            END IF
        END IF
    END FOR
    RETURN aligned
END FUNCTION


FUNCTION ASSIGN_STOPS_FOR_PLATOON_REQUEST(r, edge_uv, params):
    // Similar to baseline assignment, but with a bias to stops near the
    // platoon edge (entry/exit), to concentrate flows.

    (u, v) ← edge_uv
    edge_anchor_points ← GET_PLATOON_ENTRY_EXIT_POINTS(u, v)

    origin_candidates ← GET_FEASIBLE_STOPS_NEAR_POINT(
                            r.origin_lon, r.origin_lat,
                            r.origin_zone_h3,
                            params
                        )
    dest_candidates   ← GET_FEASIBLE_STOPS_NEAR_POINT(
                            r.dest_lon, r.dest_lat,
                            r.dest_zone_h3,
                            params
                        )

    best_pair  ← NULL
    best_score ← +∞

    FOR EACH s_o IN origin_candidates:
        FOR EACH s_d IN dest_candidates:

            walk_time_o ← ESTIMATE_WALK_TIME_TO_STOP(...)
            walk_time_d ← ESTIMATE_WALK_TIME_TO_STOP(...)
            total_walk  ← walk_time_o + walk_time_d

            IF total_walk > WALK_TIME_MAX_MIN:
                CONTINUE
            END IF

            // Bias: prefer stops closer to the platoon edge anchors
            dist_to_edge_o ← DISTANCE_TO_EDGE_ANCHOR(s_o, edge_anchor_points)
            dist_to_edge_d ← DISTANCE_TO_EDGE_ANCHOR(s_d, edge_anchor_points)

            score ← total_walk
            score ← score + params.alpha_edge_dist * (dist_to_edge_o + dist_to_edge_d)

            IF score < best_score:
                best_score ← score
                best_pair  ← (s_o, s_d)
            END IF

        END FOR
    END FOR

    IF best_pair IS NULL:
        // Fallback: use baseline stop assignment
        best_pair ← ASSIGN_BASELINE_STOPS_FOR_REQUEST(r, params)
    END IF

    RETURN best_pair.origin_stop, best_pair.dest_stop
END FUNCTION


FUNCTION BUILD_PLATOON_CONSTRAINTS(edge_uv, Z_edge, params):
    // Constructs high-level constraints for the dispatcher, such as:
    //   - vehicles carrying these requests should pass edge (u, v)
    //     within a small time window and in convoy.
    //   - or vehicles should depart from origin stops of Z_edge at
    //     nearly the same time.
    //
    // Implementation is dispatcher-specific, so this is a placeholder.

    constraints ← NEW PlatoonConstraints
    constraints.edge      ← edge_uv
    constraints.requests  ← [r.id for r in Z_edge]
    constraints.time_band ← params.platoon_time_band_width
    RETURN constraints
END FUNCTION

----------------------------------------------------------------------
6. METRICS, REWARD, AND CONSTRAINT CHECKING
----------------------------------------------------------------------

FUNCTION COMPUTE_GROUP_METRICS(plan, Z):
    // Uses the final DRT plan to compute aggregated metrics.

    total_wait      ← 0
    max_wait        ← 0
    total_detourP       ← 0
    total_detour    ← 0
    total_walk      ← 0
    max_walk        ← 0
    total_veh_km    ← COMPUTE_TOTAL_VEHICLE_KM(plan)
    total_platoon_km← COMPUTE_TOTAL_PLATOON_KM(plan)

    n ← LENGTH(Z)

    FOR EACH r IN Z:
        pr ← EXTRACT_PER_REQUEST_METRICS(plan, r.id)
        total_wait   ← total_wait   + pr.wait_time
        total_detourP    ← total_detourP    + pr.in_vehicle_time
        total_detour ← total_detour + pr.detour_ratio
        total_walk   ← total_walk   + pr.walk_time

        max_wait ← MAX(max_wait, pr.wait_time)
        max_walk ← MAX(max_walk, pr.walk_time)
    END FOR

    metrics ← NEW GroupMetrics
    metrics.n_requests        ← n
    metrics.avg_wait_time     ← total_wait   / n
    metrics.max_wait_time     ← max_wait
    metrics.avg_in_vehicle_time ← total_detourP  / n
    metrics.avg_detour_ratio  ← total_detour / n
    metrics.avg_walk_time     ← total_walk   / n
    metrics.max_walk_time     ← max_walk
    metrics.total_veh_km      ← total_veh_km
    metrics.total_platoon_km  ← total_platoon_km

    RETURN metrics
END FUNCTION


FUNCTION CHECK_HARD_CONSTRAINTS(plan, metrics, params):
    // Enforce system-wide constraints:
    //   - every passenger wait ≤ WAIT_TIME_MAX_MIN
    //   - every passenger detour ≤ DETOUR_RATIO_MAX
    //   - every passenger walk ≤ WALK_TIME_MAX_MIN

    FOR EACH r IN plan.requests:
        pr ← EXTRACT_PER_REQUEST_METRICS(plan, r.id)
        IF pr.wait_time   > WAIT_TIME_MAX_MIN:
            RETURN FALSE
        END IF
        IF pr.detour_ratio > DETOUR_RATIO_MAX:
            RETURN FALSE
        END IF
        IF pr.walk_time   > WALK_TIME_MAX_MIN:
            RETURN FALSE
        END IF
    END FOR
    RETURN TRUE
END FUNCTION


FUNCTION COMPUTE_REWARD(chosen_metrics, baseline_metrics, params):
    // Reward is defined relative to baseline stop-to-stop plan.
    // Positive reward = improvement, negative = worse.

    delta_wait   ← baseline_metrics.avg_wait_time        - chosen_metrics.avg_wait_time
    delta_detourP    ← baseline_metrics.avg_in_vehicle_time  - chosen_metrics.avg_in_vehicle_time
    delta_walk   ← baseline_metrics.avg_walk_time        - chosen_metrics.avg_walk_time
    delta_veh_km ← baseline_metrics.total_veh_km         - chosen_metrics.total_veh_km
    delta_pl_km  ← chosen_metrics.total_platoon_km       // baseline platoon_km is assumed 0

    // We want:
    //   - smaller wait and detourP  → positive
    //   - smaller walking       → positive
    //   - fewer veh_km          → positive
    //   - more platoon_km       → positive

    reward ← 0
    reward ← reward + params.W_WAIT   * delta_wait
    reward ← reward + params.W_detourP    * delta_detourP
    reward ← reward + params.W_WALK   * delta_walk
    reward ← reward + params.W_VEH_KM * delta_veh_km
    reward ← reward + params.W_PLATOON_KM * delta_pl_km

    RETURN reward
END FUNCTION

----------------------------------------------------------------------
7. CONTEXT FOR THE BANDIT AND APPLYING THE PLAN
----------------------------------------------------------------------

FUNCTION EXTRACT_CONTEXT_FOR_GROUP(
    departure_slot,
    origin_zone_h3,
    stage1_summary,
    candidate_edges,
    baseline_metrics,
    Z
):

    ctx ← NEW GroupContext

    ctx.departure_slot            ← departure_slot
    ctx.origin_zone_h3            ← origin_zone_h3
    ctx.n_requests                ← LENGTH(Z)
    ctx.stage1_veh_required       ← stage1_summary.veh_required
    ctx.stage1_platoon_possible   ← stage1_summary.platoon_possible_demand
    ctx.stage1_platoon_feasible   ← stage1_summary.platoon_feasible_now

    ctx.n_candidate_edges         ← LENGTH(candidate_edges)
    ctx.max_passengers_on_edge    ← MAX_PASSENGERS(candidate_edges)
    ctx.sum_passengers_on_edges   ← SUM_PASSENGERS(candidate_edges)

    ctx.baseline_metrics          ← baseline_metrics

    RETURN ctx
END FUNCTION


FUNCTION FIND_BASELINE_ACTION(actions):
    FOR EACH a IN actions:
        IF a.type == "BASELINE_NO_PLATOON":
            RETURN a
        END IF
    END FOR
    RETURN NULL
END FUNCTION


PROCEDURE APPLY_CHOSEN_PLAN(plan, Z, all_vehicles):
    // Integrate the chosen plan into the running simulation:
    //   - update vehicle routes
    //   - update request status (assigned, departure times, etc.)
    //   - register platoon movements for statistics

    UPDATE_VEHICLE_ROUTES_FROM_PLAN(plan, all_vehicles)
    UPDATE_REQUEST_STATUS_FROM_PLAN(plan, Z)
    REGISTER_PLATOON_MOVES(plan)
END PROCEDURE

----------------------------------------------------------------------
8. BANDIT API PLACEHOLDERS
----------------------------------------------------------------------

FUNCTION BANDIT_INIT():
    // Initialize contextual bandit model (e.g., LinUCB, Thompson-SP ).
    RETURN initial_bandit_state
END FUNCTION

FUNCTION BANDIT_CHOOSE_ACTION(bandit_state, context, actions):
    // Given context and list of actions, return index in [0, len(actions)-1]
    // of the chosen action for exploration/exploitation.
    RETURN chosen_index
END FUNCTION

PROCEDURE BANDIT_UPDATE(bandit_state, context, chosen_index, reward):
    // Update bandit parameters based on observed reward.
END PROCEDURE
