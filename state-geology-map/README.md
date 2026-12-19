# Volcanic Rocks of Washington & Oregon

Square (1:1, 2160 x 2160 px) statewide thematic maps, in the spirit of
the classic "Volcanic Rocks of Idaho" figure. Each volcanic province, plus
granitic intrusive rocks, gets one strong color. Everything else is left
white, so the big story reads at a glance. Fonts, background, water,
logo and credit line match the county series in
[`../county-geology-map`](../county-geology-map).

| Province (key) | Washington | Oregon |
|---|---|---|
| `cascade_arc` | Cascade Arc: Oligocene–today lavas, plus SW WA's Eocene Northcraft andesites | DOGAMI's Western & High Cascades, Little Butte, Boring, Dalles groups |
| `simcoe` | Simcoe Volcanics, drawn from DNR's 1:100k units that name Simcoe | – |
| `high_lava_plains` | – | High Lava Plains, Harney Basin, Winema, Powder River, Lake Owyhee, Oregon-Idaho Graben... |
| `yellowstone` | – | McDermitt caldera only: the oldest caldera on the Yellowstone hotspot track |
| `strawberry` | – | Strawberry Volcanics |
| `crb` | Columbia River Basalt (all formations) | Columbia River Basalt, incl. Steens |
| `eocene_oligocene` | Eocene volcanics: Sanpoil & Klondike Mtn. (NE), Naches/Barlow Pass/Teanaway | John Day & Clarno |
| `siletzia` | Crescent Formation, Olympic/Willapa Hills Eocene–Oligocene basalts, Goble Volcanics | Siletz River Volcanics, Tillamook, Yachats, Hembre Ridge, Goble, coastal sills |
| `intrusive` | every intrusive unit | every intrusive unit (except Coast Range sills) |

The rules are in [`../maps/volcanic_provinces.py`](../maps/volcanic_provinces.py).
Oregon's OGDC-7 tags every unit with its volcanic province
(`ThematicTerraneGroup`), so the rules there are a lookup. Leftover
generic "Neogene/Quaternary volcanic rocks" are split at the Cascade
crest (-121.35°). Washington's DNR units are generic ("Andesite flows,
Oligocene"), so the province comes from age plus location. The exception
is the Simcoe field: its 1:250k lavas are unnamed and run continuously
into Mount Adams' lavas, so it comes from the named 1:100k units instead
and is cut out of the other provinces.

## Files

- `fetch_state.py --state WA|OR` -- writes `data/<st>_*`:
  - map units: WA DNR 1:250,000, the right scale for a whole state, from
    the live service; OR DOGAMI OGDC-7, shared download/cache layout with
    the county series. Units are cached raw in `data/<st>_units_raw.geojson`,
    so re-running after a rule change skips the download.
  - provinces: units grouped, dissolved and generalized (~120 m), then
    clipped to the shoreline
  - Census cartographic state/counties (shoreline), TIGER lakes, reservoirs
    and river reaches of 4 km² or more, and the cities in `CITIES`
- `build_map.py --state WA|OR` -- renders `<st>_volcanic_rocks.png`, with
  the legend (big swatch, name, and a detail line word-wrapped to its
  column), cities (dropped if they would overlap), neighbor names, and a
  100-mile scale bar. The extent grows until the logo and scale-bar
  corners are clear of the state. `--logo-corner` moves the logo; OR
  defaults to top-right.
- `build_map.py ... --palette cvd` -- colorblind-friendly variant,
  `<st>_volcanic_rocks_cvd.png`: Okabe-Ito hues
  (`volcanic_provinces.PROVINCES_CVD`), assigned so that provinces that
  touch differ in lightness or on the blue-yellow axis, with hatching
  where that isn't enough (Columbia River Basalt `///`, intrusive rocks
  `\\\`) and on the second province of each shared hue (Simcoe dots,
  McDermitt cross-hatch). Checked against simulated protanopia,
  deuteranopia and tritanopia.

## Usage

```bash
bash setup.sh                        # first time / fresh environment only
python3 fetch_state.py --state WA    # ~1 min
python3 build_map.py --state WA
python3 fetch_state.py --state OR    # ~5 min (OGDC-7 is ~100 MB, 120k units)
python3 build_map.py --state OR
python3 build_map.py --state OR --palette cvd   # colorblind-friendly variant
```

## Notes

- census.gov's firewall sometimes answers a TIGER file with a 200
  "Request Rejected" HTML page; it did for the 2024 Stevens County, WA
  water file. `tiger_zip` throws that page away and uses the same file
  from TIGER 2025 or 2023.
- Older (pre-Cenozoic) accreted volcanic arcs, such as the Wallowa terrane
  and the North Cascades metavolcanics, are left blank, like sediments.
  They are volcanic in origin but not part of the story these maps tell.
