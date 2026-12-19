"""
Fetches everything build_map.py needs for a statewide Washington or Oregon
geologic map and writes it to data/<state>_*.geojson:

  <state>_geology.geojson -- geologic map units, dissolved by shared color
      class (../maps/geology_classes.json) and generalized for state scale
  <state>_labels.json     -- legend wording from the undissolved units
      (../maps/geology_labels.py), so ages come from the state's own data
  <state>_faults.geojson / <state>_folds.geojson -- faults, anticlines and
      synclines, generalized
  <state>_state.geojson   -- the state's shoreline land (Census cartographic
      boundary, 1:500k)
  <state>_counties.geojson -- county lines in the state and its neighbors
  <state>_water.geojson   -- lakes, reservoirs and river reaches of
      WATER_MIN_M2 or more (TIGER AREAWATER) on and around the state
  <state>_roads.geojson   -- freeways and US highways (TIGER, refined by the
      repo's OSM extract exactly as in ../county-geology-map)
  <state>_places.geojson  -- the cities in CITIES, at Census town centers

Geology sources (all public, no key):
  - Washington: WA DNR 1:250,000 statewide geologic map (live service).
    At state scale the 1:100,000 map is ~10x more polygons than a 2160 px
    image can show, so the 250k map -- DNR's own statewide compilation --
    is the right scale. Crosswalk: ../maps/geology_wadnr.py
  - Oregon: DOGAMI OGDC-7, shared with ../county-geology-map (same cache
    layout, downloaded once). Crosswalk: ../maps/geology_ogdc.py

Usage:  python3 fetch_state.py --state WA
        python3 fetch_state.py --state OR
"""
import argparse
import json
import os
import sys

import geopandas as gpd
import requests
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import unary_union

sys.path.insert(0, "../county-geology-map")
sys.path.insert(0, "../maps")
import fetch_geology as fg  # noqa: E402
import geology_ogdc  # noqa: E402
import geology_wadnr  # noqa: E402
import volcanic_provinces  # noqa: E402

CB_STATES = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_state_500k.zip"
CB_COUNTIES = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_county_500k.zip"
TIGER = fg.TIGER
STATE_INFO = fg.STATE_INFO
CONTEXT_PAD = 1.2          # degrees of neighbors (roads, water, counties) around the state
WATER_MIN_M2 = 4_000_000   # lakes/reservoirs/river reaches >= 4 km^2
SIMPLIFY_M = 120           # generalization for units/lines (~0.4 px at 2160 px)
MIN_PART_M2 = 60_000       # drop unit fragments under ~0.06 km^2 (sub-pixel)
MIN_FAULT_M = 1500         # drop fault/fold pieces shorter than this
WA_250K = fg.DNR_250K
WA_UNITS, WA_FOLDS, WA_FAULTS = 8, 1, 2
ALBERS = "EPSG:5070"       # equal-area meters for generalizing

# Cities labeled on each map: in-state first (in priority order), then a
# few across the border for orientation.
CITIES = {
    "WA": [("53", "Seattle"), ("53", "Spokane"), ("53", "Tacoma"), ("53", "Vancouver"),
           ("53", "Bellingham"), ("53", "Yakima"), ("53", "Kennewick"), ("53", "Wenatchee"),
           ("53", "Olympia"), ("53", "Walla Walla"), ("53", "Port Angeles"),
           ("53", "Aberdeen"), ("53", "Moses Lake"), ("53", "Ellensburg"), ("53", "Pullman"),
           ("53", "Omak"), ("53", "Longview"), ("53", "Colville"), ("53", "Everett"),
           ("53", "Ritzville"), ("16", "Lewiston"), ("41", "Pendleton"),
           ("41", "Portland")],
    "OR": [("41", "Portland"), ("41", "Salem"), ("41", "Eugene"), ("41", "Bend"),
           ("41", "Medford"), ("41", "Klamath Falls"), ("41", "Pendleton"),
           ("41", "Coos Bay"), ("41", "Roseburg"), ("41", "Astoria"), ("41", "La Grande"),
           ("41", "Baker City"), ("41", "Ontario"), ("41", "Burns"), ("41", "Lakeview"),
           ("41", "The Dalles"), ("41", "Newport"), ("41", "John Day"),
           ("41", "Grants Pass"), ("41", "Corvallis"), ("41", "Prineville"),
           ("41", "Enterprise"), ("41", "Madras"), ("53", "Kennewick"),
           ("06", "Redding")],
}


