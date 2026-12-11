# Digital Twin Phase 1: Pune Urban Geometry

## Prototype extent and inspected coverage

The prototype is the Kasba Peth–Shaniwar Wada heritage core in central Pune:

- South / west: `18.511°N, 73.846°E`
- North / east: `18.528°N, 73.866°E`
- Approximate extent: `2.1 km` east–west by `1.9 km` north–south
- Projection: local equirectangular metres centered on the selected bounds;
  Leaflet and the OSM basemap use the same WGS84 latitude/longitude bounds.

The bounds were checked against the official OpenStreetMap Map API on
2026-12-09 before choosing this prototype. The extract contained:

| OSM geometry | Count |
| --- | ---: |
| Closed building ways | 5,215 |
| Highway ways | 1,155 |
| Green-area ways | 19 |
| Water ways | 11 |
| `natural=tree` nodes | 534 |
| Raw buildings tagged with `height` | 35 |
| Numeric `height` values used by the scene | 31 |
| Raw buildings tagged with `building:levels` | 23 |
| Numeric level values used by the scene | 19 |

These are extract-time counts, not fixed inventory or a completeness claim.
OpenStreetMap coverage can change. OSM relations/multipolygons are not
reconstructed by this prototype, so some complex park/water boundaries may be
omitted. No administrative boundary is inferred.

## Geometry and visual encodings

- **Buildings:** Individual closed OSM footprints are extruded and batched into
  a static mesh. OSM `height` is used first; `building:levels` is converted at
  3 m per level. Buildings without either tag receive a deterministic
  illustrative 4.5–7.75 m display height and are counted as footprint-only.
- **Roads:** OSM highway paths become separate, width-aware surface meshes.
  Tagged `width` or `lanes` is preferred; otherwise road hierarchy supplies a
  clearly illustrative display width.
- **Green and water:** Closed OSM ways are separate polygon surfaces.
  `waterway` line features become separate narrow blue surfaces.
- **Trees:** Mapped `natural=tree` points are modeled individually using
  instanced low-poly trees. Additional procedural trees are placed only inside
  mapped green polygons and are illustrative, not OSM records.
- **Terrain:** The existing NASA SRTM 90 m elevation source via OpenTopoData is
  retained as a generalized terrain mesh. Missing elevation remains a neutral
  flat fallback.
- **Policy route:** Existing selection, annual timelines, and route remain
  intact. Phase 1 does not add policy-driven city evolution or geocode
  interventions.

Attribution (`© OpenStreetMap contributors`, ODbL 1.0) and data limitations are
shown in the Digital Twin and policy-specific future views.

## OSM retrieval, partial data, and offline cache

The repository includes the genuine 2026-12-09 OSM XML extract at
`backend/geography_data/pune-kasba-peth.osm`; it is loaded locally first, so
the selected prototype renders without a live OSM service. Replace it with
`CLIMATEVERSE_OSM_CACHE_FILE` to supply a newer or deployment-specific OSM XML
or JSON Map API extract. Local extracts are checked to ensure they cover the
requested bounds.

If no matching local extract is available, geographic retrieval uses:

1. `CLIMATEVERSE_OVERPASS_URL` (defaults to `https://overpass-api.de/api/interpreter`)
   with two attempts and a short backoff.
2. `https://overpass.private.coffee/api/interpreter` and
   `https://overpass.kumi.systems/api/interpreter`, also retried.
3. If Overpass is unavailable or partial, the free official OSM Map API for the
   bounded prototype extent.
4. If all live services fail, the matching persistent geographic cache.

On 2026-12-09 the configured Overpass endpoint returned a 502 capacity response
and fallback instances returned backend errors; the official OSM Map API
responded successfully for the selected bounds. Partial Overpass data is kept
if the official fallback also fails and is explicitly marked partial. A valid
empty OSM response remains an available, empty dataset; transport errors,
malformed responses, and missing datasets are marked unavailable.

Successful live results are persisted in
`backend/data/geography-cache/` by default. Override the directory with
`CLIMATEVERSE_GEOGRAPHY_CACHE_DIR`. The cached object is reused after service
failures, carries its source timestamp, and is not regenerated from synthetic
geometry.

To refresh the bundled extract, download a genuine OSM Map API extract covering
the same bounds and set `CLIMATEVERSE_OSM_CACHE_FILE` to its XML or JSON file
path. For example, the API extent is
`https://api.openstreetmap.org/api/0.6/map?bbox=73.846,18.511,73.866,18.528`.
The backend validates that the extract covers the configured bounds before
using it. The API is free and does not require a key; respect OSM service usage
policies and cache extracts rather than repeatedly downloading them.

## Performance and remaining limits

The prototype is small enough to render all 5,215 building footprints. Building
polygons are merged by geometry, road classes are batched, and tree models use
instancing. The scene uses demand-based rendering, a capped device pixel ratio,
and 2,048 px directional shadows. The terrain is a 10×10 sampled grid. No
high-resolution local terrain, verified building heights for most features,
full municipal coverage, multipolygon reconstruction, or intervention-level
locations are available.
