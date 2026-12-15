/**
 * Editor backdrops that arrive in a node's `ui` output.
 *
 * A node writes a few small images to ComfyUI's temp folder and names them in its
 * `ui` dict under its own key (`nkd_cw_source`, `nkd_mg_bg`, ...). ComfyUI sends
 * that dict in the `executed` event, sends it again when the node is served from
 * cache, and keeps it in the history; a hosted server (Comfy Cloud) uploads and
 * serves every file in it. So unlike a websocket push plus a pack route, this
 * works on any server, and a plain re-run brings the frame back after a reload.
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

/** Decoded and readable with getImageData: `crossOrigin` because a hosted server may
 *  answer /view with a redirect to its storage. */
export function loadUiImage(f: UiFile): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.crossOrigin = "anonymous";
    im.onload = () => resolve(im);
    im.onerror = () => reject(new Error(`could not load ${f.filename}`));
    im.src = uiFileUrl(f);
  });
}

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
