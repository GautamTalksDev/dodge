// The share routes: /share/... is served from GitHub, so the site never needs redeploying for a new day.
//
//   data branch  https://raw.githubusercontent.com/GautamTalksDev/dodge/data/<name>        index and feed (rolling)
//   release      https://github.com/GautamTalksDev/dodge/releases/download/<tag>/<name>    each day's files (permanent, sealed)
//
// Pure functions, no state, no secrets, no logging. A request can only ever reach a URL that one of the
// anchored patterns in routes.json builds from digits, a week label or a fixed file name. Anything else
// is a 404 before any upstream request is made. Responses get their Content-Type from the file extension
// (never from upstream) and the site's security headers, so an upload cannot change how it is interpreted.

export const RELEASES = "https://github.com/GautamTalksDev/dodge/releases/download/";
export const DATA = "https://raw.githubusercontent.com/GautamTalksDev/dodge/data/";
const MAX_BYTES = 20 * 1024 * 1024;
// Where GitHub sends a release download: a signed address that works for a few minutes. It is fetched once, by this
// Worker, for the bytes; it is never followed by the platform, never cached and never passed on to anyone.
export const ASSET_HOSTS = ["release-assets.githubusercontent.com", "objects.githubusercontent.com"];
// A 404 is kept at most a minute (a day's files appear without a deploy); nothing else but a whole 200 is ever kept.
export const NOT_FOUND_TTL = 60;
// Every upstream request: no redirect is followed, and the platform's fetch cache is not used at all (Workers
// cache: "no-store"). Caching is done in handle(), by this site's own address, for whole 200 answers only.
const UPSTREAM = { method: "GET", redirect: "manual", cache: "no-store" };
const REDIRECT = new Set([301, 302, 303, 307, 308]);

const TYPES = {
  html: "text/html; charset=utf-8", jpg: "image/jpeg", png: "image/png", mp4: "video/mp4",
  txt: "text/plain; charset=utf-8", json: "application/json",
};

// The same headers as site/public/_headers (a test keeps them in step), with one addition for pages: media-src 'self',
// so the day page can play its own clip. Files that are not pages get a locked-down policy of their own.
const SITE_CSP = "default-src 'none'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://raw.githubusercontent.com https://cloudflareinsights.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; upgrade-insecure-requests; require-trusted-types-for 'script'; trusted-types dodge";
export const PAGE_HEADERS = {
  "Content-Security-Policy": SITE_CSP + "; media-src 'self'",
  "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "X-Permitted-Cross-Domain-Policies": "none",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Cross-Origin-Opener-Policy": "same-origin",
  "Cross-Origin-Resource-Policy": "same-origin",
  "Permissions-Policy": "accelerometer=(), autoplay=(), camera=(), display-capture=(), encrypted-media=(), fullscreen=(), geolocation=(), gyroscope=(), hid=(), idle-detection=(), magnetometer=(), microphone=(), midi=(), payment=(), picture-in-picture=(), publickey-credentials-get=(), screen-wake-lock=(), serial=(), usb=(), xr-spatial-tracking=(), browsing-topics=(), clipboard-read=()",
};
// Cards, clips, captions and JSON are public CC BY material meant to be reused, so other sites may embed them.
export const FILE_HEADERS = {
  "Content-Security-Policy": "default-src 'none'; sandbox",
  "Strict-Transport-Security": PAGE_HEADERS["Strict-Transport-Security"],
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": PAGE_HEADERS["Referrer-Policy"],
  "Cross-Origin-Resource-Policy": "cross-origin",
  "Access-Control-Allow-Origin": "*",
};

export function compile(routes) {
  return routes.map((r) => ({ re: new RegExp(r.pattern), source: r.source, tag: r.tag || null, name: r.name }));
}

const fill = (tpl, m) => tpl.replace(/\$(\d)/g, (_, i) => m[Number(i)]);

// pathname -> {url, ext, ttl, page} or null
export function resolve(compiled, pathname) {
  for (const r of compiled) {
    const m = r.re.exec(pathname);
    if (!m || m[0] !== pathname) continue;
    const name = fill(r.name, m);
    const ext = name.slice(name.lastIndexOf(".") + 1);
    if (!TYPES[ext] || !/^[A-Za-z0-9._-]+$/.test(name)) return null;
    const url = r.source === "data" ? DATA + name : RELEASES + fill(r.tag, m) + "/" + name;
    return { url, ext, ttl: r.source === "data" ? 300 : 3600, page: ext === "html", source: r.source };
  }
  return null;
}

const plain = (status, text, extra = {}) =>
  new Response(text, { status, headers: { ...FILE_HEADERS, "Content-Type": TYPES.txt, "Cache-Control": "no-store", ...extra } });

async function notFound(env, ttl = 0) {
  const cc = ttl > 0 ? `public, max-age=${Math.min(ttl, NOT_FOUND_TTL)}` : "no-store";
  try {
    if (env && env.ASSETS) {
      const page = await env.ASSETS.fetch(new Request("https://assets.invalid/404"));
      return new Response(page.body, { status: 404, headers: { ...PAGE_HEADERS, "Content-Type": TYPES.html, "Cache-Control": cc } });
    }
  } catch (e) { /* fall through to plain text */ }
  return plain(404, "Not found", { "Cache-Control": cc });
}

