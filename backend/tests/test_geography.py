import asyncio
from pathlib import Path
from types import SimpleNamespace

import httpx

from app import geography


def test_pune_prototype_viewport_uses_bounded_kasba_peth_area():
    bounds = geography._viewport(18.5204, 73.8567)

    assert bounds["south"] == 18.511
    assert bounds["west"] == 73.846
    assert bounds["north"] == 18.528
    assert bounds["east"] == 73.866
    assert bounds["tile_x_min"] < bounds["tile_x_max"]
    assert bounds["tile_y_min"] < bounds["tile_y_max"]


def test_osm_map_xml_preserves_buildings_roads_areas_water_and_tree_points():
    payload = b"""<osm version="0.6">
      <bounds minlat="18.5" minlon="73.8" maxlat="18.6" maxlon="73.9"/>
      <node id="1" lat="18.52" lon="73.85"><tag k="natural" v="tree"/></node>
      <node id="2" lat="18.52" lon="73.851"/>
      <node id="3" lat="18.521" lon="73.851"/>
      <way id="10">
        <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/>
        <tag k="building" v="apartments"/><tag k="building:levels" v="4"/>
      </way>
      <way id="11">
        <nd ref="1"/><nd ref="2"/><tag k="highway" v="residential"/>
      </way>
      <way id="12">
        <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/>
        <tag k="leisure" v="park"/>
      </way>
      <way id="13">
        <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/>
        <tag k="natural" v="water"/>
      </way>
    </osm>"""

    features = geography._osm_map_features(payload, "Pune")
    by_kind = {feature["kind"]: feature for feature in features}

    assert set(by_kind) == {"building", "road", "green", "water", "tree"}
    assert by_kind["building"]["height_m"] == 12
    assert by_kind["building"]["height_source"] == "estimated_from_osm_levels"
    assert by_kind["tree"]["paths"] == [[[18.52, 73.85]]]


def test_osm_extract_must_cover_the_requested_area():
    bounds = geography._viewport(18.5204, 73.8567)
    payload = b"""<osm><bounds minlat="18.500" minlon="73.800" maxlat="18.600" maxlon="73.900"/></osm>"""

    assert geography._osm_extract_covers(payload, bounds)
    assert not geography._osm_extract_covers(
        b"""<osm><bounds minlat="18.500" minlon="73.800" maxlat="18.520" maxlon="73.900"/></osm>""",
        bounds,
    )


def test_bundled_osm_extract_contains_the_inspected_real_pune_coverage():
    class NoNetworkClient:
        async def post(self, *_args, **_kwargs):
            raise AssertionError("The bundled extract should load without Overpass.")

        async def get(self, *_args, **_kwargs):
            raise AssertionError("The bundled extract should load without a live OSM API.")

    extract = Path(__file__).parents[1] / "geography_data" / "pune-kasba-peth.osm"
    assert extract.is_file()
    features, error, available, partial, method = asyncio.run(
        geography._load_osm(NoNetworkClient(), "Pune", geography._viewport(18.5204, 73.8567), 18.5204, 73.8567)
    )
    counts = {
        kind: sum(feature["kind"] == kind for feature in features)
        for kind in ("building", "road", "green", "water", "tree")
    }

    assert error is None
    assert available is True
    assert partial is False
    assert method == "local OSM extract"
    assert counts == {"building": 5215, "road": 1155, "green": 19, "water": 11, "tree": 534}


def test_valid_empty_overpass_response_is_not_reported_as_unavailable(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"elements": []}

    class Client:
        async def post(self, *_args, **_kwargs):
            return Response()

        async def get(self, *_args, **_kwargs):
            raise AssertionError("A valid empty Overpass response should not call the fallback.")

    monkeypatch.setattr(geography, "OVERPASS_URL", "https://overpass.test/api")
    monkeypatch.setattr(geography, "OVERPASS_FALLBACK_URLS", ())
    monkeypatch.setattr(geography, "OSM_CACHE_FILE", "")
    features, error, available, partial, method = asyncio.run(
        geography._load_osm(Client(), "Pune", geography._viewport(18.5204, 73.8567), 18.5204, 73.8567)
    )

    assert features == []
    assert error is None
    assert available is True
    assert partial is False
    assert method == "Overpass API"


def test_unavailable_services_use_a_matching_persistent_cache(monkeypatch, tmp_path: Path):
    bounds = geography._viewport(18.5204, 73.8567)
    cache_key = f"pune-{bounds['south']:.3f}-{bounds['west']:.3f}"
    cache_path = tmp_path / f"{cache_key}.json"
    cached_data = {
        "city": {"id": "old-city-id", "name": "Pune"},
        "bounds": bounds,
        "features": [],
        "sources": {
            "osm": {"available": True, "cached": False, "error": None},
            "terrain": {"available": False, "cached": False, "error": "offline"},
        },
        "limitations": ["Original cached extract."],
    }
    geography._write_cache(cache_path, cached_data)
    monkeypatch.setattr(geography, "CACHE_DIRECTORY", tmp_path)
    monkeypatch.setattr(geography, "OSM_CACHE_FILE", "")
    geography._cache.clear()
    geography._cache_locks.clear()

    async def unavailable_osm(*_args, **_kwargs):
        return [], "all OSM endpoints unavailable", False, False, "unavailable"

    async def unavailable_elevation(*_args, **_kwargs):
        return [], "elevation endpoint unavailable"

    monkeypatch.setattr(geography, "_load_osm", unavailable_osm)
    monkeypatch.setattr(geography, "_load_elevation", unavailable_elevation)
    result = asyncio.run(geography.get_city_geography(
        SimpleNamespace(id="city-id", name="Pune", latitude=18.5204, longitude=73.8567),
    ))

    assert result["features"] == []
    assert result["sources"]["osm"]["available"] is True
    assert result["sources"]["osm"]["cached"] is True
    assert result["sources"]["osm"]["error"] == "all OSM endpoints unavailable"
    assert result["city"]["id"] == "city-id"
