/** Per-model prompt syntax for NKD Prompt Variables: which reference tokens each
 *  model's prompt uses, so the editor can highlight and complete them. */

export type Kind = "picture" | "video" | "audio" | "subject" | "object" | "dialogue" | "tag" | "section" | "bad" | "warn";

export interface RefDef {
  template: string; // "<Picture {n}>" — {n} is the number
  kind: Kind;
  one: string;      // tooltip name: "Picture"
  noun: string;     // for messages: "pictures"
  base: 0 | 1;
  max?: number;     // how many the model takes; none = no upper check
}

export interface Profile {
  id: string;
  label: string;
  refs: RefDef[];
  ignoreCase?: boolean;
  dialogue?: boolean; // MiniMax <d>…</d> with its inline tags
  sections?: string[]; // structured-prompt headings, "name:" at the start of a line
}

export interface Match {
  start: number;
  end: number;
  kind: Kind;
  note: string;
}

export const PROFILES: Profile[] = [
  { id: "none", label: "None", refs: [] },
  {
    id: "qwen-edit", label: "Qwen Image Edit (2509 / 2511)",
    refs: [{ template: "Picture {n}", kind: "picture", one: "Picture", noun: "pictures", base: 1, max: 3 }],
  },
  {
    id: "qwen-21", label: "Qwen Image 2.1",
    refs: [{ template: "<image{n}>", kind: "picture", one: "Image", noun: "images", base: 1, max: 16 }],
  },
  {
    // Picture has no max: Reference to Video takes 9, the image nodes up to 100.
    id: "minimax-h3", label: "MiniMax H3", dialogue: true,
    // The structured prompt of MiniMax's guide, in its order.
    sections: ["subject_definitions", "summary", "retention_analysis", "detailed_description",
      "overall_soundscape", "non_diegetic_music"],
    refs: [
      { template: "<Picture {n}>", kind: "picture", one: "Picture", noun: "pictures", base: 1 },
      { template: "<Video {n}>", kind: "video", one: "Video", noun: "videos", base: 1, max: 3 },
      // 3 standalone clips + 3 video soundtracks share the <Audio n> count.
      { template: "<Audio {n}>", kind: "audio", one: "Audio", noun: "audio clips", base: 1, max: 6 },
      { template: "<Subject {n}>", kind: "subject", one: "Subject", noun: "subjects", base: 1 },
    ],
  },
  {
    // ComfyUI's partner nodes rewrite @Image1 to "Image 1" before sending.
    id: "partner-at", label: "API nodes: MiniMax H3 / Ideogram (@Image1)", ignoreCase: true,
    refs: [
      { template: "@Image{n}", kind: "picture", one: "Image", noun: "images", base: 1, max: 9 },
      { template: "@Video{n}", kind: "video", one: "Video", noun: "videos", base: 1, max: 3 },
      { template: "@Audio{n}", kind: "audio", one: "Audio", noun: "audio clips", base: 1, max: 3 },
    ],
  },
  {
    id: "flux2", label: "FLUX.2 / Klein", ignoreCase: true,
    refs: [{ template: "image {n}", kind: "picture", one: "Reference image", noun: "reference images", base: 1, max: 10 }],
  },
  {
    id: "flux3", label: "FLUX 3 layout",
    refs: [
      { template: "<ref_image_{n}>", kind: "picture", one: "Reference image", noun: "reference images", base: 0, max: 10 },
      { template: "<obj_{n}>", kind: "object", one: "Box", noun: "boxes", base: 1 },
    ],
  },
];

// MiniMax H3 dialogue. Official: <d>[Language] …</d>, <scenetrans>, <cutoff> (the
// ComfyUI tokenizer also knows <|cutoff|>). The rest come from the community.
const OFFICIAL_TAGS = new Set(["scenetrans", "cutoff", "|cutoff|"]);
const SINGLE_TAGS = new Set([
  "pause", "long pause", "breath", "inhale", "exhale", "catches breath", "deep breath",
  "laughs", "chuckle", "sighs", "uh", "stutter", "gasp", "coughs", "clears throat",
  "sniff", "pant", "pants", "softer", "mhm", "phew",
]);
// Paired tags; smacks lips is valid unclosed (it then lands at the end of the line).
const PAIRED_TAGS = new Set(["i", "whisper", "humming", "smacks lips"]);
const OPTIONAL_CLOSE = new Set(["smacks lips"]);

export function profileById(id: string | undefined): Profile {
  return PROFILES.find((p) => p.id === id) ?? PROFILES[0];
}

function refRegex(def: RefDef, ignoreCase: boolean): RegExp {
  const [pre, post] = def.template.split("{n}").map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  // Bare words ("image 1", "@Image1") must not sit inside a longer word or number.
  const lead = /^\w/.test(def.template) ? "(?<![\\w@])" : def.template.startsWith("@") ? "(?<!\\w)" : "";
  const tail = post ? "" : "(?!\\w)";
  return new RegExp(`${lead}${pre}(\\d+)${post}${tail}`, ignoreCase ? "gi" : "g");
}

function rangeNote(def: RefDef, n: number, label: string): string | null {
  if (n < def.base) return `${label} counts ${def.noun} from ${def.base}`;
  if (def.max !== undefined && n > def.max - 1 + def.base) return `${label} takes up to ${def.max} ${def.noun}`;
  return null;
}

