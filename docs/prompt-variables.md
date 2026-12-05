# 😺NKD Prompt Variables

<img src="img/NKDPromptVariables.png" alt="😺NKD Prompt Variables" align="left" width="30%">

Builds a multiprompt with two nodes. Write your prompt and drop variable chips
into it; each chip is filled by whatever text arrives on its input socket.

- Sockets grow as you connect, renamed sockets rename their chips, and chips drag
  around the text.
- Wire a list into a variable, from [😺NKD String Split](string-split.md) for
  instance, and the prompt resolves once per item.
- Shift-click a chip, or use `Randomize All`, to make that variable pick a random
  item instead, seeded so it stays reproducible.

The node shows the resolved prompt(s) on itself.

https://github.com/user-attachments/assets/ce3f916a-3a41-4848-be44-9636dc7477bb

## Saved variables

Colours, style fragments or test prompts you keep reaching for can live in a
library of your own instead of a socket. The library is shared by every workflow.

- `Saved` opens the library. `+ New` adds an entry, and if you had text selected
  in the prompt it becomes the value.
- Click a name to rename it. Letters in any language, numbers, `-` and `_` are
  kept, and spaces become `_`.
- Each line of a value is one item, so a palette or a set of test prompts behaves
  like a wired list: one prompt per line, or shift-click the chip to pick one at
  random.
- Type `@` to insert a saved variable alongside the wired ones, or use `Insert` in
  the library. Saved chips are purple.
- The node keeps its own copy of every saved variable it uses, so a shared
  workflow still runs for someone who doesn't have your library. Editing an entry
  from this node's panel updates this node. Other nodes keep their copy until you
  insert the variable again.

## Model syntax

Every model has its own way to point at a reference: `<Picture 1>` in MiniMax H3,
`Picture 1` in Qwen Image Edit, `<image1>` in Qwen Image 2.1, `@Image1` in the API
nodes. Pick the model in the dropdown next to `Saved` and its references light up
in the prompt.

| Option | Highlights |
|---|---|
| Qwen Image Edit (2509 / 2511) | `Picture 1`–`Picture 3` |
| Qwen Image 2.1 | `<image1>`–`<image16>` |
| MiniMax H3 | `<Picture n>`, `<Video n>`, `<Audio n>`, `<Subject n>`, the dialogue `<d>[English] …</d>` with tags such as `<pause>`, `<laughs>` or `<whisper>…</whisper>` inside it, and the section headings of a structured prompt (`subject_definitions:`, `summary:`, `retention_analysis:`, `detailed_description:`, `overall_soundscape:`, `non_diegetic_music:`) at the start of a line |
| API nodes: MiniMax H3 / Ideogram | `@Image1`, `@Video1`, `@Audio1` |
| FLUX.2 / Klein | `image 1`, `image 2`… |
| FLUX 3 layout | `<ref_image_0>` (counts from 0) and the boxes `<obj_1>` |

- Type `<` to pick a reference from a menu. Letters choose the kind and digits the
  number, so `<pic2` gives `<Picture 2>` and `<vid` lists the videos. In the API
  nodes syntax the same tokens also show up in the `@` menu.
- In MiniMax H3, `<d` inserts a dialogue `<d>[English] </d>` and lists the main
  languages. Type to filter (`sp` for Spanish), then `Enter` or `Tab` puts the
  cursor on the spoken line. Typing right after the `[` of an existing dialogue
  brings the list back. MiniMax's guide only shows `[English]`; the others are
  plain language names. Inside a dialogue, `<` lists the tags instead, and `<whisper>…</whisper>`
  style tags go in as a pair with the cursor between them.
- A reference the model can't take, such as `<Video 4>` or `<image0>`, gets a red
  wavy underline. Hover it to see why.
- A dialogue `<d>` without its `</d>` is red too. `<i>`, `<whisper>` or
  `<humming>` left open inside a dialogue get a yellow underline.
- The dialogue tags other than `<scenetrans>` and `<cutoff>` come from the
  community, not from MiniMax's guide.
- It only colours the text: the prompt goes out exactly as you wrote it. The
  numbers follow the model's own count, which in Qwen 2.1 and MiniMax H3 skips
  inputs left empty.

<br clear="left">

---

[← All 😺NKD Basic Tools nodes](../README.md)
