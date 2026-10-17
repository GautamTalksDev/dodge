# Data

Everything DODGE produces is public. This page lists every file, where it lives and what each field means.

## Where to get it

| What | Where | Updated |
|---|---|---|
| Latest summary (what the site shows) | [`data` branch: latest.json](https://raw.githubusercontent.com/GautamTalksDev/dodge/data/latest.json) | Daily |
| Replay track of every pass | [`data` branch: replay.json](https://raw.githubusercontent.com/GautamTalksDev/dodge/data/replay.json) | Daily |
| Starlink elements used by the globe | [`data` branch: starlink.json](https://raw.githubusercontent.com/GautamTalksDev/dodge/data/starlink.json) | Daily |
| Raw orbit recordings | [Releases](https://github.com/GautamTalksDev/dodge/releases), `day-YYYY-MM-DD`: `gp-YYYY-MM-DD.ndjson.gz` | Every 4 hours |
| Catalog snapshot | same release: `satcat-YYYY-MM-DD.csv.gz` | Daily |
| Operators that publish ephemerides | same release: `supgp-sources-YYYY-MM-DD.json` | Daily |
| Every pass under 5 km | same release: `events-YYYY-MM-DD.json.gz` | Daily |
| That day's summary | same release: `summary-YYYY-MM-DD.json` | Daily |
| Daily cards, clip, caption, pass pages, weekly recap | [dodge.gautamkhosla.com/share/](https://dodge.gautamkhosla.com/share/) and the day's release: `share-YYYY-MM-DD-*` | Daily |
| Share feed (machine readable) | [`data` branch: share-feed.json](https://raw.githubusercontent.com/GautamTalksDev/dodge/data/share-feed.json), also at `/share/feed.json` | Daily |
| Recorder run log | [`data/runs.ndjson`](../data/runs.ndjson) on `main` | Every 4 hours |

All times are UTC. Distances are kilometres and speeds kilometres per second unless a field name says otherwise.

## Raw recordings: `gp-YYYY-MM-DD.ndjson.gz`

One JSON object per line, one line per element set first seen that UTC day. Fields follow the CCSDS Orbit Mean-Elements Message (OMM) names that CelesTrak uses.

| Field | Meaning |
|---|---|
| `src` | Which download it came from: `starlink-supgp`, `supgp-<operator>`, `active`, `analyst`, `last-30-days`, `debris`, `rocket-bodies` |
| `NORAD_CAT_ID` | Catalog number (six digits since July 2026) |
| `OBJECT_ID` | International designator, for example `2026-062C` |
| `OBJECT_NAME` | Catalog name |
| `EPOCH` | Element set epoch, UTC |
| `MEAN_MOTION` | Revolutions per day (Kozai mean motion, as SGP4 expects) |
| `ECCENTRICITY`, `INCLINATION`, `RA_OF_ASC_NODE`, `ARG_OF_PERICENTER`, `MEAN_ANOMALY` | Mean orbital elements, degrees |
| `BSTAR`, `MEAN_MOTION_DOT`, `MEAN_MOTION_DDOT` | Drag and mean motion derivatives, as in a TLE |
| `EPHEMERIS_TYPE`, `CLASSIFICATION_TYPE`, `ELEMENT_SET_NO`, `REV_AT_EPOCH` | Housekeeping fields from the source |

`src` values starting with `supgp` are fits to the operator's own published ephemerides. They are far more accurate than the radar-based public sets and are preferred whenever both exist.

## Passes: `events-YYYY-MM-DD.json.gz`

A JSON array, closest first. One entry per predicted pass under 5 km.

| Field | Meaning |
|---|---|
| `tca` | Time of closest approach, UTC, millisecond precision |
| `miss_km` | Predicted miss distance at `tca` |
| `vrel_kms` | Relative speed at `tca` |
| `starlink.id`, `starlink.name`, `starlink.epoch` | The Starlink satellite and the epoch of the element set used |
| `other.id`, `other.name`, `other.intl`, `other.epoch`, `other.src` | The other object, its designator, epoch and source |

## Summary: `latest.json` and `summary-YYYY-MM-DD.json`

| Key | Contents |
|---|---|
| `day`, `generated_at` | Screen date and generation time |
| `stats` | `start` (t0), `hours` (24), `starlink` and `others` screened, `events`, `band_km` (altitude band screened), `dropped` (why objects were left out: `stale`, `outside_band`, `starlink_public_set`), `seconds` (run time), `inputs` |
| `totals` | `under_5km`, `under_1km`, `under_0.5km` |
| `by_owner` | Per SATCAT owner: passes per tier, `objects_screened`, `per_object` (passes under 5 km per object screened), `share` of all passes, display `name` |
| `by_fleet` | Per fleet (payloads only): `operator`, passes per tier, `objects_screened`, `per_object`, `public_ephemerides` (true when that day's SupGP list has the operator's file) |
| `by_type` | Satellite (`PAY`), rocket body (`R/B`), debris (`DEB`), unknown |
| `by_launch` | Top launches by passes, keyed by the launch part of the designator (`YYYY-NNN`) |
| `by_object` | Top objects by passes, with owner, type and launch date |
| `dead_hardware` | Per owner: passes involving rocket bodies and debris |
| `closest` | The closest 300 passes, or every pass under 1 km if there are more than 300. Each adds `at` (latitude, longitude, altitude in km at `tca`), `el` for both objects (see below), and the other object's `owner`, `owner_name`, `type`, `launched` |
| `public_ephemeris_files` | The SupGP operator files that existed that day |
| `brief` | `headline` and `lines`: plain sentences built by fixed templates from the numbers above (`engine/brief.py`), no language model |
| `maneuvers` | Once at least two days of history exist: `window_days`, `threshold_km`, and per fleet and owner the payloads screened and the share seen maneuvering (`engine/maneuvers.py`). `null` before that |

## Replay: `replay.json`

A JSON array, one entry per pass: `[unix_seconds, latitude, longitude, miss_metres, type, unregistered]`. `type` is 0 satellite, 1 rocket body, 2 debris, 3 unknown. `unregistered` is 1 when the SATCAT owner is `TBD`.

## Compact elements: `el` and `starlink.json`

`[inclination, raan, arg_of_perigee, mean_anomaly, mean_motion_rev_per_day, eccentricity, epoch_unix_seconds]`. The website uses these for drawing only (two-body motion with J2 drift). They are not precise enough to screen with.

## Share assets and the feed

Every day DODGE turns that day's closest predicted pass into ready-to-post assets, and every Monday it recaps the week before. `engine/share.py` makes them from the day's summary with fixed templates, no language model, so they can only state what the summary states.

**Files.** All of a day's share files sit in that day's release, named `share-YYYY-MM-DD-<name>`. The rolling index and feed are on the `data` branch.

| File | What |
|---|---|
| `share-D-closest-call-link-1200x630.jpg` | Link preview card |
| `share-D-closest-call-feed-1080x1350.jpg` | 4:5 feed card |
| `share-D-closest-call-story-1080x1920.jpg` | 9:16 story card, text inside the platform safe zones |
| `share-D-closest-call.mp4` | Clip: 8 seconds, 1080x1920, 30 fps, H.264, no audio track |
| `share-D-caption.txt` | The full caption, with the honesty lines, a link and the data credit |
| `share-D-day.json` | This day's feed entry (schema below) |
| `share-D-index.html` | The day's page |
| `share-D-p-<id>-index.html`, `share-D-p-<id>-og.png` | A page and a 1200x630 preview image for each of the 30 closest passes, the same 30 the website lists. `<id>` is the website's `#pass=` id |
| `share-D-week-YYYY-Www-recap-feed-1080x1350.jpg`, `...-recap-link-1200x630.jpg`, `...-caption.txt`, `...-week.json`, `...-index.html` | The weekly recap, filed under the day of the run that made it (a Monday) |
| `share-feed.json`, `share-index.html` | The feed of the last 30 entries and the index page (`data` branch) |

**Where they are served.** The site maps a URL to a file by one rule: a path under `/share/YYYY-MM-DD/` becomes the release asset `share-YYYY-MM-DD-` followed by the rest of the path with slashes turned into hyphens, and a folder means `index.html`. So `/share/2026-10-11/p/62849-54569-1791712055/og.png` is `share-2026-10-11-p-62849-54569-1791712055-og.png` in release `day-2026-10-11`. `/share/` and `/share/feed.json` come from the `data` branch. The exact patterns are in [`site/worker/routes.json`](../site/worker/routes.json), read by both the Worker and the tests.

**What the pictures show.** The big number is the predicted miss distance of the day's closest pass. The globe is the site's own dotted globe centred where the pass happens. The two crossing paths are a schematic, never to scale: their angle is worked out from the closing speed and the two orbits, and the ring marks the pass because a miss of tens of metres is too small to draw. The clip replays the predicted separation on a log scale, using the straight-line approach the screen itself uses near closest approach, and ends on the predicted miss. Its bearing is cosmetic and the clip says so.

**A day with nothing under 1 km** gets the same assets. The card shows the closest predicted pass, which is farther than 1 km, and says "No predicted pass under 1 km in this screen". A day with nothing under 5 km gets cards and a caption that say so, and no clip or pass pages.

**Integrity.** The day's share files are listed in the day's attested `SHA256SUMS-YYYY-MM-DD`, and the publish job uploads only files that match that list byte for byte. The next day's manifest seals them with the rest of the release. The weekly recap uses only days whose summary matches that day's sealed manifest and says how many of the 7 days it includes. Each entry records the SHA-256 of the summary it was made from.

### `share/feed.json`

Newest first, at most 30 entries. The JSON Schema is [`share-feed.schema.json`](share-feed.schema.json). Every key listed there is always present; a value that can be missing is `null`.

| Key | Meaning |
|---|---|
| `schema` | `dodge-share-feed/1`. A breaking change gets a new number |
| `generated_at` | When the newest day's screen finished. Not the wall clock: the same inputs give the same feed |
| `license`, `credit` | `CC BY 4.0` and the credit line to keep with any use |
| `items[]` | Entries of kind `daily` or `weekly` |

A `daily` entry:

| Key | Meaning |
|---|---|
| `id`, `day`, `created_at` | `daily-YYYY-MM-DD`, the screen day and when its screen finished. Use `id` to avoid posting twice |
| `scope` | `sub-km`: the closest pass is under 1 km. `under-5km`: none under 1 km, the closest is shown. `none`: nothing under 5 km, `pass` is `null` |
| `counts` | Passes within 5 km, 1 km and 500 m, and how many Starlinks and other objects were screened |
| `pass` | The closest pass: `id`, `page`, both objects, `tca`, `miss_km`, `closing_speed_kms`, `location`, and `og_image` |
| `passes` | The 30 passes that have a page: `id`, `rank`, `page`, `miss_km`, names |
| `text.caption`, `text.caption_short` | The full caption, and a version of at most 280 characters (a link counts as 23) |
| `text.alt.link`, `.feed`, `.story`, `.video` | Alt text for each asset |
| `assets.link`, `.feed`, `.story`, `.video`, `.caption` | Each: `url`, `path`, `release_asset`, `content_type`, `bytes`, `sha256`, and `width` and `height` or `duration_s`. `video` is `null` when no clip could be made |
| `honesty` | The statement that must stay with the assets, the credit and the licence |
| `source` | The summary file and its `summary_sha256`, the release, and `state`: `attested` (made today, sealed by tomorrow's manifest) or `sealed` |

A `weekly` entry has `week`, `week_start`, `week_end`, `days_included`, `days_missing`, `counts` (sums of the daily screens, with a `note`: screens can overlap or leave short gaps, so these are not counts of unique passes), `closest` (the week's five closest predicted passes, each with a `page` only when that pass page exists), the same `text`, `assets` (`feed`, `link`, `caption`), `honesty`, and `source.summary_files` with the hash of every day used.

**If you repost these assets,** keep the screening grade statement and the credit "DODGE (dodge.gautamkhosla.com)". DODGE publishes predictions from public data to support transparency. It does not assign blame, and neither should the post.

## Licences and credit

* **Code:** MIT, see [LICENSE](../LICENSE).
* **DODGE's derived data** (passes, summaries, replay): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit "DODGE (dodge.gautamkhosla.com)".
* **Raw recordings** are CelesTrak data, republished with credit, as a fixed subset of fields plus the source (`src`). CelesTrak's [usage policy](https://celestrak.org/NORAD/elements/) applies to them.
* **Catalog numbers, names and owners** come from the CelesTrak SATCAT.
