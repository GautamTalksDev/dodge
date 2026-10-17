#!/usr/bin/env python3
"""DODGE recorder: keeps the orbit history that CelesTrak does not.

CelesTrak serves only the latest element set per object, so DODGE records
its own history. Each run downloads every source once, keeps element sets it
has not seen before, and merges them into one gzipped NDJSON file per UTC day.

Rules we follow (celestrak.org/NORAD/documentation/gp-data-formats.php):
at most one download per update, never more often than every 2 hours, well
under 250 MB a day. A 403 means "not updated since your last download" and is
skipped, never retried.

Standard library only, so the CI runner needs nothing installed.
"""
import csv
import gzip
import zlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

GP = "https://celestrak.org/NORAD/elements/gp.php?FORMAT=json&"
SOURCES = [
    # Operator-supplied Starlink ephemerides, fitted by CelesTrak (SupGP).
    ("starlink-supgp", "https://celestrak.org/NORAD/elements/supplemental/sup-gp.php?FILE=starlink&FORMAT=json"),
    ("active", GP + "GROUP=active"),
    ("analyst", GP + "GROUP=analyst"),
    ("last-30-days", GP + "GROUP=last-30-days"),
    ("debris", GP + "NAME=DEB"),
    ("rocket-bodies", GP + "NAME=R/B"),
]
# Other operators that publish their own ephemerides in LEO. Where these
# exist, screening uses them instead of the public radar-based sets.
SUP = "https://celestrak.org/NORAD/elements/supplemental/sup-gp.php?FORMAT=json&FILE="
for _f in ("planet", "oneweb", "kuiper", "ast", "iridium", "orbcomm", "iss", "css", "eumetsat", "telesat"):
    SOURCES.append(("supgp-" + _f, SUP + _f))
SATCAT = "https://celestrak.org/pub/satcat.csv"
UA = "DODGE recorder (+https://github.com/GautamTalksDev/dodge)"
KEEP = (
    "NORAD_CAT_ID", "OBJECT_ID", "OBJECT_NAME", "EPOCH", "MEAN_MOTION", "ECCENTRICITY",
    "INCLINATION", "RA_OF_ASC_NODE", "ARG_OF_PERICENTER", "MEAN_ANOMALY", "BSTAR",
    "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT", "EPHEMERIS_TYPE", "CLASSIFICATION_TYPE",
    "ELEMENT_SET_NO", "REV_AT_EPOCH",
)


MAX_BODY = 256 * 1024 * 1024  # bytes; a larger answer is treated as a failed fetch
RETRY_WAIT = (20, 60, 120)  # seconds between attempts when CelesTrak is slow or briefly down


