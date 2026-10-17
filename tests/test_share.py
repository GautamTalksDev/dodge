"""Share assets: cards, clip, caption, pass pages, weekly recap and feed. Offline, from a trimmed copy of a real summary.

What these tests pin down:
  * the honesty wording is on every card, caption, page and feed entry, including days with nothing under 1 km
    and days with nothing under 5 km;
  * hostile names cannot reach HTML, JSON, captions or images unescaped;
  * the pages need no script, no inline style and no third party;
  * the weekly recap only uses days whose summary matches its sealed manifest;
  * the same inputs give the same bytes;
  * every file the generator writes is reachable by a route of the Worker, under the name the release gives it.
"""
import contextlib
import copy
import html.parser
import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "engine"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import manifest  # noqa: E402
import share  # noqa: E402
import sharecard as sc  # noqa: E402
import sharedata as sd  # noqa: E402
import sharevideo as sv  # noqa: E402
import verify  # noqa: E402
from PIL import Image  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "summary-2026-10-11.trimmed.json")
SCHEMA = os.path.join(ROOT, "docs", "share-feed.schema.json")
ROUTES = os.path.join(ROOT, "site", "worker", "routes.json")
DAY = "2026-10-11"
PAGES = 4  # pass pages per run in these tests (the real number is sd.PASS_PAGES)


def fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def shifted(s, day):
    """The same screen on another day: every date moves by the same number of days."""
    s = copy.deepcopy(s)
    delta = datetime.fromisoformat(day) - datetime.fromisoformat(s["day"])

    def move(t):
        return (datetime.fromisoformat(t) + delta).isoformat(timespec="milliseconds" if "." in t else "seconds")
    s["day"] = day
    s["stats"]["start"] = move(s["stats"]["start"])
    s["generated_at"] = move(s["generated_at"])
    for e in s["closest"]:
        e["tca"] = move(e["tca"])
    return s


def write(folder, s, name=None):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name or f"summary-{s['day']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(s, f, separators=(",", ":"))
    return path


def run(tmp, s, name="out", **kw):
    """Run the generator on summary s, into tmp/name (flat) and tmp/name-tree. Returns (flat dir, tree dir, result)."""
    summ = write(os.path.join(tmp, "in-" + name), s)
    flat, tree = os.path.join(tmp, name), os.path.join(tmp, name + "-tree")
    with unittest.mock.patch.object(sd, "PASS_PAGES", kw.pop("pages", PAGES)):
        res = share.run(summ, flat, tree=tree, make_video=kw.pop("video", False), **kw)
    return flat, tree, res


def files_under(root):
    out = []
    for dp, _, fs in os.walk(root):
        for f in fs:
            out.append(os.path.join(dp, f))
    return sorted(out)


