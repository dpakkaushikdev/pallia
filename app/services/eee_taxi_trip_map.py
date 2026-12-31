"""The map a trip ran, drawn from the cab's own tracker (the user, 22 Dec 2026).

Sanjay attaches a map to every EY invoice and to PWC's rentals, downloaded by hand from the tracker's
portal one trip at a time. This draws it instead: when the duty is closed, the cab's GPS trail for the
pick-up to drop window is read from Intellicar once, drawn over OpenStreetMap tiles, and kept as the
trip's **GPS** document, which the invoice run already knows how to attach (``eee_taxi_documents``).

Why one call at close and not at invoice time: Intellicar allows **24 history calls a vehicle a day**.
A month-end batch would ask one cab for thirty windows at once and run out; closing asks once, for the
window that has just ended, while the trail is certainly there.

Why OpenStreetMap's own tiles and no key: EY every trip plus PWC's rentals is about **135 trips a
month** (measured on live, 22 Dec 2026), so roughly five maps a day and sixty tiles -- well inside
OSM's fair use with the named user agent their policy asks for, and nothing to pay or sign up for. If
that ever became hundreds a day it would need a tile key; the one place to change is ``TILE_URL``.
"""
import io
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from app.utils.logging_config import logger

TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_AGENT = "pallia-eee-billing/1.0 (trip map for invoices; ai@eeetaxi.com)"
TILE = 256
MAX_TILES = 6            # a side: at most 6x6 tiles, so 1536px before the crop
MIN_ZOOM, MAX_ZOOM = 9, 16
WIDE = 1100              # the drawn map's greatest width in pixels
TALL = 760               # and its greatest height
LEAST_WIDE = 640         # a tall, narrow route is still drawn this wide, so the caption has room
PAD = 0.12               # the trail's own box, grown by this much on every side
CAPTION = 86             # the strip under the map that names the trip
FETCH_WORKERS = 6
TILE_TIMEOUT = 6
IST = timedelta(hours=5, minutes=30)

# Pick-up to drop, with a little either side: a tracker's point lands every 20 to 40 seconds, and the
# cab is at the gate a minute before the guest.
BEFORE = timedelta(minutes=4)
AFTER = timedelta(minutes=4)
LONGEST = timedelta(hours=18)    # past this the times are mistyped; nothing is asked of the tracker


# ---- the window the trip ran in ----

def _at(day, clock) -> datetime | None:
    """A trip's ISO date and an HH:MM, read as one naive UTC moment (the sheet's times are India's)."""
    if not day or not clock:
        return None
    if isinstance(day, str):
        try:
            day = date.fromisoformat(day.strip()[:10])
        except ValueError:
            return None
    text = str(clock).strip()
    for shape in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p"):
        try:
            when = datetime.strptime(text.upper(), shape)
        except ValueError:
            continue
        return datetime.combine(day, when.time()) - IST
    return None


def window(trip, pad: bool = True) -> tuple[datetime, datetime] | None:
    """The trip's pick-up to drop in UTC, or None when the times do not make a sane window.

    ``pad`` adds the minutes either side that a map wants; the tracker's km are asked for the bare times.
    """
    start = _at(trip.date, trip.pickup_time)
    end = _at((trip.trip_end_date or "").strip() or trip.date, trip.drop_time)
    if start is None or end is None:
        return None
    if end <= start:
        end += timedelta(days=1)        # a drop after midnight with no end date typed
    if end - start > LONGEST:
        return None
    return (start - BEFORE, end + AFTER) if pad else (start, end)


# ---- the trail ----

def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def trail(vehicle_no: str, start: datetime, end: datetime) -> list[tuple[float, float]]:
    """The cab's positions over the window, in order. One Intellicar history call."""
    from app.services import intellicar

    points = []
    for record in intellicar.gps_history(vehicle_no, start, end):
        lat, lng = _num(record.get("lat")), _num(record.get("lng"))
        if lat is None or lng is None or (lat == 0 and lng == 0):
            continue
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        points.append((lat, lng))
    return _thin(points)


def _thin(points, most=900):
    """Keep the shape and drop the rest: a long trail draws the same line with a tenth of the points."""
    if len(points) <= most:
        return points
    step = len(points) / most
    kept = [points[int(n * step)] for n in range(most)]
    if kept[-1] != points[-1]:
        kept.append(points[-1])
    return kept


# ---- the drawing ----

def _project(lat, lng, zoom):
    """Web Mercator: a position to pixels at a zoom, with the world 256 * 2^zoom pixels wide."""
    n = TILE * (2 ** zoom)
    x = (lng + 180.0) / 360.0 * n
    sin = math.sin(math.radians(max(-85.05, min(85.05, lat))))
    y = (0.5 - math.log((1 + sin) / (1 - sin)) / (4 * math.pi)) * n
    return x, y


def _box(points):
    """The trail's box, grown by PAD, never narrower than about 400 m so one spot is not a blank zoom."""
    lats = [p[0] for p in points]
    lngs = [p[1] for p in points]
    south, north, west, east = min(lats), max(lats), min(lngs), max(lngs)
    grow_lat = max((north - south) * PAD, 0.002)
    grow_lng = max((east - west) * PAD, 0.002)
    return south - grow_lat, north + grow_lat, west - grow_lng, east + grow_lng


