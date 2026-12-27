"""Offline geographic game districts for Compute War CITY v4.

The three center points are public city reference coordinates. These small H3
clusters are fictional playable districts, NOT actual municipal/district or
property boundaries, and their fictional alliance affiliations carry no
real-world political meaning. No GPS/user-location input or network is used.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from typing import Any

import h3


H3_RESOLUTION = 10
INITIAL_RADIUS = 5
ALLOWED_RADII = (5, 6, 8, 10)

# Public UNGEGN World Geographical Names (source NGA GEOnet Names Server).
# Values intentionally retain only the fields in CONTRACT_V4.
CITY_DEFS: dict[str, dict[str, Any]] = {
    "wonju": {
        "id": "wonju", "name": "원주", "center": [127.945278, 37.351389],
        "alliance_id": "aster",
    },
    "chuncheon": {
        "id": "chuncheon", "name": "춘천", "center": [127.734167, 37.874722],
        "alliance_id": "novaris",
    },
    "gangneung": {
        "id": "gangneung", "name": "강릉", "center": [128.9, 37.75],
        "alliance_id": "vesper",
    },
}
_CITY_COORDINATE_SOURCES = {
    "wonju": "https://ungegn.un.org/dashboard/cities/details?id=2640",
    "chuncheon": "https://ungegn.un.org/dashboard/cities/details?id=2587",
    "gangneung": "https://ungegn.un.org/dashboard/cities/details?id=2591",
}


def _center(cell: str) -> list[float]:
    lat, lon = h3.cell_to_latlng(cell)
    return [lon, lat]


def _closed_ccw_ring(cell: str) -> list[list[float]]:
    """Convert to GeoJSON order (lon, lat), explicitly close exterior ring."""
    ring = [[lon, lat] for lat, lon in h3.cell_to_boundary(cell)]
    # These compact South Korean districts are nowhere near the date line.
    signed_area2 = sum(
        p[0] * q[1] - q[0] * p[1]
        for p, q in zip(ring, ring[1:] + ring[:1])
    )
    if signed_area2 < 0:
        ring.reverse()
    return ring + [list(ring[0])]


@lru_cache(maxsize=len(CITY_DEFS) * len(ALLOWED_RADII))
def _city_features(city_id: str, radius: int) -> dict[str, Any]:
    city = CITY_DEFS[city_id]
    lon, lat = city["center"]
    origin = h3.latlng_to_cell(lat, lon, H3_RESOLUTION)
    cells = set(h3.grid_disk(origin, radius))
    # Adding a ring never changes the stable index/name for an existing cell.
    ordered_cells = sorted(cells, key=lambda c: (h3.grid_distance(origin, c), c))
    features: list[dict[str, Any]] = []
    points: list[list[float]] = []
    for idx, cell in enumerate(ordered_cells, start=1):
        ring = _closed_ccw_ring(cell)
        points.extend(ring)
        features.append({
            "type": "Feature",
            "id": cell,
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {
                "id": cell,
                "city_id": city_id,
                "name": f"{city['name']} 셀 {idx:03d}",
                "neighbors": sorted((set(h3.grid_disk(cell, 1)) - {cell}) & cells),
                "center": _center(cell),
                "cell_area_km2": h3.cell_area(cell, unit="km^2"),
                # H3 has global pentagons; these deployment clusters contain
                # none. Any future global game must make them nonclaimable or
                # handle them explicitly. No real ownership or alliance implied.
                "claimable": not h3.is_pentagon(cell),
                "spawn_faction": None,
            },
        })
    bbox = [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]
    return {"center_h3": origin, "bbox": bbox, "features": features}


def get_city_map(radii: dict[str, int] | None = None) -> dict[str, Any]:
    """Return independent, bounded FeatureCollection for all three cities.

    Server controls city progression. Omitted city radii default to stage 5.
    No arbitrary user center, unlimited radius, or global H3 materialization.
    """
    if radii is None:
        radii = {}
    if not isinstance(radii, dict) or any(k not in CITY_DEFS for k in radii):
        raise ValueError("radii must be a dict keyed by a known city id")
    active_radii = {}
    for city_id in CITY_DEFS:
        value = radii.get(city_id, INITIAL_RADIUS)
        if type(value) is not int or value not in ALLOWED_RADII:
            raise ValueError(f"invalid radius for {city_id}: allowed {ALLOWED_RADII}")
        active_radii[city_id] = value

    all_features: list[dict[str, Any]] = []
    city_metadata: dict[str, Any] = {}
    all_ids: set[str] = set()
    for city_id, radius in active_radii.items():
        result = _city_features(city_id, radius)
        features = result["features"]
        ids = {f["id"] for f in features}
        if all_ids.intersection(ids):
            raise RuntimeError("configured city game clusters must be disjoint")
        all_ids.update(ids)
        all_features.extend(features)
        city_metadata[city_id] = {
            "center": CITY_DEFS[city_id]["center"],
            "center_h3": result["center_h3"],
            "bbox": result["bbox"],
            "radius": radius,
            "total_cells": len(features),
            "coordinate_source": _CITY_COORDINATE_SOURCES[city_id],
            # Globe/continent data are present for all cities; detailed street
            # features are shipped only around the public Wonju demo seed.
            "street_detail_available": city_id == "wonju",
        }
    boxes = [meta["bbox"] for meta in city_metadata.values()]
    return deepcopy({
        "type": "FeatureCollection",
        "bbox": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes)],
        "features": all_features,
        "metadata": {
            "schema_version": 4,
            "resolution": H3_RESOLUTION,
            "radii": active_radii,
            "cities": city_metadata,
            "fictional_game_territory": True,
            "coverage_notice": (
                "Public city centroids, not municipal boundaries. "
                "Detailed offline street layer limited to Wonju; geographic "
                "world overview only for Chuncheon and Gangneung."
            ),
        },
    })


if __name__ == "__main__":
    import json
    print(json.dumps(get_city_map(), ensure_ascii=False, separators=(",", ":")))
