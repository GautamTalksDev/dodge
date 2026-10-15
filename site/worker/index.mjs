// Cloudflare Worker entry for dodge.gautamkhosla.com. It runs first only for /share and /share/* (see
// run_worker_first in wrangler.jsonc); every other request goes straight to the static assets as before.
import ROUTES from "./routes.json";
import { compile, handle } from "./router.mjs";

const compiled = compile(ROUTES.routes);

export default {
  async fetch(request, env, ctx) {
    const path = new URL(request.url).pathname;
    if (!path.startsWith("/share")) return env.ASSETS.fetch(request);
    // the Cache API keeps whole 200 answers (and 404s for a minute) by this site's address; see router.mjs
    const cache = typeof caches !== "undefined" && caches.default ? caches.default : null;
    return handle(request, env, compiled, fetch, cache, ctx && ctx.waitUntil ? (p) => ctx.waitUntil(p) : null);
  },
};