// The bytes of an upstream body, never more than MAX_BYTES. A Content-Length header may be missing (chunked) or wrong,
// and a compressed body counts after it is decoded. Past the cap the stream errors: nothing larger is ever sent on, and
// a body that errored is never kept by the cache (put() rejects).
export function capped(body, max = MAX_BYTES) {
  if (!body) return body;
  let n = 0;
  return body.pipeThrough(new TransformStream({
    transform(chunk, ctrl) {
      n += chunk.byteLength;
      if (n > max) ctrl.error(new Error("upstream file too large"));
      else ctrl.enqueue(chunk);
    },
  }));
}

// Gate 16 Oct: a /share/YYYY-MM-DD/ path must name a real calendar day, no later than tomorrow (UTC), so made-up
// dates never reach GitHub.
export function realDay(pathname, now = Date.now()) {
  const m = /^\/share\/(\d{4})-(\d{2})-(\d{2})\//.exec(pathname);
  if (!m) return true;
  const [y, mo, d] = [+m[1], +m[2], +m[3]];
  const t = Date.UTC(y, mo - 1, d);
  const dt = new Date(t);
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return false;
  return y >= 2026 && t <= now + 86400000;
}

const hostOf = (u) => { try { return new URL(u).hostname; } catch (e) { return null; } };

// The upstream answer for r, or null when it is not one we serve. A release download answers with a redirect to a
// signed address on one of ASSET_HOSTS: that one hop is fetched here, with the same no-store, and nothing else is ever
// followed. The data branch never redirects.
async function upstream(r, headers, fetchImpl) {
  let up = await fetchImpl(r.url, { ...UPSTREAM, headers });
  let from = hostOf(r.url);
  if (r.source === "release" && REDIRECT.has(up.status)) {
    let next;
    try { next = new URL(up.headers.get("Location") || "", r.url); } catch (e) { return null; }
    if (next.protocol !== "https:" || !ASSET_HOSTS.includes(next.hostname)) return null;
    up = await fetchImpl(next.toString(), { ...UPSTREAM, headers });
    from = next.hostname;
  }
  if (REDIRECT.has(up.status) || (up.status >= 300 && up.status < 400)) return null;
  if (up.url && hostOf(up.url) !== from) return null;
  return up;
}

// cache: the Workers Cache API (caches.default) or null; waitUntil: ctx.waitUntil, so a write to it outlives the answer.
export async function handle(request, env, compiled, fetchImpl, cache = null, waitUntil = null) {
  if (request.method !== "GET" && request.method !== "HEAD") return plain(405, "Method not allowed", { Allow: "GET, HEAD" });
  const url = new URL(request.url);
  const r = realDay(url.pathname) ? resolve(compiled, url.pathname) : null;
  if (!r) {
    if (!url.pathname.endsWith("/") && realDay(url.pathname + "/") && resolve(compiled, url.pathname + "/")) {
      return new Response(null, { status: 301, headers: { Location: url.pathname + "/", "Cache-Control": "public, max-age=3600" } });
    }
    return notFound(env);
  }
  const headers = new Headers();
  const range = request.headers.get("Range");
  // "bytes=0-" asks for the whole file, so it is served (and kept) as a whole request.
  const ranged = !r.page && !!range && range !== "bytes=0-" && /^bytes=(\d{1,12}-\d{0,12}|-\d{1,12})$/.test(range);
  if (ranged) headers.set("Range", range);
  const head = (res) => (request.method === "HEAD" ? new Response(null, { status: res.status, headers: res.headers }) : res);
  // Our own cache, keyed by this site's address (never GitHub's, and never a signed one): whole 200 answers for their
  // ttl and a 404 for at most a minute. A redirect, a partial answer or an error is never kept.
  const key = new Request(url.origin + url.pathname, { method: "GET" });
  const keep = (res) => {
    if (!cache) return;
    const p = Promise.resolve().then(() => cache.put(key, res.clone())).catch(() => {});
    if (waitUntil) waitUntil(p);
  };
  if (cache && !ranged) {
    let hit;
    try { hit = await cache.match(key); } catch (e) { hit = undefined; }
    if (hit) return head(hit);
  }
  let up;
  try {
    up = await upstream(r, headers, fetchImpl);
  } catch (e) {
    return plain(502, "Upstream unavailable");
  }
  if (!up) return plain(502, "Unexpected upstream");
  if (up.status === 404) {
    const nf = await notFound(env, NOT_FOUND_TTL);
    if (!ranged) keep(nf);
    return head(nf);
  }
  if (up.status !== 200 && !(up.status === 206 && ranged)) return plain(502, "Upstream unavailable");
  const len = Number(up.headers.get("Content-Length") || 0);
  if (len > MAX_BYTES) return plain(502, "Upstream file too large"); // declared up front; capped() covers the rest
  const out = { ...(r.page ? PAGE_HEADERS : FILE_HEADERS), "Content-Type": TYPES[r.ext], "Cache-Control": `public, max-age=300, s-maxage=${r.ttl}` };
  if (!r.page) out["Accept-Ranges"] = "bytes";
  if (len && (r.ext === "jpg" || r.ext === "png" || r.ext === "mp4")) out["Content-Length"] = String(len); // text types may be compressed in transit
  const cr = up.headers.get("Content-Range");
  if (cr && /^bytes \d+-\d+\/(\d+|\*)$/.test(cr)) out["Content-Range"] = cr;
  const res = new Response(capped(up.body), { status: up.status, headers: out });
  if (up.status === 200 && !ranged) keep(res);
  return head(res);
}