def tiger_zip(url):
    """fg.cached(url), but checked: census.gov's firewall sometimes answers a
    file with a 200 "Request Rejected" HTML page (seen for the 2024 Stevens
    County, WA water file). Throw that away and fall back to the same file
    from the next or previous TIGER vintage, which changes little year to year."""
    import zipfile
    for year in ("2024", "2025", "2023"):
        u = url.replace("TIGER2024", f"TIGER{year}").replace("tl_2024_", f"tl_{year}_")
        path = fg.cached(u)
        if zipfile.is_zipfile(path):
            if year != "2024":
                print(f"  {os.path.basename(url)} rejected by census.gov; using TIGER{year}")
            return path
        os.remove(path)
    raise SystemExit(f"could not download {url}")


def generalize(geoms, crs=4326):
    """Dissolve, simplify in meters, drop sub-pixel parts; back to lon/lat."""
    s = gpd.GeoSeries(geoms, crs=crs).to_crs(ALBERS)
    g = unary_union(list(s.simplify(SIMPLIFY_M / 4).buffer(0))).simplify(SIMPLIFY_M).buffer(0)
    parts = [p for p in getattr(g, "geoms", [g]) if p.area >= MIN_PART_M2]
    back = gpd.GeoSeries(parts, crs=ALBERS).to_crs(4326).make_valid()
    return fg.clean_polygon(unary_union([g for g in back if g.area > 0]))


def arcgis_all(service, layer, fields, offset_deg=0.0005):
    """Every feature of an ArcGIS layer (paged by object id), generalized
    server-side by maxAllowableOffset to keep the download small."""
    base = f"{service}/{layer}/query"
    r = requests.get(base, params={"where": "1=1", "returnIdsOnly": "true", "f": "json"}, timeout=120)
    r.raise_for_status()
    ids = sorted(r.json()["objectIds"])
    feats = []
    for i in range(0, len(ids), 500):
        r = requests.post(base, data={"objectIds": ",".join(map(str, ids[i:i + 500])),
                                      "outFields": fields, "outSR": 4326,
                                      "maxAllowableOffset": offset_deg, "f": "geojson"}, timeout=300)
        r.raise_for_status()
        feats += r.json()["features"]
        print(f"  {len(feats)}/{len(ids)}", end="\r", flush=True)
    print()
    if len(feats) != len(ids):
        raise SystemExit(f"layer {layer}: got {len(feats)} of {len(ids)} features")
    return feats


def geology_wa():
    print("fetching DNR 1:250k map units ...")
    feats = arcgis_all(WA_250K, WA_UNITS, "MapUnit")
    units = sorted({f["properties"]["MapUnit"] for f in feats})
    dmu = {}
    for i in range(0, len(units), 50):
        where = "MapUnit IN (%s)" % ",".join("'%s'" % u.replace("'", "''") for u in units[i:i + 50])
        r = requests.post(f"{WA_250K}/{fg.DMU_250K}/query", data={
            "where": where, "outFields": "MapUnit,Name,Age,Description", "f": "json"}, timeout=120)
        r.raise_for_status()
        for f in r.json()["features"]:
            a = f["attributes"]
            dmu[a["MapUnit"]] = (a["Name"] or "", a["Age"] or "", a["Description"] or "")
    out = []
    for f in feats:
        if not f["geometry"]:
            continue
        unit = f["properties"]["MapUnit"]
        sym = fg.re.sub(r"_[NS][EW]$", "", unit)
        uname, age, desc = dmu.get(unit, ("", "", ""))
        out.append((shape(f["geometry"]).buffer(0), {
            "code": sym, "class": geology_wadnr.classify(sym, uname, age, desc),
            "name": uname, "age": age, "desc": desc[:400]}))

    return out


