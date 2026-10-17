"""The HTML for the share pages: one per pass, per day, per week, and the index.

Static pages with no script and no inline style, so the site's Content Security Policy
needs nothing new from them. Every value that came from data goes through sd.esc();
every URL is built from constants plus ids and dates that were validated earlier.
Pages load only /styles.css and /share.css from the site itself.
"""
import sharedata as sd

esc = sd.esc


def page_path(u):
    """Site-relative path of one of this site's page URLs."""
    if not str(u).startswith(sd.SITE + "/"):
        raise sd.ShareError("page is not on this site")
    return str(u)[len(sd.SITE):]


def rel(a):
    """Site-relative path of an asset (pages link to their own site by path, so a preview server works too)."""
    u = a["url"]
    if not u.startswith(sd.SITE + "/"):
        raise sd.ShareError("asset is not on this site")
    return u[len(sd.SITE):]

REPO = "https://github.com/GautamTalksDev/dodge"

NOTE = (f"{sd.HONEST} {sd.ACCURACY_LONG} DODGE publishes predictions from public data to support transparency about who "
        "and what shares low Earth orbit. It does not assign blame.")


def shell(title, description, canonical, og_image, og_alt, body, og_size=(1200, 630), og_type="image/jpeg"):
    """A whole page. Meta text is escaped here; body is trusted HTML assembled by the callers below."""
    t, dsc, can = esc(title), esc(description), esc(canonical)
    img, alt = esc(og_image), esc(og_alt)
    w, h = og_size
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}: DODGE</title>
<meta name="description" content="{dsc}">
<meta property="og:site_name" content="DODGE">
<meta property="og:title" content="{t}">
<meta property="og:description" content="{dsc}">
<meta property="og:type" content="website">
<meta property="og:url" content="{can}">
<meta property="og:image" content="{img}">
<meta property="og:image:type" content="{esc(og_type)}">
<meta property="og:image:width" content="{w}">
<meta property="og:image:height" content="{h}">
<meta property="og:image:alt" content="{alt}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image:alt" content="{alt}">
<meta name="theme-color" content="#08090c">
<link rel="canonical" href="{can}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/styles.css">
<link rel="stylesheet" href="/share.css">
</head>
<body>
<header class="bar">
  <a class="brand" href="/" aria-label="DODGE, home"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="16" cy="4" r="2.4" fill="#f4733b"/></svg>DODGE</a>
  <span></span>
  <nav class="nav" aria-label="Site"><a class="keep" href="/">Today</a><a class="keep" href="/share/">Share</a><a class="keep" href="/method/">Method</a></nav>
