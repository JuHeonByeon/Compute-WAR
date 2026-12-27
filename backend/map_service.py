"""Offline, deterministic H3 demo geography for Compute War.

Real coordinates are only a basemap reference. The regions and factions are
fictional game state, not administrative or property boundaries. No GPS or
other location input is accepted; no external network is used at runtime.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from typing import Any

import h3

# Fixed public city reference point from UNGEGN/GNS, not a player's location.
# https://ungegn.un.org/dashboard/cities/details?id=2640
DEMO_CENTER_LAT = 37.351389
DEMO_CENTER_LON = 127.945278
H3_RESOLUTION = 10
DEMO_RADIUS = 5
ALLOWED_RADII = (5, 6, 8, 10)
SPAWN_DISTANCE = 3
FACTIONS = ("aster", "novaris", "vesper")


def _center(cell: str) -> list[float]:
    lat, lon = h3.cell_to_latlng(cell)
    return [lon, lat]


def _boundary(cell: str) -> list[list[float]]:
    """Convert H3 lat/lng to RFC 7946 lon/lat, closed CCW exterior."""
    ring = [[lon, lat] for lat, lon in h3.cell_to_boundary(cell)]
    # Signed shoelace area. Demo is nowhere near the antimeridian.
    signed = sum(
        p[0] * q[1] - q[0] * p[1]
        for p, q in zip(ring, ring[1:] + ring[:1])
    )
    if signed < 0:
        ring.reverse()
    return ring + [list(ring[0])]


def _spawns(origin: str) -> dict[str, str]:
    ring3 = [c for c in h3.grid_disk(origin, SPAWN_DISTANCE)
             if h3.grid_distance(origin, c) == SPAWN_DISTANCE]
    # Center plus opposite ring-three cells. Sorting by index breaks ties,
    # yielding identical spawns regardless of H3 traversal order.
    east = max(ring3, key=lambda c: (_center(c)[0], c))
    west = max(
        (c for c in ring3 if c != east),
        key=lambda c: (h3.grid_distance(east, c), -_center(c)[0], c),
    )
    seeds = dict(zip(FACTIONS, (origin, east, west), strict=True))
    assert all(h3.grid_distance(a, b) >= 3
               for a in seeds.values() for b in seeds.values() if a != b)
    return seeds


@lru_cache(maxsize=len(ALLOWED_RADII))
def _build_map(radius: int) -> dict[str, Any]:
    origin = h3.latlng_to_cell(DEMO_CENTER_LAT, DEMO_CENTER_LON, H3_RESOLUTION)
    cells = set(h3.grid_disk(origin, radius))
    spawns = _spawns(origin)
    owner_by_seed = {cell: faction for faction, cell in spawns.items()}
    ordered = sorted(cells, key=lambda c: (h3.grid_distance(origin, c), c))
    features = []
    bounds: list[list[float]] = []
    for index, cell in enumerate(ordered, start=1):
        center = _center(cell)
        ring = _boundary(cell)
        bounds.extend(ring)
        faction_id = owner_by_seed.get(cell)
        neighbors = sorted((set(h3.grid_disk(cell, 1)) - {cell}) & cells)
        # Pentagons are not playable under the six-edge tile rule. None occur
        # in this compact demo. Actual global expansion needs explicit handling
        # of H3's pentagons and antimeridian in its own implementation.
        features.append({
            "type": "Feature",
            "id": cell,
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {
                "id": cell,
                "neighbors": neighbors,
                "name": (f"{faction_id.title()} Capital" if faction_id
                         else f"Sector {index:02d}"),
                "spawn_faction": faction_id,
                "claimable": not h3.is_pentagon(cell),
                "center": center,
                "cell_area_km2": h3.cell_area(cell, unit="km^2"),
            },
        })
    return {
        "type": "FeatureCollection",
        "bbox": [min(p[0] for p in bounds), min(p[1] for p in bounds),
                 max(p[0] for p in bounds), max(p[1] for p in bounds)],
        "features": features,
        "metadata": {
            "schema_version": 1,
            "resolution": H3_RESOLUTION,
            "demo_radius": radius,
            "center": [DEMO_CENTER_LON, DEMO_CENTER_LAT],
            "center_h3": origin,
            "coordinate_reference": "UNGEGN World Geographical Names public city reference",
            "coordinate_source": "https://ungegn.un.org/dashboard/cities/details?id=2640",
            "fictional_game_territory": True,
        },
    }


def get_map(radius: int = DEMO_RADIUS) -> dict[str, Any]:
    """Return a defensive copy of a bounded server-authoritative game map.

    Radius is chosen by the game service from the allowed progression steps,
    never from an unconstrained client request. IDs, names, areas, polygons
    and capitals are stable; the next concentric rings only append neutrals.
    """
    if type(radius) is not int or radius not in ALLOWED_RADII:
        raise ValueError(f"radius must be one of {ALLOWED_RADII}")
    return deepcopy(_build_map(radius))


if __name__ == "__main__":
    # Optional data generation tool for local review or fixtures.
    import json
    print(json.dumps(get_map(), ensure_ascii=False, separators=(",", ":")))
