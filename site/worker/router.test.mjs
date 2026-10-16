// Run: node --test site/worker/
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { compile, resolve, handle, realDay, capped, PAGE_HEADERS, FILE_HEADERS, RELEASES, DATA, NOT_FOUND_TTL } from "./router.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const routes = JSON.parse(fs.readFileSync(path.join(here, "routes.json"), "utf8")).routes;
const compiled = compile(routes);

const DAY = "2026-10-11";
const PASS = "62849-54569-1791712055";
const OK = [
  ["/share/", DATA + "share-index.html", "html"],
  ["/share/feed.json", DATA + "share-feed.json", "json"],
  [`/share/${DAY}/`, `${RELEASES}day-${DAY}/share-${DAY}-index.html`, "html"],
  [`/share/${DAY}/closest-call-link-1200x630.jpg`, `${RELEASES}day-${DAY}/share-${DAY}-closest-call-link-1200x630.jpg`, "jpg"],
  [`/share/${DAY}/closest-call-feed-1080x1350.jpg`, `${RELEASES}day-${DAY}/share-${DAY}-closest-call-feed-1080x1350.jpg`, "jpg"],
  [`/share/${DAY}/closest-call-story-1080x1920.jpg`, `${RELEASES}day-${DAY}/share-${DAY}-closest-call-story-1080x1920.jpg`, "jpg"],
  [`/share/${DAY}/closest-call.mp4`, `${RELEASES}day-${DAY}/share-${DAY}-closest-call.mp4`, "mp4"],
  [`/share/${DAY}/caption.txt`, `${RELEASES}day-${DAY}/share-${DAY}-caption.txt`, "txt"],
  [`/share/${DAY}/day.json`, `${RELEASES}day-${DAY}/share-${DAY}-day.json`, "json"],
  [`/share/${DAY}/p/${PASS}/`, `${RELEASES}day-${DAY}/share-${DAY}-p-${PASS}-index.html`, "html"],
  [`/share/${DAY}/p/${PASS}/og.png`, `${RELEASES}day-${DAY}/share-${DAY}-p-${PASS}-og.png`, "png"],
  [`/share/${DAY}/week/2026-W41/`, `${RELEASES}day-${DAY}/share-${DAY}-week-2026-W41-index.html`, "html"],
  [`/share/${DAY}/week/2026-W41/recap-feed-1080x1350.jpg`, `${RELEASES}day-${DAY}/share-${DAY}-week-2026-W41-recap-feed-1080x1350.jpg`, "jpg"],
  [`/share/${DAY}/week/2026-W41/recap-link-1200x630.jpg`, `${RELEASES}day-${DAY}/share-${DAY}-week-2026-W41-recap-link-1200x630.jpg`, "jpg"],
  [`/share/${DAY}/week/2026-W41/caption.txt`, `${RELEASES}day-${DAY}/share-${DAY}-week-2026-W41-caption.txt`, "txt"],
  [`/share/${DAY}/week/2026-W41/week.json`, `${RELEASES}day-${DAY}/share-${DAY}-week-2026-W41-week.json`, "json"],
];

const REJECT = [
  "/", "/share", "/share//", "//share/", "/share/index.html", "/share/feed.json/", "/share/FEED.json",
  "/share/../etc/passwd", `/share/${DAY}/../${DAY}/`, "/share/%2e%2e/", "/share/%2E%2E/x", `/share/${DAY}/%2e%2e/`,
  `/share/${DAY}/closest-call.mp4/`, `/share/${DAY}/closest-call.mp4%00.html`, `/share/${DAY}/caption.txt%0a`,
  `/share/${DAY}/p/${PASS}/index.html`, `/share/${DAY}/p/${PASS}/og.png/`, `/share/${DAY}/p/../`, `/share/${DAY}/p//og.png`,
  `/share/${DAY}/p/abc-1-2/`, `/share/${DAY}/p/1-2-3/`, `/share/${DAY}/p/${PASS}x/`, `/share/${DAY}/week/2026-w41/`,
  `/share/${DAY}/week/2026-W41/other.jpg`, "/share/2026-10-11x/", "/share/26-10-11/", "/share/2026-10-111/",
  `/share/${DAY}/evil.html`, `/share/${DAY}/x.js`, `/share/${DAY}/script.mjs`, `/share/${DAY}/a\\b`, `/share/${DAY}/p/${PASS}/og.png?x=1`,
  "/share/https://evil.example/", `/share/${DAY}/‥/`, `/share/${DAY}/caption.txt\n`, "/sharefoo/", "/share/2026-10-11/day.json.html",
];