</header>
<main class="share-page">
{body}
</main>
<footer class="foot"><div><p>{esc(sd.CREDIT)}</p><p>Independent project by <a href="https://gautamkhosla.com">Gautam Khosla</a>. Not affiliated with SpaceX, Starlink or any operator named on this site.</p></div></footer>
</body>
</html>
"""


def eyebrow(text):
    return f'<div class="eyebrow micro"><span class="rule"></span><span>{esc(text)}</span></div>'


def asset_link(a, label, download=True):
    dl = " download" if download else ""
    return f'<a class="btn" href="{esc(rel(a))}"{dl}>{esc(label)}</a>'


def figure(a, alt, caption, cls=""):
    c = f' class="{cls}"' if cls else ""
    return (f'<figure{c}><img src="{esc(rel(a))}" width="{a["width"]}" height="{a["height"]}" alt="{esc(alt)}" loading="lazy">'
            f'<figcaption>{caption}</figcaption></figure>')


STATE_TEXT = {
    "attested": "Attested by this repository's workflow on the day it was made. It is sealed into the chained manifest with the next day's screen.",
    "sealed": "Sealed: listed in the chained manifest.",
}


def provenance_rows(source):
    rows = [("Source file", source["summary_file"]), ("SHA-256", source["summary_sha256"]),
            ("Release", source["release_tag"]), ("Status", STATE_TEXT[source["state"]])]
    return "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows)


# --- one pass ----------------------------------------------------------------

def pass_page(d, p, rank, og, source):
    """og: asset dict of this page's preview image."""
    secs = p.tca.strftime("%H:%M:%S")
    place = f"Over {sd.fmt_latlon(p.lat, p.lon)} at {p.alt:.0f} km altitude" if p.has_place else "Not available"
    cross = f"About {p.crossing_deg:.0f} degrees (worked out from the closing speed and the two orbits)" if p.crossing_deg >= 0 else "Not available"
    facts = [
        ("Predicted miss", sd.fmt_dist(p.miss_km)),
        ("Closest approach", f"{secs} UTC on {sd.fmt_date(p.tca.date())}"),
        ("Closing speed", f"{p.vrel_kms:.1f} km/s"),
        ("Place", place),
        ("Crossing angle", cross),
        ("Starlink satellite", f"{p.starlink_name} (catalog number {p.starlink_id})"),
        ("Other object", f"{p.other_name} (catalog number {p.other_id}{', ' + p.intl if p.intl else ''})"),
        ("Type and owner on record", f"{p.type}, {p.owner_name}"),
        ("Rank in that screen", f"No. {rank} of the {d.listed or len(d.pages)} closest predicted passes of the day"),
    ]
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts)
    day_link = f'<a class="btn" href="/share/{esc(d.day)}/">The day\'s cards</a>'
    notice = ""
    if rank == 1 and d.scope == "under-5km":
        notice = "<p class=\"note\">No predicted pass came within 1 km of a Starlink satellite in this screen.</p>"
    body = f"""{eyebrow(f"Predicted pass, screen of {sd.fmt_date(d.day)}")}
<h1>{esc(p.starlink_name)} and {esc(p.other_name)}</h1>
<p class="lede">Predicted <b>{esc(sd.fmt_dist(p.miss_km))}</b> apart at {esc(secs)} UTC on {esc(sd.fmt_date(p.tca.date()))}, closing at {p.vrel_kms:.1f}&nbsp;km/s.</p>
{notice}
{figure(og, sd.alt_text(d, "link") if rank == 1 else f"Preview card from DODGE: {sd.pass_title(p)}. {sd.HONEST} {sd.ACCURACY}", "The preview image of this page. The picture is a schematic, not to scale.", "wide")}
<dl class="facts">{dl}</dl>
<p class="note">{esc(NOTE)}</p>
<p class="acts"><a class="btn" href="/#pass={esc(p.id)}">Show it on the globe <span class="arr" aria-hidden="true">&rarr;</span></a> {day_link}</p>
<p class="micro">The globe shows a pass only while it is in the latest 24 hour screen. This page is a fixed record of the prediction made in the screen of {esc(sd.fmt_date(d.day))}; later screens may predict it differently.</p>
<h2>Where this came from</h2>
<dl class="facts small">{provenance_rows(source)}</dl>
<p>Check it: <a href="{REPO}/blob/main/docs/VERIFYING.md" rel="noopener">how to verify DODGE data</a>.</p>"""
    return shell(sd.pass_title(p), sd.pass_description(p), sd.pass_link(d.day, p), og["url"],
                 f"Preview card from DODGE: {sd.pass_title(p)}. {sd.HONEST} {sd.ACCURACY}", body, (og["width"], og["height"]), og["content_type"])


# --- one day -----------------------------------------------------------------

