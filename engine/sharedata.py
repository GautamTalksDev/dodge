"""What the share assets say, and nothing else. No drawing and no files here.

Everything a card, caption, page or feed entry states is computed from one
day's summary JSON (latest.json / summary-YYYY-MM-DD.json) by fixed templates,
in the same spirit as engine/brief.py: no language model, so the words cannot
claim anything the data does not contain.

Rules enforced here for every text the share assets print:
  * the honesty lines are always present (screening grade, ~1 km accuracy,
    data credit and licence);
  * names that come from the third-party catalogue are reduced to a short
    ASCII subset before they go anywhere (cards, captions, pages, feed);
  * no em dash, en dash or double hyphen can be produced.
"""
import hashlib
import json
import math
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone

SITE = "https://dodge.gautamkhosla.com"
SHARE_URL = SITE + "/share/"
FEED_SCHEMA = "dodge-share-feed/1"
# The site's "Closest predicted passes" table lists this many rows and gives
# each a Post button, so each gets a page with its own preview image.
# Keep in step with `slice(0, 30)` in site/public/app.js.
PASS_PAGES = 30

HONEST = "Screening grade, not collision probability."
ACCURACY = "Public orbits are good to about 1 km."
ACCURACY_LONG = "Public orbits are good to about 1 km, so the real distance can differ from this prediction by about that much."
CREDIT = "Data: CelesTrak public orbit data. DODGE results: CC BY 4.0, credit DODGE (dodge.gautamkhosla.com)."
CREDIT_SHORT = "Data: CelesTrak. DODGE: CC BY 4.0."
MUST_APPEAR = (HONEST, ACCURACY)

MU = 398600.4418  # km^3/s^2
RE_KM = 6378.137
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK_RE = re.compile(r"^\d{4}-W\d{2}$")
PASS_ID_RE = re.compile(r"^\d{1,7}-\d{1,7}-\d{9,11}$")


class ShareError(Exception):
    """The input cannot be trusted to make assets from. Publish nothing."""


# --- text safety -----------------------------------------------------------

_KEEP = re.compile(r"[^A-Za-z0-9 ()\[\]+./#&:,'_-]")


def clean(value, limit=40):
    """Third-party text reduced to a short, printable ASCII subset.

    Satellite names come from a public catalogue. They are shown on images,
    in captions, in HTML and in JSON, so anything outside plain letters,
    digits and a few separators becomes "?" (this also removes control and
    bidirectional override characters), runs of hyphens collapse to one
    (the house rule bans a double hyphen in any text), and length is capped.
    """
    s = "" if value is None else str(value)
    s = re.sub(r"\s+", " ", s)
    s = _KEEP.sub("?", s)
    s = re.sub(r"-{2,}", "-", s).strip()
    if len(s) > limit:
        s = s[: max(1, limit - 3)].rstrip() + "..."
    return s or "?"


def esc(value):
    """HTML-escape for text and double-quoted attributes."""
    return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def no_dashes(text):
    return not any(ch in text for ch in (chr(0x2013), chr(0x2014))) and "--" not in text


# --- validation helpers ----------------------------------------------------

def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x, lo=0, hi=10**9):
    return isinstance(x, int) and not isinstance(x, bool) and lo <= x <= hi


def valid_day(s):
    if not isinstance(s, str) or not DAY_RE.fullmatch(s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def parse_time(s):
    if not isinstance(s, str):
        raise ShareError("time is not a string")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError as e:
        raise ShareError(f"bad time {s!r}") from e
    if dt.tzinfo is None:
        raise ShareError("time has no zone")
    return dt.astimezone(timezone.utc)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


# --- formatting ------------------------------------------------------------

def fmt_int(n):
    return f"{n:,}"


def fmt_dist(km):
    """Same rule as the website and the brief: "<1 m" under half a metre, whole metres below 999.5 m, else km with
    two decimals (so 0.9995 km reads "1.00 km", never "1000 m")."""
    m = math.floor(km * 1000 + 0.5)
    if km >= 1 or m >= 1000:
        return f"{km:.2f} km"
    return "<1 m" if m < 1 else f"{m} m"


def big_number(km):
    """(number, unit label) for the big figure on a card."""
    m = math.floor(km * 1000 + 0.5)
    if km < 1 and m < 1000:
        return ("<1", "metre apart") if m < 1 else (str(m), "metre apart" if m == 1 else "metres apart")
    return f"{km:.2f}", "km apart"


def fmt_date(d):
    d = d if isinstance(d, date) else date.fromisoformat(d)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def fmt_range(a, b):
    a, b = date.fromisoformat(a), date.fromisoformat(b)
    if a.year == b.year and a.month == b.month:
        return f"{a.day} to {b.day} {MONTHS[b.month - 1]} {b.year}"
    if a.year == b.year:
        return f"{a.day} {MONTHS[a.month - 1]} to {b.day} {MONTHS[b.month - 1]} {b.year}"
    return f"{fmt_date(a)} to {fmt_date(b)}"


def fmt_hhmm(dt):
    return dt.strftime("%H:%M")


def fmt_latlon(lat, lon):
    return f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} {abs(lon):.1f}°{'E' if lon >= 0 else 'W'}"


