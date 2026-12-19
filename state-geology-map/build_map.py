"""
Renders a square (2160 x 2160 px) "Volcanic Rocks of <State>" map from the
files fetch_state.py wrote:

    python3 build_map.py --state WA   ->  wa_volcanic_rocks.png
    python3 build_map.py --state OR   ->  or_volcanic_rocks.png
    python3 build_map.py --state WA --palette cvd  ->  wa_volcanic_rocks_cvd.png

A thematic map in the spirit of the classic "Volcanic Rocks of Idaho"
figure: each volcanic province (plus granitic intrusive rocks) gets one
strong color and everything else is left blank, so the big story reads
at a glance -- the Cascade Arc, the Columbia River flood basalts, the
seafloor basalts of Siletzia. Provinces and their wording live in
../maps/volcanic_provinces.py; fonts, background, logo and credit line
match the county series in ../county-geology-map.
"""
import argparse
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.patheffects as pe
from matplotlib.patches import Rectangle
import cartopy.crs as ccrs
import numpy as np
import shapely
from shapely.geometry import box, shape
from shapely.ops import unary_union

MAPS_DIR = "../maps"
sys.path.insert(0, MAPS_DIR)
sys.path.insert(0, "../county-geology-map")
import volcanic_provinces as vp  # noqa: E402
from fetch_geology import STATE_INFO, clean_polygon  # noqa: E402

# ---------- fonts ----------
FONT_DIR = "/usr/share/fonts/truetype/google-fonts/"
f_bold = fm.FontProperties(fname=FONT_DIR + "Poppins-Bold.ttf")
f_reg = fm.FontProperties(fname=FONT_DIR + "Poppins-Regular.ttf")
f_med = fm.FontProperties(fname=FONT_DIR + "Poppins-Medium.ttf")

# ---------- colors (background, water, lines: same as the county series) ----------
BG = "#f7f6f2"
INK = "#2b2a26"
WATER = "#BCD6EC"
WATER_EDGE = "#7FA6C8"
NEIGHBOR_LAND = "#e3e1da"
STATE_LAND = "white"

# Neighbor names, placed by hand in open ground (lon, lat).
NEIGHBOR_NAMES = {
    "WA": [("BRITISH COLUMBIA", -120.3, 49.35), ("IDAHO", -116.35, 47.3),
           ("OREGON", -119.4, 45.3), ("PACIFIC\nOCEAN", -125.0, 46.9)],
    "OR": [("WASHINGTON", -119.6, 46.45), ("IDAHO", -116.1, 43.9),
           ("CALIFORNIA", -121.7, 41.45), ("NEVADA", -118.3, 41.45),
           ("PACIFIC\nOCEAN", -125.4, 43.9)],
}
CREDIT = {
    "WA": "Washington DNR 1:250,000 Geologic Map",
    "OR": "DOGAMI Oregon Geologic Data Compilation (OGDC-7)",
}