def _zoom_for(south, north, west, east):
    """The closest zoom whose pixels for this box still fit the map we draw."""
    for zoom in range(MAX_ZOOM, MIN_ZOOM - 1, -1):
        x0, y0 = _project(north, west, zoom)
        x1, y1 = _project(south, east, zoom)
        if (x1 - x0) <= WIDE and (y1 - y0) <= TALL and (x1 - x0) <= TILE * MAX_TILES and (y1 - y0) <= TILE * MAX_TILES:
            return zoom
    return MIN_ZOOM


def _tile(z, x, y):
    import urllib.request
    request = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": TILE_AGENT})
    with urllib.request.urlopen(request, timeout=TILE_TIMEOUT) as reply:
        return reply.read()


def _tiles(zoom, left, top, right, bottom):
    """Every tile of the grid, by (x, y). A tile that will not come back is simply left out."""
    from PIL import Image

    want = [(x, y) for x in range(left, right + 1) for y in range(top, bottom + 1)]
    got = {}

    def one(xy):
        x, y = xy
        if not (0 <= y < 2 ** zoom):
            return
        try:
            got[xy] = Image.open(io.BytesIO(_tile(zoom, x % (2 ** zoom), y))).convert("RGB")
        except Exception as exc:    # a missing tile leaves a grey square; the route still reads
            logger.warning("Map tile {}/{}/{} did not come: {}", zoom, x, y, exc)

    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        list(pool.map(one, want))
    return got


def _route(draw, pixels):
    """The line the cab took: a white casing so it reads over any map, then the blue line."""
    if len(pixels) >= 2:
        draw.line(pixels, fill=(255, 255, 255), width=9, joint="curve")
        draw.line(pixels, fill=(21, 101, 192), width=5, joint="curve")
    for spot, colour in ((pixels[0], (34, 139, 70)), (pixels[-1], (200, 40, 40))):
        x, y = spot
        draw.ellipse([x - 11, y - 11, x + 11, y + 11], fill=(255, 255, 255))
        draw.ellipse([x - 8, y - 8, x + 8, y + 8], fill=colour)


def _font(size):
    from PIL import ImageFont
    # The last is the font the app ships: a server with no fonts of its own drew the caption in Pillow's tiny default.
    own = Path(__file__).resolve().parents[1] / "static" / "assets" / "fonts" / "DejaVuSans-Bold.ttf"
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", str(own)):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fit(pen, parts, font, room):
    """The caption's facts joined with dots, dropping the last ones until the line fits the map."""
    parts = list(parts)
    while parts:
        line = "  ·  ".join(parts)
        if pen.textlength(line, font=font) <= room:
            return line
        parts.pop()
    return ""


def draw(points, title: str, lines: tuple[str, ...] = ()) -> bytes:
    """The trail over OpenStreetMap tiles, with a caption naming the trip. PNG bytes."""
    from PIL import Image, ImageDraw

    south, north, west, east = _box(points)
    zoom = _zoom_for(south, north, west, east)
    x0, y0 = _project(north, west, zoom)
    x1, y1 = _project(south, east, zoom)
    if x1 - x0 < LEAST_WIDE:        # a north-south run: widen the box either side rather than draw a strip
        middle = (x0 + x1) / 2
        x0, x1 = middle - LEAST_WIDE / 2, middle + LEAST_WIDE / 2
    wide, tall = max(1, round(x1 - x0)), max(1, round(y1 - y0))

    left, top = int(x0 // TILE), int(y0 // TILE)
    right, bottom = int((x0 + wide) // TILE), int((y0 + tall) // TILE)
    tiles = _tiles(zoom, left, top, right, bottom)

    sheet = Image.new("RGB", ((right - left + 1) * TILE, (bottom - top + 1) * TILE), (233, 231, 225))
    for (x, y), tile in tiles.items():
        sheet.paste(tile, ((x - left) * TILE, (y - top) * TILE))
    cut_x, cut_y = round(x0) - left * TILE, round(y0) - top * TILE
    board = sheet.crop((cut_x, cut_y, cut_x + wide, cut_y + tall))

    page = Image.new("RGB", (wide, tall + CAPTION), "white")
    page.paste(board, (0, 0))
    pen = ImageDraw.Draw(page)
    _route(pen, [(round(_project(lat, lng, zoom)[0] - x0), round(_project(lat, lng, zoom)[1] - y0))
                 for lat, lng in points])
    pen.rectangle([0, tall, wide - 1, tall + CAPTION - 1], fill="white", outline=(210, 210, 210))
    pen.text((14, tall + 11), title, font=_font(19), fill=(20, 20, 20))
    pen.text((14, tall + 38), _fit(pen, lines, _font(15), wide - 28), font=_font(15), fill=(70, 70, 70))
    # OpenStreetMap's licence asks for this wherever its tiles are shown.
    credit = "Map data (c) OpenStreetMap contributors"
    pen.text((14, tall + 62), credit, font=_font(12), fill=(120, 120, 120))

    out = io.BytesIO()
    page.save(out, format="PNG", optimize=True)
    return out.getvalue()
