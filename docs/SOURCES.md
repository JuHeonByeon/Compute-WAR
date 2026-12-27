# Geographic source notes
- World land: Natural Earth ne_110m_land, 1:110m, public-domain dataset, https://www.naturalearthdata.com/about/terms-of-use/ , downloaded 2026-12-27 from https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_land.zip . Converted with ogr2ogr -f GeoJSON -lco COORDINATE_PRECISION=5. Bundled frontend/public/data/land.geojson (world overview only, not road-level geography). 
- City coordinates public reference, not user location; map data agent documents exact source and local OSM data receipt/attribution if available. 
- H3 cells generated at res10 from coordinates, cite https://h3geo.org/docs/core-library/restable/ and https://h3geo.org/docs/library/terminology/. H3 res10 cells average area 0.015 km², area varies. 
- Map rendering: MapLibre GL JS https://maplibre.org/maplibre-gl-js/docs/; all map data local in demo. No Google/Tmap/Naver asset copying. When OSM data used, ODbL attribution © OpenStreetMap contributors linked https://www.openstreetmap.org/copyright. No public standard tile bulk downloads. 

- Neighborhood data: successfully materialized one public official OpenFreeMap z13 tile; offline GDAL conversion into roads, road labels, water and buildings layers. See frontend/public/data/SOURCES.md for exact URL, source hash, data license, limitations; no runtime tile requests.

- Country boundaries: official Natural Earth admin-0 110m data, 177 features, source and terms listed in frontend/public/data/SOURCES.md. Real geographic reference only, not virtual ownership.