def simcoe_100k():
    """The Simcoe Mountains volcanic field from DNR's 1:100,000 map (see
    volcanic_provinces.SIMCOE_100K), cached in data/wa_simcoe_100k.geojson."""
    path = "data/wa_simcoe_100k.geojson"
    if not os.path.exists(path):
        x0, y0, x1, y1 = volcanic_provinces.SIMCOE_ENVELOPE
        env = {"xmin": x0, "ymin": y0, "xmax": x1, "ymax": y1, "spatialReference": {"wkid": 4326}}
        dmu = fg.dnr_dmu()
        out = []
        for f in fg.dnr_query(fg.UNITS_LAYER, env, "MAP_UNIT_100K"):
            sym = f["properties"]["MAP_UNIT_100K"]
            uname, age, desc = dmu.get(sym, ("", "", ""))
            if not volcanic_provinces.SIMCOE_100K.search(f"{uname} {desc}"):
                continue
            if geology_wadnr.classify(sym, uname, age, desc) not in ("cz_volcanic", "plutonic"):
                continue  # e.g. Troutdale Formation gravels that carry Simcoe clasts
            out.append({"type": "Feature", "properties": {"code": sym, "name": uname, "age": age},
                        "geometry": fg.round_coords(mapping(shape(f["geometry"]).buffer(0)), 5)})
        fg.write(out, path)
    return [shape(f["geometry"]) for f in json.load(open(path))["features"]]


