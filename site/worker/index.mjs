// Cloudflare Worker entry for dodge.gautamkhosla.com. It runs first only for /share and /share/* (see
// run_worker_first in wrangler.jsonc); every other request goes straight to the static assets as before.
import ROUTES from "./routes.json";
import { compile, handle } from "./router.mjs";

const compiled = compile(ROUTES.routes);

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (!path.startsWith("/share")) return env.ASSETS.fetch(request);
    return handle(request, env, compiled, fetch);
  },
};