def iso_week_of(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def valid_week(week):
    if not isinstance(week, str) or not WEEK_RE.fullmatch(week):
        return False
    try:
        week_bounds(week)
    except ValueError:
        return False
    return True


def week_bounds(week):
    """(Monday, Sunday) dates of an ISO week label such as 2026-W41."""
    y, w = int(week[:4]), int(week[6:])
    mon = date.fromisocalendar(y, w, 1)
    return mon, mon + timedelta(days=6)


def previous_complete_week(d):
    """The ISO week that ended before day d (the Monday run recaps the week that just finished)."""
    return iso_week_of(d - timedelta(days=d.isoweekday()))


# --- one pass --------------------------------------------------------------

@dataclass(frozen=True)
class Pass:
    id: str
    starlink_id: int
    starlink_name: str
    other_id: int
    other_name: str
    intl: str
    owner: str
    owner_name: str
    type: str
    miss_km: float
    vrel_kms: float
    tca: datetime
    lat: float
    lon: float
    alt: float
    has_place: bool
    crossing_deg: float
    rank: int = 0         # 1-based place in the day's closest list (the website's table row); 0 until load_day sets it


def pass_id(starlink_id, other_id, tca):
    """Same id the website builds: starlink id, other id, floor of TCA in unix seconds."""
    return f"{starlink_id}-{other_id}-{(tca - EPOCH) // timedelta(seconds=1)}"


def _speed(r_km, mean_motion_rev_day):
    """Orbit speed at radius r (vis-viva) for an orbit with this mean motion. None if not computable."""
    if not _num(mean_motion_rev_day) or mean_motion_rev_day <= 0:
        return None
    n = mean_motion_rev_day * 2 * math.pi / 86400.0
    a = (MU / (n * n)) ** (1.0 / 3.0)
    v2 = MU * (2.0 / r_km - 1.0 / a)
    return math.sqrt(v2) if v2 > 0 else None


def crossing_angle(vrel, r_km, mm1, mm2):
    """Angle between the two velocity vectors at the pass, in degrees, from the closing speed.

    |v1 - v2|^2 = v1^2 + v2^2 - 2 v1 v2 cos(theta). The speeds follow from each
    orbit's mean motion at the pass radius. Returns None when the numbers do
    not fit together, in which case the picture is drawn without the claim.
    """
    v1, v2 = _speed(r_km, mm1), _speed(r_km, mm2)
    if not v1 or not v2 or not _num(vrel):
        return None
    c = (v1 * v1 + v2 * v2 - vrel * vrel) / (2 * v1 * v2)
    if c < -1.03 or c > 1.03:
        return None
    return round(math.degrees(math.acos(max(-1.0, min(1.0, c)))), 1)


def norm_pass(e):
    """Validate one entry of summary["closest"] and return a Pass. Raises ShareError."""
    try:
        s, o = e["starlink"], e["other"]
        sid, oid = s["id"], o["id"]
        if not (_int(sid, 1) and _int(oid, 1)):
            raise ShareError("bad object id")
        miss, vrel = e["miss_km"], e["vrel_kms"]
        if not (_num(miss) and miss >= 0 and _num(vrel) and vrel >= 0):
            raise ShareError("bad miss distance or speed")
        tca = parse_time(e["tca"])
        at = e.get("at")
        has_place = (isinstance(at, list) and len(at) == 3 and all(_num(x) for x in at)
                     and -90 <= at[0] <= 90 and -180 <= at[1] <= 180 and -100 <= at[2] <= 100000)
        lat, lon, alt = (float(at[0]), float(at[1]), float(at[2])) if has_place else (0.0, 0.0, 0.0)
        ang = None
        if has_place and isinstance(s.get("el"), list) and isinstance(o.get("el"), list) and len(s["el"]) >= 5 and len(o["el"]) >= 5:
            ang = crossing_angle(vrel, RE_KM + alt, s["el"][4], o["el"][4])
        owner = o.get("owner") or "UNK"
        return Pass(
            id=pass_id(sid, oid, tca), starlink_id=sid, starlink_name=clean(s.get("name"), 32),
            other_id=oid, other_name=clean(o.get("name"), 32), intl=clean(o.get("intl") or "", 16) if o.get("intl") else "",
            owner=clean(owner, 12), owner_name=clean(o.get("owner_name") or owner, 44),
            type=clean(o.get("type") or "Unknown", 16), miss_km=float(miss), vrel_kms=float(vrel), tca=tca,
            lat=lat, lon=lon, alt=alt, has_place=has_place, crossing_deg=ang if ang is not None else -1.0)
    except (KeyError, TypeError, AttributeError) as ex:
        raise ShareError(f"malformed pass entry: {ex!r}") from ex


# --- one day ---------------------------------------------------------------

@dataclass(frozen=True)
class Day:
    day: str
    screen_start: str
    under_5km: int
    under_1km: int
    under_500m: int
    starlinks: int
    others: int
    top: "Pass | None"
    scope: str            # "sub-km": closest pass is under 1 km; "under-5km": none under 1 km; "none": no pass under 5 km
    pages: tuple          # Pass objects that get their own page (the closest PASS_PAGES), each with its rank
    source_sha256: str
    generated_at: str
    listed: int = 0       # how many rows the website's table lists for the day (a skipped row still counts)


def load_day(path):
    """Read and validate a day's summary file. Returns Day. Raises ShareError on anything off."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise ShareError(f"cannot read {path}: {e}") from e
    try:
        s = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ShareError(f"{path} is not valid JSON") from e
    return day_from_summary(s, sha256_bytes(raw))


def day_from_summary(s, sha):
    if not isinstance(s, dict):
        raise ShareError("summary is not an object")
    day = s.get("day")
    if not valid_day(day):
        raise ShareError("summary has no valid day")
    t, st = s.get("totals"), s.get("stats")
    if not isinstance(t, dict) or not isinstance(st, dict):
        raise ShareError("summary has no totals or stats")
    n5, n1, n05 = t.get("under_5km"), t.get("under_1km"), t.get("under_0.5km")
    if not (_int(n5) and _int(n1) and _int(n05)) or n1 > n5 or n05 > n1:
        raise ShareError("inconsistent totals")
    if not (_int(st.get("starlink")) and _int(st.get("others")) and isinstance(st.get("start"), str)):
        raise ShareError("bad stats")
    start = parse_time(st["start"])
    if start.date().isoformat() != day:
        raise ShareError("summary day does not match its screen start")
    closest = s.get("closest")
    if not isinstance(closest, list):
        raise ShareError("summary has no closest list")
    started = start.isoformat(timespec="seconds")
    try:
        gen = parse_time(s.get("generated_at")).isoformat(timespec="seconds")
    except ShareError:
        gen = started
    if not closest:
        if n5 != 0:
            raise ShareError("totals say passes exist but the closest list is empty")
        return Day(day, started, n5, n1, n05, st["starlink"], st["others"], None, "none", (), sha, gen)
    passes = []
    for i, e in enumerate(closest[:PASS_PAGES]):
        try:
            passes.append(replace(norm_pass(e), rank=i + 1))
        except ShareError:
            if i == 0:
                raise
            # A damaged later row costs that row its page, never the day's card. The rows after it keep the place
            # the website's table gives them (rank), so "No. N" on a page is always that row's real position.
            continue
    misses = [e.get("miss_km") for e in closest if isinstance(e, dict)]
    if not all(_num(x) for x in misses) or min(misses) != passes[0].miss_km:
        raise ShareError("closest list is not sorted closest first")
    top = passes[0]
    if top.miss_km < 1.0:
        scope = "sub-km"
        if n1 == 0:
            raise ShareError("a pass under 1 km is listed but the totals say none")
    else:
        scope = "under-5km"
        if n1 != 0:
            raise ShareError("totals say passes under 1 km exist but the closest list has none")
    if top.miss_km >= 5.0 or n5 == 0:
        raise ShareError("closest pass is not under 5 km")
    return Day(day, started, n5, n1, n05, st["starlink"], st["others"], top, scope, tuple(passes), sha, gen,
               min(len(closest), PASS_PAGES))


# --- words -----------------------------------------------------------------

def pass_phrase(p):
    return f"{p.starlink_name} and {p.other_name} ({p.type.lower()}, owner on record: {p.owner_name})"


def when_phrase(p):
    return f"{fmt_hhmm(p.tca)} UTC on {fmt_date(p.tca.date())}"


def lead_sentence(d):
    """The one-sentence statement of the day's closest pass, honest in every case."""
    if d.scope == "none":
        return f"No predicted passes within 5 km of a Starlink satellite in the screen of {fmt_date(d.day)}."
    p = d.top
    core = (f"{pass_phrase(p)}, predicted {fmt_dist(p.miss_km)} apart at {fmt_hhmm(p.tca)} UTC on "
            f"{fmt_date(p.tca.date())}, closing at {p.vrel_kms:.1f} km/s.")
    if d.scope == "sub-km":
        return f"Closest predicted pass of the screen of {fmt_date(d.day)}: {core}"
    return (f"No predicted pass came within 1 km of a Starlink satellite in the screen of {fmt_date(d.day)}. "
            f"The closest predicted pass: {core}")


def counts_sentence(d):
    return (f"In the next 24 hours: {fmt_int(d.under_5km)} predicted passes within 5 km of a Starlink satellite, "
            f"{fmt_int(d.under_1km)} of them within 1 km.")


def pass_link(day, p):
    return f"{SHARE_URL}{day}/p/{p.id}/"


def day_link(day):
    return f"{SHARE_URL}{day}/"


def week_link(day, week):
    return f"{SHARE_URL}{day}/week/{week}/"


def flat_name(rel):
    """Site path -> release asset name. share/2026-10-11/p/ID/og.png -> share-2026-10-11-p-ID-og.png.

    Release assets have no folders, so each day's files live in that day's release (sealed by its
    manifest) under this name. The Worker in site/worker/index.mjs applies the same rule in reverse
    direction (URL to asset name); tests/share_routes.json pins both to the same table.
    """
    parts = rel.strip("/").split("/")
    if rel.endswith("/"):
        parts.append("index.html")
    if parts[0] != "share" or len(parts) < 2 or not all(parts):
        raise ShareError(f"not a share path: {rel!r}")
    return "share-" + "-".join(parts[1:])


def caption(d):
    """The full caption for a post. Always carries the honesty lines, the credit and a link."""
    link = pass_link(d.day, d.top) if d.top else day_link(d.day)
    if d.top is None:  # nothing under 5 km: the lead already says it, and there is no prediction to qualify
        parts = [lead_sentence(d), f"{HONEST} {ACCURACY}"]
    else:
        parts = [lead_sentence(d), counts_sentence(d), f"{HONEST} {ACCURACY_LONG}"]
    parts += [f"Every number can be checked: {link}", CREDIT]
    text = "\n\n".join(parts) + "\n"
    if not no_dashes(text):
        raise ShareError("text has a dash")
    return text


def caption_short(d):
    """A post of at most 280 characters (a link counts as 23), for X-like limits."""
    link = pass_link(d.day, d.top) if d.top else day_link(d.day)
    if d.top:
        p = d.top
        head = (f"{'Closest' if d.scope == 'sub-km' else 'No pass under 1 km. Closest'} predicted pass: "
                f"{p.starlink_name} and {p.other_name}, {fmt_dist(p.miss_km)} apart.")
    else:
        head = f"No predicted passes within 5 km of a Starlink satellite in the screen of {fmt_date(d.day)}."
    tail = f"{HONEST} {ACCURACY} Data: CelesTrak. DODGE: CC BY 4.0."
    for name_limit in (32, 24, 16, 10):
        h = head
        if d.top and name_limit < 32:
            p = d.top
            h = head.replace(p.starlink_name, clean(p.starlink_name, name_limit)).replace(p.other_name, clean(p.other_name, name_limit))
        text = f"{h} {tail} {link}"
        if len(text) - len(link) + 23 <= 280:
            if not no_dashes(text):
                raise ShareError("text has a dash")
            return text
    raise ShareError("short caption does not fit")


def alt_text(d, kind):
    base = {"link": "Preview card", "feed": "Feed card", "story": "Story card", "video": "Short clip"}[kind]
    if d.scope == "none":
        what = f"No predicted passes within 5 km of a Starlink satellite in the screen of {fmt_date(d.day)}."
    else:
        p = d.top
        lead = "Closest predicted pass" if d.scope == "sub-km" else "No predicted pass under 1 km. Closest predicted pass"
        what = (f"{lead}: {p.starlink_name} and {p.other_name}, {fmt_dist(p.miss_km)} apart at {fmt_hhmm(p.tca)} UTC "
                f"on {fmt_date(p.tca.date())}.")
    return f"{base} from DODGE. {what} {HONEST} {ACCURACY}"


def pass_title(p):
    return f"{p.starlink_name} and {p.other_name}: predicted {fmt_dist(p.miss_km)} apart"


def pass_description(p):
    return (f"{p.starlink_name} and {p.other_name} are predicted to pass {fmt_dist(p.miss_km)} apart at "
            f"{when_phrase(p)}, closing at {p.vrel_kms:.1f} km/s. {HONEST}")


# --- one week --------------------------------------------------------------

@dataclass(frozen=True)
class WeekDay:
    day: str
    under_5km: int
    under_1km: int
    under_500m: int
    sha256: str
    top: "Pass | None"
    closest: tuple        # up to 10 Pass objects, closest first


@dataclass(frozen=True)
class Week:
    week: str
    start: str
    end: str
    days: tuple           # WeekDay, oldest first, sealed days only
    missing: tuple        # day strings in the week that are not part of the recap
    totals: dict
    closest: tuple        # (Pass, day) pairs, the week's five closest, closest first
    busiest: "WeekDay | None"


def week_from_days(week, days, missing):
    """days: Day objects of the sealed days in this week; missing: day strings left out."""
    mon, sun = week_bounds(week)
    wd = tuple(WeekDay(d.day, d.under_5km, d.under_1km, d.under_500m, d.source_sha256, d.top, tuple(d.pages[:10]))
               for d in sorted(days, key=lambda x: x.day))
    if not wd:
        raise ShareError("no sealed days to recap")
    # Daily screens can overlap by a few minutes, so one pass can be predicted twice. Keep the newest prediction.
    pool = []
    for w in reversed(wd):
        for p in w.closest:
            if not any(q.starlink_id == p.starlink_id and q.other_id == p.other_id and abs((q.tca - p.tca).total_seconds()) < 600
                       for q, _ in pool):
                pool.append((p, w.day))
    pool.sort(key=lambda x: (x[0].miss_km, x[1], x[0].id))
    totals = {"under_5km": sum(w.under_5km for w in wd), "under_1km": sum(w.under_1km for w in wd),
              "under_0.5km": sum(w.under_500m for w in wd), "days": len(wd)}
    busiest = max(wd, key=lambda w: (w.under_1km, w.day))
    return Week(week, mon.isoformat(), sun.isoformat(), wd, tuple(missing), totals, tuple(pool[:5]), busiest)


def week_caption(w, run_day):
    """run_day: the screen day whose run built this recap (the recap is filed under it)."""
    t = w.totals
    n = t["days"]
    lines = [f"DODGE weekly recap, {fmt_range(w.start, w.end)}: {fmt_int(t['under_5km'])} predicted passes within 5 km of a Starlink satellite, "
             f"{fmt_int(t['under_1km'])} of them within 1 km, summed over {n} daily 24 hour screen{'s' if n != 1 else ''}."]
    note = "Screens can overlap or leave short gaps, so these are sums of the screens, not counts of unique passes."
    if w.missing:
        note += f" {n} of 7 days are included; not included: {', '.join(fmt_date(d) for d in w.missing)} (no sealed screen)."
    lines.append(note)
    if w.closest:
        p, screen_day = w.closest[0]
        lines.append(f"Closest of the week: {p.starlink_name} and {p.other_name}, predicted {fmt_dist(p.miss_km)} apart "
                     f"(screen of {fmt_date(screen_day)}).")
    lines.append(f"{HONEST} {ACCURACY_LONG}")
    lines.append(f"Every number can be checked: {week_link(run_day, w.week)}")
    lines.append(CREDIT)
    text = "\n\n".join(lines) + "\n"
    if not no_dashes(text):
        raise ShareError("text has a dash")
    return text


def week_alt_text(w):
    t = w.totals
    return (f"Weekly recap from DODGE for {fmt_range(w.start, w.end)}: {fmt_int(t['under_5km'])} predicted passes within 5 km "
            f"of a Starlink satellite, {fmt_int(t['under_1km'])} within 1 km, summed over {t['days']} daily screen{'' if t['days'] == 1 else 's'}, "
            f"with a bar chart of passes within 1 km by day. {HONEST} {ACCURACY}")
