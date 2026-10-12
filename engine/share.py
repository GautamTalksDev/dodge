#!/usr/bin/env python3
"""Turn a day's screen into ready-to-post assets: cards, a clip, a caption, pass pages, a weekly recap and a feed.

    python engine/share.py SUMMARY.json OUTDIR [--history DIR ...] [--sealed DIR ...]
                           [--prev-feed FILE] [--week YYYY-Www] [--no-video] [--tree DIR]

SUMMARY.json is the day's summary (out/days/YYYY-MM-DD.json, the same bytes as summary-YYYY-MM-DD.json in
the release). OUTDIR gets flat files named for the release (see sharedata.flat_name):

  share-D-index.html, share-D-closest-call-{link,feed,story}-*.jpg, share-D-closest-call.mp4,
  share-D-caption.txt, share-D-day.json          the day's page, cards, clip, caption and feed entry
  share-D-p-<starlink>-<other>-<unix>-{index.html,og.png}   a page and a preview image per close pass
  share-D-week-YYYY-Www-*                        the weekly recap (built once, for the last finished week)
  share-feed.json, share-index.html              the rolling feed and index (they go on the data branch)

where D is the screen day. The day's files go into that day's release and are sealed by its manifest.
--tree DIR also writes the same files in the shape of the site's URLs (share/D/p/ID/og.png ...), for previews.

Nothing here is random and nothing reads the clock: the same inputs give the same files. A summary that fails
validation produces no assets at all (exit code 2). The weekly recap uses only days whose summary matches its
manifest (--sealed).
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import sharecard as sc  # noqa: E402
import sharedata as sd  # noqa: E402
import sharepages as sp  # noqa: E402
import sharevideo as sv  # noqa: E402
import verify  # noqa: E402  (load_manifest: shape checks for manifests)
from manifest import sha256_file  # noqa: E402

REPO = "GautamTalksDev/dodge"
FEED_KEEP = 30
CARDS = {  # kind -> (file name, width, height)
    "link": ("closest-call-link-1200x630.jpg", 1200, 630),
    "feed": ("closest-call-feed-1080x1350.jpg", 1080, 1350),
    "story": ("closest-call-story-1080x1920.jpg", 1080, 1920),
}
VIDEO_NAME = "closest-call.mp4"
CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "mp4": "video/mp4", "txt": "text/plain; charset=utf-8",
                 "json": "application/json", "html": "text/html; charset=utf-8"}


# --- files -------------------------------------------------------------------

class Out:
    """Writes flat release-named files into one folder (and, if asked, a copy in the shape of the site's URLs).

    Names are built here from validated parts, and every path is checked to stay inside its root.
    """

    def __init__(self, flat_dir, tree_dir=None):
        self.flat = os.path.realpath(flat_dir)
        self.tree = os.path.realpath(tree_dir) if tree_dir else None
        os.makedirs(self.flat, exist_ok=True)

    @staticmethod
    def _inside(root, rel):
        full = os.path.realpath(os.path.join(root, rel))
        if not full.startswith(root + os.sep):
            raise sd.ShareError(f"path escapes the output folder: {rel}")
        return full

    def flat_path(self, rel):
        return self._inside(self.flat, sd.flat_name(rel))

    def produce(self, rel, fn):
        """fn(path) writes the file; it is then copied to the tree if there is one."""
        p = self.flat_path(rel)
        fn(p)
        if self.tree:
            t = self._inside(self.tree, rel.rstrip("/") + ("/index.html" if rel.endswith("/") else ""))
            os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.copyfile(p, t)
        return p

    def write(self, rel, data):
        def w(p):
            if isinstance(data, bytes):
                with open(p, "wb") as f:
                    f.write(data)
            else:
                with open(p, "w", encoding="utf-8", newline="\n") as f:
                    f.write(data)
        return self.produce(rel, w)

    def asset(self, rel, **extra):
        p = self.flat_path(rel)
        ext = rel.rsplit(".", 1)[1]
        a = {"url": f"{sd.SITE}/{rel}", "path": rel, "release_asset": sd.flat_name(rel), "content_type": CONTENT_TYPES[ext],
             "bytes": os.path.getsize(p), "sha256": sha256_file(p)}
        a.update(extra)
        return a


def dump_json(obj):
    return json.dumps(obj, indent=1, ensure_ascii=True) + "\n"


# --- one day -----------------------------------------------------------------

def release_url(day):
    return f"https://github.com/{REPO}/releases/tag/day-{day}"


def pass_summary(day, p):
    return {"id": p.id, "page": sd.pass_link(day, p), "starlink": {"id": p.starlink_id, "name": p.starlink_name},
            "other": {"id": p.other_id, "name": p.other_name, "designator": p.intl or None, "owner": p.owner,
                      "owner_name": p.owner_name, "type": p.type},
            "tca": p.tca.isoformat(timespec="milliseconds"), "miss_km": p.miss_km, "closing_speed_kms": p.vrel_kms,
            "location": {"lat": p.lat, "lon": p.lon, "alt_km": p.alt} if p.has_place else None}


def build_pass_pages(out, d, entries, state):
    """entries: [(rank, Pass)]. Writes a page and a preview image per pass. Returns {id: og asset}."""
    ogs = {}
    source = {"summary_file": f"summary-{d.day}.json", "summary_sha256": d.source_sha256, "release_tag": f"day-{d.day}",
              "state": state}
    for rank, p in entries:
        if not sd.PASS_ID_RE.fullmatch(p.id):
            raise sd.ShareError("bad pass id")
        canvas = sc.card(d, "link", p, rank, lite=True)
        if not sc.honesty_present(canvas):
            raise sd.ShareError("honesty line missing on a pass preview")
        base = f"share/{d.day}/p/{p.id}"
        out.produce(f"{base}/og.png", lambda path, c=canvas: sc.save_png8(c, path))
        og = out.asset(f"{base}/og.png", width=1200, height=630)
        ogs[p.id] = og
        out.write(f"{base}/", sp.pass_page(d, p, rank, og, source))
    return ogs


def build_day(out, d, make_video, state="attested"):
    base = f"share/{d.day}"
    assets = {}
    for kind, (name, w, h) in CARDS.items():
        canvas = sc.card(d, kind)
        if not sc.honesty_present(canvas):  # the honesty lines are on every card, or nothing is published
            raise sd.ShareError(f"honesty line missing on the {kind} card")
        out.produce(f"{base}/{name}", lambda path, c=canvas: sc.save_jpeg(c, path))
        assets[kind] = out.asset(f"{base}/{name}", width=w, height=h)
    video = None
    if make_video and d.top is not None:
        try:
            info = {}
            out.produce(f"{base}/{VIDEO_NAME}", lambda path: info.update(sv.render(d, path)))
            video = out.asset(f"{base}/{VIDEO_NAME}", width=info["width"], height=info["height"], duration_s=info["duration_s"])
        except sd.ShareError as e:
            print(f"::warning::no clip today: {e}", file=sys.stderr)
            for leftover in (out.flat_path(f"{base}/{VIDEO_NAME}"),):
                if os.path.exists(leftover):
                    os.remove(leftover)
    assets["video"] = video
    cap = sd.caption(d)
    out.write(f"{base}/caption.txt", cap)
    assets["caption"] = out.asset(f"{base}/caption.txt")
    text = {"lead": sd.lead_sentence(d), "caption": cap, "caption_short": sd.caption_short(d),
            "link": sd.pass_link(d.day, d.top) if d.top else sd.day_link(d.day),
            "alt": {k: sd.alt_text(d, k) for k in ("link", "feed", "story", "video")}}
    ogs = build_pass_pages(out, d, [(i + 1, p) for i, p in enumerate(d.pages)], state)
    item = {
        "id": f"daily-{d.day}", "kind": "daily", "created_at": d.generated_at, "day": d.day,
        "title": f"Closest call of the day, {sd.fmt_date(d.day)}", "page": sd.day_link(d.day), "scope": d.scope,
        "counts": {"under_5km": d.under_5km, "under_1km": d.under_1km, "under_0.5km": d.under_500m,
                   "starlinks_screened": d.starlinks, "objects_screened": d.others},
        "pass": None, "passes": [],
        "text": text, "assets": assets,
        "honesty": {"statement": f"{sd.HONEST} {sd.ACCURACY}", "credit": sd.CREDIT, "license": "CC BY 4.0"},
        "source": {"summary_file": f"summary-{d.day}.json", "summary_sha256": d.source_sha256, "release_tag": f"day-{d.day}",
                   "release_url": release_url(d.day), "screen_start": d.screen_start, "state": state,
                   "sealed_in": f"manifest-{d.day}.json, published with the next day's screen"},
    }
    if d.top is not None:
        top = pass_summary(d.day, d.top)
        top["og_image"] = ogs[d.top.id]
        item["pass"] = top
        item["passes"] = [{"id": p.id, "rank": i + 1, "page": sd.pass_link(d.day, p), "miss_km": p.miss_km,
                           "starlink": p.starlink_name, "other": p.other_name} for i, p in enumerate(d.pages)]
    out.write(f"{base}/day.json", dump_json(item))
    out.write(f"{base}/", sp.day_page(d, item))
    return item


# --- one week ----------------------------------------------------------------

def find_summary(day, history):
    for h in history:
        p = os.path.join(h, f"summary-{day}.json")
        if os.path.isfile(p):
            return p
    return None


def is_sealed(day, path, sealed_dirs):
    """True when a manifest for this day lists this exact summary (hash and size)."""
    for s in sealed_dirs:
        mp = os.path.join(s, f"manifest-{day}.json")
        if not os.path.isfile(mp):
            continue
        m = verify.load_manifest(mp)
        if m is None or m["day"] != day:
            continue
        meta = m["files"].get(f"summary-{day}.json")
        if meta and meta["bytes"] == os.path.getsize(path) and meta["sha256"] == sha256_file(path):
            return True
    return False


def gather_week(week, history, sealed):
    mon, _ = sd.week_bounds(week)
    days, missing = {}, []
    for i in range(7):
        day = (mon + timedelta(days=i)).isoformat()
        path = find_summary(day, history)
        if not path or not is_sealed(day, path, sealed):
            missing.append(day)
            continue
        try:
            days[day] = sd.load_day(path)
        except sd.ShareError as e:
            print(f"::warning::{day} left out of the recap: {e}", file=sys.stderr)
            missing.append(day)
    return days, missing


def build_week(out, d, week, history, sealed, known_pages):
    """The recap of one finished ISO week, filed under the run's day. known_pages: {pass id: page URL} that already exist."""
    days, missing = gather_week(week, history, sealed)
    if not days:
        return None
    w = sd.week_from_days(week, list(days.values()), missing)
    base = f"share/{d.day}/week/{week}"
    assets = {}
    for kind, name, (cw, ch) in (("feed", "recap-feed-1080x1350.jpg", (1080, 1350)), ("link", "recap-link-1200x630.jpg", (1200, 630))):
        canvas = sc.week_card(w, kind)
        if not sc.honesty_present(canvas):
            raise sd.ShareError(f"honesty line missing on the recap {kind} card")
        out.produce(f"{base}/{name}", lambda path, c=canvas: sc.save_jpeg(c, path))
        assets[kind] = out.asset(f"{base}/{name}", width=cw, height=ch)
    cap = sd.week_caption(w, d.day)
    out.write(f"{base}/caption.txt", cap)
    assets["caption"] = out.asset(f"{base}/caption.txt")
    page = sd.week_link(d.day, week)
    text = {"lead": cap.split("\n\n")[0], "caption": cap, "link": page,
            "alt": {"feed": sd.week_alt_text(w), "link": sd.week_alt_text(w)}}
    item = {
        "id": f"weekly-{week}", "kind": "weekly", "created_at": d.generated_at, "week": week,
        "week_start": w.start, "week_end": w.end, "title": f"Weekly recap, {sd.fmt_range(w.start, w.end)}", "page": page,
        "days_included": [x.day for x in w.days], "days_missing": list(w.missing),
        "counts": {"under_5km": w.totals["under_5km"], "under_1km": w.totals["under_1km"], "under_0.5km": w.totals["under_0.5km"],
                   "daily_screens": w.totals["days"],
                   "note": "Sum of the daily 24 hour screens. Screens can overlap or leave short gaps, so this is not a count of unique passes."},
        "closest": [{**pass_summary(day, p), "screen_day": day, "page": known_pages.get(p.id)} for p, day in w.closest],
        "text": text, "assets": assets,
        "honesty": {"statement": f"{sd.HONEST} {sd.ACCURACY}", "credit": sd.CREDIT, "license": "CC BY 4.0"},
        "source": {"state": "sealed", "summary_files": [{"day": x.day, "file": f"summary-{x.day}.json", "sha256": x.sha256} for x in w.days]},
    }
    for c in item["closest"]:  # the pass_summary page field names a page that may not exist; only known pages are linked
        c["page"] = known_pages.get(c["id"])
    out.write(f"{base}/week.json", dump_json(item))
    out.write(f"{base}/", sp.week_page(w, item))
    return item


# --- the feed ----------------------------------------------------------------

ID_RE = re.compile(r"^(daily-\d{4}-\d{2}-\d{2}|weekly-\d{4}-W\d{2})$")
DAILY_KEYS = {"id", "kind", "created_at", "day", "title", "page", "scope", "counts", "pass", "passes", "text", "assets", "honesty", "source"}
WEEKLY_KEYS = {"id", "kind", "created_at", "week", "week_start", "week_end", "title", "page", "days_included", "days_missing", "counts",
               "closest", "text", "assets", "honesty", "source"}


def valid_item(it):
    """A previous feed entry is data from an earlier run, not trusted blindly: shape-check before reuse."""
    try:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not ID_RE.fullmatch(it["id"]):
            return False
        if it.get("kind") not in ("daily", "weekly") or not it["id"].startswith(it["kind"]):
            return False
        if set(it) != (DAILY_KEYS if it["kind"] == "daily" else WEEKLY_KEYS):
            return False
        if not isinstance(it.get("created_at"), str) or not isinstance(it.get("page"), str) or not it["page"].startswith(sd.SHARE_URL):
            return False
        t, a = it["text"], it["assets"]
        if not all(isinstance(t.get(k), str) for k in ("lead", "caption")) or not isinstance(t["alt"].get("link"), str):
            return False
        if not isinstance(a["link"]["url"], str) or not a["link"]["url"].startswith(sd.SHARE_URL):
            return False
        if it["kind"] == "daily":
            return sd.valid_day(it.get("day")) and it["id"] == f"daily-{it['day']}" and isinstance(it.get("passes"), list)
        return sd.valid_week(it.get("week")) and it["id"] == f"weekly-{it['week']}" \
            and sd.valid_day(it.get("week_start")) and sd.valid_day(it.get("week_end"))
    except (KeyError, TypeError, AttributeError):
        return False


def load_feed(path):
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            feed = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(feed, dict) or feed.get("schema") != sd.FEED_SCHEMA or not isinstance(feed.get("items"), list):
        return []
    return [it for it in feed["items"] if valid_item(it)]


def known_pass_pages(items):
    """{pass id: page URL} for every pass page an earlier daily run published."""
    out = {}
    for it in items:
        if it["kind"] != "daily":
            continue
        for p in it["passes"]:
            if isinstance(p, dict) and isinstance(p.get("id"), str) and sd.PASS_ID_RE.fullmatch(p["id"]) and isinstance(p.get("page"), str) \
                    and p["page"].startswith(sd.SHARE_URL):
                out[p["id"]] = p["page"]
    return out


def merge_feed(prev_items, new_items):
    by_id = {it["id"]: it for it in prev_items}
    by_id.update({it["id"]: it for it in new_items})
    items = sorted(by_id.values(), key=lambda it: (it["created_at"], it["kind"] == "daily", it["id"]), reverse=True)
    return items[:FEED_KEEP]


def write_feed(out, items, generated_at):
    feed = {"schema": sd.FEED_SCHEMA, "generated_at": generated_at, "site": sd.SITE, "license": "CC BY 4.0",
            "credit": sd.CREDIT, "items": items}
    out.write("share/feed.json", dump_json(feed))
    out.write("share/", sp.index_page(items))


# --- main --------------------------------------------------------------------

def run(summary, outdir, history=(), sealed=(), prev_feed=None, week=None, make_video=True, tree=None, state="attested"):
    d = sd.load_day(summary)
    out = Out(outdir, tree)
    prev = load_feed(prev_feed)
    items = [build_day(out, d, make_video, state)]
    target = week or sd.previous_complete_week(date.fromisoformat(d.day))
    if not sd.valid_week(target):
        raise sd.ShareError("bad week")
    if week or f"weekly-{target}" not in {it["id"] for it in prev}:
        wi = build_week(out, d, target, list(history), list(sealed), known_pass_pages(prev + items))
        if wi:
            items.append(wi)
    write_feed(out, merge_feed(prev, items), d.generated_at)
    files = sorted(os.listdir(out.flat))
    return {"day": d.day, "scope": d.scope, "files": len(files), "weekly": [i["id"] for i in items if i["kind"] == "weekly"],
            "video": bool(items[0]["assets"]["video"]), "summary_sha256": d.source_sha256}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("summary")
    ap.add_argument("outdir")
    ap.add_argument("--history", nargs="*", default=[], help="folders with summary-YYYY-MM-DD.json for the weekly recap")
    ap.add_argument("--sealed", nargs="*", default=[], help="folders with manifest-YYYY-MM-DD.json to check those summaries against")
    ap.add_argument("--prev-feed", default=None)
    ap.add_argument("--week", default=None, help="build this ISO week's recap now (default: the last finished week, once)")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--tree", default=None, help="also write the files in the shape of the site's URLs, for previews")
    a = ap.parse_args(argv)
    try:
        # Everything is made in a scratch folder inside OUTDIR and moved in only when all of it succeeded,
        # so a failure never leaves half a set of assets next to the daily data.
        os.makedirs(a.outdir, exist_ok=True)
        stage = tempfile.mkdtemp(prefix=".share-", dir=a.outdir)
        try:
            res = run(a.summary, stage, a.history, a.sealed, a.prev_feed, a.week, not a.no_video, a.tree)
            for name in sorted(os.listdir(stage)):
                os.replace(os.path.join(stage, name), os.path.join(a.outdir, name))
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    except sd.ShareError as e:
        print(f"share: refusing to publish: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
