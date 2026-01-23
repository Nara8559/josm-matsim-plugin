PROCEDURE STAGE1_ORIGIN_TIME_FILTER(
    SCENARIO,
    TIME_WINDOW_MIN,   15   // e.g. 15
    VEH_CAPACITY,       8  // e.g. 8
    MIN_PLATOON_VEH,    2  // e.g. 2
    MAX_VEH_ON_SITE      3 // e.g. 3 (optional)
):

    INPUT_FILE  ← SCENARIO + "_real_time.csv"
    trips       ← READ_CSV(INPUT_FILE)

    PARSE_DATETIME_COLUMN(trips, "time")

    // 1) Compute departure slot (round up)
    FOR EACH row IN trips:
        t        ← row["time"]
        t_floor  ← FLOOR_TO_MINUTE_WINDOW(t, TIME_WINDOW_MIN)
        slot     ← t_floor + TIME_WINDOW_MIN minutes

        row["time_floor_15"]  ← t_floor
        row["departure_slot"] ← slot
    END FOR

    // 2) Group by (departure_slot, o_h3)
    groups      ← GROUP_ROWS_BY(trips, ["departure_slot", "o_h3"])
    group_stats ← EMPTY_TABLE()

    FOR EACH (slot, origin_hex), group_rows IN groups:

        n_trips      ← COUNT_ROWS(group_rows)
        veh_required ← CEIL(n_trips / VEH_CAPACITY)

        platoon_possible_demand ← (veh_required ≥ MIN_PLATOON_VEH)
        platoon_feasible_now    ← (platoon_possible_demand AND veh_required ≤ MAX_VEH_ON_SITE)

        APPEND_ROW(group_stats, {
            "departure_slot"          : slot,
            "o_h3"                    : origin_hex,
            "n_trips"                 : n_trips,
            "veh_required"            : veh_required,
            "platoon_possible_demand" : platoon_possible_demand,
            "platoon_feasible_now"    : platoon_feasible_now
        })
    END FOR

    // 3) Merge back to trip level & keep only Stage-1-passed trips
    trips_with_stats ← LEFT_JOIN(
        trips,
        group_stats,
        on_columns = ["departure_slot", "o_h3"]
    )

    stage1_trips ← FILTER_ROWS(
        trips_with_stats,
        CONDITION = (row["platoon_possible_demand"] == TRUE)
    )

    // 4) Save
    WRITE_CSV(group_stats,  "platoon_origin_stage1_summary_" + SCENARIO + ".csv")
    WRITE_CSV(stage1_trips, "platoon_origin_stage1_trips_"   + SCENARIO + ".csv")

    RETURN stage1_trips
END PROCEDURE