function findDialogue(text: string, out: Match[]) {
  const open = /<d>/g;
  for (let m = open.exec(text); m; m = open.exec(text)) {
    const close = text.indexOf("</d>", m.index + 3);
    const reopen = text.indexOf("<d>", m.index + 3);
    if (close === -1 || (reopen !== -1 && reopen < close)) {
      out.push({ start: m.index, end: m.index + 3, kind: "bad", note: "Dialogue is missing its </d>" });
      continue;
    }
    out.push({ start: m.index, end: m.index + 3, kind: "dialogue", note: "Dialogue" });
    const lang = /^\[[^\]\n]{1,24}\]/.exec(text.slice(m.index + 3, close));
    if (lang) out.push({ start: m.index + 3, end: m.index + 3 + lang[0].length, kind: "dialogue", note: "Spoken language" });
    const inner = text.slice(0, close);
    const tag = /<(\/?)(\|cutoff\||[a-z]+(?: [a-z]+)?)>/g;
    tag.lastIndex = m.index + 3;
    for (let t = tag.exec(inner); t; t = tag.exec(inner)) {
      const [whole, slash, name] = t;
      const at = { start: t.index, end: t.index + whole.length };
      if (!slash && OFFICIAL_TAGS.has(name)) {
        out.push({ ...at, kind: "tag", note: "MiniMax dialogue tag" });
      } else if (!slash && SINGLE_TAGS.has(name)) {
        out.push({ ...at, kind: "tag", note: "Community tag" });
      } else if (PAIRED_TAGS.has(name)) {
        const closed = slash || inner.includes(`</${name}>`, at.end) || OPTIONAL_CLOSE.has(name);
        out.push({ ...at, kind: closed ? "tag" : "warn", note: closed ? "Community tag" : `Closing </${name}> missing` });
      }
    }
    out.push({ start: close, end: close + 4, kind: "dialogue", note: "Dialogue" });
    open.lastIndex = close + 4;
  }
}

/** Every token of the profile in text, sorted by position. */
export function findRefs(text: string, profile: Profile): Match[] {
  const out: Match[] = [];
  for (const def of profile.refs) {
    for (const m of text.matchAll(refRegex(def, !!profile.ignoreCase))) {
      const bad = rangeNote(def, Number(m[1]), profile.label);
      out.push({
        start: m.index!, end: m.index! + m[0].length,
        kind: bad ? "bad" : def.kind,
        note: bad ?? `${def.one} ${m[1]}`,
      });
    }
  }
  if (profile.dialogue) findDialogue(text, out);
  if (profile.sections) {
    const re = new RegExp(`^[ \t]*(${profile.sections.join("|")})[ \t]*:`, "gm");
    for (const m of text.matchAll(re)) {
      const start = m.index! + m[0].indexOf(m[1]);
      out.push({ start, end: m.index! + m[0].length, kind: "section", note: "Structured prompt section" });
    }
  }
  return out.sort((a, b) => a.start - b.start);
}

export interface Completion {
  label: string; // shown in the menu
  text: string;  // inserted in place of the trigger and what was typed after it
  caret: number; // caret position inside text after inserting
  select?: number; // when set, text from caret to here is left selected, ready to overwrite
  kind: Kind;
}

const letters = (s: string) => s.toLowerCase().replace(/[^a-z]/g, "");

/** True when pos sits inside a MiniMax <d>…</d> that is still open there. */
export function inDialogue(text: string, pos: number): boolean {
  const before = text.slice(0, pos);
  return before.lastIndexOf("<d>") > before.lastIndexOf("</d>");
}

/** Menu items for what was typed after the trigger (`<` or `@`): "pic2" → <Picture 2>.
 *  Letters pick the token, digits pick the number. */
export function completions(profile: Profile, query: string, dialogue = false): Completion[] {
  const m = /^([A-Za-z_ |]*?)\s*(\d*)$/.exec(query);
  if (!m) return [];
  const word = letters(m[1]);
  const num = m[2] === "" ? null : Number(m[2]);
  const out: Completion[] = [];
  if (profile.dialogue && num === null) {
    if (dialogue) {
      const tag = (name: string, paired: boolean): Completion => {
        const open = `<${name}>`;
        return { label: paired ? `${open}…</${name}>` : open, text: paired ? `${open}</${name}>` : open, caret: open.length, kind: "tag" };
      };
      for (const t of [...PAIRED_TAGS]) if (letters(t).startsWith(word)) out.push(tag(t, true));
      for (const t of [...OFFICIAL_TAGS, ...SINGLE_TAGS]) {
        if (t !== "|cutoff|" && letters(t).startsWith(word)) out.push(tag(t, false));
      }
    } else if ("dialogue".startsWith(word) || "d".startsWith(word)) {
      out.push({ label: "<d>[English] …</d>  dialogue", text: "<d>[English] </d>", caret: 4, select: 11, kind: "dialogue" });
    }
  }
  for (const def of profile.refs) {
    if (!letters(def.template.replace("{n}", "")).startsWith(word)) continue;
    const last = def.base + Math.min(def.max ?? 9, 9) - 1;
    const nums = num === null ? Array.from({ length: last - def.base + 1 }, (_, i) => def.base + i) : [num];
    for (const n of nums) {
      if (n < def.base || (def.max !== undefined && n > def.max - 1 + def.base)) continue;
      const text = def.template.replace("{n}", String(n));
      out.push({ label: text, text, caret: text.length, kind: def.kind });
    }
  }
  return out;
}

// Main spoken languages for MiniMax's <d>[Language]; its guide itself only shows [English].
export const LANGUAGES = [
  "English", "Chinese", "Spanish", "Japanese", "Korean", "French",
  "German", "Portuguese", "Italian", "Russian", "Arabic", "Hindi",
];

/** Languages starting with query; each inserts "Name] " so the caret lands on the line. */
export function languageCompletions(query: string): Completion[] {
  const q = query.toLowerCase();
  return LANGUAGES.filter((l) => l.toLowerCase().startsWith(q))
    .map((l) => ({ label: l, text: `${l}] `, caret: l.length + 2, kind: "dialogue" as Kind }));
}
