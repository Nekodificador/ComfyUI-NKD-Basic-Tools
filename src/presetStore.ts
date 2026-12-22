/**
 * User presets in ComfyUI's own per-user file store (`/userdata/<file>`).
 *
 * Every ComfyUI server has that store, hosted ones (Comfy Cloud) included, and it
 * is per user on a shared server, so the pack keeps no files or routes of its own
 * for presets. Older versions did: on a local server the pack still answers
 * `legacyRoute` with what they saved, and the first read here moves it across.
 */
import { api } from "../../scripts/api.js";

export type Named = { name: string };

export const PRESET_NAME_RE = /^[\w \-().]{1,64}$/;

// Legacy routes already asked this session: one look is enough (on a hosted server the
// answer is always "no such route").
const legacyAsked = new Set<string>();

export function presetStore<T extends Named>(file: string, legacyRoute: string,
                                             clean: (p: any) => T | null) {
  const url = `/userdata/${encodeURIComponent(file)}`;
  const tidy = (list: any): T[] =>
    Array.isArray(list) ? list.map(clean).filter((p): p is T => !!p) : [];

  async function write(list: T[]): Promise<void> {
    const res = await api.fetchApi(`${url}?overwrite=true`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(list, null, 2),
    });
    if (!res.ok) throw new Error(res.statusText || String(res.status));
  }

  async function list(): Promise<T[]> {
    const res = await api.fetchApi(url, { cache: "no-store" });
    if (res.ok) return tidy(await res.json().catch(() => []));
    if (res.status !== 404 || legacyAsked.has(legacyRoute)) return [];
    legacyAsked.add(legacyRoute);
    // Nothing stored yet: bring over what an older version saved, if anything.
    try {
      const old = await api.fetchApi(legacyRoute, { cache: "no-store" });
      if (!old.ok) return [];
      const found = tidy((await old.json())?.user);
      if (found.length) await write(found);
      return found;
    } catch {
      return [];
    }
  }

  /** Add or replace (names compare case-insensitively). */
  async function save(preset: T): Promise<void> {
    const all = await list();
    const i = all.findIndex((p) => p.name.toLowerCase() === preset.name.toLowerCase());
    if (i >= 0) all[i] = preset; else all.push(preset);
    await write(all);
  }

  async function remove(name: string): Promise<void> {
    const all = await list();
    await write(all.filter((p) => p.name.toLowerCase() !== name.toLowerCase()));
  }

  return { list, save, remove };
}
