/**
 * 😺NKD Mask Painter — 😺NKD Paint's canvas in mask mode (paint.ts does the editing).
 *
 * This file is only what the node adds on top: what execute() sends back (a layer it baked
 * from the upstream mask, uploaded from here; a clear; the fingerprints the next run
 * compares against; the upstream mask itself for the combined display), Reseed,
 * re-running on Clear, and the green node while it carries a mask.
 */
import { app as comfyApp } from "../../scripts/app.js";
import { viewUrl, type MediaRef } from "./mediaProbe";
import { greyToAlpha, setupPaintWidget } from "./paint";
import { loadImage, readable } from "./uiImages";

const NODE_NAME = "NKDMaskPainter";
const MASK_COLOR = "#1e3a1e", MASK_BG = "#0f1f0f";

function runNode(node: any) {
  // queueNodeIds only resolves on the root graph; inside a subgraph run the whole thing.
  if (node.graph === comfyApp.rootGraph) comfyApp.queuePrompt(0, 1, { queueNodeIds: [String(node.id)] });
  else comfyApp.queuePrompt(0, 1);
}

function setup(node: any) {
  const h = setupPaintWidget(node, {
    widget: "image", input: "images", subfolder: "nkd_masks", prefix: "nkd_mask_",
    title: "😺 Mask Painter", mask: true, onClear: () => runNode(node),
  });
  if (!h) return;
  const layerW = node.widgets.find((w: any) => w.name === "image");

  const reseed = document.createElement("button");
  reseed.title = "Copy the upstream mask into the canvas, on top of what you painted (undoable)";
  reseed.textContent = "Reseed";
  reseed.className = "nkd-pt-btn nkd-pt-txt";
  reseed.style.cssText = "color:var(--foreground,#efefef);border:0;border-radius:6px;" +
    "font:11px sans-serif;padding:0 7px;cursor:pointer;flex:0 0 auto;height:24px;";
  reseed.addEventListener("click", () => {
    const up = h.upstream();
    if (up) { h.L.paste(up); return; }
    comfyApp.extensionManager?.toast?.add?.({ severity: "info", summary: "NKD Mask Painter",
      detail: "Run the node once with a mask connected first.", life: 4000 });
  });
  h.row1.insertBefore(reseed, h.row1.querySelector("button[title='Clear the layer']"));

  const origExecuted = node.onExecuted;
  node.onExecuted = function (this: any, out: any) {
    origExecuted?.apply(this, arguments);
    // Fingerprints of this run's image and upstream mask: the next run compares against
    // them (on_image_change, Replace). On the node, so they travel with the workflow and
    // the server keeps nothing between runs.
    if (Array.isArray(out?.nkd_fp)) {
      node.properties ??= {};
      node.properties.nkd_image_fp = String(out.nkd_fp[0] ?? "");
      node.properties.nkd_upstream_fp = String(out.nkd_fp[1] ?? "");
    }
    const bake: MediaRef | undefined = out?.nkd_bake?.[0];
    // Not kept: forget the upstream fingerprint, so the next run bakes it again.
    if (bake) void h.adoptFile(bake).then((ok) => { if (!ok) node.properties.nkd_upstream_fp = ""; });
    else if (out?.nkd_clear) h.adopt("");
    const ref: MediaRef | undefined = out?.nkd_upstream?.[0];
    if (!ref) { h.setUpstream(null); return; }
    loadImage(`${viewUrl(ref)}&t=${Date.now()}`).then((img) => {
      if (readable(img)) h.setUpstream(greyToAlpha(img, img.naturalWidth, img.naturalHeight));
    }, () => { /* not shown */ });
  };

  const origBg = node.onDrawBackground;
  node.onDrawBackground = function (this: any, ...args: any[]) {
    origBg?.apply(this, args);
    if (layerW?.value) { node.color = MASK_COLOR; node.bgcolor = MASK_BG; }
    else if (node.color === MASK_COLOR) { delete node.color; delete node.bgcolor; }
  };
}

export function registerMaskPainter(): void {
  comfyApp.registerExtension({
    name: "NKD.BasicTools.MaskPainter",
    async beforeRegisterNodeDef(nodeType: any, nodeData: any) {
      if (nodeData.name !== NODE_NAME || nodeType.prototype.__nkdMaskPainterWrapped) return;
      nodeType.prototype.__nkdMaskPainterWrapped = true;
      const origCreated = nodeType.prototype.onNodeCreated;
      nodeType.prototype.onNodeCreated = function (this: any) {
        const r = origCreated?.apply(this, arguments);
        setup(this);
        return r;
      };
    },
  });
}
