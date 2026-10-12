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
const UPSTREAM_HOSTS = ["github.com", "githubusercontent.com"];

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
    return { url, ext, ttl: r.source === "data" ? 300 : 3600, page: ext === "html" };
  }
  return null;
}

const plain = (status, text, extra = {}) =>
  new Response(text, { status, headers: { ...FILE_HEADERS, "Content-Type": TYPES.txt, "Cache-Control": "no-store", ...extra } });

async function notFound(env) {
  try {
    if (env && env.ASSETS) {
      const page = await env.ASSETS.fetch(new Request("https://assets.invalid/404"));
      return new Response(page.body, { status: 404, headers: { ...PAGE_HEADERS, "Content-Type": TYPES.html, "Cache-Control": "no-store" } });
    }
  } catch (e) { /* fall through to plain text */ }
  return plain(404, "Not found");
}

export async function handle(request, env, compiled, fetchImpl) {
  if (request.method !== "GET" && request.method !== "HEAD") return plain(405, "Method not allowed", { Allow: "GET, HEAD" });
  const url = new URL(request.url);
  const r = resolve(compiled, url.pathname);
  if (!r) {
    if (!url.pathname.endsWith("/") && resolve(compiled, url.pathname + "/")) {
      return new Response(null, { status: 301, headers: { Location: url.pathname + "/", "Cache-Control": "public, max-age=3600" } });
    }
    return notFound(env);
  }
  const headers = new Headers();
  const range = request.headers.get("Range");
  if (range && !r.page && /^bytes=\d{0,12}-\d{0,12}$/.test(range)) headers.set("Range", range);
  let up;
  try {
    up = await fetchImpl(r.url, { method: "GET", headers, redirect: "follow", cf: { cacheEverything: true, cacheTtl: r.ttl } });
  } catch (e) {
    return plain(502, "Upstream unavailable");
  }
  if (up.url) {
    const host = new URL(up.url).hostname;
    if (!UPSTREAM_HOSTS.some((h) => host === h || host.endsWith("." + h))) return plain(502, "Unexpected upstream");
  }
  if (up.status === 404) return notFound(env);
  if (up.status !== 200 && up.status !== 206) return plain(502, "Upstream unavailable");
  const len = Number(up.headers.get("Content-Length") || 0);
  if (len > MAX_BYTES) return plain(502, "Upstream file too large");
  const out = { ...(r.page ? PAGE_HEADERS : FILE_HEADERS), "Content-Type": TYPES[r.ext], "Cache-Control": `public, max-age=300, s-maxage=${r.ttl}` };
  if (!r.page) out["Accept-Ranges"] = "bytes";
  if (len && (r.ext === "jpg" || r.ext === "png" || r.ext === "mp4")) out["Content-Length"] = String(len); // text types may be compressed in transit
  const cr = up.headers.get("Content-Range");
  if (cr && /^bytes \d+-\d+\/(\d+|\*)$/.test(cr)) out["Content-Range"] = cr;
  return new Response(request.method === "HEAD" ? null : up.body, { status: up.status, headers: out });
}
