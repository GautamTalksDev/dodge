# Threat model

Method: STRIDE over the data flow, plus misuse. Reviewed 2026-10-07, and again 2026-10-12 when the share assets and the `/share/` Worker were added. It is reviewed again whenever a workflow, a data source or the website's loading model changes.

## What we protect

| Asset | Why it matters |
|---|---|
| Published data (releases, `data` branch) | People cite it. A silent change would mislead them and discredit the project |
| The website | Visitors run its code. It must not become a way to attack them |
| Share assets and the `/share/` Worker | They are what people repost. A wrong card, an unsealed file or a page that runs hostile text would carry DODGE's name |
| The workflows and their tokens | They write releases and the `data` branch |
| The maintainer's accounts (GitHub, Cloudflare) | They control everything above |

## Trust boundaries

```mermaid
flowchart LR
  subgraph External["Untrusted inputs"]
    CT["CelesTrak data<br/>(names, numbers)"]
    PR["Pull requests<br/>from forks"]
  end
  subgraph Build["GitHub Actions: build jobs<br/>contents: read"]
    REC["recorder"]
    ENG["engine + tests"]
  end
  subgraph Sign["attest job<br/>id-token, attestations"]
    ATT["SHA256SUMS + Sigstore"]
  end
  subgraph Pub["publish jobs<br/>contents: write"]
    REL["releases"]
    DB["data branch"]
  end
  subgraph Browser["Visitor's browser<br/>CSP + Trusted Types"]
    SITE["dodge.gautamkhosla.com"]
  end
  CT -->|"parsed as data only"| REC
  REC --> ENG --> ATT --> REL
  ATT --> DB
  DB -->|"JSON, escaped before display"| SITE
  PR -.->|"ci.yml only, read token, no secrets"| ENG
```

## STRIDE

