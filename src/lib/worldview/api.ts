/**
 * Where the frontend gets its data.
 *
 * Normally everything comes from the analysis backend (see apiUrl). The GitHub Pages
 * build has no backend: `VITE_STATIC_DATA=1` makes the same calls read JSON snapshots
 * that scripts/export_static_data.py wrote into public/data/ -- so the dashboard shows
 * the finished study but can't run new queries or save runs.
 */

import { WORLDVIEW_API_URL } from "./stream/config";

export const STATIC_DATA: boolean =
  ((import.meta.env ?? {}) as Record<string, string | undefined>)["VITE_STATIC_DATA"] === "1";

/** A file under public/, correct whether the site is served from "/" or from a sub-path (GitHub Pages). */
export function assetUrl(path: string): string {
  const base = ((import.meta.env ?? {}) as Record<string, string | undefined>)["BASE_URL"] ?? "/";
  return `${base.endsWith("/") ? base : `${base}/`}${path.replace(/^\//, "")}`;
}

export function apiUrl(path: string): string {
  try {
    const origin = new URL(WORLDVIEW_API_URL, window.location.origin).origin;
    return `${origin}${path}`;
  } catch {
    return path;
  }
}

/** API path -> the static snapshot that stands in for it. */
const STATIC_FILES: Record<string, string> = {
  "/api/karnataka/districts": "data/districts.json",
  "/api/personas": "data/personas.json",
  "/api/karnataka/districts-research": "data/districts-research.json",
  "/api/persona-library": "data/persona-library.json",
  "/api/stunting": "data/niti-stunting.json",
  "/api/stunting/research": "data/stunting-research.json",
  "/api/district-mocha": "data/district-mocha.json",
  "/api/district-income": "data/district-income.json",
  "/api/district-income/research": "data/income-research.json",
  "/api/persona-eval": "data/persona-eval.json",
};

/** API path prefix -> the folder of per-id snapshots that stands in for it (`<prefix><id>` -> `<folder>/<id>.json`). */
const STATIC_PREFIXES: [string, string][] = [
  ["/api/persona-library/extras/", "data/persona-extras"],
  ["/api/persona-library/gen-context/", "data/persona-gen"],
];

function staticFile(path: string): string | undefined {
  if (STATIC_FILES[path]) return STATIC_FILES[path];
  const hit = STATIC_PREFIXES.find(([prefix]) => path.startsWith(prefix));
  const id = hit ? path.slice(hit[0].length) : "";
  return hit && /^[\w-]+$/.test(id) ? `${hit[1]}/${id}.json` : undefined;
}

/** URL to read an API resource from: the backend, or its snapshot in a static build. */
export function dataUrl(path: string): string {
  if (!STATIC_DATA) return apiUrl(path);
  const file = staticFile(path);
  return file ? assetUrl(file) : path;
}

/**
 * Fetch-once JSON loader with a module-level cache; resolves null on failure. If the backend is
 * unreachable, the static snapshot in /data stands in for it (same files a Pages build serves), and a
 * failed load is not cached, so the next call retries instead of staying empty for the whole session.
 */
export function cachedJson<T>(path: string): () => Promise<T | null> {
  let inflight: Promise<T | null> | null = null;
  const get = (url: string): Promise<T | null> =>
    fetch(url)
      .then((r) => (r.ok ? (r.json() as Promise<T>) : null))
      .catch(() => null);
  return () => {
    inflight ??= get(dataUrl(path)).then(async (data) => {
      if (data !== null) return data;
      const file = staticFile(path);
      const snapshot = !STATIC_DATA && file ? await get(assetUrl(file)) : null;
      if (snapshot === null) inflight = null; // let the next caller try again
      return snapshot;
    });
    return inflight;
  };
}
