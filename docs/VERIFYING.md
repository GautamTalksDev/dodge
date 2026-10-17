# Verifying DODGE data

You do not have to trust DODGE. Every published file can be checked three ways: that it has not changed, that this repository's workflow produced it, and that the archive has not been rewritten.

You need the [GitHub CLI](https://cli.github.com) and Python 3.

## 1. Download a day and the day before it

```bash
gh release download day-2026-10-08 -R GautamTalksDev/dodge -D check
gh release download day-2026-10-07 -R GautamTalksDev/dodge -D check
```

## 2. Check the hashes and the chain

```bash
python tools/verify.py check
```

```
2026-10-07: 5/5 files checked, first link
2026-10-08: 5/5 files checked, chained to 2026-10-07
OK
```

`verify.py` uses no network and no dependencies. Only the genesis day (2026-10-07) has no previous link; the publishing workflow refuses to seal any other day without one. Only the files a manifest lists are covered; a file in the folder that no manifest lists is not part of the seal. A file the manifest lists but that is not in the folder is reported as MISSING and the check fails (exit 3) unless you pass `--allow-missing`. For each day it confirms that every file matches its manifest, and that the manifest names the exact SHA-256 of the previous day's manifest. If anyone changed an earlier file, the chain breaks from that day on.

## 3. Check who produced it

Each day's release has an attestation, signed through Sigstore by this repository's `screen` workflow and recorded in the public Rekor transparency log.

```bash
gh attestation verify check/manifest-2026-10-07.json -R GautamTalksDev/dodge \
  --signer-workflow GautamTalksDev/dodge/.github/workflows/screen.yml
gh attestation verify check/events-2026-10-08.json.gz -R GautamTalksDev/dodge
```

A manifest for day N is attested in the release for day N+1, when the day is sealed.

## 4. Check the files the website reads

The `data` branch carries `SHA256SUMS-YYYY-MM-DD` next to the three files the site uses:

```bash
git clone --branch data --depth 1 https://github.com/GautamTalksDev/dodge.git dodge-data
cd dodge-data && sha256sum -c --ignore-missing SHA256SUMS-*
gh attestation verify latest.json -R GautamTalksDev/dodge
```

## 5. Reproduce a screen

The recordings are kept in the releases, so you can rerun a screen. The screen reads up to 7 days of recordings (listed in that day's `stats.inputs`), and a day's file keeps growing after the 01:47 screen, so a rerun sees some element sets the original did not; most passes match, and a few can differ:

```bash
git clone https://github.com/GautamTalksDev/dodge.git && cd dodge
python3 -m venv .venv && .venv/bin/pip install --require-hashes --no-deps -r requirements.txt
for d in 2026-10-01 2026-10-02 2026-10-03 2026-10-04 2026-10-05 2026-10-06 2026-10-07; do gh release download day-$d -D work -p "gp-*" -p "satcat-*" -p "supgp-sources-*" || true; done
.venv/bin/python engine/screen.py work/gp-*.ndjson.gz --start 2026-10-07T01:47:00 --out mine.json
```

Use the `start` time from that day's summary (`stats.start`). With the same inputs, results match to the metre on the same platform. Across processors, the last digit of a floating point sum can differ, which can move a borderline pass across the 5 km line. Totals agree to within a handful of passes.

## 6. Check a card, a clip or a pass page

The daily cards, clip, caption, pass pages and weekly recap are made from that day's summary and published in that day's release as `share-YYYY-MM-DD-*`. They are listed in the day's attested `SHA256SUMS` and sealed by the next day's manifest, like every other file.

```bash
gh release download day-2026-10-11 -R GautamTalksDev/dodge -D check -p "share-*" -p "summary-*" -p "SHA256SUMS-*"
cd check && sha256sum -c --ignore-missing SHA256SUMS-2026-10-11
gh attestation verify share-2026-10-11-closest-call.mp4 -R GautamTalksDev/dodge
```

Once the next day's manifest is out, `python tools/verify.py check` also confirms the share files against the chain (download `manifest-2026-10-11.json` into the same folder).

To confirm that what the site serves is what was published, compare hashes. The URL is the file name with the hyphens after the date turned back into slashes:

```bash
curl -s https://dodge.gautamkhosla.com/share/2026-10-11/caption.txt | sha256sum
sha256sum share-2026-10-11-caption.txt
```

Every asset in [`share/feed.json`](https://dodge.gautamkhosla.com/share/feed.json) lists its `sha256`, and every entry lists the `summary_sha256` of the summary it was made from. That hash must equal `sha256sum summary-2026-10-11.json`. To rebuild the assets yourself, run `python engine/share.py summary-2026-10-11.json out` (needs the pinned Pillow from `requirements.txt`, and ffmpeg for the clip). The same summary gives the same cards, captions and pages; the clip's bytes depend on the ffmpeg version.

## When a seal fails

The daily screen still publishes; the workflow run fails at its last step with "the seal step ended with ...". Each day can only be sealed after the day before it. To recover, run the `screen` workflow by hand with `seal_day` set to the oldest unsealed day, wait for it to finish, and repeat for each later day in order. A day that has no release at all cannot be chained: the chain stops there, and that is reported, not hidden.

`record` and `screen` queue in separate groups and can run at the same time. `record` writes only the recordings of the day it fetched and never into a sealed day; `screen` seals only the day before its own screen day, after checking that day's outputs against its attested checksums. A record run of the day being sealed that is delayed by more than about five hours and finishes after the seal is still possible in principle; verify.py would then report that day as a MISMATCH. If a whole UTC day has no release at all, the chain cannot continue past it; restarting it is a maintainer decision (a published, attested gap notice), not something the workflow does on its own.