test("every documented URL resolves to exactly the asset the generator names", () => {
  for (const [p, url, ext] of OK) {
    const r = resolve(compiled, p);
    assert.ok(r, p);
    assert.equal(r.url, url, p);
    assert.equal(r.ext, ext, p);
    assert.equal(r.page, ext === "html", p);
  }
});

test("everything else is rejected before any upstream request", async () => {
  for (const p of REJECT) assert.equal(resolve(compiled, p), null, JSON.stringify(p));
  let called = 0;
  const fetchImpl = async () => { called += 1; return new Response("x"); };
  for (const p of ["/share/../etc/passwd", "/share/%2e%2e/", `/share/${DAY}/evil.html`, "/share/https://evil.example/"]) {
    const res = await handle(new Request("https://dodge.gautamkhosla.com" + p), {}, compiled, fetchImpl);
    assert.equal(res.status, 404, p);
  }
  assert.equal(called, 0);
});

test("a folder without its slash is redirected, to a path on this site only", async () => {
  for (const p of ["/share", `/share/${DAY}`, `/share/${DAY}/p/${PASS}`, `/share/${DAY}/week/2026-W41`]) {
    const res = await handle(new Request("https://dodge.gautamkhosla.com" + p + "?next=https://evil.example"), {}, compiled, async () => new Response("x"));
    assert.equal(res.status, 301, p);
    assert.equal(res.headers.get("Location"), p + "/");
  }
});

// An upstream answer. With redirect "manual" a response's url is the address that was asked for; pass url to pretend
// an answer came from somewhere else.
const up = (body, init = {}, url = null) => {
  const r = new Response(body, init);
  if (url) Object.defineProperty(r, "url", { value: url });
  return r;
};

test("pages carry the site headers plus media-src; files carry a locked-down policy; type comes from the extension", async () => {
  const seen = [];
  const fetchImpl = async (u, init) => { seen.push([u, init]); return up("<script>alert(1)</script>", { status: 200, headers: { "Content-Type": "application/octet-stream" } }); };
  let res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/`), {}, compiled, fetchImpl);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("Content-Type"), "text/html; charset=utf-8");
  assert.match(res.headers.get("Content-Security-Policy"), /default-src 'none'/);
  assert.match(res.headers.get("Content-Security-Policy"), /script-src 'self' https:\/\/static\.cloudflareinsights\.com/);
  assert.match(res.headers.get("Content-Security-Policy"), /media-src 'self'/);
  assert.equal(res.headers.get("X-Content-Type-Options"), "nosniff");
  assert.equal(res.headers.get("X-Frame-Options"), "DENY");
  assert.equal(seen[0][0], `${RELEASES}day-${DAY}/share-${DAY}-index.html`);
  assert.equal(seen[0][1].redirect, "manual", "the platform never follows a redirect");
  assert.equal(seen[0][1].cache, "no-store", "and never caches an upstream answer");
  assert.equal(seen[0][1].cf, undefined, "no cacheEverything, no cacheTtl");

  res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/closest-call-link-1200x630.jpg`), {}, compiled, fetchImpl);
  assert.equal(res.headers.get("Content-Type"), "image/jpeg");
  assert.equal(res.headers.get("Content-Security-Policy"), "default-src 'none'; sandbox");
  assert.equal(res.headers.get("Cross-Origin-Resource-Policy"), "cross-origin");
  assert.equal(res.headers.get("X-Content-Type-Options"), "nosniff");
  assert.equal(res.headers.get("Set-Cookie"), null);
});

test("the page headers match site/public/_headers, apart from the one added directive", () => {
  const text = fs.readFileSync(path.join(here, "..", "public", "_headers"), "utf8");
  const block = text.split(/\n(?=\S)/)[0];
  assert.ok(block.startsWith("/*"));
  const site = {};
  for (const line of block.split("\n").slice(1)) {
    const m = /^\s+([A-Za-z-]+):\s*(.*)$/.exec(line);
    if (m) site[m[1]] = m[2].trim();
  }
  for (const [k, v] of Object.entries(PAGE_HEADERS)) {
    const want = k === "Content-Security-Policy" ? v.replace("; media-src 'self'", "") : v;
    assert.equal(site[k], want, k);
  }
  for (const k of Object.keys(site)) assert.ok(k in PAGE_HEADERS, `header ${k} in _headers is missing from the worker`);
});

