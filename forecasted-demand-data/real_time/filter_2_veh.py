import pandas as pd

# Read the original stage 2 file
df = pd.read_csv("platoon_segments_stage2_edge_load_S4.csv")

# Keep only rows where need_2plus_vehicles is True
df = df[df["need_2plus_vehicles"] == True].copy()

# Make sure departure_slot is a datetime
df["departure_slot"] = pd.to_datetime(df["departure_slot"])

# Group by each departure_slot (each 15-minute slot)
for dep_time, group in df.groupby("departure_slot"):
    # dep_time is a Timestamp -> format like 7_15am for filename
    # (Windows does not like ':' in filenames, so use '_' instead)
    time_str = dep_time.strftime("%I_%M%p").lower()  # e.g. '07_15am'
    time_str = time_str.lstrip("0")                  # -> '7_15am'

    file_name = f"Stage_2_{time_str}.csv"

    # Save this slot to its own CSV
    group.to_csv(file_name, index=False)
    print(f"Saved {file_name}")
