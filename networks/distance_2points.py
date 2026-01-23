import math

# Mean Earth radius in meters (good practical accuracy)
EARTH_RADIUS_M = 6371008.8

def distance_xy_deg(x1, y1, x2, y2):
    """
    Accurate distance between two points on Earth in METERS.
    x1, y1, x2, y2 are:
        x = longitude in degrees
        y = latitude in degrees
    """
    # Convert degrees to radians
    lon1 = math.radians(x1)
    lat1 = math.radians(y1)
    lon2 = math.radians(x2)
    lat2 = math.radians(y2)

    dlon = lon2 - lon1
    dlat = lat2 - lat1

    # Haversine formula
    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))

    distance_m = EARTH_RADIUS_M * c
    return distance_m
