/**
 * Editor backdrops that arrive in a node's `ui` output.
 *
 * A node writes a few small images to ComfyUI's temp folder and names them in its
 * `ui` dict under its own key (`nkd_cw_source`, `nkd_mg_bg`, ...). ComfyUI sends
 * that dict in the `executed` event, sends it again when the node is served from
 * cache, and keeps it in the history; a hosted server (Comfy Cloud) uploads and
 * serves every file in it. So unlike a websocket push plus a pack route, this
 * works on any server, and a plain re-run brings the frame back after a reload.
 *
 * Most editors share three keys: `nkd_src` (the frame the node ran on), `nkd_src_mask`
 * and `nkd_src_size` (its full [width, height]; the file may be smaller).
 */
import { app as comfyApp } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

export type UiFile = { filename: string; subfolder?: string; type?: string };

export function uiFileUrl(f: UiFile): string {
  const q = new URLSearchParams({
    filename: f.filename, type: f.type || "temp", subfolder: f.subfolder || "",
  });
  return (api as any).apiURL ? (api as any).apiURL(`/view?${q}`) : `/view?${q}`;
}

/** The first file of `output[key]`, if that key holds one. */
export function uiFile(output: any, key: string): UiFile | null {
  const f = output?.[key]?.[0];
  return f && typeof f.filename === "string" ? f : null;
}

// Images that only loaded without CORS: fine to show, but a canvas they are drawn on can
// no longer be read (getImageData, toBlob, a WebGL upload).
const locked = new WeakSet<object>();
export const readable = (im: object) => !locked.has(im);

/** Load an image so its pixels can be read: `crossOrigin` because a hosted server may answer
 *  /view with a redirect to its storage. If the storage doesn't allow that, load it plain, to
 *  at least show it; `readable` tells the two apart. */
export function loadImage(url: string, im = new Image()): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    im.crossOrigin = "anonymous";
    im.onload = () => resolve(im);
    im.onerror = () => {
      if (locked.has(im)) { reject(new Error(`could not load ${url}`)); return; }
      locked.add(im);
      im.crossOrigin = null;
      im.src = url;
    };
    im.src = url;
  });
}

export const loadUiImage = (f: UiFile) => loadImage(uiFileUrl(f));

/** Pixels exactly as stored (no colour management), for data packed into an image. */
export async function uiImagePixels(f: UiFile): Promise<ImageData> {
  let src: CanvasImageSource;
  try {
    const blob = await (await fetch(uiFileUrl(f), { credentials: "include" })).blob();
    src = await createImageBitmap(blob, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  } catch {
    src = await loadUiImage(f);
  }
  const w = (src as any).width, h = (src as any).height;
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(src, 0, 0);
  return ctx.getImageData(0, 0, w, h);
}

/** Cut a strip of `n` equal frames laid side by side into one canvas each. */
export function sliceStrip(im: HTMLImageElement, n: number): HTMLCanvasElement[] {
  const tw = Math.round(im.naturalWidth / Math.max(1, n));
  const th = im.naturalHeight;
  return Array.from({ length: Math.max(1, n) }, (_, i) => {
    const c = document.createElement("canvas");
    c.width = tw; c.height = th;
    c.getContext("2d")!.drawImage(im, i * tw, 0, tw, th, 0, 0, tw, th);
    return c;
  });
}

/** What the node produced on its last run, as the frontend still holds it (it keeps
 *  outputs across a reload of the same workflow in recent versions). */
export function lastOutput(node: any): any {
  const outs = (comfyApp as any).nodeOutputs;
  return outs?.[String(node.id)] ?? outs?.[node.id] ?? null;
}

/** `use` gets the node's `ui` after every run, and once on load if the page still has the
 *  last run's. Call from onNodeCreated. */
export function onOutput(node: any, use: (output: any) => void): void {
  const origExecuted = node.onExecuted;
  node.onExecuted = function (this: any, output: any) {
    origExecuted?.apply(this, arguments);
    if (output) use(output);
  };
  // Deferred: the node has no id until it is in the graph.
  setTimeout(() => { const last = lastOutput(node); if (last) use(last); }, 0);
}

/** The frame the node ran on (`nkd_src`), decoded, with its full size. */
export function onSourceFrame(node: any,
                              use: (im: HTMLImageElement, fullW: number, fullH: number, output: any) => void): void {
  let seq = 0;
  onOutput(node, async (output) => {
    const f = uiFile(output, "nkd_src");
    if (!f) return;
    const mine = ++seq;
    try {
      const im = await loadUiImage(f);
      const [w, h] = output.nkd_src_size ?? [];
      if (mine === seq) use(im, w || im.naturalWidth, h || im.naturalHeight, output);
    } catch { /* no backdrop */ }
  });
}

/** The same as bytes, for the previews that compute on it: RGB, and the mask as one byte
 *  per pixel when the node had one. */
export function onSourcePixels(node: any, use: (rgb: Uint8Array, w: number, h: number,
                                                mask: Uint8Array | null, fullW: number, fullH: number) => void): void {
  let seq = 0;
  const bytes = (d: ImageData, n: number) => {
    const out = new Uint8Array(d.width * d.height * n);
    for (let i = 0, j = 0; i < d.data.length; i += 4) for (let c = 0; c < n; c++) out[j++] = d.data[i + c];
    return out;
  };
  onOutput(node, async (output) => {
    const f = uiFile(output, "nkd_src"), m = uiFile(output, "nkd_src_mask");
    if (!f) return;
    const mine = ++seq;
    try {
      const [px, mask] = await Promise.all([uiImagePixels(f), m ? uiImagePixels(m) : null]);
      const [w, h] = output.nkd_src_size ?? [px.width, px.height];
      if (mine === seq) use(bytes(px, 3), px.width, px.height, mask && bytes(mask, 1), w, h);
    } catch { /* not readable here: the preview keeps asking for a run */ }
  });
}
