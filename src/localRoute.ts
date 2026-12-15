/**
 * Did a request hit one of this pack's local-only routes, or nothing at all?
 *
 * Those routes are registered only on a server you run yourself (local_routes_enabled in
 * helpers.py). Where they are missing the answer is a 404, a 405 (ComfyUI's catch-all
 * static route takes every GET path, so a POST to a missing route is "method not allowed"),
 * or, behind a hosted front end, the app's own HTML page with a 200. The routes themselves
 * always answer JSON or an image, and never 404.
 */
export function routeMissing(res: Response): boolean {
  if (res.status === 404 || res.status === 405) return true;
  const type = res.headers.get("Content-Type") || "";
  return res.ok && type.includes("text/html");
}