def day_page(d, item):
    a = item["assets"]
    t = item["text"]
    top = item["pass"]
    lead = esc(t["lead"])
    parts = [eyebrow(f"Ready to post, screen of {sd.fmt_date(d.day)}"),
             "<h1>Closest call of the day.</h1>", f'<p class="lede">{lead}</p>']
    if d.scope == "under-5km":
        parts.append('<p class="note">No predicted pass came within 1 km of a Starlink satellite in this screen, so the card shows the closest predicted pass, which is farther than that.</p>')
    if d.scope == "none":
        parts.append('<p class="note">No predicted passes within 5 km of a Starlink satellite in this screen, so there is no pass card and no clip today.</p>')
    parts.append('<div class="grid">')
    parts.append(figure(a["feed"], t["alt"]["feed"], f'Feed card, 1080x1350. {asset_link(a["feed"], "Download")}'))
    parts.append(figure(a["story"], t["alt"]["story"], f'Story card, 1080x1920. {asset_link(a["story"], "Download")}'))
    parts.append("</div>")
    parts.append(figure(a["link"], t["alt"]["link"], f'Link card, 1200x630. {asset_link(a["link"], "Download")}', "wide"))
    if a.get("video"):
        v = a["video"]
        parts.append(f'<figure class="clip"><video controls preload="metadata" width="{v["width"]}" height="{v["height"]}" '
                     f'poster="{esc(rel(a["story"]))}" src="{esc(rel(v))}" aria-label="{esc(t["alt"]["video"])}"></video>'
                     f'<figcaption>Clip, {v["width"]}x{v["height"]}, {v["duration_s"]:.0f} seconds, no sound. {asset_link(v, "Download")} '
                     'A schematic replay of the predicted separation on a log scale; the bearing is not real.</figcaption></figure>')
    else:
        parts.append('<p class="micro">No clip was made for this day.</p>')
    parts.append(f'<h2>Caption</h2><pre class="caption">{esc(t["caption"])}</pre><p class="acts">{asset_link(a["caption"], "Download caption.txt")}</p>')
    if top:
        parts.append(f'<p class="acts"><a class="btn" href="/share/{esc(d.day)}/p/{esc(top["id"])}/">Open the pass page <span class="arr" aria-hidden="true">&rarr;</span></a></p>')
    rows = "".join(f'<tr><td class="num">{p.rank}</td><td><a href="/share/{esc(d.day)}/p/{esc(p.id)}/">{esc(p.starlink_name)} and {esc(p.other_name)}</a></td>'
                   f'<td class="r num">{esc(sd.fmt_dist(p.miss_km))}</td><td class="r num">{esc(p.tca.strftime("%H:%M"))} UTC</td></tr>'
                   for p in d.pages)
    if rows:
        parts.append(f'<h2>The closest passes of the day</h2><div class="table-wrap"><table class="data"><thead><tr><th>No.</th><th>Pass</th>'
                     f'<th class="r">Predicted miss</th><th class="r">Time</th></tr></thead><tbody>{rows}</tbody></table></div>')
    parts.append(f'<p class="note">{esc(NOTE)}</p>')
    parts.append(f'<h2>Where this came from</h2><dl class="facts small">{provenance_rows(item["source"])}</dl>')
    parts.append(f'<p>Check it: <a href="{REPO}/blob/main/docs/VERIFYING.md" rel="noopener">how to verify DODGE data</a>. '
                 f'Machine-readable: <a href="/share/feed.json">feed.json</a>.</p>')
    title = f"Closest call of the day, {sd.fmt_date(d.day)}"
    return shell(title, t["lead"], item["page"], a["link"]["url"], t["alt"]["link"], "\n".join(parts), (1200, 630), "image/jpeg")


# --- one week ----------------------------------------------------------------