| Threat | Example | Controls | Residual risk |
|---|---|---|---|
| **Spoofing** | A fake mirror or forged release claims to be DODGE data | Sigstore attestations tied to this repository's workflow (`gh attestation verify --repo`); HTTPS with HSTS on the site | Readers who never verify. Mitigated by [VERIFYING.md](VERIFYING.md) and by publishing checksums next to the data |
| **Tampering: supply chain** | A compromised GitHub Action (like `tj-actions/changed-files` in March 2025) or a malicious PyPI release | Every action pinned to a full commit SHA; Python dependencies installed with `--require-hashes --no-deps`; Dependabot with a 7 day cooldown; harden-runner network audit; zizmor and CodeQL on workflows | A malicious change in a pinned dependency we update to. Reviewed on each Dependabot PR |
| **Tampering: published data** | Someone with write access edits a past release | SHA-256 manifest per day, each naming the hash of the previous day's manifest; manifests and outputs attested with Sigstore (Rekor transparency log) | The maintainer's own account. See "Elevation" |
| **Tampering: upstream data** | CelesTrak serves malformed or hostile strings | Recorder keeps a fixed set of fields; engine parses numbers only; names reach the page only through escaping and a Trusted Types policy | Bad numbers produce bad predictions. Tests and validation catch gross errors, not subtle ones |
| **Tampering: share assets** | A card or page states something the day's data does not, or an unsealed or altered file is published | Assets are made by fixed templates from one validated summary (inconsistent data produces nothing); they are listed in the attested `SHA256SUMS` and `publish` uploads only files that match it byte for byte, with no unlisted extras; the next manifest seals them; each carries the hash of its source; the weekly recap uses only days that match their sealed manifest | A bug in a template. Tests pin the honesty wording, the empty-day wording and the numbers shown |
| **Injection through names** | A satellite name such as `<script>` or a bidirectional override reaches an image, caption, page or JSON | Names are reduced to a safe ASCII subset at the one place they enter (`sharedata.clean`), pages escape again, pages have no script and no inline style, the CSP is unchanged apart from `media-src 'self'`; tests feed hostile names through the whole run | None known |
| **Request smuggling or SSRF through the Worker** | A crafted `/share/...` path makes the Worker fetch an arbitrary URL, serve an unintended file or leak upstream detail | Anchored patterns allow only digits, a week label and fixed file names; `..`, encoded dots, extra slashes and unknown extensions are rejected before any fetch; the upstream host is fixed and the one redirect a release download makes is fetched by the Worker itself, only over https to GitHub's two asset hosts; Content-Type comes from the extension; upstream errors are reduced to 404 or 502 with no detail; GET and HEAD only | The Worker serves whatever the repository's releases and `data` branch contain, so it is only as trustworthy as the publishing path above |
| **A stuck error or a leaked signed address through the Worker's cache** | A GitHub 404, a redirect, an error or a short-lived signed asset address is cached and served for an hour, or the signed address reaches a visitor | The platform's fetch cache is off (`cache: "no-store"`, no `cacheEverything`) and no redirect is followed by it; the Worker keeps copies itself, by this site's address only, for whole 200 answers (5 minutes for data, one hour for release files) and a 404 for at most 60 seconds; redirects, partial answers, errors and bodies cut off at the 20 MB cap are never kept; the signed address is fetched once and never returned; tests with a stand-in cache pin all of it | A file GitHub served and the Worker accepted can stay up to an hour at one Cloudflare location. Cloudflare's own edge behaviour is checked on a staging deploy before the first release |
| **Repudiation** | "DODGE never published that" | Rekor transparency log entries for each attestation; git history; run log in `data/runs.ndjson` | None significant |
| **Information disclosure** | A token leaks in logs; visitor IPs collected | No long-lived secrets in workflows (only the short-lived `GITHUB_TOKEN`); `persist-credentials: false`; secret scanning with push protection; no cookies or accounts; privacy page discloses that GitHub serves the data files | GitHub and Cloudflare see visitor IPs, as any host would |
| **Denial of service** | CelesTrak blocks the runner IPs; the scheduled workflows get disabled after 60 days without commits | One request per source per run, at most 3 spaced retries on a timeout or 5xx, stop on any other unexpected status; the recorder commits a run log every 4 hours, which keeps the repository active | A long CelesTrak outage leaves a gap in the archive. Gaps are visible in the run log |
| **Elevation of privilege** | A fork pull request runs with write access (`pull_request_target`); script injection through `${{ }}` in `run:` | No `pull_request_target` or `workflow_run`; inputs reach shell only through `env:` and are validated; top-level `permissions: {}`; jobs that run third-party code hold read-only tokens | Maintainer account takeover. Mitigated by passkey 2FA on GitHub and Cloudflare |
| **Misuse** | Someone treats DODGE predictions as operational collision warnings | "Screening grade, not collision probability" on every page that shows a pass; method and validation published | Cannot be fully prevented. Wording is deliberate |

## OWASP Top 10:2025 mapping

| Category | Where it applies | Control |
|---|---|---|
| A01 Broken Access Control | Workflow tokens, repository settings | Least-privilege permissions per job; rulesets on `main` |
| A02 Security Misconfiguration | Site headers, Actions settings | Strict CSP, Trusted Types, full header set; read-only default token |
| A03 Software Supply Chain Failures | Actions, PyPI, fonts | SHA pins, hashed requirements, self-hosted fonts, Scorecard, Dependabot |
| A04 Cryptographic Failures | Integrity of data | SHA-256 manifests and checksums, Sigstore signing, TLS everywhere |
| A05 Injection | DOM XSS from data, workflow script injection | Escaping, Trusted Types policy `dodge`, no `${{ }}` in `run:`, zizmor |
| A06 Insecure Design | Overall | This threat model, job separation, fail closed |
| A07 Authentication Failures | Maintainer accounts | Passkey 2FA; no user accounts exist |
| A08 Software or Data Integrity Failures | Releases, `data` branch | Chained manifests, attestations, verification guide |
| A09 Security Logging and Alerting Failures | Workflows | Run log, workflow failure notifications, harden-runner egress log (data and publishing workflows) |
| A10 Mishandling of Exceptional Conditions | CelesTrak errors, partial data | Stop on unexpected status, tests gate publishing, stale-data banner on the site |
