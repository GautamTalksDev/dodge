# Changelog

Every change that can move a published number is listed here, with the date it took effect. Dates are UTC.

## Unreleased, 2026-10-12: share assets

Nothing here moves a published number. It adds new published files, and changes where the website's Post buttons point.

### Added

* Daily share assets (`engine/share.py`, `sharedata.py`, `sharecard.py`, `sharevideo.py`, `sharepages.py`): the day's closest predicted pass as a 1200x630 link card, a 1080x1350 feed card, a 1080x1920 story card, an 8 second clip with no sound, and a caption with the honesty lines and the data credit. Days with nothing under 1 km, or under 5 km, get honest assets that say so.
* A page and a 1200x630 preview image for each of the 30 closest passes, so a shared pass link shows a card. The website's Post buttons now share these pages.
* A weekly recap card and page, built once per finished ISO week from days whose summary matches their sealed manifest.
* `share/feed.json` (schema `dodge-share-feed/1`, documented in `docs/DATA.md` and `docs/share-feed.schema.json`) so a posting queue can pick the assets up.
* A small Worker (`site/worker/`) serving `/share/` from GitHub releases and the `data` branch, so a new day needs no site deploy. It never lets the platform follow a redirect or cache GitHub's answers; it keeps whole 200 answers itself by this site's own address (a 404 for at most a minute), and cuts a body off at 20 MB even when no length is declared.
* On a pass page and the day page, "No. N" is the pass's place in the website's table even if an earlier row had to be skipped.
* Pillow (hash-pinned) in `requirements.txt`; ffmpeg is installed with apt in the daily `build` job.
* `tools/manifest.py` also seals `share-YYYY-MM-DD-*` files. Older manifests are unaffected.

### Changed

* `screen.yml`: share assets are generated in `build`, attested with the rest, and published only if they match the attested list. If that step fails, the daily data is still published and the run ends red.
* The privacy page and the threat model describe the Worker.

## v1.0.0, 2026-10-07: first public release

### Added

* Recorder (`recorder/record.py`, `record.yml`): every 4 hours, CelesTrak GP groups (active, analyst, last 30 days, all debris, all rocket bodies), SupGP for Starlink and ten other operators, and the SATCAT. New element sets go into that day's release.
* Screen (`engine/screen.py`): SGP4 on a 10 s grid for 24 hours, a 100 km spatial hash, a straight-line closest approach per candidate, and 50 ms SGP4 refinement. Passes under 5 km are reported.
* Attribution (`engine/attribute.py`, `engine/fleets.py`): owner, fleet, type, launch and object tables, per-object rates, hardware nobody can steer, and public ephemeris status.
* Daily publication (`engine/daily.py`, `screen.yml`): the `data` branch for the website, plus the events and summary in each day's release.
* Website at dodge.gautamkhosla.com: live globe, 24 hour replay, focus view of single passes, leaderboards, a countdown to the next pass under 1 km.
* Validation: spatial hash exactness test, crafted crossing test, recall check against brute force (80 of 80 on 6 October 2026).

### Added on 2026-10-07

* Maneuver detection from the recorded history (`engine/maneuvers.py`), active once two days exist.
* The daily brief (`engine/brief.py`), template sentences from the day's numbers.
* Fuzzing with ClusterFuzzLite and Atheris on OMM parsing and the verifier.
* SLSA provenance (`provenance-*.intoto.jsonl`) on every release.

### Method decisions

* Operator ephemerides (SupGP) are preferred over public sets for the same object.
* The element set closest to the screen start is used, not simply the newest.
* Starlink to Starlink passes are out of scope.
