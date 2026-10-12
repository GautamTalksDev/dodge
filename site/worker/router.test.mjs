// Run: node --test site/worker/
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { compile, resolve, handle, PAGE_HEADERS, FILE_HEADERS, RELEASES, DATA } from "./router.mjs";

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

const up = (body, init = {}, url = "https://objects.githubusercontent.com/abc") => {
  const r = new Response(body, init);
  Object.defineProperty(r, "url", { value: url });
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
  assert.equal(seen[0][1].redirect, "follow");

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