@contextlib.contextmanager
def quiet():
    """Keep the test output readable: the CLI and the verifier print what they refuse."""
    with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        yield


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs = [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs += [(tag, k, v) for k, v in attrs]


def parse(path):
    p = Page()
    p.feed(read(path))
    return p


# --- a tiny JSON Schema checker: just the keywords docs/share-feed.schema.json uses -----------------------

def validate(inst, schema, root, path="$"):
    errs = []
    if "$ref" in schema:
        node = root
        for part in schema["$ref"][2:].split("/"):
            node = node[part]
        return validate(inst, node, root, path)
    if "const" in schema and inst != schema["const"]:
        errs.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and inst not in schema["enum"]:
        errs.append(f"{path}: {inst!r} not in enum")
    if "oneOf" in schema:
        ok = [s for s in schema["oneOf"] if not validate(inst, s, root, path)]
        if len(ok) != 1:
            errs.append(f"{path}: matches {len(ok)} of oneOf")
    t = schema.get("type")
    if t:
        names = t if isinstance(t, list) else [t]
        py = {"object": dict, "array": list, "string": str, "number": (int, float), "integer": int, "null": type(None)}

        def is_t(n):
            return isinstance(inst, py[n]) and not (isinstance(inst, bool) and n in ("integer", "number"))
        if not any(is_t(n) for n in names):
            return errs + [f"{path}: expected {names}, got {type(inst).__name__}"]
    if isinstance(inst, dict):
        for k in schema.get("required", []):
            if k not in inst:
                errs.append(f"{path}: missing {k}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for k in inst:
                if k not in props:
                    errs.append(f"{path}: unexpected {k}")
        for k, v in inst.items():
            if k in props:
                errs += validate(v, props[k], root, f"{path}.{k}")
    if isinstance(inst, list):
        if "maxItems" in schema and len(inst) > schema["maxItems"]:
            errs.append(f"{path}: too many items")
        for i, v in enumerate(inst):
            if "items" in schema:
                errs += validate(v, schema["items"], root, f"{path}[{i}]")
    if isinstance(inst, str) and "pattern" in schema and not re.search(schema["pattern"], inst):
        errs.append(f"{path}: {inst!r} does not match {schema['pattern']}")
    if isinstance(inst, (int, float)) and not isinstance(inst, bool) and "minimum" in schema and inst < schema["minimum"]:
        errs.append(f"{path}: below minimum")
    return errs


# --- shared run: the day, plus a recap of the week before it -----------------------------------------------

class Shared(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        t = cls.tmp = cls._tmp.name
        base = fixture()
        hist, cls.hist = os.path.join(t, "hist"), os.path.join(t, "hist")
        # 5, 6, 7, 8, 9 Oct sealed; 10 Oct has a manifest but its summary was changed afterwards; 11 Oct is today's own screen.
        prev = None
        for i, day in enumerate(["2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09", "2026-10-10"]):
            s = shifted(base, day)
            s["totals"] = {"under_5km": 12000 + i, "under_1km": 450 + i, "under_0.5km": 100 + i}
            write(hist, s)
            m = manifest.build(day, hist, prev)
            mp = os.path.join(hist, f"manifest-{day}.json")
            with open(mp, "w", encoding="utf-8") as f:
                json.dump(m, f, indent=1, sort_keys=True)
            prev = mp
            if day == "2026-10-10":
                s["totals"]["under_5km"] += 1000  # tampered after sealing
                write(hist, s)
        cls.flat, cls.tree, cls.res = run(t, base, history=[hist], sealed=[hist], week="2026-W41")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()


class SharedTests(Shared):
    def feed(self):
        with open(os.path.join(self.flat, "share-feed.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_what_was_made(self):
        names = set(os.listdir(self.flat))
        for want in ("share-2026-10-11-index.html", "share-2026-10-11-caption.txt", "share-2026-10-11-day.json",
                     "share-2026-10-11-closest-call-link-1200x630.jpg", "share-2026-10-11-closest-call-feed-1080x1350.jpg",
                     "share-2026-10-11-closest-call-story-1080x1920.jpg", "share-feed.json", "share-index.html",
                     "share-2026-10-11-week-2026-W41-index.html", "share-2026-10-11-week-2026-W41-recap-feed-1080x1350.jpg",
                     "share-2026-10-11-week-2026-W41-recap-link-1200x630.jpg", "share-2026-10-11-week-2026-W41-caption.txt"):
            self.assertIn(want, names)
        pages = [n for n in names if re.match(r"share-2026-10-11-p-\d+-\d+-\d+-index\.html$", n)]
        ogs = [n for n in names if re.match(r"share-2026-10-11-p-\d+-\d+-\d+-og\.png$", n)]
        self.assertEqual(len(pages), PAGES)
        self.assertEqual(len(ogs), PAGES)
        self.assertFalse([n for n in names if n.endswith(".mp4")], "no clip without video")

    def test_card_sizes_and_formats(self):
        for kind, (name, w, h) in share.CARDS.items():
            with Image.open(os.path.join(self.flat, f"share-{DAY}-{name}")) as im:
                self.assertEqual(im.size, (w, h))
                self.assertEqual(im.format, "JPEG")
        og = [n for n in os.listdir(self.flat) if n.endswith("-og.png")][0]
        with Image.open(os.path.join(self.flat, og)) as im:
            self.assertEqual((im.size, im.format), ((1200, 630), "PNG"))
        self.assertLess(os.path.getsize(os.path.join(self.flat, og)), 90_000, "a pass preview must stay small")

    def test_pass_id_is_the_one_the_site_uses(self):
        s = fixture()["closest"][0]
        # the site: `${starlink.id}-${other.id}-${Math.floor(Date.parse(tca) / 1000)}`
        ms = int(datetime.fromisoformat(s["tca"]).timestamp() * 1000 + 0.5)
        want = f"{s['starlink']['id']}-{s['other']['id']}-{ms // 1000}"
        self.assertEqual(sd.norm_pass(s).id, want)
        self.assertEqual(want, "62849-54569-1791712055")

    def test_honesty_wording_in_every_text(self):
        for name in os.listdir(self.flat):
            if name.endswith((".html", ".txt")):
                text = read(os.path.join(self.flat, name))
                text = re.sub(r"\s+", " ", text)
                self.assertIn(sd.HONEST, text, name)
                self.assertIn("about 1 km", text, name)
        f = self.feed()
        for it in f["items"]:
            self.assertIn(sd.HONEST, it["honesty"]["statement"])
            self.assertIn(sd.ACCURACY, it["honesty"]["statement"])
            self.assertIn("CelesTrak", it["honesty"]["credit"])
            self.assertEqual(it["honesty"]["license"], "CC BY 4.0")
            self.assertIn(sd.HONEST, it["text"]["caption"])
            self.assertIn("CelesTrak", it["text"]["caption"])
            self.assertIn("CC BY 4.0", it["text"]["caption"])
            for alt in it["text"]["alt"].values():
                self.assertIn(sd.HONEST, alt)
        daily = [i for i in f["items"] if i["kind"] == "daily"][0]
        self.assertIn(sd.HONEST, daily["text"]["caption_short"])
        self.assertIn(sd.ACCURACY, daily["text"]["caption_short"])

    def test_honesty_is_drawn_on_every_card_kind(self):
        d = sd.load_day(os.path.join(self.tmp, "in-out", f"summary-{DAY}.json"))
        for kind in sc.SIZES:
            self.assertTrue(sc.honesty_present(sc.card(d, kind)), kind)
        self.assertTrue(sc.honesty_present(sc.card(d, "link", d.pages[2], 3, lite=True)))
        self.assertTrue(sc.honesty_present(sv.static_layer(d, d.top)))
        days, missing = share.gather_week("2026-W41", [self.hist], [self.hist])
        w = sd.week_from_days("2026-W41", list(days.values()), missing)
        for kind in ("feed", "link"):
            self.assertTrue(sc.honesty_present(sc.week_card(w, kind)), kind)

    def test_no_dashes_in_any_generated_text(self):
        for name in os.listdir(self.flat):
            if name.endswith((".html", ".txt", ".json")):
                text = read(os.path.join(self.flat, name))
                self.assertNotIn(chr(0x2013), text, name)
                self.assertNotIn(chr(0x2014), text, name)
                self.assertNotIn("--", text, name)

    def test_feed_matches_its_schema_and_the_files(self):
        with open(SCHEMA, encoding="utf-8") as f:
            schema = json.load(f)
        feed = self.feed()
        self.assertEqual(validate(feed, schema, schema), [])
        for it in feed["items"]:
            for key, a in it["assets"].items():
                if a is None:
                    continue
                p = os.path.join(self.flat, a["release_asset"])
                self.assertEqual(os.path.getsize(p), a["bytes"], key)
                self.assertEqual(manifest.sha256_file(p), a["sha256"], key)
                self.assertEqual(a["url"], f"{sd.SITE}/{a['path']}")
                self.assertEqual(sd.flat_name(a["path"]), a["release_asset"])
        daily = [i for i in feed["items"] if i["kind"] == "daily"][0]
        self.assertEqual(daily["source"]["summary_sha256"], manifest.sha256_file(os.path.join(self.tmp, "in-out", f"summary-{DAY}.json")))
        self.assertEqual(daily["source"]["state"], "attested")
        self.assertEqual(len(daily["passes"]), PAGES)
        self.assertIsNone(daily["assets"]["video"])
        # the day.json file is the feed entry
        with open(os.path.join(self.flat, f"share-{DAY}-day.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), daily)

    def test_every_file_is_reachable_through_a_worker_route(self):
        with open(ROUTES, encoding="utf-8") as f:
            routes = json.load(f)["routes"]
        rules = [(re.compile(r["pattern"]), r) for r in routes]
        seen = set()
        for path in files_under(os.path.join(self.tree, "share")):
            rel = os.path.relpath(path, self.tree).replace(os.sep, "/")
            url = "/" + rel
            if url.endswith("/index.html"):
                url = url[: -len("index.html")]
            hits = [(m, r) for rx, r in rules for m in [rx.fullmatch(url)] if m]
            self.assertEqual(len(hits), 1, url)
            m, r = hits[0]
            name = re.sub(r"\$(\d)", lambda x: m.group(int(x.group(1))), r["name"])
            self.assertEqual(name, sd.flat_name(rel if not rel.endswith("/index.html") else rel[: -len("index.html")]), url)
            self.assertTrue(os.path.exists(os.path.join(self.flat, name)), name)
            seen.add(name)
        self.assertEqual(seen, set(os.listdir(self.flat)), "every flat file has a URL, and every URL a file")

    def test_pages_have_no_script_no_inline_style_and_no_third_party_requests(self):
        for name in os.listdir(self.flat):
            if not name.endswith(".html"):
                continue
            pg = parse(os.path.join(self.flat, name))
            self.assertNotIn("script", pg.tags, name)
            self.assertNotIn("style", pg.tags, name)
            self.assertNotIn("iframe", pg.tags, name)
            self.assertNotIn("form", pg.tags, name)
            for tag, k, v in pg.attrs:
                self.assertFalse(k.startswith("on"), f"{name}: {k}")
                self.assertNotEqual(k, "style", name)
                if k in ("src", "poster"):
                    self.assertTrue(v.startswith("/") and not v.startswith("//"), f"{name}: {tag} {k}={v}")
                if k == "href" and tag in ("a",):
                    ok = v.startswith("/") and not v.startswith("//") or v.startswith(("https://github.com/GautamTalksDev/dodge", "https://gautamkhosla.com"))
                    self.assertTrue(ok, f"{name}: {v}")
                if k == "href" and tag == "link":
                    self.assertTrue(v.startswith(("/", sd.SITE)), f"{name}: {v}")
            # stylesheets come from the site itself
            sheets = [v for tag, k, v in pg.attrs if tag == "link" and k == "href" and v.endswith(".css")]
            self.assertEqual(sorted(sheets), ["/share.css", "/styles.css"], name)

    def test_open_graph_tags_on_every_pass_page(self):
        pages = [n for n in os.listdir(self.flat) if re.match(r"share-.*-p-.*-index\.html$", n)]
        self.assertTrue(pages)
        for n in pages:
            text = read(os.path.join(self.flat, n))
            for prop in ("og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height", "og:image:alt"):
                self.assertIn(f'property="{prop}"', text, f"{n} {prop}")
            self.assertIn('name="twitter:card" content="summary_large_image"', text)
            m = re.search(r'property="og:image" content="([^"]+)"', text)
            self.assertTrue(m.group(1).startswith(f"{sd.SITE}/share/{DAY}/p/") and m.group(1).endswith("/og.png"), m.group(1))
            self.assertIn('rel="canonical"', text)

    def test_weekly_recap_uses_only_days_that_match_their_manifest(self):
        feed = self.feed()
        w = [i for i in feed["items"] if i["kind"] == "weekly"][0]
        self.assertEqual(w["week"], "2026-W41")
        self.assertEqual(w["days_included"], ["2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09"])
        self.assertEqual(w["days_missing"], ["2026-10-10", "2026-10-11"])
        self.assertEqual(w["counts"]["under_5km"], sum(12000 + i for i in range(5)))
        self.assertEqual(w["counts"]["under_1km"], sum(450 + i for i in range(5)))
        self.assertEqual(w["counts"]["daily_screens"], 5)
        self.assertEqual(w["source"]["state"], "sealed")
        self.assertEqual([s["day"] for s in w["source"]["summary_files"]], w["days_included"])
        cap = w["text"]["caption"]
        self.assertIn("5 of 7 days are included", cap)
        self.assertIn("not counts of unique passes", cap)
        self.assertLessEqual(len(w["closest"]), 5)
        self.assertEqual([p["miss_km"] for p in w["closest"]], sorted(p["miss_km"] for p in w["closest"]))
        self.assertTrue(all(p["page"] is None for p in w["closest"]), "no earlier feed, so no pass page is claimed to exist")

    def test_the_recap_links_only_to_pass_pages_that_exist(self):
        t = os.path.join(self.tmp, "linked")
        flat5, _, _ = run(t, shifted(fixture(), "2026-10-05"), "d5")  # an earlier daily run, with its pass pages
        feed5 = os.path.join(flat5, "share-feed.json")
        with open(feed5, encoding="utf-8") as f:
            known = {p["id"] for p in json.load(f)["items"][0]["passes"]}
        flat, _, _ = run(t, fixture(), "d11", history=[self.hist], sealed=[self.hist], week="2026-W41", prev_feed=feed5)
        with open(os.path.join(flat, "share-feed.json"), encoding="utf-8") as f:
            w = [i for i in json.load(f)["items"] if i["kind"] == "weekly"][0]
        linked = [c for c in w["closest"] if c["page"]]
        self.assertTrue(linked, "a pass from 5 Oct has a page, so it is linked")
        for c in w["closest"]:
            if c["screen_day"] == "2026-10-05" and c["id"] in known:
                self.assertEqual(c["page"], f"{sd.SITE}/share/2026-10-05/p/{c['id']}/")
            else:
                self.assertIsNone(c["page"], c["id"])
        self.assertIn('href="/share/2026-10-05/p/', read(os.path.join(flat, f"share-{DAY}-week-2026-W41-index.html")))

    def test_weekly_recap_is_built_once(self):
        t = os.path.join(self.tmp, "again")
        flat, _, res = run(t, fixture(), history=[self.hist], sealed=[self.hist], prev_feed=os.path.join(self.flat, "share-feed.json"))
        self.assertEqual(res["weekly"], [], "the recap for 2026-W41 is already in the feed")
        self.assertFalse([n for n in os.listdir(flat) if "-week-" in n])
        with open(os.path.join(flat, "share-feed.json"), encoding="utf-8") as f:
            ids = [i["id"] for i in json.load(f)["items"]]
        self.assertEqual(sorted(ids), ["daily-2026-10-11", "weekly-2026-W41"])

    def test_deterministic(self):
        t = os.path.join(self.tmp, "twice")
        flat2, _, _ = run(t, fixture(), history=[self.hist], sealed=[self.hist], week="2026-W41")
        a, b = sorted(os.listdir(self.flat)), sorted(os.listdir(flat2))
        self.assertEqual(a, b)
        for n in a:
            self.assertEqual(manifest.sha256_file(os.path.join(self.flat, n)), manifest.sha256_file(os.path.join(flat2, n)), n)

    def test_manifest_seals_the_share_files_of_that_day_only(self):
        folder = os.path.join(self.tmp, "seal")
        os.makedirs(folder)
        for n in os.listdir(self.flat):
            with open(os.path.join(self.flat, n), "rb") as src, open(os.path.join(folder, n), "wb") as dst:
                dst.write(src.read())
        other = os.path.join(folder, "share-2026-10-10-index.html")
        with open(other, "w") as f:
            f.write("another day")
        os.environ["DODGE_GENESIS_DAY"] = DAY  # a single test day is its own genesis
        self.addCleanup(os.environ.pop, "DODGE_GENESIS_DAY", None)
        m = manifest.build(DAY, folder)
        listed = set(m["files"])
        self.assertIn(f"share-{DAY}-closest-call-link-1200x630.jpg", listed)
        self.assertIn(f"share-{DAY}-p-" + [n for n in os.listdir(self.flat) if "-p-" in n][0].split("-p-")[1], listed)
        self.assertNotIn("share-2026-10-10-index.html", listed)
        self.assertNotIn("share-feed.json", listed, "the rolling feed lives on the data branch, not in a day's seal")
        with open(os.path.join(folder, f"manifest-{DAY}.json"), "w") as f:
            json.dump(m, f)
        with quiet():
            self.assertEqual(verify.main(folder), 0)
        with open(os.path.join(folder, f"share-{DAY}-caption.txt"), "a") as f:
            f.write("changed")
        with quiet():
            self.assertEqual(verify.main(folder), 2, "a changed share file breaks verification")


class PassPages(unittest.TestCase):
    def test_the_site_and_the_generator_agree_on_how_many_passes_get_pages(self):
        text = read(os.path.join(ROOT, "site", "public", "app.js"))
        m = re.search(r"const SHARE_PAGES = (\d+);", text)
        self.assertTrue(m, "app.js must name SHARE_PAGES")
        self.assertEqual(int(m.group(1)), sd.PASS_PAGES)
        self.assertIn(".slice(0, SHARE_PAGES)", text)
        self.assertIn("/share/${D.day}/p/${passId(e)}/", text)
        self.assertIn(sd.HONEST, text, "the Post button's text carries the honesty line too")
        self.assertNotIn("innerHTML", text, "the site script reaches the DOM only through the Trusted Types helper")


class QuietDays(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_day_with_nothing_under_1_km_says_so(self):
        s = fixture()
        s["closest"] = s["closest"][:6]
        for i, e in enumerate(s["closest"]):
            e["miss_km"] = round(1.1 + 0.3 * i, 3)
        s["totals"] = {"under_5km": 12000, "under_1km": 0, "under_0.5km": 0}
        flat, tree, res = run(self.tmp, s, pages=2)
        self.assertEqual(res["scope"], "under-5km")
        cap = read(os.path.join(flat, f"share-{DAY}-caption.txt"))
        self.assertIn("No predicted pass came within 1 km", cap)
        self.assertIn("1.10 km apart", cap)
        self.assertIn(sd.HONEST, cap)
        d = sd.load_day(os.path.join(self.tmp, "in-out", f"summary-{DAY}.json"))
        for kind in sc.SIZES:
            c = sc.card(d, kind)
            self.assertTrue(c.says("No predicted pass under 1 km in this screen"), kind)
            self.assertTrue(c.says("1.10"), kind)
            self.assertTrue(sc.honesty_present(c))
        page = read(os.path.join(flat, f"share-{DAY}-index.html"))
        self.assertIn("No predicted pass came within 1 km", page)
        with open(os.path.join(flat, f"share-{DAY}-day.json"), encoding="utf-8") as f:
            item = json.load(f)
        self.assertEqual(item["scope"], "under-5km")
        self.assertEqual(item["counts"]["under_1km"], 0)

    def test_a_day_with_no_pass_at_all_still_gets_honest_assets(self):
        s = fixture()
        s["closest"] = []
        s["totals"] = {"under_5km": 0, "under_1km": 0, "under_0.5km": 0}
        flat, tree, res = run(self.tmp, s, video=True)
        self.assertEqual(res["scope"], "none")
        self.assertFalse(res["video"])
        cap = read(os.path.join(flat, f"share-{DAY}-caption.txt"))
        self.assertIn("No predicted passes within 5 km of a Starlink satellite", cap)
        self.assertIn(sd.HONEST, cap)
        self.assertEqual([n for n in os.listdir(flat) if "-p-" in n], [], "no pass, no pass pages")
        self.assertTrue(os.path.exists(os.path.join(flat, f"share-{DAY}-closest-call-feed-1080x1350.jpg")))
        d = sd.load_day(os.path.join(self.tmp, "in-out", f"summary-{DAY}.json"))
        self.assertIsNone(d.top)
        for kind in sc.SIZES:
            c = sc.card(d, kind)
            self.assertTrue(sc.honesty_present(c), kind)
            self.assertTrue(c.says("No predicted passes within 5 km"), kind)
        with self.assertRaises(sd.ShareError):
            sv.render(d, os.path.join(self.tmp, "x.mp4"))

    def test_data_that_does_not_add_up_is_refused_and_nothing_is_written(self):
        cases = {}
        s = fixture(); s["closest"] = []; cases["empty list but passes counted"] = s
        s = fixture(); s["closest"] = list(reversed(s["closest"])); cases["not sorted closest first"] = s
        s = fixture(); s["totals"]["under_1km"] = 0; cases["sub km listed, totals say none"] = s
        s = fixture(); s["day"] = "2026-10-12"; cases["day does not match the screen start"] = s
        s = fixture(); s["day"] = "2026-13-45"; cases["impossible date"] = s
        s = fixture(); s["totals"] = {"under_5km": 5, "under_1km": 9, "under_0.5km": 1}; cases["more under 1 km than under 5 km"] = s
        s = fixture(); s["closest"][0]["miss_km"] = float("nan"); cases["nan miss"] = s
        s = fixture(); del s["closest"][0]["starlink"]["id"]; cases["pass without id"] = s
        s = fixture(); s["closest"][0]["tca"] = "yesterday"; cases["bad time"] = s
        for why, s in cases.items():
            out = os.path.join(self.tmp, "refused")
            path = write(os.path.join(self.tmp, "refused-in"), s, "summary.json")
            with quiet():
                self.assertEqual(share.main([path, out, "--no-video"]), 2, why)
            self.assertFalse(os.path.exists(out) and os.listdir(out), why)
        bad = os.path.join(self.tmp, "broken.json")
        with open(bad, "w") as f:
            f.write("{not json")
        with quiet():
            self.assertEqual(share.main([bad, os.path.join(self.tmp, "o2")]), 2)
            self.assertEqual(share.main([os.path.join(self.tmp, "missing.json"), os.path.join(self.tmp, "o3")]), 2)

    def test_the_command_line_moves_everything_in_at_once_next_to_the_daily_data(self):
        out = os.path.join(self.tmp, "out")
        os.makedirs(out)
        with open(os.path.join(out, "latest.json"), "w") as f:
            f.write("{}")
        path = write(os.path.join(self.tmp, "in"), fixture())
        with unittest.mock.patch.object(sd, "PASS_PAGES", 2), quiet():
            self.assertEqual(share.main([path, out, "--no-video"]), 0)
        names = os.listdir(out)
        self.assertIn("latest.json", names, "the daily data is left alone")
        self.assertIn("share-feed.json", names)
        self.assertIn(f"share-{DAY}-index.html", names)
        self.assertFalse([n for n in names if n.startswith(".share-")], "no scratch folder is left behind")
        self.assertEqual(len([n for n in names if n.endswith("-og.png")]), 2)

    def test_the_big_number_always_fits_its_column(self):
        for num in ("53", "132", "<1", "1.10", "4.99", "0"):
            for biggest, width in ((300, 470), (188, 330)):
                size = sc.number_size(num, width, biggest)
                self.assertLessEqual(sc.font("mono", size, 500).getlength(num), width, (num, biggest))
                self.assertGreaterEqual(size, 110)

    def test_hostile_names_never_reach_output_unescaped(self):
        s = fixture()
        e = s["closest"][0]
        evil = '<script>alert(1)</script>"><img src=x onerror=alert(1)>&amp;' + chr(0x202E) + chr(0x2014) + ' -- \n\t\x00'
        e["starlink"]["name"] = evil
        e["other"]["name"] = "'; DROP TABLE passes; -- <b>x</b>"
        e["other"]["owner_name"] = "<svg onload=alert(1)>"
        e["other"]["type"] = "Debris<script>"
        e["other"]["intl"] = '"><iframe src=//evil>'
        flat, tree, res = run(self.tmp, s, pages=2)
        tags = {"html", "head", "meta", "title", "link", "body", "header", "a", "svg", "circle", "span", "nav", "main", "footer", "div", "p",
                "h1", "h2", "b", "figure", "img", "figcaption", "dl", "dt", "dd", "video", "pre", "table", "thead", "tbody", "tr", "th", "td", "strong"}
        for n in os.listdir(flat):
            if not n.endswith((".html", ".txt", ".json")):
                continue
            text = read(os.path.join(flat, n))
            for bad in ("<script", "<img src=x", "<svg onload", "<iframe", "<b>x", chr(0x202E), chr(0x2014), "--", "\x00"):
                self.assertNotIn(bad, text, f"{n}: {bad!r}")
            if n.endswith((".txt", ".json")):
                self.assertNotIn("<", text.replace("<1", ""), n)
            else:
                pg = parse(os.path.join(flat, n))
                self.assertFalse(set(pg.tags) - tags, f"{n}: unexpected tags {set(pg.tags) - tags}")
                self.assertFalse([a for _, a, _ in pg.attrs if a.startswith("on") or a in ("style", "srcdoc")], n)
        # the pass page says what the data said, reduced to plain text, and the names are still readable
        d = sd.load_day(os.path.join(self.tmp, "in-out", f"summary-{DAY}.json"))
        self.assertNotRegex(d.top.starlink_name, "[<>\"" + chr(0x202E) + "\n\t\x00]")
        self.assertNotIn("--", d.top.starlink_name + d.top.other_name)
        pg = parse(os.path.join(flat, f"share-{DAY}-p-{d.top.id}-index.html"))
        self.assertNotIn("script", pg.tags)
        # defence in depth: the escaper alone is also correct
        self.assertEqual(sd.esc('<a href="x" onclick=\'y\'>&</a>'), "&lt;a href=&quot;x&quot; onclick=&#39;y&#39;&gt;&amp;&lt;/a&gt;")

    def test_clean_reduces_names_to_a_safe_subset(self):
        self.assertEqual(sd.clean("STARLINK-1234"), "STARLINK-1234")
        self.assertEqual(sd.clean("CZ-2D R/B"), "CZ-2D R/B")
        self.assertEqual(sd.clean("a" + chr(0x202E) + "b"), "a?b")
        self.assertEqual(sd.clean("a\nb\tc"), "a b c")
        self.assertEqual(sd.clean("x--y---z"), "x-y-z")
        self.assertEqual(sd.clean(None), "?")
        self.assertEqual(sd.clean(""), "?")
        self.assertLessEqual(len(sd.clean("A" * 500, 40)), 40)
        self.assertEqual(sd.clean("é中"), "??")

    def test_no_network_is_used(self):
        s = fixture()
        with unittest.mock.patch("socket.socket", side_effect=AssertionError("the share generator must not use the network")):
            flat, _, res = run(self.tmp, s, pages=1)
        self.assertTrue(res["files"] > 8)

    def test_a_pass_predicted_by_two_overlapping_screens_is_listed_once_newest_wins(self):
        a = sd.day_from_summary(shifted(fixture(), "2026-10-10"), "a" * 64)
        s = shifted(fixture(), "2026-10-11")
        for e in s["closest"]:  # the next screen sees the same passes a couple of minutes later, with a slightly different miss
            e["tca"] = (datetime.fromisoformat(e["tca"]) - timedelta(days=1, seconds=-120)).isoformat(timespec="milliseconds")
            e["miss_km"] = round(e["miss_km"] + 0.001, 3)
        b = sd.day_from_summary(s, "b" * 64)
        w = sd.week_from_days("2026-W41", [a, b], [])
        pairs = [(p.starlink_id, p.other_id) for p, _ in w.closest]
        self.assertEqual(len(pairs), len(set(pairs)), "no pass twice")
        self.assertTrue(all(day == "2026-10-11" for _, day in w.closest), "the newer prediction is kept")
        self.assertEqual(w.totals["days"], 2)

    def test_a_skipped_damaged_row_leaves_the_rows_after_it_at_their_real_place(self):
        # the website's table counts every row; a row that cannot be paged must not shift the numbers of the rest
        s = fixture()
        del s["closest"][1]["starlink"]["id"]
        flat, _, res = run(self.tmp, s, pages=4)
        with unittest.mock.patch.object(sd, "PASS_PAGES", 4):
            d = sd.day_from_summary(s, "c" * 64)
            clean = sd.day_from_summary(fixture(), "d" * 64)
        self.assertEqual([p.rank for p in d.pages], [1, 3, 4])
        self.assertEqual(d.listed, 4)
        self.assertEqual([p.rank for p in clean.pages], [1, 2, 3, 4])
        with open(os.path.join(flat, f"share-{DAY}-day.json"), encoding="utf-8") as f:
            item = json.load(f)
        self.assertEqual([p["rank"] for p in item["passes"]], [1, 3, 4])
        third = [p for p in d.pages if p.rank == 3][0]
        page = read(os.path.join(flat, f"share-{DAY}-p-{third.id}-index.html"))
        self.assertIn("No. 3 of the 4 closest predicted passes of the day", page)
        day_page = read(os.path.join(flat, f"share-{DAY}-index.html"))
        self.assertEqual(re.findall(r'<td class="num">(\d+)</td><td><a href="/share/', day_page), ["1", "3", "4"])

    def test_week_with_no_sealed_day_is_skipped_not_faked(self):
        hist = os.path.join(self.tmp, "hist")
        write(hist, shifted(fixture(), "2026-10-06"))  # a summary with no manifest
        flat, _, res = run(self.tmp, fixture(), history=[hist], sealed=[hist], week="2026-W41", pages=1)
        self.assertEqual(res["weekly"], [])
        self.assertFalse([n for n in os.listdir(flat) if "-week-" in n])

    def test_previous_feed_entries_are_checked_before_reuse(self):
        good_flat, _, _ = run(self.tmp, shifted(fixture(), "2026-10-09"), "good", pages=1)
        with open(os.path.join(good_flat, "share-feed.json"), encoding="utf-8") as f:
            good = json.load(f)["items"][0]
        bad_items = [
            {**copy.deepcopy(good), "id": "daily-2026-10-08"},                                  # id and day disagree
            {**copy.deepcopy(good), "id": "../../etc", "day": "2026-10-07"},                      # not an id
            {**copy.deepcopy(good), "page": "https://evil.example/share/2026-10-09/"},           # off-site
            {k: v for k, v in good.items() if k != "assets"},                                    # missing keys
            {**copy.deepcopy(good), "id": "daily-2026-10-07", "day": "2026-10-07", "extra": "<script>"},  # a key this code never writes
            "not an object",
        ]
        feed = os.path.join(self.tmp, "prev.json")
        with open(feed, "w", encoding="utf-8") as f:
            json.dump({"schema": sd.FEED_SCHEMA, "items": bad_items + [good]}, f)
        self.assertEqual([i["id"] for i in share.load_feed(feed)], ["daily-2026-10-09"])
        with open(feed, "w", encoding="utf-8") as f:
            json.dump({"schema": "other", "items": [good]}, f)
        self.assertEqual(share.load_feed(feed), [])
        self.assertEqual(share.load_feed(os.path.join(self.tmp, "nope.json")), [])
        many = []
        for i in range(70):
            it = copy.deepcopy(good)
            day = (datetime(2026, 1, 1) + timedelta(days=i)).strftime("%Y-%m-%d")
            it["id"], it["day"], it["created_at"] = f"daily-{day}", day, day
            many.append(it)
        merged = share.merge_feed(many, [])
        self.assertEqual(len(merged), share.FEED_KEEP)
        self.assertEqual(merged[0]["day"], "2026-03-11", "newest first")

    def test_times_are_normalised_and_odd_weeks_refused(self):
        s = fixture()
        s["generated_at"] = "not a time <b>"
        s["stats"]["start"] = "2026-10-11T07:52:00Z"
        d = sd.day_from_summary(s, "0" * 64)
        self.assertEqual(d.screen_start, "2026-10-11T07:52:00+00:00")
        self.assertEqual(d.generated_at, "2026-10-11T07:52:00+00:00", "an unreadable generation time falls back to the screen start")
        self.assertTrue(sd.valid_week("2026-W41"))
        for bad in ("2026-W99", "2026-W00", "2026-41", "../x", None, "2026-W41\n"):
            self.assertFalse(sd.valid_week(bad), repr(bad))
        with self.assertRaises(sd.ShareError):
            run(self.tmp, fixture(), week="2026-W99", pages=1)

    def test_output_paths_cannot_leave_the_output_folder(self):
        out = share.Out(os.path.join(self.tmp, "o"))
        for bad in ("../x", "a/../../x"):
            with self.assertRaises(sd.ShareError):
                out._inside(out.flat, bad)
        with self.assertRaises(sd.ShareError):
            sd.flat_name("etc/passwd")
        with self.assertRaises(sd.ShareError):
            sd.flat_name("share//x")
        self.assertEqual(sd.flat_name("share/2026-10-11/p/1-2-3/og.png"), "share-2026-10-11-p-1-2-3-og.png")
        self.assertEqual(sd.flat_name("share/2026-10-11/"), "share-2026-10-11-index.html")
        self.assertEqual(sd.flat_name("share/"), "share-index.html")
        self.assertEqual(sd.flat_name("share/feed.json"), "share-feed.json")
        self.assertNotIn("/", sd.flat_name("share/2026-10-11/week/2026-W41/week.json"))

    def test_formatting_matches_the_site(self):
        self.assertEqual(sd.fmt_dist(0.053), "53 m")
        self.assertEqual(sd.fmt_dist(0.9996), "1.00 km")  # never "1000 m"
        self.assertEqual(sd.fmt_dist(0.0004), "<1 m")
        self.assertEqual(sd.fmt_dist(1.234), "1.23 km")
        self.assertEqual(sd.big_number(0.053), ("53", "metres apart"))
        self.assertEqual(sd.big_number(0.0004), ("<1", "metre apart"))
        self.assertEqual(sd.big_number(2.5), ("2.50", "km apart"))
        self.assertEqual(sd.fmt_range("2026-10-05", "2026-10-11"), "5 to 11 Oct 2026")
        self.assertEqual(sd.fmt_range("2026-09-28", "2026-10-04"), "28 Sep to 4 Oct 2026")
        self.assertEqual(sd.previous_complete_week(datetime(2026, 10, 12).date()), "2026-W41")
        self.assertEqual(sd.previous_complete_week(datetime(2026, 10, 14).date()), "2026-W41")
        self.assertEqual(sd.previous_complete_week(datetime(2026, 10, 18).date()), "2026-W41")
        self.assertEqual(sd.previous_complete_week(datetime(2026, 10, 19).date()), "2026-W42")

    def test_short_caption_fits_and_keeps_the_honesty_lines(self):
        d = sd.day_from_summary(fixture(), "0" * 64)
        text = sd.caption_short(d)
        self.assertLessEqual(len(text) - len(sd.pass_link(d.day, d.top)) + 23, 280)
        self.assertIn(sd.HONEST, text)
        self.assertIn(sd.ACCURACY, text)
        self.assertTrue(text.endswith("/"))


class Clip(unittest.TestCase):
    def test_the_readout_follows_the_straight_line_approach_and_ends_on_the_predicted_miss(self):
        miss, v = 0.053, 10.68
        self.assertAlmostEqual(sv.separation(miss, v, 0), miss)
        self.assertAlmostEqual(sv.separation(miss, v, 90), (miss ** 2 + (v * 90) ** 2) ** 0.5)
        taus = [sv.tau_at(i / sv.FPS, miss, v) for i in range(sv.FRAMES)]
        self.assertTrue(all(a >= b for a, b in zip(taus, taus[1:])), "time before closest approach only falls")
        self.assertEqual(taus[0], sv.TAU_MAX)
        self.assertEqual(taus[-1], 0.0)
        seps = [sv.separation(miss, v, t) for t in taus]
        self.assertTrue(all(a >= b for a, b in zip(seps, seps[1:])))
        self.assertEqual(sv.sep_text(miss)[0], "53")
        self.assertEqual(sv.sep_text(961.2), ("961", "km"))
        self.assertEqual(sv.sep_text(1.234), ("1.23", "km"))
        # the radar maps 1 m to the centre and 1,000 km to the rim
        self.assertEqual(sv.radius_for(1e-3), 0)
        self.assertEqual(sv.radius_for(1000.0), sv.R)
        self.assertGreater(sv.radius_for(0.053), sv.radius_for(0.01))

    def test_frames_draw_without_error_and_say_what_they_show(self):
        d = sd.day_from_summary(fixture(), "0" * 64)
        base = sv.static_layer(d, d.top)
        pts = sv.trail_points(d.top)
        for t in (0.3, 2.0, 5.0, 5.7, 6.5, 7.9):
            im = sv.frame_at(base, d, d.top, t, pts)
            self.assertEqual(im.size, (sv.W, sv.H))
        final = sv.frame_at(base, d, d.top, 7.9, pts)
        self.assertNotEqual(final.tobytes(), base.img.tobytes())
        self.assertEqual(sv.FRAMES, int(sv.FPS * sv.SECONDS))
        self.assertTrue(6 <= sv.SECONDS <= 10, "the clip is 6 to 10 seconds")

    @unittest.skipUnless(sv.have_ffmpeg(), "ffmpeg is not installed")
    def test_clip_is_encoded_as_mp4_without_sound(self):
        d = sd.day_from_summary(fixture(), "0" * 64)
        with tempfile.TemporaryDirectory() as t, unittest.mock.patch.object(sv, "FRAMES", 12):
            out = os.path.join(t, "c.mp4")
            info = sv.render(d, out)
            with open(out, "rb") as f:
                head = f.read(12)
            self.assertEqual(head[4:8], b"ftyp")
            self.assertGreater(os.path.getsize(out), 1000)
            self.assertEqual((info["width"], info["height"]), (1080, 1920))

    def test_ffmpeg_is_called_without_a_shell_and_with_no_audio(self):
        cmd = sv.ffmpeg_cmd("out.mp4")
        self.assertIsInstance(cmd, list)
        self.assertIn("-an", cmd)
        self.assertEqual(cmd[-1], "out.mp4")
        self.assertNotIn("-i", [c for c in cmd if c.startswith("http")])

    def test_a_missing_encoder_is_reported_not_crashed(self):
        d = sd.day_from_summary(fixture(), "0" * 64)
        with unittest.mock.patch.object(sv, "have_ffmpeg", return_value=False):
            with self.assertRaises(sd.ShareError):
                sv.render(d, "x.mp4")
        with tempfile.TemporaryDirectory() as t, unittest.mock.patch.object(sv, "have_ffmpeg", return_value=False):
            with quiet():
                flat, _, res = run(t, fixture(), pages=1, video=True)
            self.assertFalse(res["video"])
            self.assertTrue(os.path.exists(os.path.join(flat, f"share-{DAY}-closest-call-link-1200x630.jpg")))


class Crossing(unittest.TestCase):
    def test_crossing_angle_from_closing_speed(self):
        # two circular 550 km orbits, 7.59 km/s each: at 90 degrees the closing speed is v * sqrt(2)
        mm = 15.06
        r = 6378.137 + 550
        v = sd._speed(r, mm)
        self.assertAlmostEqual(sd.crossing_angle(v * 2 ** 0.5, r, mm, mm), 90.0, delta=1.0)
        self.assertAlmostEqual(sd.crossing_angle(2 * v, r, mm, mm), 180.0, delta=1.0)
        self.assertIsNone(sd.crossing_angle(40.0, r, mm, mm), "an impossible closing speed draws no angle")
        self.assertIsNone(sd.crossing_angle(10.0, r, 0, mm))


if __name__ == "__main__":
    unittest.main()