def week_page(w, item):
    a = item["assets"]
    t = item["text"]
    parts = [eyebrow(f"Weekly recap, {sd.fmt_range(w.start, w.end)}"), "<h1>The week in close passes.</h1>",
             f'<p class="lede">{esc(t["lead"])}</p>',
             '<p class="note">Totals add up each day\'s 24 hour screen. Screens can overlap or leave short gaps, so this is a sum of the screens, '
             "not a count of unique passes.</p>"]
    if w.missing:
        parts.append(f'<p class="note">{w.totals["days"]} of 7 days are included. Not included: '
                     f'{esc(", ".join(sd.fmt_date(x) for x in w.missing))} (no sealed screen).</p>')
    parts.append('<div class="grid">')
    parts.append(figure(a["feed"], t["alt"]["feed"], f'Recap card, 1080x1350. {asset_link(a["feed"], "Download")}'))
    parts.append(figure(a["link"], t["alt"]["link"], f'Link card, 1200x630. {asset_link(a["link"], "Download")}'))
    parts.append("</div>")
    drows = "".join(f'<tr><td class="num">{esc(x.day)}</td><td class="r num">{sd.fmt_int(x.under_5km)}</td>'
                    f'<td class="r num">{sd.fmt_int(x.under_1km)}</td><td class="r num">{sd.fmt_int(x.under_500m)}</td></tr>' for x in w.days)
    parts.append(f'<h2>Counts by day</h2><div class="table-wrap"><table class="data"><thead><tr><th>Screen day (UTC)</th><th class="r">Within 5 km</th>'
                 f'<th class="r">Within 1 km</th><th class="r">Within 500 m</th></tr></thead><tbody>{drows}</tbody></table></div>')
    prow = []
    for (p, day), c in zip(w.closest, item["closest"]):
        name = f"{esc(p.starlink_name)} and {esc(p.other_name)}"
        link = f'<a href="{esc(page_path(c["page"]))}">{name}</a>' if c.get("page") else name
        prow.append(f'<tr><td class="r num">{esc(sd.fmt_dist(p.miss_km))}</td><td>{link}</td><td class="num">{esc(sd.fmt_date(p.tca.date()))}</td></tr>')
    if prow:
        parts.append(f'<h2>The five closest predicted passes</h2><div class="table-wrap"><table class="data"><thead><tr><th class="r">Predicted miss</th>'
                     f'<th>Pass</th><th>Date</th></tr></thead><tbody>{"".join(prow)}</tbody></table></div>')
    parts.append(f'<h2>Caption</h2><pre class="caption">{esc(t["caption"])}</pre><p class="acts">{asset_link(a["caption"], "Download caption.txt")}</p>')
    parts.append(f'<p class="note">{esc(NOTE)}</p>')
    srcs = "".join(f"<dt>{esc(s['day'])}</dt><dd>{esc(s['file'])}, SHA-256 {esc(s['sha256'])}</dd>" for s in item["source"]["summary_files"])
    parts.append(f'<h2>Where this came from</h2><p>Every day in this recap was checked against its sealed manifest before it was used.</p><dl class="facts small">{srcs}</dl>')
    parts.append(f'<p>Check it: <a href="{REPO}/blob/main/docs/VERIFYING.md" rel="noopener">how to verify DODGE data</a>. '
                 f'Machine-readable: <a href="/share/feed.json">feed.json</a>.</p>')
    title = f"Weekly recap, {sd.fmt_range(w.start, w.end)}"
    return shell(title, t["lead"], item["page"], a["link"]["url"], t["alt"]["link"], "\n".join(parts), (1200, 630), "image/jpeg")


# --- the index ---------------------------------------------------------------

def index_page(items):
    cards = []
    for it in items[:40]:
        a = it["assets"]
        if it["kind"] == "daily":
            head = f"{sd.fmt_date(it['day'])}"
            kicker = "Closest call of the day"
            line = it["text"]["lead"]
        else:
            head = sd.fmt_range(it["week_start"], it["week_end"])
            kicker = "Weekly recap"
            line = it["text"]["lead"]
        cards.append(f'<a class="tile" href="{esc(page_path(it["page"]))}"><img src="{esc(rel(a["link"]))}" width="1200" height="630" '
                     f'alt="{esc(it["text"]["alt"]["link"])}" loading="lazy"><span class="micro">{esc(kicker)}</span>'
                     f'<strong>{esc(head)}</strong><span class="tl">{esc(line)}</span></a>')
    body = f"""{eyebrow("Ready to post")}
<h1>Every day, one close call.</h1>
<p class="lede">Each day DODGE turns that day's closest predicted pass into three cards, a short clip and a caption, and each week into a recap. All of it is made by fixed templates from the day's data, so it states only what the data says.</p>
<p class="note">{esc(NOTE)}</p>
<div class="tiles">{"".join(cards) or "<p>Nothing yet.</p>"}</div>
<p>Machine-readable: <a href="/share/feed.json">feed.json</a>. Files and schema: <a href="{REPO}/blob/main/docs/DATA.md" rel="noopener">docs/DATA.md</a>.</p>"""
    desc = "The closest predicted pass of each day and a weekly recap, as ready-to-post cards, clips and captions made from public data."
    first = items[0]["assets"]["link"]["url"] if items else sd.SITE + "/og.jpg"
    return shell("Share", desc, sd.SHARE_URL, first, "DODGE share cards", body, (1200, 630), "image/jpeg")