def fetch(url):
    """Return (status, bytes). 403/404 come back as a status, not an exception.

    Timeouts, connection errors and 5xx are retried (CelesTrak has short outages); if every attempt
    fails the status is 0, so the run is logged as a miss instead of crashing the whole recording.
    """
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    for attempt in range(len(RETRY_WAIT) + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read(MAX_BODY + 1)
                if len(body) > MAX_BODY:
                    return 0, b""
                if r.headers.get("Content-Encoding") == "gzip":
                    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    body = d.decompress(body, MAX_BODY + 1)
                    if len(body) > MAX_BODY or d.unconsumed_tail:
                        return 0, b""
                return r.status, body
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == len(RETRY_WAIT):
                return e.code, b""
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            if attempt == len(RETRY_WAIT):
                return 0, b""
        time.sleep(RETRY_WAIT[attempt])
    return 0, b""


def load_day(path):
    seen, rows = set(), []
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                seen.add((r["src"], r["NORAD_CAT_ID"], r["EPOCH"]))
                rows.append(r)
    return seen, rows


def main(workdir):
    os.makedirs(workdir, exist_ok=True)
    now = datetime.now(timezone.utc)
    # The workflow passes the day it read the release for, so a run that crosses midnight names its files for that day.
    env_day = os.environ.get("DODGE_DAY", "")
    day = env_day if len(env_day) == 10 and env_day[4] == "-" and env_day[7] == "-" and env_day.replace("-", "").isdigit() else now.strftime("%Y-%m-%d")
    day_path = os.path.join(workdir, f"gp-{day}.ndjson.gz")
    seen, rows = load_day(day_path)
    run = {"ran_at": now.isoformat(timespec="seconds"), "sources": {}}

    for key, url in SOURCES:
        status, body = fetch(url)
        info = {"status": status, "bytes": len(body)}
        if status not in (200, 403):
            # CelesTrak's usage policy: stop querying on any unexpected
            # response, never retry in a loop. Keep what this run already
            # has; the next scheduled run tries again in 4 hours.
            run["sources"][key] = info
            run["stopped_at"] = key
            print(f"::warning::CelesTrak returned {status} for {key}; stopping this run", file=sys.stderr)
            break
        if status == 200:
            try:
                data = json.loads(body)
            except ValueError:
                # CelesTrak answers some errors with 200 and plain text.
                info["error"] = body[:120].decode("utf-8", "replace")
                data = []
            if not isinstance(data, list):
                info["error"] = "answer was not a list"
                data = []
            data = [o for o in data if isinstance(o, dict)]
            new = 0
            for o in data:
                # an id or epoch that is not a plain value cannot be keyed; skip it rather than crash the run
                if not isinstance(o.get("NORAD_CAT_ID"), (int, str)) or not isinstance(o.get("EPOCH"), str):
                    continue
                rec = {k: o.get(k) for k in KEEP}
                rec["src"] = key
                k = (key, rec["NORAD_CAT_ID"], rec["EPOCH"])
                if k in seen:
                    continue
                seen.add(k)
                rows.append(rec)
                new += 1
            info.update(objects=len(data), new=new)
        run["sources"][key] = info
        time.sleep(2)  # be gentle between requests

    # mtime=0: the same rows always give the same bytes, so an unchanged file is never uploaded again
    with gzip.GzipFile(day_path, "wb", compresslevel=9, mtime=0) as gz, io.TextIOWrapper(gz, encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    run["day_rows"] = len(rows)

    # The catalog (owner, type, launch) changes slowly: once a day is plenty.
    satcat_path = os.path.join(workdir, f"satcat-{day}.csv.gz")
    if not os.path.exists(satcat_path):
        status, body = fetch(SATCAT)
        try:
            text = body.decode("utf-8") if status == 200 and body.startswith(b"OBJECT_NAME,") else None
        except UnicodeDecodeError:
            text = None
        if text is not None:
            n = sum(1 for _ in csv.reader(io.StringIO(text))) - 1
            with gzip.open(satcat_path, "wb", compresslevel=9) as f:
                f.write(body)
            run["satcat"] = {"status": status, "objects": n}
        else:
            run["satcat"] = {"status": status}

    # Which operators publish their own ephemerides through CelesTrak SupGP.
    # One small page a day; the list is what "publishes publicly" means on the site.
    sup_path = os.path.join(workdir, f"supgp-sources-{day}.json")
    if not os.path.exists(sup_path):
        status, body = fetch("https://celestrak.org/NORAD/elements/supplemental/")
        if status == 200:
            import re
            files = sorted(set(re.findall(rb"sup-gp\.php\?FILE=([A-Za-z0-9_-]+)", body)))
            with open(sup_path, "w") as f:
                json.dump({"checked_at": run["ran_at"], "files": [x.decode() for x in files]}, f)
            run["supgp_sources"] = len(files)

    print(json.dumps(run))
    return run


if __name__ == "__main__":
    out = main(sys.argv[1] if len(sys.argv) > 1 else "work")
    ok = any(s["status"] in (200, 403) for s in out["sources"].values())
    if not ok:
        # every run is logged, a miss included: the workflow still appends run.json, and uploads no file whose bytes did not change
        print("::warning::no source answered this run; logged as a miss", file=sys.stderr)
    sys.exit(0)
