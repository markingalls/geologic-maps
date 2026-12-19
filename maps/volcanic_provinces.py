"""
Groups map units into the volcanic provinces (plus granitic intrusive
rocks) shown on the statewide "Volcanic Rocks of <state>" maps in
../state-geology-map. Every other unit -- sediments, metamorphic rocks,
older accreted volcanic arcs -- is left blank on those maps.

Input is one unit's properties as written by fetch_state.py (its shared
color `class` from geology_wadnr / geology_ogdc, plus the source's own
name/age/terrane fields) and a point inside it, since in Washington the
province of an Eocene lava depends on where it is.

Province keys are shared by both states, so a province has one color on
both maps; the legend wording is per state.
"""
import re

# Legend order (youngest province first, intrusive rocks last) and colors.
PROVINCES = {
    "cascade_arc": "#D7442E",
    "simcoe": "#D45FA0",
    "high_lava_plains": "#9B5FB5",
    "yellowstone": "#9E1B32",
    "strawberry": "#34508A",
    "crb": "#E39B2D",
    "eocene_oligocene": "#73AD3C",
    "siletzia": "#2C8C87",
    "intrusive": "#86B4EA",
}

# Colorblind-friendly variant (build_map.py --palette cvd): Okabe-Ito hues,
# assigned so that provinces that touch differ in lightness or on the
# blue-yellow axis (which protanopia and deuteranopia keep), checked with
# simulated protan/deutan/tritan renders. Vermillion, orange and reddish
# purple all turn to olive under protan/deutan and to reds under tritan,
# so no two of them touch: the Columbia River Basalt, which borders nearly
# every other province, is orange *and* hatched; the High Lava Plains
# (next to the Cascades and the CRB) are sky blue. Two pairs share a hue
# and never touch -- Simcoe (WA) takes the High Lava Plains' sky blue (OR),
# and the small McDermitt caldera the Cascades' vermillion -- the second
# of each hatched. Intrusive rocks' purple and the Eocene / John Day green
# both turn mid-gray under protan/deutan and touch in the North Cascades and
# Blue Mountains, so intrusive rocks are hatched too (against the CRB's).
PROVINCES_CVD = {  # key: (fill, hatch)
    "cascade_arc": ("#D55E00", None),
    "simcoe": ("#56B4E9", "...."),
    "high_lava_plains": ("#56B4E9", None),
    "yellowstone": ("#D55E00", "xxx"),
    "strawberry": ("#F0E442", None),
    "crb": ("#E69F00", "///"),
    "eocene_oligocene": ("#009E73", None),
    "siletzia": ("#0072B2", None),
    "intrusive": ("#CC79A7", "\\\\\\"),
}

LABELS = {
    "WA": {
        "cascade_arc": ("Cascade Arc volcanic rocks",
                        "Rainier, St. Helens, Adams & older arc lavas; ~42 million years ago to today"),
        "simcoe": ("Simcoe Volcanics",
                   "Simcoe Mountains volcanic field, east of Mount Adams; ~4.5–0.6 million years ago"),
        "crb": ("Columbia River Basalt", "flood basalts, ~17–6 million years ago"),
        "eocene_oligocene": ("Eocene volcanic rocks",
                             "Sanpoil, Klondike Mountain & Naches; ~55–45 million years ago"),
        "siletzia": ("Crescent Formation & Coast Range basalts",
                     "Siletzia seafloor & seamounts, Goble Volcanics; ~55–35 million years ago"),
        "intrusive": ("Granite & other intrusive rocks",
                      "North Cascades, Okanogan & Kaniksu batholiths"),
    },
    "OR": {
        "cascade_arc": ("Cascade Arc volcanic rocks",
                        "Western & High Cascades; ~40 million years ago to today"),
        "yellowstone": ("Yellowstone hotspot: McDermitt caldera",
                        "the oldest caldera on the hotspot track; ~16.5–15.5 million years ago"),
        "high_lava_plains": ("High Lava Plains & SE Oregon volcanic fields",
                             "Newberry, Harney Basin, Owyhee & Winema; ~16 million years ago to today"),
        "strawberry": ("Strawberry Volcanics",
                       "Strawberry Mountains volcanic field; ~16–15 million years ago"),
        "crb": ("Columbia River Basalt", "incl. Steens Basalt; ~17–6 million years ago"),
        "eocene_oligocene": ("John Day & Clarno volcanic rocks", "~54–20 million years ago"),
        "siletzia": ("Coast Range basalts",
                     "Siletz River Volcanics (Siletzia), Tillamook, Hembre Ridge & Goble; "
                     "~56–35 million years ago"),
        "intrusive": ("Granite & other intrusive rocks", "Klamath & Blue Mountains plutons"),
    },
}

ORDER = {st: [k for k in PROVINCES if k in LABELS[st]] for st in LABELS}