test("range requests pass through for files, never for pages", async () => {
  const seen = [];
  const fetchImpl = async (u, init) => { seen.push(init.headers.get("Range")); return up("abc", { status: 206, headers: { "Content-Range": "bytes 0-2/10", "Content-Length": "3" } }); };
  let res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/closest-call.mp4`, { headers: { Range: "bytes=0-2" } }), {}, compiled, fetchImpl);
  assert.equal(res.status, 206);
  assert.equal(res.headers.get("Content-Range"), "bytes 0-2/10");
  assert.equal(res.headers.get("Accept-Ranges"), "bytes");
  assert.equal(res.headers.get("Content-Length"), "3");
  assert.equal(seen[0], "bytes=0-2");
  await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/closest-call.mp4`, { headers: { Range: "bytes=0-2,5-9; evil" } }), {}, compiled, fetchImpl);
  assert.equal(seen[1], null);
  await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/`, { headers: { Range: "bytes=0-2" } }), {}, compiled, fetchImpl);
  assert.equal(seen[2], null);
});

test("upstream trouble becomes a clean 404 or 502, never a leak", async () => {
  const req = (p) => new Request("https://dodge.gautamkhosla.com" + p);
  let res = await handle(req(`/share/${DAY}/`), {}, compiled, async () => up("nope", { status: 404 }));
  assert.equal(res.status, 404);
  res = await handle(req(`/share/${DAY}/`), {}, compiled, async () => up("boom", { status: 500 }));
  assert.equal(res.status, 502);
  assert.equal(res.headers.get("Cache-Control"), "no-store");
  res = await handle(req(`/share/${DAY}/`), {}, compiled, async () => { throw new Error("network down: secret detail"); });
  assert.equal(res.status, 502);
  assert.ok(!(await res.text()).includes("secret"));
  res = await handle(req(`/share/${DAY}/`), {}, compiled, async () => up("x", { status: 200 }, "https://evil.example/x"));
  assert.equal(res.status, 502);
  res = await handle(req(`/share/${DAY}/closest-call.mp4`), {}, compiled, async () => up("x", { status: 200, headers: { "Content-Length": String(50 * 1024 * 1024) } }));
  assert.equal(res.status, 502);
});

test("only GET and HEAD; HEAD has no body", async () => {
  const fetchImpl = async () => up("body", { status: 200 });
  let res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/`, { method: "POST", body: "x" }), {}, compiled, fetchImpl);
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("Allow"), "GET, HEAD");
  res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/`, { method: "HEAD" }), {}, compiled, fetchImpl);
  assert.equal(res.status, 200);
  assert.equal(await res.text(), "");
});

test("a branded 404 comes from the site's own assets when they are available", async () => {
  const env = { ASSETS: { fetch: async () => new Response("<h1>Missed</h1>", { status: 200 }) } };
  const res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/evil.html`), env, compiled, async () => new Response("x"));
  assert.equal(res.status, 404);
  assert.equal(res.headers.get("Content-Type"), "text/html; charset=utf-8");
  assert.equal(await res.text(), "<h1>Missed</h1>");
});

test("file headers never include page-only directives and never set cookies", () => {
  assert.ok(!("Set-Cookie" in FILE_HEADERS));
  assert.equal(FILE_HEADERS["Content-Security-Policy"], "default-src 'none'; sandbox");
});

// ---------------------------------------------------------------- security review (12 Oct): what is cached, and how

/** a stand-in for the Workers Cache API: keyed by URL, refuses a 206 like the real one, records every write */
function fakeCache() {
  const m = new Map(), puts = [];
  return {
    m, puts,
    async match(req) { const e = m.get(req.url); return e ? e.clone() : undefined; },
    async put(req, res) {
      if (req.method !== "GET") throw new Error("GET only");
      if (res.status === 206) throw new Error("no partial answers");
      const bytes = await res.arrayBuffer(); // like the real one: the whole body is read, and an errored body rejects
      puts.push({ key: req.url, status: res.status, cc: res.headers.get("Cache-Control"), location: res.headers.get("Location") });
      m.set(req.url, new Response(bytes, { status: res.status, headers: res.headers }));
    },
  };
}
const SIGNED = "https://release-assets.githubusercontent.com/github-production-release-asset/1/2?sp=r&sv=2018&se=2026-10-12T10%3A05Z&sig=SECRETSIG";
const ttlOf = (cc) => Math.max(0, ...[...String(cc).matchAll(/(?:s-)?max-age=(\d+)/g)].map((m) => Number(m[1])));

