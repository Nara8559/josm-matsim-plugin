import math
from pathlib import Path

import pandas as pd

# -----------------------
# PARAMETERS
# -----------------------
SCENARIO = "S4"   # <- change to "S1", "S2", "S3", "S4" when needed

CSV_FILE = f"{SCENARIO}_real_time_3.0x.csv"   # e.g. base_real_time.csv, S1_real_time.csv
TIME_WINDOW_MIN = 7.5
VEH_CAPACITY = 8
MIN_PLATOON_VEH = 2
MAX_VEH_ON_SITE = 3

# -----------------------
# 1. LOAD DATA
# -----------------------
data_path = Path(CSV_FILE)
if not data_path.exists():
    raise FileNotFoundError(f"Cannot find {data_path.resolve()}")

df = pd.read_csv(data_path)
df["time"] = pd.to_datetime(df["time"])

print("Total trips in dataset:", len(df))

# -----------------------
# 2. 15-MIN DEPARTURE SLOTS (ROUND UP)
#    07:00–07:15 -> 07:15, etc. (your rule)
# -----------------------
df["time_floor_15"] = df["time"].dt.floor(f"{TIME_WINDOW_MIN}min")
df["departure_slot"] = df["time_floor_15"] + pd.Timedelta(minutes=TIME_WINDOW_MIN)

# -----------------------
# 3. GROUP BY (departure_slot, origin hex)
#    we only require same origin; destinations may differ
# -----------------------
group_cols = ["departure_slot", "o_h3"]

group_stats = (
    df.groupby(group_cols)
      .size()
      .reset_index(name="n_trips")
)

# vehicles required at that origin/slot
group_stats["veh_required"] = group_stats["n_trips"].apply(
    lambda n: math.ceil(n / VEH_CAPACITY)
)

# where demand alone suggests >=2 vehicles
group_stats["platoon_possible_demand"] = group_stats["veh_required"] >= MIN_PLATOON_VEH

# where that's feasible with your current on-site fleet
group_stats["platoon_feasible_now"] = (
    (group_stats["veh_required"] >= MIN_PLATOON_VEH)
    & (group_stats["veh_required"] <= MAX_VEH_ON_SITE)
)

print("\nNumber of time–origin groups:")
print("  Total groups:", len(group_stats))
print("  Demand-based platoon groups (veh_required >= 2):",
      group_stats["platoon_possible_demand"].sum())
print("  Feasible now with current 3 vehicles:",
      group_stats["platoon_feasible_now"].sum())

# -----------------------
# 4. ATTACH INFO BACK TO TRIPS
# -----------------------
df = df.merge(group_stats, on=group_cols, how="left")

df_platoon_trips = df[df["platoon_possible_demand"].fillna(False)].copy()
share = 100 * len(df_platoon_trips) / len(df)

print("\nTrips that belong to origin-based platoon groups:", len(df_platoon_trips))
print(f"Share of trips with origin-based platooning potential: {share:.1f}%")

# -----------------------
# 5. SAVE RESULTS
# -----------------------
group_stats.to_csv(f"platoon_origin_stage1_summary_7.5min_{SCENARIO}.csv", index=False)
df_platoon_trips.to_csv(f"platoon_origin_stage1_trips_7.5min_{SCENARIO}.csv", index=False)

print("\nSaved:")
print(f" - platoon_origin_stage1_summary_7.5min_{SCENARIO}.csv")
print(f" - platoon_origin_stage1_trips_7.5min_{SCENARIO}.csv")
print("   Summary stats and trips that may benefit from platooning based on origin demand.")
