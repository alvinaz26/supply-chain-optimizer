"""
distances.py — great-circle distance between two points, in miles.

Shipping cost on a lane = production cost at the factory
                        + (miles x cost-per-unit-mile rate).
"""

from math import radians, sin, cos, asin, sqrt

EARTH_RADIUS_MILES = 3958.8


def miles(lat1, lon1, lat2, lon2):
    """Haversine formula — good enough for network planning."""
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(a))