test("security review: a release file is fetched through GitHub's signed address once, served as bytes, and kept only by this site's address", async () => {
  const cache = fakeCache(), calls = [], waits = [];
  const fetchImpl = async (u, init) => {
    calls.push([u, init]);
    if (u.startsWith(RELEASES)) return up(null, { status: 302, headers: { Location: SIGNED } });
    if (u === SIGNED) return up("JPEGBYTES", { status: 200, headers: { "Content-Length": "9" } });
    throw new Error("unexpected " + u);
  };
  const req = () => new Request(`https://dodge.gautamkhosla.com/share/${DAY}/closest-call-link-1200x630.jpg`);
  const res = await handle(req(), {}, compiled, fetchImpl, cache, (p) => waits.push(p));
  await Promise.all(waits);
  assert.equal(res.status, 200);
  assert.equal(await res.text(), "JPEGBYTES");
  assert.equal(res.headers.get("Location"), null, "the signed address is never passed on");
  assert.equal(calls.length, 2);
  for (const [, init] of calls) { assert.equal(init.redirect, "manual"); assert.equal(init.cache, "no-store"); assert.equal(init.cf, undefined); }
  // one write, by this site's own address; never the signed one, never the redirect
  assert.deepEqual(cache.puts.map((x) => [x.key, x.status, x.location]), [[`https://dodge.gautamkhosla.com/share/${DAY}/closest-call-link-1200x630.jpg`, 200, null]]);
  assert.ok(![...cache.m.keys()].some((k) => /githubusercontent|github\.com|sig=/.test(k)));
  // the next request is served from that copy, without asking GitHub
  const again = await handle(req(), {}, compiled, fetchImpl, cache);
  assert.equal(await again.text(), "JPEGBYTES");
  assert.equal(calls.length, 2);
});

test("security review: redirects, errors and partial answers are never cached, and a redirect is only followed to GitHub's asset hosts", async () => {
  const req = (p, init) => new Request("https://dodge.gautamkhosla.com" + p, init);
  const cases = [
    [`/share/${DAY}/`, async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: "https://evil.example/x" } }) : up("x")), 502],
    [`/share/${DAY}/`, async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: "http://release-assets.githubusercontent.com/x" } }) : up("x")), 502],
    [`/share/${DAY}/`, async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: SIGNED } }) : up(null, { status: 302, headers: { Location: SIGNED + "&again" } })), 502],
    [`/share/${DAY}/`, async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: SIGNED } }) : up("expired", { status: 403 })), 502],
    [`/share/${DAY}/`, async () => up("boom", { status: 500 }), 502],
    ["/share/feed.json", async () => up(null, { status: 301, headers: { Location: "https://raw.githubusercontent.com/elsewhere" } }), 502],
  ];
  for (const [path, fetchImpl, status] of cases) {
    const cache = fakeCache();
    const res = await handle(req(path), {}, compiled, fetchImpl, cache);
    assert.equal(res.status, status, path);
    assert.equal(res.headers.get("Cache-Control"), "no-store");
    assert.equal(cache.puts.length, 0, "nothing kept");
  }
  // a range request goes through to the file and is never kept
  const cache = fakeCache();
  const ranged = await handle(req(`/share/${DAY}/closest-call.mp4`, { headers: { Range: "bytes=0-2" } }), {}, compiled,
    async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: SIGNED } }) : up("abc", { status: 206, headers: { "Content-Range": "bytes 0-2/10" } })), cache);
  assert.equal(ranged.status, 206);
  assert.equal(cache.puts.length, 0);
});