ap = argparse.ArgumentParser(description=__doc__,
                             formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--state", required=True, type=str.upper, choices=sorted(STATE_INFO))
ap.add_argument("--logo-corner", choices=["bottom-right", "top-right"],
                help="where the logo sits inside the map frame (default: off the state -- "
                     "top-right for OR, whose southeast corner reaches the frame)")
ap.add_argument("--palette", choices=["standard", "cvd"], default="standard",
                help="cvd: colorblind-friendly variant (Okabe-Ito hues, hatching where "
                     "two provinces share a hue), like ../county-geology-map's")
ap.add_argument("--out", help="output PNG path (default <state>_volcanic_rocks[_cvd].png)")
args = ap.parse_args()
st = args.state.lower()
logo_corner = args.logo_corner or {"OR": "top-right"}.get(args.state, "bottom-right")
state_fips, state_name = STATE_INFO[args.state]

# province -> (fill, hatch)
COLOR = (vp.PROVINCES_CVD if args.palette == "cvd" else
         {k: (c, None) for k, c in vp.PROVINCES.items()})
HATCH_COLOR = "#2b2a26"
plt.rcParams["hatch.linewidth"] = 0.6

provinces = {f["properties"]["province"]: clean_polygon(shape(f["geometry"]))
             for f in json.load(open(f"data/{st}_provinces.geojson"))["features"]}
state_land = clean_polygon(shape(json.load(open(f"data/{st}_state.geojson"))["features"][0]["geometry"]))
water = [clean_polygon(shape(f["geometry"])) for f in json.load(open(f"data/{st}_water.geojson"))["features"]]
counties = json.load(open(f"data/{st}_counties.geojson"))["features"]
places = json.load(open(f"data/{st}_places.geojson"))["features"]

# ---------- figure: exactly square ----------
FIG, DPI = 10, 216
fig = plt.figure(figsize=(FIG, FIG), dpi=DPI)
fig.patch.set_facecolor(BG)
LEFT, WIDTH = 0.05, 0.90
MAP_TOP = 0.925

# ---------- legend (custom: big swatch, bold name, gray detail line) ----------
# Detail lines are measured and word-wrapped to their column, so a long
# one never runs into the next block; a row grows to fit its tallest entry.
keys = [k for k in vp.ORDER[args.state] if k in provinces]
COLS = 2
SW_W, SW_H = 0.042, 0.032
TEXT_DX = SW_W + 0.012
TITLE_PT, DETAIL_PT = 11.5, 7.6
DETAIL_LINE = 0.0145          # figure fraction per detail line
ROW_GAP = 0.016
col_w = WIDTH / COLS
text_w = col_w - TEXT_DX - 0.015
rows = -(-len(keys) // COLS)
renderer = fig.canvas.get_renderer()


def text_width(txt, font, size):
    t = fig.text(0, 0, txt, fontproperties=font, fontsize=size)
    w = fig.transFigure.inverted().transform(t.get_window_extent(renderer))[:, 0]
    t.remove()
    return w[1] - w[0]


def wrap(txt, font, size, width):
    # break at "; " first, then between words
    lines = []
    for part in txt.split("; "):
        cur = ""
        for word in part.split(" "):
            trial = f"{cur} {word}".strip()
            if cur and text_width(trial, font, size) > width:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    # re-join "; " pieces that fit on one line together
    out = [lines[0]]
    for ln in lines[1:]:
        if text_width(f"{out[-1]}; {ln}", font, size) <= width and not out[-1].endswith(","):
            out[-1] = f"{out[-1]}; {ln}"
        else:
            out.append(ln)
    return out


entries = []
for i, k in enumerate(keys):
    title, detail = vp.LABELS[args.state][k]
    entries.append((k, title, wrap(detail, f_reg, DETAIL_PT, text_w)))
grid = [[None] * COLS for _ in range(rows)]
for i, e in enumerate(entries):
    col, row = divmod(i, rows)  # fill down each column: reads top-to-bottom, left-to-right
    grid[row][col] = e
row_h = [max(SW_H + 0.004, 0.022 + DETAIL_LINE * max(len(e[2]) for e in r if e)) + ROW_GAP
         for r in grid]
LEGEND_BOTTOM = 0.045
legend_top = LEGEND_BOTTOM + sum(row_h)
y_top = legend_top
for r, h in zip(grid, row_h):
    for col, e in enumerate(r):
        if not e:
            continue
        k, title, lines = e
        x = LEFT + col * col_w
        fig.patches.append(Rectangle((x, y_top - SW_H), SW_W, SW_H, transform=fig.transFigure,
                                     facecolor=COLOR[k][0], hatch=COLOR[k][1],
                                     edgecolor=HATCH_COLOR if COLOR[k][1] else INK, linewidth=0.5))
        fig.text(x + TEXT_DX, y_top + 0.002, title, fontproperties=f_med, fontsize=TITLE_PT,
                 color=INK, va="top")
        fig.text(x + TEXT_DX, y_top - 0.022, "\n".join(lines), fontproperties=f_reg,
                 fontsize=DETAIL_PT, color="#5a584f", va="top", linespacing=1.35)
    y_top -= h

# ---------- map box and extent: state + margin, stretched to fill the box ----------
# Set in projected meters, so the map fills its box exactly (a lon/lat
# extent comes out curved in this projection and leaves dead space).
map_bottom = legend_top + 0.025
box_w_in = WIDTH * FIG
box_h_in = (MAP_TOP - map_bottom) * FIG
x0, y0, x1, y1 = state_land.bounds
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
proj = ccrs.NearsidePerspective(central_longitude=cx, central_latitude=cy,
                                satellite_height=4_000_000)
pc = ccrs.PlateCarree()
ax = fig.add_axes([LEFT, map_bottom, WIDTH, MAP_TOP - map_bottom], projection=proj)
ax.set_anchor("N")
ax.set_facecolor(WATER)
_ring = np.vstack([np.asarray(p.exterior.coords) for p in getattr(state_land, "geoms", [state_land])])
_xy = proj.transform_points(pc, _ring[:, 0], _ring[:, 1])[:, :2]
(px0, py0), (px1, py1) = _xy.min(axis=0), _xy.max(axis=0)
pcx, pcy = (px0 + px1) / 2, (py0 + py1) / 2
# extra room below for the scale bar and logo, and around for neighbor names
half_w, half_h = (px1 - px0) / 2 * 1.07, (py1 - py0) / 2 * 1.16
target = box_w_in / box_h_in
if half_w / half_h > target:
    half_h = half_w / target
else:
    half_w = half_h * target
# Grow the extent until the logo corner and the scale-bar corner are off
# the state (Oregon's corners reach the frame at the default margin).
LOGO_PATH = "../assets/ingalls_weather_logo.png"
logo_img = plt.imread(LOGO_PATH) if os.path.exists(LOGO_PATH) else None
LOGO_FRAC = 0.10                                   # of the map's width
INSET_IN = 22 / DPI
logo_hw = (LOGO_FRAC * box_w_in * (logo_img.shape[0] / logo_img.shape[1]) if logo_img is not None
           else 0) / box_h_in
corners = [  # (x0, y0, x1, y1) as fractions of the map box, with a little air
    (1 - LOGO_FRAC - 2 * INSET_IN / box_w_in, 0, 1, logo_hw + 2 * INSET_IN / box_h_in)
    if logo_corner == "bottom-right" else
    (1 - LOGO_FRAC - 2 * INSET_IN / box_w_in, 1 - logo_hw - 2 * INSET_IN / box_h_in, 1, 1),
    (0, 0, 0.30, 0.09),                           # scale bar
]
state_proj = shapely.transform(
    state_land, lambda xy: proj.transform_points(pc, xy[:, 0], xy[:, 1])[:, :2]).buffer(0)
for _ in range(30):
    xmin, ymin = pcx - half_w, pcy - half_h
    boxes = [box(xmin + a * 2 * half_w, ymin + b * 2 * half_h, xmin + c * 2 * half_w,
                 ymin + d * 2 * half_h) for a, b, c, d in corners]
    if not any(b.intersects(state_proj) for b in boxes):
        break
    half_w, half_h = half_w * 1.02, half_h * 1.02
ax.set_xlim(pcx - half_w, pcx + half_w)
ax.set_ylim(pcy - half_h, pcy + half_h)

# ---------- land: Natural Earth (Canada) + Census cartographic counties ----------
land = json.load(open(f"{MAPS_DIR}/land_slim.json"))
ax.add_geometries([shape(f["geometry"]) for f in land["features"]], crs=pc,
                  facecolor=NEIGHBOR_LAND, edgecolor="none", zorder=1)
county_geoms = [clean_polygon(shape(f["geometry"])) for f in counties]
ax.add_geometries(county_geoms, crs=pc, facecolor=NEIGHBOR_LAND, edgecolor="none", zorder=1.05)
ax.add_geometries([state_land], crs=pc, facecolor=STATE_LAND, edgecolor="none", zorder=1.1)

# ---------- provinces ----------
for k in keys:
    ax.add_geometries([provinces[k]], crs=pc, facecolor=COLOR[k][0],
                      edgecolor=COLOR[k][0], linewidth=0.15, zorder=2)
    if COLOR[k][1]:
        ax.add_geometries([provinces[k]], crs=pc, facecolor="none", edgecolor=HATCH_COLOR,
                          linewidth=0, hatch=COLOR[k][1], alpha=0.6, zorder=2.01)

# ---------- water on top (lakes, reservoirs, the Columbia, Puget Sound) ----------
ax.add_geometries([g for g in water if not g.is_empty], crs=pc, facecolor=WATER,
                  edgecolor="none", zorder=3)

# ---------- state lines (each state's dissolved counties), clipped to land ----------
land_mask = unary_union(county_geoms).buffer(0.003)
by_state = {}
for f, g in zip(counties, county_geoms):
    by_state.setdefault(f["properties"]["state"], []).append(g.buffer(0.0005))
for sfp, geoms in by_state.items():
    line = unary_union(geoms).boundary.intersection(land_mask)
    if sfp == state_fips:
        continue
    ax.add_geometries([line], crs=pc, facecolor="none", edgecolor="#9a978c",
                      linewidth=1.0, zorder=3.5)
# The state outline: its cartographic (shoreline) counties dissolved, so it
# follows the coast and border rivers but not rivers inside the state.
# Islands get a lighter line than the mainland.
outline = unary_union(by_state[state_fips])
parts = sorted(getattr(outline, "geoms", [outline]), key=lambda p: -p.area)
ax.add_geometries([parts[0].exterior], crs=pc, facecolor="none", edgecolor=INK,
                  linewidth=1.5, zorder=6)
ax.add_geometries([p.exterior for p in parts[1:] if p.area > 0.002], crs=pc,
                  facecolor="none", edgecolor=INK, linewidth=0.7, zorder=6)

# ---------- scale bar (miles), bottom-left inside the frame ----------
# Straight, in projected meters: true to scale near the map's center.
MILES = 100
(xa, xb), (ya, yb) = ax.get_xlim(), ax.get_ylim()
sx0, sy0 = xa + 0.03 * (xb - xa), ya + 0.035 * (yb - ya)
sx1 = sx0 + MILES * 1609.344
tick = 0.012 * (yb - ya)
ax.plot([sx0, sx1], [sy0, sy0], color=INK, linewidth=2.2, solid_capstyle="butt", zorder=10)
scale_artists = []
for frac, lab in [(0, "0"), (0.5, f"{MILES // 2}"), (1, f"{MILES} miles")]:
    px = sx0 + frac * (sx1 - sx0)
    ax.plot([px, px], [sy0, sy0 + tick], color=INK, linewidth=1.2, zorder=10)
    scale_artists.append(ax.text(
        px, sy0 + 1.6 * tick, lab, ha="left" if frac == 1 else "center", va="bottom",
        fontproperties=f_reg, fontsize=8.5, color=INK, zorder=10,
        path_effects=[pe.withStroke(linewidth=2.2, foreground="white", alpha=0.8)]))

# ---------- labels: neighbors, cities (no overlaps) ----------
fig.canvas.draw()
renderer = fig.canvas.get_renderer()
ax_box = ax.get_window_extent(renderer)
_lz = 0.15 * ax_box.width
_ly = ax_box.y1 - _lz if logo_corner == "top-right" else ax_box.y0
logo_zone = (ax_box.x1 - _lz, _ly, ax_box.x1, _ly + _lz)
_s0 = ax.transData.transform((sx0, sy0))
_s1 = ax.transData.transform((sx1, sy0))
scale_zone = (_s0[0] - 6, _s0[1] - 6, _s1[0] + 6, _s1[1] + 10)
taken = [logo_zone, scale_zone]


def overlaps(b1, b2, pad=3):
    return not (b1[2] + pad < b2[0] or b2[2] + pad < b1[0] or b1[3] + pad < b2[1] or b2[3] + pad < b1[1])


def bbox(artist):
    bb = artist.get_window_extent(renderer)
    return (bb.x0, bb.y0, bb.x1, bb.y1)


def in_frame(b):
    return (b[0] > ax_box.x0 + 4 and b[2] < ax_box.x1 - 4 and
            b[1] > ax_box.y0 + 4 and b[3] < ax_box.y1 - 4)


taken += [bbox(t) for t in scale_artists]
for name, lon, lat in NEIGHBOR_NAMES[args.state]:
    t = ax.text(lon, lat, name, transform=pc, ha="center", va="center", fontproperties=f_med,
                fontsize=10.5, color="#8d8a80" if "OCEAN" not in name else "#5f86ad",
                linespacing=1.1, zorder=7)
    b = bbox(t)
    if in_frame(b):
        taken.append(b)
    else:
        t.remove()


def place_label(lon, lat, text, font, size, ms):
    xy = ax.transData.transform(proj.transform_point(lon, lat, pc))
    dot = (xy[0] - ms, xy[1] - ms, xy[0] + ms, xy[1] + ms)
    if not in_frame(dot) or any(overlaps(dot, t, 0) for t in taken):
        return False
    off = ms + 4
    for dx, dy, ha, va in [(off, 0, "left", "center"), (-off, 0, "right", "center"),
                           (0, off, "center", "bottom"), (0, -off, "center", "top")]:
        tx, ty = ax.transData.inverted().transform((xy[0] + dx, xy[1] + dy))
        t = ax.text(tx, ty, text, ha=ha, va=va, fontproperties=font, fontsize=size,
                    color="black", zorder=9)
        b = bbox(t)
        if in_frame(b) and not any(overlaps(b, o) for o in taken) and not overlaps(b, dot):
            t.set_path_effects([pe.withStroke(linewidth=2.4, foreground="white", alpha=0.85)])
            ax.plot(lon, lat, marker="o", markersize=4.5, color="black",
                    markeredgecolor="white", markeredgewidth=0.8, transform=pc, zorder=8)
            taken.extend([b, dot])
            return True
        t.remove()
    return False


for f in sorted(places, key=lambda f: f["properties"]["rank"]):
    lon, lat = f["geometry"]["coordinates"]
    place_label(lon, lat, f["properties"]["name"], f_med, 10.5, 4)

# ---------- frame ----------
ax.spines["geo"].set_edgecolor("black")
ax.spines["geo"].set_linewidth(1.6)
ax.spines["geo"].set_zorder(100)
fig.canvas.draw()
map_pos = ax.get_position()

# ---------- logo (bottom-right inside the frame) ----------
if logo_img is not None:
    img_h, img_w = logo_img.shape[:2]
    inset = 22 / (FIG * DPI)
    logo_w = LOGO_FRAC * (map_pos.x1 - map_pos.x0)
    logo_h = logo_w * (img_h / img_w)
    logo_y = map_pos.y1 - inset - logo_h if logo_corner == "top-right" else map_pos.y0 + inset
    logo_ax = fig.add_axes([map_pos.x1 - inset - logo_w, logo_y, logo_w, logo_h], zorder=20)
    logo_ax.imshow(logo_img)
    logo_ax.axis("off")

# ---------- title ----------
fig.text(map_pos.x0, map_pos.y1 + 0.018, f"Volcanic Rocks of {state_name}",
         fontproperties=f_bold, fontsize=24, color=INK)

# ---------- attribution ----------
fig.text(0.5, 0.014, f"{CREDIT[args.state]} / US Census / Natural Earth — Ingalls Weather",
         fontproperties=f_reg, fontsize=8.5, color="#5a584f", ha="center")

out = args.out or f"{st}_volcanic_rocks{'_cvd' if args.palette == 'cvd' else ''}.png"
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
plt.savefig(out, facecolor=fig.get_facecolor(), dpi=DPI)
print(f"saved {out}")
