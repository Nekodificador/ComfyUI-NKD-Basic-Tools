/** Self-check for the per-model prompt syntax: npm run test:syntax */
import { completions, findRefs, inDialogue, languageCompletions, profileById } from "../src/promptSyntax";

function ok(cond: boolean, msg: string): void {
  if (!cond) throw new Error(msg);
}

const kinds = (id: string, text: string) =>
  findRefs(text, profileById(id)).map((m) => `${text.slice(m.start, m.end)}:${m.kind}`);

const eq = (a: string[], b: string[], msg: string) => ok(JSON.stringify(a) === JSON.stringify(b), `${msg}\n  got  ${JSON.stringify(a)}\n  want ${JSON.stringify(b)}`);

eq(kinds("none", "<Picture 1> image 1"), [], "None highlights nothing");

eq(kinds("qwen-edit", "Put Picture 1 on Picture 4, not Picture 12x"),
  ["Picture 1:picture", "Picture 4:bad"], "Qwen Edit: max 3, no partial numbers");

eq(kinds("qwen-21", "<image1> and <image0> and <image17>"),
  ["<image1>:picture", "<image0>:bad", "<image17>:bad"], "Qwen 2.1: from 1, up to 16");

eq(kinds("minimax-h3", "<Subject 1> is in <Picture 12>, voice <Audio 7>, clip <Video 2>"),
  ["<Subject 1>:subject", "<Picture 12>:picture", "<Audio 7>:bad", "<Video 2>:video"],
  "MiniMax local: Picture unbounded, Audio up to 6");

eq(kinds("partner-at", "@image1 with @Video2 but mail@Image1 and @Image10"),
  ["@image1:picture", "@Video2:video", "@Image10:bad"], "Partner: case-insensitive, not after a word, up to 9");

eq(kinds("flux2", "the cat from Image 2 in image 1, not myimage 1"),
  ["Image 2:picture", "image 1:picture"], "FLUX.2: plain words, whole word only");

eq(kinds("flux3", "In <ref_image_0>, move <obj_1>; <ref_image_10> is too far"),
  ["<ref_image_0>:picture", "<obj_1>:object", "<ref_image_10>:bad"], "FLUX 3: ref_image from 0, up to 10");

eq(kinds("minimax-h3", "(S1) says <d>[English] Okay. <pause> <whisper>Don't.</whisper> <smacks lips> <made up> <i>no</d> <pause>"),
  ["<d>:dialogue", "[English]:dialogue", "<pause>:tag", "<whisper>:tag", "</whisper>:tag",
    "<smacks lips>:tag", "<i>:warn", "</d>:dialogue"],
  "MiniMax dialogue: tags only inside <d>, unknown ignored, unclosed <i> warns");

eq(kinds("minimax-h3", "<d>[English] cut <|cutoff|></d> <d>never closed"),
  ["<d>:dialogue", "[English]:dialogue", "<|cutoff|>:tag", "</d>:dialogue", "<d>:bad"],
  "MiniMax dialogue: unclosed <d> is bad");

eq(kinds("minimax-h3", "<d>[English] left open <d>[English] Hi.</d>"),
  ["<d>:bad", "<d>:dialogue", "[English]:dialogue", "</d>:dialogue"],
  "MiniMax dialogue: an open <d> doesn't borrow the next one's </d>");

ok(findRefs("<Picture 2>", profileById("minimax-h3"))[0].note === "Picture 2", "tooltip names the token");
ok(findRefs("<Video 4>", profileById("minimax-h3"))[0].note === "MiniMax H3 takes up to 3 videos", "tooltip explains the range");

console.log("prompt syntax: all checks passed");

// --- completions ---
const texts = (id: string, q: string, d = false) => completions(profileById(id), q, d).map((c) => c.text);

eq(texts("minimax-h3", "pic2"), ["<Picture 2>"], "letters pick the token, digits the number");
ok(texts("minimax-h3", "vid").length === 3, "Video offers 1 to 3");
eq(texts("minimax-h3", "vid4"), [], "out-of-range numbers are not offered");
eq(texts("minimax-h3", "pic15"), ["<Picture 15>"], "unbounded Picture takes any typed number");
eq(texts("minimax-h3", "d"), ["<d>[English] </d>"], "outside a dialogue, d offers one");
eq(texts("minimax-h3", "wh", true), ["<whisper></whisper>"], "inside a dialogue, paired tags insert both ends");
eq(texts("minimax-h3", "long", true), ["<long pause>"], "multi-word tags match without the space");
eq(texts("flux3", "ref0"), ["<ref_image_0>"], "FLUX 3 counts ref_image from 0");
eq(texts("partner-at", "image3"), ["@Image3"], "partner tokens");
eq(texts("flux2", "2"), ["image 2"], "digits alone are enough");
eq(texts("none", ""), [], "None offers nothing");
const dlg = completions(profileById("minimax-h3"), "d")[0];
ok(dlg.text.slice(dlg.caret, dlg.select) === "English", "the dialogue's language comes selected");
ok(completions(profileById("minimax-h3"), "wh", true)[0].caret === "<whisper>".length, "caret lands between paired tags");
ok(inDialogue("<d>[English] hi ", 16) && !inDialogue("<d>hi</d> ", 10), "inDialogue");

console.log("completions: all checks passed");
eq(languageCompletions("sp").map((c) => c.text), ["Spanish] "], "languages filter by prefix");
ok(languageCompletions("")[0].label === "English" && languageCompletions("").length > 5, "all languages, English first");
console.log("languages: all checks passed");
eq(kinds("minimax-h3", "subject_definitions:\n<Subject 1> is me.\n  summary : a walk\nno summary: here"),
  ["subject_definitions::section", "<Subject 1>:subject", "summary ::section"],
  "MiniMax sections: only at the start of a line");
console.log("sections: all checks passed");
