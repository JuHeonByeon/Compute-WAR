# Offline map sources (Compute War v3)
Civil geography references are independent of fictional-game hex ownership.

| File / source | Provenance and status | Attribution / limitations |
|---|---|---|
| land.geojson | Natural Earth 1:110m land, converted by integration lead from official Natural Earth download: https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_land.zip | Natural Earth public domain: https://www.naturalearthdata.com/about/terms-of-use/ ; world overview only, not accurate for street-level boundaries |
| Game H3 hexes | Runtime backend/map_service.py, h3-py 4.5.1, fixed UNGEGN city reference for Wonju https://ungegn.un.org/dashboard/cities/details?id=2640 | H3 Apache-2.0: https://github.com/uber/h3/blob/master/LICENSE ; 91 playable resolution-10 cells in demo radius; fictional region names; do not represent actual property or political claims |
| roads.geojson | 314 authentic line geometries derived from OpenFreeMap/OpenMapTiles transportation layer, OSM data, one z13 tile clipped to demo bbox | ODbL 1.0; styling categories are normalized (for example source class minor → residential for map rendering only, not an exact road legal classification) |
| roads_names.geojson | 82 authentic named line geometries from transportation_name layer, Korean names where available | ODbL 1.0; optional text labels; not complete naming |
| water.geojson | 7 polygons, source water layer | ODbL 1.0; coarse z13 geometry |
| buildings.geojson | 1 aggregate MultiPolygon from source building layer, generic footprint geometry (no address, POI identity, or individual building detail) | ODbL 1.0; optional; coarse z13 building aggregate |

## OpenFreeMap extract (all four derived GeoJSON files)
- Visible map credit: **[OpenFreeMap](https://openfreemap.org) · © [OpenMapTiles](https://www.openmaptiles.org/) · © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)**.
- Source TileJSON: https://tiles.openfreemap.org/planet. Official provider service terms: https://openfreemap.org/tos/. No live external URL or request from the game. One bounded developer read of one zoom-13 vector tile covering the demonstration district, not bulk tile retrieval.
- Exact source tile: https://tiles.openfreemap.org/planet/20261220_080001_pt/13/7007/3178.pbf (retrieved 2026-12-27; provider generation label 20261220_080001_pt). Size 71,351 bytes; SHA-256 41617aa4f4fb0cd09b9647e63f88e367992ca84dc08e8fd9fc3f81c0a3b34770.
- Conversion: GDAL MVT driver with tile z=13/x=7007/y=3178; reproject to EPSG:4326/RFC 7946, clip to requested demonstration vicinity bbox [127.930,37.339,127.959,37.364]; keep actual transportation lines only, selected source road class / optional source subclass, separate actual named road lines, generic water and building geometries. No address, contact, user geolocation, external provider credential or user data included.
- Data license: [Open Database License 1.0 (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). These derived layers are included as separate accessible GeoJSON files under that license. Keep ODbL database source/attribution and any required share-alike/derived database obligations when using/distributing them. They are not merged into the game state database, and are not relicensed as proprietary game code.
- Reproduction: one bounded source request, GDAL command `ogr2ogr -f GeoJSON -oo X=7007 -oo Y=3178 -oo Z=13 -t_srs EPSG:4326 -lco RFC7946=YES raw.geojson 3178.pbf transportation`, same for transportation_name, water, building; then `ogr2ogr -f GeoJSON -clipsrc 127.930 37.339 127.959 37.364 -lco RFC7946=YES clipped.geojson raw.geojson`. Source classification and name extraction only. Source data may move/update; the shipped files are the static offline extract.

Developer provenance: 2026-12-27. Public fixed Wonju city seed [longitude, latitude] = [127.945278, 37.351389], not user location. Initial bounded public Overpass road query returned HTTP 503 and alternate instance 504; one successful alternate OpenFreeMap tile read supplied real local geography. Do not poll public data servers in the runtime. Coverage outside the local source extent falls back to actual Natural Earth world land; full country/global street-level coverage and licensing/deployment review remain future work.

## Optional world overview country outlines
`countries.geojson`: Natural Earth public-domain 1:110m admin 0 countries v5.1.1, official https://naturalearth.s3.amazonaws.com/110m_cultural/ne_110m_admin_0_countries.zip (retrieved 2026-12-27; archive SHA-256 0f243aeac8ac6cf26f0417285b0bd33ac47f1b5bdb719fd3e0df37d03ea37110). Converted with GDAL to WGS84/RFC 7946, retaining only polygon geometry and Natural Earth NAME field (renamed to name), converted to MultiPolygon and retained only polygonal components (one source repair contained a nonpolygon fragment). 177 geographic outline features; all rings closed and coordinates checked. Source terms: https://www.naturalearthdata.com/about/terms-of-use/ . Geographic reference at low zoom only; does not represent a legal or political position or game claims, and is not authoritative boundary data for navigation.

## CITY v4 public center references
A game city is a compact fictional grid centered on a public geographical name reference, never a municipal or property boundary. UNGEGN World Geographical Names (coordinates from NGA GEOnet Names Server):
- Wonju 원주: [127.945278, 37.351389], https://ungegn.un.org/dashboard/cities/details?id=2640
- Chuncheon 춘천: [127.734167, 37.874722], https://ungegn.un.org/dashboard/cities/details?id=2587
- Gangneung 강릉: [128.9, 37.75], https://ungegn.un.org/dashboard/cities/details?id=2591

These are fixed public points and do not come from the user's location. Actual offline neighborhood road/water/aggregate building detail remains limited to the previously sourced single Wonju OpenFreeMap tile; Chuncheon and Gangneung have only global Natural Earth geographic land/country overview plus real H3 grid. No synthetic streets, external runtime requests, or claim of official municipal boundaries.