test("security review: a 404 is kept a minute at most, so a new day's files show up without waiting an hour", async () => {
  const cache = fakeCache(), waits = [];
  let n = 0;
  const fetchImpl = async () => { n += 1; return up("Not Found", { status: 404 }); };
  const res = await handle(new Request("https://dodge.gautamkhosla.com/share/2026-10-13/"), {}, compiled, fetchImpl, cache, (p) => waits.push(p));
  await Promise.all(waits);
  assert.equal(res.status, 404);
  assert.ok(ttlOf(res.headers.get("Cache-Control")) <= NOT_FOUND_TTL && NOT_FOUND_TTL <= 60);
  assert.equal(cache.puts.length, 1);
  assert.ok(ttlOf(cache.puts[0].cc) <= 60, cache.puts[0].cc);
  assert.doesNotMatch(cache.puts[0].cc, /s-maxage/);
  assert.equal(n, 1);
});

test("security review: the 20 MB cap holds with no Content-Length: the body is cut off at the cap and never kept", async () => {
  const MB = 1024 * 1024;
  const stream = (chunks, size) => { let i = 0; return new ReadableStream({ pull(c) { if (i++ < chunks) c.enqueue(new Uint8Array(size)); else c.close(); } }); };
  const fetchFor = (body) => async (u) => (u.startsWith(RELEASES) ? up(null, { status: 302, headers: { Location: SIGNED } }) : up(body, { status: 200 }));
  const req = () => new Request(`https://dodge.gautamkhosla.com/share/${DAY}/closest-call.mp4`);
  // 25 MB, nothing declared
  let cache = fakeCache(), waits = [];
  const res = await handle(req(), {}, compiled, fetchFor(stream(25, MB)), cache, (p) => waits.push(p));
  assert.equal(res.status, 200);
  let got = 0, failed = false;
  try { const rd = res.body.getReader(); for (;;) { const { done, value } = await rd.read(); if (done) break; got += value.byteLength; } } catch (e) { failed = true; }
  assert.ok(failed, "the stream ends in an error, not in a complete oversize file");
  assert.ok(got <= 20 * MB, `at most the cap was sent (${got})`);
  await Promise.all(waits);
  assert.equal(cache.puts.length, 0, "an oversize body is never kept");
  // 3 MB, nothing declared: served whole and kept
  cache = fakeCache(); waits = [];
  const ok = await handle(req(), {}, compiled, fetchFor(stream(3, MB)), cache, (p) => waits.push(p));
  assert.equal((await ok.arrayBuffer()).byteLength, 3 * MB);
  await Promise.all(waits);
  assert.equal(cache.puts.length, 1);
  // the helper on its own
  const r = new Response(capped(stream(3, 10), 25));
  await assert.rejects(() => r.arrayBuffer());
  assert.equal(capped(null), null);
});

test("gate 16 Oct: made-up or far-future dates never reach GitHub", async () => {
  let called = 0;
  const fetchImpl = async () => { called++; return new Response("x"); };
  for (const p of ["/share/2099-02-30", "/share/2026-02-30", "/share/9999-99-99/", "/share/2026-02-30/day.json", "/share/2026-13-01/", "/share/2025-12-31/", "/share/2999-01-01/caption.txt"]) {
    const res = await handle(new Request("https://dodge.gautamkhosla.com" + p), {}, compiled, fetchImpl);
    assert.equal(res.status, 404, p);
  }
  assert.equal(called, 0);
  assert.equal(realDay("/share/2026-10-11/", Date.UTC(2026, 9, 16)), true);
  assert.equal(realDay("/share/2026-10-18/", Date.UTC(2026, 9, 16)), false);
});

test("gate 16 Oct: bytes=0- is a whole request and is kept in the cache; the 301 is cacheable only an hour", async () => {
  const seen = [];
  const cache = { m: new Map(), async match(k) { return this.m.get(typeof k === "string" ? k : k.url)?.clone(); }, async put(k, v) { this.m.set(typeof k === "string" ? k : k.url, v); } };
  const fetchImpl = async (u, init) => { seen.push(init.headers.get("Range")); return new Response("abc", { status: 200, headers: { "Content-Length": "3" } }); };
  const waits = [];
  const res = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}/caption.txt`, { headers: { Range: "bytes=0-" } }), {}, compiled, fetchImpl, cache, (p) => waits.push(p));
  await Promise.all(waits);
  assert.equal(res.status, 200);
  assert.equal(seen[0], null);
  assert.equal(cache.m.size, 1);
  const r301 = await handle(new Request(`https://dodge.gautamkhosla.com/share/${DAY}`), {}, compiled, fetchImpl);
  assert.equal(r301.headers.get("Cache-Control"), "public, max-age=3600");
});
