// Canvas colours from the ComfyUI theme, as Sigmas Curve does it: a canvas can't read CSS
// variables, so resolve --foreground and --input to RGB once and redraw when the theme changes.
type Rgb = [number, number, number];

const probe = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
let cache: { fg: Rgb; bg: Rgb } | null = null;

function toRgb(color: string): Rgb {
  probe.clearRect(0, 0, 1, 1);
  probe.fillStyle = "#000";
  probe.fillStyle = color;
  probe.fillRect(0, 0, 1, 1);
  const d = probe.getImageData(0, 0, 1, 1).data;
  return [d[0], d[1], d[2]];
}

function theme() {
  if (!cache) {
    const cs = getComputedStyle(document.documentElement);
    const v = (name: string, fallback: string) => cs.getPropertyValue(name).trim() || fallback;
    cache = { fg: toRgb(v("--foreground", "#efefef")), bg: toRgb(v("--input", "#111318")) };
  }
  return cache;
}

export const themeFg = (a: number) => `rgba(${theme().fg},${a})`;
export const themeBg = (a: number) => `rgba(${theme().bg},${a})`;

const listeners = new Set<() => void>();
let observer: MutationObserver | null = null;

/** Calls `fn` after a palette change. Returns the unsubscribe. */
export function onThemeChange(fn: () => void): () => void {
  listeners.add(fn);
  if (!observer) {
    observer = new MutationObserver(() => { cache = null; listeners.forEach((f) => f()); });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
    observer.observe(document.head, { childList: true, subtree: true, characterData: true });
  }
  return () => { listeners.delete(fn); };
}