def geology_or():
    """Statewide OGDC-7, read whole (it is Oregon's own compilation) and
    classified like ../county-geology-map's geology_or; clipping to the
    shoreline happens after dissolving, which is far faster than per unit."""
    if not os.path.exists(fg.OGDC_GDB):
        fg.geology_or(box(-117.3, 45.0, -117.2, 45.1))  # downloads + unpacks the bundle
    print("reading OGDC-7 map units ...")
    units = []
    gdf = gpd.read_file(fg.OGDC_GDB, layer="MapUnitPolys")
    gdf["geometry"] = gdf.simplify(150).buffer(0)  # feet; ~45 m, far below a pixel
    for r in gdf.to_crs(4326).itertuples():
        if r.geometry is None:
            continue
        cls = geology_ogdc.classify(r.ThematicRockType, r.ThematicAge, r.ThematicTerraneGroup,
                                    r.ThematicFormation, r.MapUnitName)
        units.append((r.geometry, {"code": r.MapUnit, "class": cls, "name": r.MapUnitName,
                                   "age": r.ThematicAge, "group": r.ThematicTerraneGroup,
                                   "formation": r.ThematicFormation}))
    return units


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True, type=str.upper, choices=sorted(STATE_INFO))
    args = ap.parse_args()
    st = args.state.lower()
    fips = STATE_INFO[args.state][0]
    os.makedirs("data", exist_ok=True)

    # ---- the state's land: Census cartographic boundary (shoreline) ----
    states = gpd.read_file(fg.cached(CB_STATES)).to_crs(4326)
    state = states[states.STATEFP == fips].geometry.iloc[0].buffer(0)
    x0, y0, x1, y1 = state.bounds
    clip = box(x0 - CONTEXT_PAD, y0 - CONTEXT_PAD, x1 + CONTEXT_PAD, y1 + CONTEXT_PAD)

    counties = fg.tiger_counties()
    near = counties[counties.intersects(clip)]

    # ---- water: big lakes/reservoirs/river reaches, in-state and around ----
    water = []
    for g_id in sorted(near.GEOID):
        w = gpd.read_file(tiger_zip(f"{TIGER}/AREAWATER/tl_2024_{g_id}_areawater.zip"))
        water += list(w[w.AWATER >= WATER_MIN_M2].geometry)
    water_g = gpd.GeoSeries(water, crs=4326).to_crs(ALBERS).simplify(80).buffer(0).to_crs(4326)
    fg.write([{"type": "Feature", "properties": {},
               "geometry": fg.round_coords(mapping(g), 4)} for g in water_g if not g.is_empty],
             f"data/{st}_water.geojson")
    in_water = unary_union([g for g in water_g if g.intersects(state)]).buffer(0)
    land = state.difference(in_water).buffer(0)
    fg.write([{"type": "Feature", "properties": {"role": "land"},
               "geometry": fg.round_coords(mapping(generalize([land])))}],
             f"data/{st}_state.geojson")

    cb = gpd.read_file(fg.cached(CB_COUNTIES)).to_crs(4326)
    cb = cb[cb.intersects(clip) & cb.STATEFP.isin(fg.NEIGHBOR_STATES)]
    fg.write([{"type": "Feature", "properties": {"state": c.STATEFP, "name": c.NAME},
               "geometry": fg.round_coords(mapping(c.geometry.simplify(0.001)), 4)}
              for c in cb.itertuples()], f"data/{st}_counties.geojson")

    # ---- geology: raw units cached, then grouped into provinces ----
    raw_path = f"data/{st}_units_raw.geojson"
    if not os.path.exists(raw_path):
        units = (geology_wa if args.state == "WA" else geology_or)()
        fg.write([{"type": "Feature", "properties": p,
                   "geometry": fg.round_coords(mapping(g), 5)}
                  for g, p in units if g is not None and not g.is_empty and g.area > 0], raw_path)
    feats = json.load(open(raw_path))["features"]

    print("grouping units into volcanic provinces ...")
    by_prov = {}
    for f in feats:
        g = shape(f["geometry"])
        c = g.representative_point()
        prov = volcanic_provinces.classify(args.state, f["properties"], c.x, c.y)
        if prov:
            by_prov.setdefault(prov, []).append(g)
    cut = None
    if args.state == "WA":
        simcoe = simcoe_100k()
        by_prov["simcoe"] = simcoe
        cut = unary_union(simcoe).buffer(0)
    land_prep = land.buffer(0.002)  # a hair past the shoreline; the outline covers the seam
    out = []
    for prov in volcanic_provinces.ORDER[args.state]:
        if prov not in by_prov:
            continue
        g = generalize(by_prov[prov])
        if cut is not None and prov != "simcoe":
            g = g.difference(cut)
        g = fg.clean_polygon(g.intersection(land_prep))
        km2 = gpd.GeoSeries([g], crs=4326).to_crs(ALBERS).area.iloc[0] / 1e6
        print(f"  {prov}: {len(by_prov[prov])} units, {km2:,.0f} km2")
        out.append({"type": "Feature", "properties": {"province": prov, "km2": round(km2)},
                    "geometry": fg.round_coords(mapping(g), 4)})
    fg.write(out, f"data/{st}_provinces.geojson")

    # ---- cities ----
    out = []
    for rank, (sfp, nm) in enumerate(CITIES[args.state]):
        pl = gpd.read_file(tiger_zip(f"{TIGER}/PLACE/tl_2024_{sfp}_place.zip"))
        hit = pl[(pl.NAME == nm) & pl.CLASSFP.str.startswith("C")]
        if hit.empty:
            raise SystemExit(f"no incorporated place {nm!r} in state {sfp}")
        p = hit.iloc[0]
        out.append({"type": "Feature",
                    "properties": {"name": nm, "rank": rank, "in_state": sfp == fips},
                    "geometry": mapping(Point(float(p.INTPTLON), float(p.INTPTLAT)))})
    fg.write(out, f"data/{st}_places.geojson")


if __name__ == "__main__":
    main()
