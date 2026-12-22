/**
 * Did a request hit one of this pack's local-only routes, or nothing at all?
 *
 * Those routes are registered only on a server you run yourself (local_routes_enabled in
 * helpers.py). Where they are missing the answer is a 404, a 405 (ComfyUI's catch-all
 * static route takes every GET path, so a POST to a missing route is "method not allowed"),
 * a 401, 403 or 501 from a gateway that only lets its own API through, or, behind a hosted
 * front end, the app's own HTML page with a 200. The routes themselves always answer JSON or
 * an image; the only one of these they send is a 403 to another site's page, which has to do
 * without them too.
 */
export function routeMissing(res: Response): boolean {
  if ([401, 403, 404, 405, 501].includes(res.status)) return true;
  const type = res.headers.get("Content-Type") || "";
  return res.ok && type.includes("text/html");
}
