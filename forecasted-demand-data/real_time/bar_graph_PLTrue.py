import csv
from collections import Counter  # still used just for convenience in union of keys
import numpy as np
import matplotlib.pyplot as plt

# ------------------- PARAMETERS -------------------

SCENARIO = "S4"  # "base", "S1", "S2", "S3", "S4"

# Original CSV file (your full data)
CSV_FILE = f"platoon_segments_stage2_edge_load_10min_{SCENARIO}.csv"

# New CSV file (only rows where need_2plus_vehicles is True)
OUT_FILE = f"platoon_segments_stage2_edge_load_{SCENARIO}_PLTrue.csv"

# Corridors you care about: (label, u_start, v_end)
CORRIDORS = [
    ("u=732 to v=665", 732, 665),
    ("u=316 to v=240", 316, 240),
    ("u=396 to v=457", 396, 457),
    ("u=457 to v=972", 457, 972),
    ("u=585 to v=1412", 585, 1412),
]

# For each corridor:
#   label -> { departure_slot -> max_passengers_on_edge }
corridor_max = {label: {} for (label, _, _) in CORRIDORS}

# ------------------- READ + FILTER + WRITE -------------------

with open(CSV_FILE, mode="r", newline="", encoding="utf-8") as fin, \
     open(OUT_FILE, mode="w", newline="", encoding="utf-8") as fout:

    reader = csv.DictReader(fin)
    fieldnames = reader.fieldnames

    writer = csv.DictWriter(fout, fieldnames=fieldnames)
    writer.writeheader()

    for row in reader:
        # Filter on need_2plus_vehicles
        need_2plus = row["need_2plus_vehicles"].strip().lower() == "true"
        if not need_2plus:
            continue

        # Keep the row in the filtered CSV (same format)
        writer.writerow(row)

        # Values used for corridor checks
        dep_slot = row["departure_slot"]
        u_val = int(row["u"])
        v_val = int(row["v"])
        passengers = int(row["passengers_on_edge"])

        # Update max passengers per corridor & departure slot
        for label, u_limit, v_limit in CORRIDORS:
            lo, hi = sorted((u_limit, v_limit))  # numeric range

            # Edge is inside this corridor if both u and v are between lo and hi
            if lo <= u_val <= hi and lo <= v_val <= hi:
                current_max = corridor_max[label].get(dep_slot, 0)
                if passengers > current_max:
                    corridor_max[label][dep_slot] = passengers

# ------------------- PREPARE DATA FOR BAR CHART -------------------

# All departure_slot values that appear in any corridor
all_slots = sorted(
    set().union(*(set(d.keys()) for d in corridor_max.values()))
)

x = np.arange(len(all_slots))          # positions on x-axis
num_corridors = len(CORRIDORS)
bar_width = 0.8 / num_corridors       # total width ~0.8, split across corridors
offset_start = -bar_width * (num_corridors - 1) / 2.0

colors = ["tab:blue", "tab:orange", "tab:green", "tab:red", "tab:purple"]

# ------------------- DRAW BAR CHART -------------------

plt.figure(figsize=(12, 6))

for i, (label, _, _) in enumerate(CORRIDORS):
    # For each slot, get the max passengers (0 if no segment in this corridor)
    max_vals = [corridor_max[label].get(slot, 0) for slot in all_slots]

    plt.bar(
        x + offset_start + i * bar_width,
        max_vals,
        width=bar_width,
        label=label,
        color=colors[i % len(colors)],   # different color for each corridor
    )

plt.xlabel("Departure slot")
plt.ylabel("Maximum passengers on a segment (need_2plus_vehicles = True)")
plt.title(f"Max passengers per departure slot by corridor – {SCENARIO}")

plt.xticks(x, all_slots, rotation=45, ha="right")
plt.legend()
plt.tight_layout()
plt.show()

print(f"Done. Filtered file saved as: {OUT_FILE}")