# ---------- Oregon: OGDC-7's ThematicTerraneGroup names the province ----------
OR_GROUPS = {
    "cascade_arc": {"Late High Cascade Volcanics", "Early High Cascade Volcanics",
                    "Late Western Cascade Volcanics", "Early Western Cascade Volcanics",
                    "Little Butte Volcanics", "Boring Volcanic Field", "Dalles Group",
                    "Willamette Group"},
    "high_lava_plains": {"High Lava Plains Volcanic Province", "Harney Basin Volcanic Field",
                         "Winema Volcanic Field", "Early Winema Volcanic Field",
                         "Quaternary Winema Volcanic Field",
                         "Powder River Volcanic Field", "Kivett Volcanics",
                         # mid-Miocene silicic fields some tie to the Yellowstone
                         # plume head, but off the hotspot track itself
                         "Lake Owyhee Volcanic Field", "Oregon-Idaho Graben",
                         "Northern Nevada Volcanics"},
    # Only the McDermitt caldera complex: the oldest caldera on the
    # Yellowstone hotspot track, which is well established. (Lake Owyhee and
    # the Oregon-Idaho Graben are sometimes linked to the plume head, but
    # that's an interpretation, so they stay with the volcanic fields.)
    "yellowstone": {"McDermitt Volcanic Field"},
    "strawberry": {"Strawberry Volcanics"},
    "eocene_oligocene": {"John Day/Clarno Group", "Paleogene volcanic rocks"},
    "siletzia": {"Siletz Terrane", "Yachats-Tillamook Group", "Coastal Alkalic Basalts",
                 "Coastal Intrusives Group", "Elkton-Yamhill Group",
                 # Eocene forearc basalts of the northern Coast Range (St. Helens,
                 # Vernonia, Tillamook Highlands) -- not the Cascade Arc
                 "Goble Group", "Hembre Ridge-Three Rivers Group"},
}
OR_BY_GROUP = {g: k for k, gs in OR_GROUPS.items() for g in gs}
# The Cascade crest, roughly: generic "Neogene" / "Quaternary" volcanic
# units west of this are Cascade Arc, east of it High Lava Plains & the
# volcanic fields of eastern Oregon (Newberry sits just east, at -121.2).
OR_CASCADE_EAST_LON = -121.35


def _or(p, cls, lon):
    group = (p.get("group") or "").strip()
    if cls == "plutonic":
        # mafic sills of the Coast Range belong with its basalts
        return "siletzia" if OR_BY_GROUP.get(group) == "siletzia" else "intrusive"
    if re.search(r"Columbia River", p.get("name") or ""):
        return "crb"
    if cls != "cz_volcanic":
        return None
    if group in OR_BY_GROUP:
        return OR_BY_GROUP[group]
    return "cascade_arc" if lon < OR_CASCADE_EAST_LON else "high_lava_plains"


# ---------- Washington: DNR 1:250k units are generic, so age + place ----------
CRESCENT = re.compile(r"Cres?cent|Metchosin", re.I)
# Simcoe Mountains volcanic field. DNR's 1:250k units there are unnamed
# ("Basalt flows, Pleistocene-Pliocene") and run continuously into Mount
# Adams' lavas, so fetch_state.py draws the field from DNR's 1:100k map
# instead: every volcanic unit whose name or description names Simcoe
# (the "Simcoe Mountains, volcanic rocks of" units plus the Lincoln Plateau,
# Balch Lake and County Park basalts). That area is then cut out of the
# other provinces.
SIMCOE_100K = re.compile(r"Simcoe", re.I)
SIMCOE_ENVELOPE = (-121.7, 45.55, -120.2, 46.55)  # lon/lat box the 100k query covers


def _wa(p, cls, lon, lat):
    age = p.get("age") or ""
    eocene_only = re.fullmatch(r"\s*(lower |middle |upper )?Eocene\s*", age, re.I) is not None
    if cls == "plutonic":
        # Eocene gabbro/diabase sills in the Crescent Formation (Black Hills, Willapa Hills)
        if eocene_only and lon < -122.8 and re.search(r"basic|mafic|gabbro|diabase", p.get("name") or "", re.I):
            return "siletzia"
        return "intrusive"
    if cls != "cz_volcanic":
        return None
    if CRESCENT.search(f"{p.get('name')} {p.get('desc')}") or "(c)" in (p.get("code") or ""):
        return "siletzia"
    # Anything Eocene-to-Oligocene west of -123 is Olympic / Willapa Hills
    # basalt, e.g. the Olympic core's OEvb ("Oligocene-Eocene" pillow basalt
    # and greenstone) -- there's no Cascade Arc rock that far west.
    if lon < -123.0 and re.search(r"Eocene", age, re.I) and not re.search(r"Miocene", age, re.I):
        return "siletzia"
    if eocene_only:
        if lon < -123.0:
            return "siletzia"           # Olympic & Willapa Hills basalts
        if lat > 47.0 or lon > -121.0:
            return "eocene_oligocene"   # Naches, Barlow Pass, Teanaway; Sanpoil & Klondike Mtn.
        if lon < -122.6 and re.search(r"basalt", p.get("name") or "", re.I):
            return "siletzia"           # SW WA: Goble Volcanics, Coast Range forearc basalts
        return "cascade_arc"            # SW WA: Northcraft andesites, the earliest arc lavas
    return "cascade_arc"


def classify(state, p, lon, lat):
    """Province key for one unit, or None if it isn't shown."""
    cls = p["class"]
    if cls.startswith("crb"):
        return "crb"
    return _wa(p, cls, lon, lat) if state == "WA" else _or(p, cls, lon)
