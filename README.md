# YOU FOUND IT! GOOD JOB! I need to clean up this README, and some testing before release. Feel free to try it out!

# Z-Arc Standard Edition

A companion who lives on your computer. She talks with you by voice and by text, hears your actual voice,
sees what you show her, remembers your conversations in her own words, and has a body on screen if you
give her one (a VRoid model). Everything runs here: her brain, her voice, her hearing, her memories. Nothing
is sent anywhere, and Z-Arc itself never goes online (only the installer and setup's download do).

Z-Arc grew out of Z-Waif. Where it came from, and why it works the way it does, is in **HISTORY.md**.

## What you need

- **Windows 10 or 11**, 64-bit.
- **A graphics card with 6 GB or more** (NVIDIA, AMD or Intel; handhelds and laptops with Intel Arc or AMD
  graphics work too). Setup measures yours and suggests a brain that fits. Without one she still runs, on the
  processor, just slowly.
- **16 GB of RAM** or more is comfortable.
- **About 20 GB of disk** for her brain, voice and hearing.
- **Python 3.12** (python.org; tick "Add python.exe to PATH"). Her voice needs 3.10 to 3.12.
- Edge or Chrome for her window (Edge comes with Windows).

## License

Z-Arc is **source-available** under the **PolyForm Shield License 1.0.0** (LICENSE.md). In short, and the license
itself is what counts:

- **You can** use Z-Arc for anything, including making money with it (streaming with your companion, using it
  at work), change it, and share it, with the license and its copyright notice included.
- **You can't** sell Z-Arc or a version of it, or use it to make anything that competes with it or with
  Redcane's AI chatbot, companion and assistant software.

Z-Arc is made and maintained by Redcane (SugarcaneDefender). It doesn't take code contributions: fork it and
make it yours under the license, and the main Z-Arc stays here.

Z-Arc uses other people's work under their own licenses: three.js and three-vrm (MIT, included in
`zarc\ui\static\lib` with their license files), and, downloaded by install.bat and setup: llama.cpp (MIT),
Kokoro (Apache 2.0), Whisper for OpenVINO and Silero VAD (MIT), and the brain you choose, under the license
shown on its Hugging Face page.

## Your responsibility

Z-Arc is provided "as is", without warranty of any kind. You are responsible for how you use it: the models you
choose (some are uncensored), what you write, and anything you create, share or act on. AI can be wrong or say
inappropriate things; don't rely on it for medical, legal, financial, mental-health or emergency help. Z-Arc is for
adults (18+, or the age of majority where you live). The authors and contributors are not liable for any damages
or claims arising from its use, to the fullest extent the law allows. Setup asks you to accept this before
anything else.

## Getting started

1. **install.bat**: sets up Python's packages, llama.cpp (the program that runs her brain), her hearing
   (Whisper) and her voice (Kokoro), each built for your graphics card (see **Your graphics card** below).
   Everything it installs is tested before it's trusted; anything that can't use your card falls back to a
   version that works without it.
2. **launch.bat**: the first time, **setup** opens in its own window:
   - **Names:** hers, and yours (what she calls you). **Her, Him or Them**: your companion's pronouns, used
     in her card (`{pronouns}`) and in all of Z-Arc's own wording. (This README says "she" throughout; Z-Arc
     itself follows your choice.) And a **voice**, which follows that choice until you pick one yourself:
     **Listen** plays each one. Kokoro's American and British voices, plus Japanese and Mandarin ones (those
     speak English with their own accent).
   - **Her brain:** six Gemma 4 models, with a bar for each showing how much of your graphics memory it
     would take (her brain, her eyes and ears, her context, and working room). Keep it under the white
     line (70%) so everything else has room too. Setup suggests one for your card and downloads it.
   - **System prompt:** who she is and how she talks, with the names already filled in. The starter works as it
     is; change it freely. Around 1,000 tokens is ideal: everything here takes room from her working memory.
   - **History** (optional): bring your companion over from another app. Add files as many times as you like,
     choose what to bring, then Import; anything already imported is skipped.
     - **Z-Waif:** ChatLog files, LiveLog.json, LiveSummaryLog.json.
     - **Character.AI:** message.json and character.json from your data export, or a chat saved by an exporter.
       The official export doesn't say who wrote each message, so its chats are read as taking turns from the
       character's greeting: tick the chats with your companion, and Flip any that started with you.
     - **SillyTavern** and apps that export to it (JanitorAI and others): chat .jsonl files.
     - Character cards aren't brought over: the system prompt (step 3) is where your companion's personality goes.
     - **Kindroid** (the .jsonl from Export data) and **anything else** saved as .json or .jsonl: Z-Arc finds the
       messages, and asks which speaker is your companion when it can't tell.
     A different brain and a new program take some getting used to, for both of you: if something feels off,
     adjust it bit by bit.
   - **Start.**
3. Talk to her. Her window opens with her chat, her buttons and a box to type in; the mic is Right Ctrl
   (or the mic button). The **book** button opens her book: her card, memories, lorebook, faces, closet,
   motions and settings.

Coming from **Z-Waif**? Drag your whole Z-Waif folder onto **import_zwaif.bat** (or menu [2]): her history
and summaries come along, in order.

Change any of setup later: the menu's **[4] Setup** (type `/back` in the chat to reach the menu). Her card is
also in her book (**Card** tab: Her view shows it the way she gets it; **Fresh start** saves it and has her
start on it at once; old versions are kept in `data\backups\persona`).

## Who's talking

Settings -> **Your name** is what she calls you (her persona's `{user}`, her memories, your messages).
Settings -> **Who's talking** decides whose name goes on what's said at the mic and typed in the interface,
both for her ("Sam says to you: ...") and in the chat:

- **You**: your name.
- **Someone else**: the name typed below it, e.g. a friend using the mic.
- **No names**: she hears "You hear: ..." with no name, the log marks the message `unnamed`, and the chat shows no
  names at all (only how it came, voice or overheard, and when).

Messages already in her log keep the name they were said under. Discord messages always carry their sender's
name.

## Roaming temperatures

Each of her replies draws a sampling tier at random (the operating system's own randomness):

| Tier | Odds | temperature | min_p | top_k | top_p |
|---|---|---|---|---|---|
| Temperate | 90% | 1.0 | 0.07 | 48 | 1.0 (off) |
| Tempered | 8% | 1.2 | 0.05 | 64 | 1.0 |
| Blazing | 2% | 1.5 | 0.03 | 72 | 1.0 |

The whole reply uses its tier; her memories and tidy-ups keep the plain `sampling` settings. The Info tab
shows each reply's tier. Edit the tiers in config\config.json under `"roam"` (any llama.cpp sampling key works
in a tier). Note: llama.cpp applies min_p *before* temperature, so a hotter tier needs a lower min_p to open
up; raising both cancels out. Settings -> **Roaming temperatures** turns it off.

Settings -> **When she's stuck in \*asterisks\***: when several replies in a row are mostly narration,
**Soft reset** (a memory of the stretch, then a fresh start), **Heat up** (her next 3 replies Blazing, to
break out; `roam.heat_replies`, `roam.heat_tier`) or **Nothing**.

## Your graphics card

install.bat looks at what this computer has and installs to match:

| | Her brain (llama.cpp) | Her voice (Kokoro, PyTorch) |
|---|---|---|
| **NVIDIA** | the CUDA build, with NVIDIA's runtime: CUDA 13 on an RTX 20-series or newer with driver 580+, CUDA 12 otherwise. Vulkan is installed beside it as a fallback. | PyTorch for CUDA (12.8 for RTX 20-series and newer, 12.6 for older cards) |
| **AMD** | the Vulkan build: needs only the normal Adrenalin driver, and is as quick as ROCm for this on Windows | PyTorch for ROCm (AMD's Windows release) on a Radeon RX 7700 or newer, RX 9000, PRO W7000 / AI PRO or Ryzen AI Max, with Python 3.12 and a recent Adrenalin driver; otherwise the CPU |
| **Intel** | the Vulkan build (Arc, and Arc graphics in laptops and handhelds) | the CPU |
| **No graphics card** | the Vulkan build, running on the processor (slow) | the CPU |

Each one is tested after installing: llama.cpp has to find your card, PyTorch has to reach it. If not (an old
driver, say), Z-Arc uses the version that runs without it, and says so. Her voice checks again every time it
starts, so a driver update can't leave her silent; the console shows "on the graphics card" or "on the CPU"
when her voice is ready. Her hearing (Whisper on OpenVINO) uses an Intel NPU if there is one, otherwise the
CPU, on any computer.

The GPU builds of PyTorch are big downloads (1 to 4 GB), once. Updating your graphics driver and running
install.bat again is the first thing to try if something says it fell back. To choose for yourself:
`install_backends` in config.json (e.g. `["vulkan", "rocm"]` to try AMD's ROCm build of llama.cpp too; it
also needs AMD's HIP SDK), and `speech.device` (`"cpu"` keeps her voice off the graphics card).

## Her brain

She thinks with one Gemma 4 model, picked in setup. All six use the same prompt format and tokenizer, so her
card, memories, history, cues and everything else carry over if you switch.

| | Download | On the graphics card* | Feel |
|---|---|---|---|
| **E4B 4-bit** | 6.0 GB | about 5.5 GB | small and quick; the lightest |
| **E4B 8-bit** | 9.0 GB | about 7.5 GB | the same, steadier and a little sharper |
| **E4B Uncensored 4-bit** (HauhauCS) | 6.4 GB | about 5.6 GB | uncensored, light |
| **E4B Uncensored 8-bit** (HauhauCS) | 9.1 GB | about 7.6 GB | uncensored, full quality |
| **12B Uncensored 4-bit** (Heretic, llmfan46) | 7.8 GB | about 10.8 GB | clearly smarter; on Google's quantization-aware 4-bit weights |
| **12B 8-bit** | 12.8 GB | about 16 GB | the smartest; needs a big card |

\* with a 16k context (12k for the 12B). The E4B keeps its per-layer tables (2 to 3 GB) in RAM, so it needs
much less graphics memory than its download.

**Uncensored** brains have had their refusals trained out. They're more free (fewer refusals; they follow
the conversation wherever it goes), and also a bit dumber: taking the refusals out costs some smarts and
steadiness. The others are Google's own.

**Context** is her working memory of the conversation: the bigger, the longer she goes between tidy-ups (when
she writes a memory and starts fresh). Setup picks the largest that fits; each brain's card has a picker.

**To switch:** the menu's **[4] Setup** → Her brain. It downloads the new one there (through the installer:
Z-Arc itself never goes online) and takes effect the next time Z-Arc starts. The old brain's files stay in
`models\` until you delete them. Everything is in config.json's `model` section, including `ctx_size` and
`extra_args` for llama-server (the 12B runs an 8-bit context cache).

If a brain won't load, run **repair.bat** for the newest llama.cpp; Z-Arc names the problem when it can tell.

## Her voice

**After updating to this build, run install.bat once.** Her voice runs in its own environment
(`venv-voice\`), because Kokoro needs Python 3.10, 3.11 or 3.12; if you only have 3.13, install
3.12 from python.org alongside it and run install.bat again. It installs PyTorch for the CPU and
Kokoro, and downloads Kokoro's model and preset voices once (about 330 MB, into `models\hf\`).
Without it, everything else works as before and the chat says why she's quiet.

- **Asterisk filter** (`/asterisks`, off by default): takes the `*` out of her replies the moment
  they arrive from the server, before anything shows, speaks, saves or re-reads them. `strip` (the
  default when you switch it on) removes just the `*` characters, so "*smiles* hi" becomes "smiles hi"
  and all of it is spoken; `/asterisks drop` removes the words between them too ("hi"; single-word
  emphasis goes with it). `conversation.asterisk_filter`: "off", "strip" or "drop". Her log keeps
  what came through the filter; nothing already saved is changed. The filter also covers the
  memories (summaries) she writes at a rebake or reset, from now on; old ones stay as written.
  **Pair allowance:** `/asterisks 4` lets her first 4 asterisk pairs in each reply through as she
  wrote them and filters only the ones after that (`/asterisks drop 2` works too; `/asterisks 0`
  filters them all again). Kept in `conversation.asterisk_keep` (default 0).
- **What's spoken:** everything she writes, except text in `*asterisks*` (her narration and
  thoughts) and in `[square brackets]` (tags she makes up for herself, like `[laugh]` or
  `[excited]`). One exception: a single word in asterisks inside a sentence ("that's *so* cool") is
  emphasis, so it's spoken and shown **bold**. A lone action word (`*smiles*`, `*nods*`) or anything
  longer stays narration. Right after a colon, asterisks are spoken whatever their length ("here's
  the thing: *you actually did it*"); a colon *inside* asterisks doesn't count. `speech.emphasis_words`
  (1; 0 turns single-word emphasis off), `speech.speak_after_colon`. Both still show on screen. The tags are logged with each reply, ready for later
  stages (a voice that can laugh, emotes, the soundboard).
- **When:** each sentence is spoken as soon as she finishes writing it, and the next one is made
  while the current one plays. Her reasoning in careful mode is never spoken.
- **Interrupt: Right Alt** (or `/stop`). It cuts her off mid-sentence and also stops her writing,
  keeping what she'd said so far (logged as interrupted). It works even while the hotkeys are
  locked, because it only ever stops her. Sending a message or turning the mic on also cuts her off
  (`speech.stop_when_you_talk`).
- **She doesn't hear herself:** while she's speaking, the mic drops its sound
  (`speech.pause_mic_while_speaking`), so semi-auto can stay on.
- **Her voice:** `speech.voice` is a Kokoro preset (`af_heart`), a custom voice from the voice
  forge copied into `config\voices\` (`my_voice.pt`), or a blend (`my_voice.pt:0.7+af_heart:0.3`).
  `speech.fx` holds designer effects, or point `speech.profile` at a profile saved by the voice
  test playground's `/save` (copy `NAME.kokoro.json` into `config\voices\`). Restart after changing it.
- **Where it plays:** the Windows default output, or `speech.output_device` (part of a device's
  name, e.g. `"Headphones"`).
- **A second copy of her voice:** `speech.mirror_device`, e.g. `"CABLE Input"` for a virtual audio
  cable, so a VTuber model can lip-sync to her while you still hear her on the main output.
- **Her pulse wave:** it's part of her interface (below), and on its own at **http://127.0.0.1:8079/pulse** (if something else already has that
  port, Z-Arc picks the next free one and prints it). Thin glowing purple-to-red lines run the full width of the window and ring out
  when she speaks, following her loudness and shedding tiny fading sparks; a faint breathing line when she's quiet, with
  LISTENING / RESTING shown small at the bottom. Click for full screen. Only this computer can open
  it. `display.pulse`, `display.pulse_port`, `display.pulse_color` (one web colour, or two to blend
  across the lines: `"#9d3cff, #ff2a6a"`).
- **The pause between sentences:** `speech.sentence_gap_ms` (120; 0 runs them together). Kokoro pads
  every sentence with silence at both ends (about a second in all), which is trimmed first
  (`speech.trim_silence`), so the gap is exactly what you set. If the start of a word sounds clipped,
raise `speech.trim_keep_ms` (80, the lead-in kept before the first sound); if only the first
sentence after a pause loses its start, that's the output waking up: raise `speech.wake_ms` (60;
Bluetooth often needs 200). Restart to apply.
- `/speak` turns her voice off and on, `/voice` shows what it runs on and times a line.

**Your keybinds:** updates never overwrite `config\keybinds.json`, so add the interrupt key to
yours: `["RIGHT_ALT", "Interrupt"]` (any key works; Z-Waif's key names).

**Privacy:** the voice worker blocks all network access for its whole life and counts any attempt;
Kokoro loads from disk only. The self-check's S1 shows the count (it should be 0).

## Her interface (full screen, touch)

When Z-Arc starts, it opens her interface in its own window (Edge or Chrome app mode, no browser
bars): **http://127.0.0.1:8079**. Tap ⛶ for true full screen.

- **Left half: her chat log**, all of it, imported history included. Scroll with your finger;
  older messages load as you go up, and the messages under your finger stay put. If you're scrolled
  back when she says something new, a "↓ newest" button takes you down. Her *narration* is dimmed,
  emphasis bold, [tags] small, the same as the terminal. Her words appear as she writes them.
- **Battery** (top right, next to the buttons): your laptop's or handheld's charge in % (none on a desktop), with ⚡ when plugged in. It turns
  yellow at 25% and red at 10% on battery; hover or long-press for the time left. Read from Windows itself.
- **Right half:** her pulse wave, what's switched on (recording, semi-auto, language, camera, name
  gate, soundboard), and big buttons: Mic, Semi-auto, Stop, Voice, Camera, Language, Name gate, Wake.
  They do exactly what the controller buttons do.
- **The box at the bottom:** type to her (Windows' touch keyboard comes up when you tap it). Enter
  sends; commands like `/camera` work there too.

It works once you pick "Talk to her" in Z-Arc (before that, the log is there but the buttons wait).
The terminal keeps working alongside it.

**Any window size.** The page picks one of three layouts as the window changes:
- **wide** (full screen, or any wide window): chat on the left, everything else on the right.
- **stacked** (tall and narrow, e.g. snapped to half the screen): chat on top, a slim strip with
  the pulse, switches and buttons below.
- **chat only** (small or short windows): just the chat, with tiny REC / SEMI badges in the
  header. The chat button (a speech bubble) slides the controls up over the chat; tap it or the chat to put them away.

In a roomy window, the chat button hides the controls for good (remembered) so the chat takes the whole window;
tap it again to bring them back. Text gets a little smaller in small windows.

Settings in `display`: `face` (on/off), `face_open` ("app", "browser" or "off" to open it yourself),
`face_font_px` (16), `face_history_page` (80 messages per load). The pulse-only page is at
http://127.0.0.1:8079/pulse (for OBS and the like).

**Her book (the book button in the header)** has four tabs: Info, Summaries, Lorebook and Settings. It covers the
controls in a wide window and the whole window otherwise; ✕ closes it. It remembers the last tab.

- **Summaries:** every memory she's written (and the imported Z-Waif ones), newest first, with a search
  box. The newest few are marked "in her prompt" (`memory.summary_episodes`). Read only: her history
  stays as written.
- **Lorebook:** edit `config\lorebook.json` right there. Each entry has a name, the words that bring it
  up (comma-separated) and its text. + New adds one; Delete needs a second tap. Save writes the file
  (keeping a copy of the previous version in `data\backups\lorebook\`, the last 30) and she uses it from
  her next reply.
- **Settings:** sliders, saved to config.json when you let go and used from her next reply:
  - **Her replies** (`conversation.max_reply_tokens`): the most she can write in one reply.
  - **Start wrapping up at** (`conversation.wrap_up_at_percent`, 70%) and **How firmly**
    (`conversation.wrap_up_strength`, 6): her soft landing. Once she's written that share of her limit,
    her reply carries straight on with the end of her message made more likely, so she finishes her
    thought at a natural spot instead of being cut off at the limit. For the last tenth of her limit the
    nudge doubles (up to 30), so she nearly always closes herself. 100% turns it off. The Info tab
    shows "wrapping up from N tokens" on replies where it kicked in, and under **Asking the model**
    each request her reply took (how much room, the nudge, how it ended). **What went to her voice**
    shows exactly what she said out loud, to compare with what she wrote.
    If the model server stops her partway (her context filled up, say), what she'd already said is
    kept and her reply ends there; the chat window says so.
  - **Her summaries** (`epoch.episode_max_tokens`): the most she can write in one memory.
  - **Text size** (`display.face_font_px`, 16): changes the page right away.
  - **Soft reset** (at the top): the same as `/reset`; tap twice, so a stray touch can't do it.
  - **Asterisk filter** (Off / Strip / Drop) and **Let through her first** N pairs: the same as
    `/asterisks`, but saved, so it stays after a restart.

**Info** shows the last few turns in full, newest first (◀ ▶ to step back):
- **What came to mind:** each memory that surfaced, its tier (faint, medium, strong), its score, the
  words that brought it up, exactly what she was given, and the whole memory.
- **What she looked up** ([recall]) and **what she saw** (camera pictures, from auto or [look]).
- **What she heard:** your voice clips, playable.
- **Her notes**, **your turn exactly as sent** (with [audio 1] / [picture 2] markers where the clips
  and pictures went in), **what she wrote, raw**, and **the whole prompt**.

The audio and pictures for this are kept **in memory only**, never written to disk, for the last
`display.info_keep_turns` turns (5; 0 keeps nothing). They're gone when Z-Arc closes.

**Only this computer can use it.** It's served on 127.0.0.1, every request must name this computer
as its host (so a website that points its own name at your machine is turned away), and sending a
message or pressing a button needs a key the page gets when it loads, which no other site can read.
Nothing in it loads from the internet.

## Her body (3D, VRM)

Put a VRM model of her (`.vrm`, e.g. exported from **VRoid Studio**, free) in **`config\body\`** and her
interface shows her where the pulse wave was. Without a model there, the pulse wave shows as before.

- She breathes and sways a little, blinks, and looks at you (with small glances away).
- Her mouth moves with her voice (the same loudness her pulse wave draws).
- Her feelings show on her face as she writes them: [happy], [excited], [sad], [soft], [annoyed]... map to
  VRM's expressions (happy, angry, sad, relaxed, surprised). Change a feeling's face with its cue's
  `"emote"` in `config\cues\<name>\cue.json`: `"happy:0.6"`, or `"happy:0.8,surprised:0.3"`. A feeling
  fades after about 9 seconds; [normal] clears it.
- Resting: eyes closed, head lowered. While you're recording, she leans in a little.
- **Moving the view:** drag to turn around her, scroll (or pinch) to zoom, right-drag (or two fingers) to
  slide the view, double-click (double-tap) to go back to the usual view. Her eyes follow you, and her
  head turns part of the way toward you (a comfortable turn, not all the way round).
- **The Closet** (a tab in her interface's panel) holds her outfits, her lighting and her space, and moves
  aside so you see her change. **Her lighting:** Studio (the usual), Soft, Sunset, Night, Neon, Dramatic,
  or Match her space (colours taken from her background), and a Brightness slider. VRoid models use anime
  "toon" shading, which keeps faces evenly lit on purpose, so the lighting shows mostly as colour and in her
  hair and clothes rather than as deep shadows.
  **How she's drawn:** Detail (Standard, Fine, Sharp) draws her at 1, 1.5 or 2 times the screen's resolution
  and scales down, smoothing thin lines like her mouth (Sharp asks more of the graphics chip); textures are
  also filtered so they stay crisp at an angle. Soften edges adds a slight blur over her. **Her space** has
  Brightness, Contrast, Colour and Blur sliders that change only the picture behind her. **Her space:** **Upload a picture** (or drop pictures in `config\backgrounds\`), then tap
  one to put it behind her; None goes back to the dark glow. ✕ removes one (tap twice).
- Settings -> **Her body** / **Pulse only** switches (the page reloads).
- **Outfits:** put each version of her as its own .vrm in `config\body\` (name the files the way you'd like
  them listed: `Aria Base.vrm`, `Aria Summer.vrm`...). The Closet shows them all, each with the picture
  VRoid saved inside it; tap one and she changes straight away, no reload (the old model's memory is let go
  of). The choice is kept in `display.body_model`. Her faces from the Face tab work in every outfit made in VRoid.

It's drawn with three.js and pixiv's three-vrm (both MIT), shipped inside Z-Arc, so nothing loads from
the internet. The model stays on this computer.

**Trifold** (Settings -> Layout): her and her space fill the whole screen, with the chat floating on the
left and her buttons on the right, both see-through over her space. "Fits the window" is the usual: the chat
and her side by side, or stacked in a narrow window. A window too small for trifold uses the usual layout.

**Ears and tail: not in Standard Edition yet.** Z-Arc's first companion had animal ears and a tail that
moved with her moods: a tail with a muscle at its base that wagged faster the happier she was, ears that perked
up, drooped and twitched. That code was written for one model and isn't general enough yet, so it's switched
off here, but it's all still in `zarc\ui\static\body.js` (`findParts`, commented out), for anyone who wants
to pick it up.

### Her faces (the Face tab)

Like VTube Studio's expressions. VRoid Studio's expression editor sets her five whole-face feelings, but
a VRoid model also carries every single part separately: brows, eyes (each eye on its own), mouth shapes,
fangs, teeth. The **Face** tab in her interface's panel has a slider for each, live on her body (the
panel moves over the chat so her face stays in view).

- **Make a face:** slide the parts, give it a name (smug, wink, pout...) and **Save**. **Try talking**
  shows how it looks while she speaks. Tap a saved face to load it back into the sliders; ✕ deletes it
  (tap twice). Her normal feelings come back as soon as you leave the tab.
- **Her tags:** choose which face each of her tags shows, and how strongly. "Its own mix" is the built-in
  mix (or the tag's own `"emote"` in its cue.json); "no face" keeps her neutral for that tag.
- Saved in `config\body\faces.json`, by the parts' VRoid names (`Fcl_BRW_Angry`, `Fcl_MTH_SkinFung_R`...).
  Every VRoid export uses the same names, so your faces keep working when you edit her model and export it
  again; a part a model doesn't have is simply skipped. A cue.json `"emote"` can name faces and single
  parts too: `"emote": "smug:0.8"` or `"Fcl_EYE_Close_R, happy:0.5"`.
- While she speaks, a face's mouth eases a little and her talking mouth opens less, the same as her
  feelings, so the two never stack into a too-wide mouth.

### Her motions (the Motions tab)

Dances, waves, poses, idle loops: VRM Animation files (`.vrma`) and MikuMikuDance motions (`.vmd`).
VRoid's free motion pack, BOOTH, MMD motions, or your own (Blender, bvh2vrma) all work.

- **Where they go:** `config\motions\` (drop the `.vrma` / `.vmd` files in), or **Upload** in the Motions tab.
  Like the rest of her, they stay in `config\` and never ship with Z-Arc.
- **The tab:** a picture of her mid-motion for each one (made the first time you open the tab). **Tap the
  picture** and she does it straight away. Give it the name she uses (lowercase, up to 24), a short note on
  what it looks like (she sees the note), switch each one on or off, ✕ removes it (tap twice).
- **She can use them:** while on, a short how-to and her list of switched-on motions join her instructions:
  she writes `[dance: spin]` and her body does the motion called "spin". Switch it off and nothing about
  motions is in her prompt (tags she still writes do nothing). The tag word ("dance") and the how-to text
  can be changed there too; "Back to the usual" restores the default how-to.
- Prompt changes join at her next tidy-up or `/reload`, like cues. A motion blends in over her idle pose and
  back out; her face, eyes, ears and tail keep going through it.
- **MMD motions (.vmd)** are translated onto her when they're played: MMD's Japanese bone names to her VRM
  bones, MMD's arms-angled-down rest pose to her T-pose, and MMD's foot IK (most dances move the feet with
  IK targets) solved for her legs, so her feet land where the dance puts them; sizes follow her leg length.
  Her lowest foot is put on the floor (motions made on a model with higher ankles would float her),
  fingers keep their curl but lose any twist along their length (converted motions often twist them), her
  elbows bend only as elbows do (forward, a little carry to the side, the forearm turning), and a big twist
  along her upper arm, which wrings her shoulder, is carried by her forearm instead when the elbow is
  fairly straight (forearm and hand end up exactly where they were).
  Face keys in a VMD (its lip sync and blinks) are left out: her own face, voice mouth and blinking carry on.
  A Japanese file name gets a plain starting name ("motion", "motion 2"...): rename it in the tab.
- **Her idle:** "Built-in" (breathing, a slow sway, arms down) or any of her motions, looping. **Smooth the
  loop** (0-3 s, 0.5 by default) blends the last part of the loop into its start, so a loop whose end doesn't
  quite meet its start flows round without a jump. Her tag motions play over it and hand back to it, and her
  head still turns toward you and breathes on top of it.
- **Fitted to her** (on by default; tap it for **Played as is**): when an idle is chosen it's fitted to her
  body once, then looped. A loop leaning her back more than 5 degrees is stood up to that, in her spine and
  chest. Her arms are kept out of her body: her shape (torso and chest, clothes included) is read from her
  model, and wherever a forearm or hand would sink in, the arm slides out (forward if it's in front of her,
  back if behind, out if beside her), elbow and wrist together, her hand keeping its angle; resting against
  her is fine. The fix is the same through the whole loop (the most any moment needs), so her arms only move
  as the loop moves them. Her skirt isn't treated as solid: her hands and forearms push it aside instead,
  the way cloth gives. Her head is kept level: a loop's built-in head and neck tilt is taken out (its small
  movements stay); tag motions keep their tilts, those are hers. The tab says what fitting did.
- **Her head and eyes** turn toward you from whatever pose she's in, gently (a touch in her back, mostly her
  neck and head): about half the way to the side and under half up or down,
  less during a tag motion. Her eyes do the rest, up to about 35 degrees from where her head points
  sideways (20 down, 25 up), so she keeps meeting your eyes out toward the edges.
- In her built-in idle her arms hang a little out from her sides, so her skirt can sway past her hands
  without catching on them.
- **Several in one reply take turns:** the one playing finishes, then the next one starts. At most one waits
  its turn; any more tags while one is already waiting are let go. A tap in the tab plays straight away and
  clears what was waiting.
- Kept in `config\motions\motions.json` (names, notes, on/off, the switch, the how-to); pictures in
  `config\motions\.thumbs\`.

## A gamepad

Any XInput gamepad (an Xbox controller, most PC pads, a handheld's built-in controls) works as Z-Arc's
controls, in any window:

| Button | Does |
|---|---|
| **A** | mic: start recording, press again to send (like Right Ctrl) |
| **X** | semi-auto on/off |
| **Y** | name gate on/off (she answers only when her name is said) |
| **B** | interrupt: stop her talking and writing |
| **D-pad down** | Whisper's language: Japanese / English (shown as `[JA]` / `[EN]` by the prompt) |
| **D-pad up** | her camera: private → manual → auto (shown as `[LOOK]` / `[CAM]`; private shows nothing) |

A short rumble confirms each toggle: **one buzz = on, two quick buzzes = off** (for the language:
one = Japanese, two = English; for the camera: one long = auto, two = manual, three = private), so you
don't have to look at the screen. Z-Arc says "Controller buttons: ..." when it starts.

A handheld's controller has to be in its gamepad (XInput) mode: in a "desktop mode" it acts as a mouse
and keyboard and Z-Arc won't see it. It uses Windows' own XInput driver; nothing to install.
Change the buttons in `controller.buttons` (actions: mic, semi, name_gate, interrupt, reset, wake,
speak, lang, camera; buttons: A B X Y LB RB START BACK DPAD_UP/DOWN/LEFT/RIGHT), `controller.rumble` to turn the buzz
off, `controller.enabled` to turn it all off. The controller ignores the keyboard hotkey lock. Button
presses while she's mid-reply take effect when she finishes, except B, which cuts in at once.

## Her cues

Tags she writes in `[square brackets]` are never spoken; some of them do something. **Each cue is a
folder in `config\cues\`** (`cue.json` inside), read when Z-Arc starts and at `/reload`. Add a folder
and she has a new cue, edit one to change it, set `"enabled": false` to switch one off.
`config\cues\README.txt` explains the fields. Later, each folder also holds that cue's sound clips
and its Unity emote.

Her tags work the same in her words and inside her `*narration*`: `*smiles [happy]*` shows happy on her
face and shades her voice, `*[dance: spin]*` spins, `*giggles [sound: chime]*` plays the chime (the
narration around it stays unspoken). With the asterisk filter on "drop", a tag inside a dropped span is
kept.

- **Feelings** shade her voice from that sentence on, until another feeling or the end of her reply:
  `[excited]`, `[happy]`, `[playful]`, `[sad]`, `[soft]`, `[whisper]`, `[serious]`, `[nervous]`,
  `[annoyed]`; `[normal]` goes back to her usual voice. Each has synonyms (`[giggles]`, `[softly]`...)
  and a `"voice"` (speed x, pitch in semitones, volume in dB). The folder name is the tag: a folder
  `sleepy` is `[sleepy]`.
- **Longer tags count:** a feeling or sound named inside one works, so `[an excited tone]` is
  `[excited]` and `[speaking softly]` is `[soft]`. With two feelings, the last one wins (`[nervous but
  excited]`); a word after "not"/"no"/"without" is ignored (`[not sad at all]`). A cue with
  `"exact": true` in its `cue.json` only triggers from its own tag or synonyms: `[rest]` is exact, so
  `[takes a break from typing]` won't put her to rest. Actions default to exact, feelings and sounds
  don't. `cues.match_words` turns word matching off for every cue.
- **`[rest]`** (or `[rest: why]`): her way to take a break when it's too much. She stops listening
  (mic and semi-auto off, typed messages held back), the prompt shows `[ARIA RESTING]` (her name), and it's
  logged with her reason. Only you can wake her: **W** (hotkeys unlocked) or **`/wake`**, never by
  voice. Her next reply knows how long she rested and what she said before, so she can tell you why.
  She stays resting across a restart.
- **`cues.cue_hints`**: `"Automatic"` (default) gives her system prompt a short section listing every
  enabled cue, so the list grows as you add folders (it reaches her at the next tidy-up, or `/reload`).
  `"Manual"` adds nothing: write your own section in `persona.md`.
- **Pruned tags** (`"kind": "prune"`): tags she shouldn't be writing at all, like the `[thought]` she
  started putting before her narration. They're hidden on screen and taken out of what she re-reads
  (so the habit doesn't feed on itself). They're removed from her new replies before they're saved,
  and the log entry notes which were pruned; nothing already in her log is ever changed. `config\cues\thought\` covers
  `[thought]`, `[thinking]`, `[inner thoughts]`, `[narration]`... Make a folder for any other.
- Her cue section tells her to use a tag only when it adds something; most replies need none.
- **`/cues`** lists them all, and any tags she used this session that have no folder yet.
- On screen, her tags have their own colour, silver by default (`display.tag_color`: gray, slate,
  silver, offwhite, lavender, sky, mint, peach...; `/colors` shows them all).

**Your keybinds:** add `["W", "Wake"]` to `config\keybinds.json` (updates don't change your copy).

## Her soundboard

`[soundboard: chime]` in her reply plays `config\soundboard\chime.wav` right where she wrote it,
between her sentences, through her voice's output (so the virtual cable and the pulse wave get it
too). Sound names are the file names; close spellings work (`[soundboard: spooky sound]` finds
`spooky.wav`). **`/soundboard`** turns it on or off and tells her on her next turn which sounds she
has, without a re-read; when it's on, her prompt lists them after each tidy-up. `/soundboard list`
shows them. Off by default. `soundboard.gain_db` (-3) is their loudness against her voice,
`soundboard.max_per_reply` (2) how many per reply. WAV always works; FLAC and OGG after install.bat
adds `soundfile`. Two starter sounds come with it: `chime` and `spooky`. Sounds play even when the name gate
says something wasn't said to her: her murmured words stay quiet, but her soundboard reacts out
loud (her overheard note tells her so).

## Her camera

Three modes, cycled with **D-pad up** or **`/camera`** (`/camera private|manual|auto` to pick one):

- **Private** (the default): the camera is closed. She can't see anything; a `[look]` just tells her
  the camera is off.
- **Manual** `[LOOK]`: on standby. She writes **`[look]`** when she wants to see, and a picture of
  what's in front of the camera comes back to her right then, mid-reply (the same way `[recall]` works),
  and she carries on. One per reply (`camera.max_looks_per_reply`). Her prompt tells her about it.
- **Auto** `[CAM]`: every message you send, typed or spoken, comes with a picture.

**Nothing is ever saved.** A picture lives in memory for the one reply it belongs to. Her context
keeps only a note that she looked, and her log records that a picture was taken (and its size),
never the picture. Switching modes tells her on her next turn, without a re-read. The camera is
open only while it can be used (always in auto, for `camera.keep_open_s` after a look in manual), so
its light is a true signal. **`/camera test`** takes one picture to check it works; nobody sees it.

Any plain USB webcam works; `camera.device` picks which (0 = the first). `camera.rotate` (0/90/180/270)
and `camera.mirror` fix a camera mounted sideways or flipped. Pictures are shrunk to `camera.max_side`
(768) pixels before she sees them, about the same cost as a few seconds of your voice. Uses OpenCV
(installed by install.bat; no network, no telemetry). If the camera's own mic shows up, make sure the
Windows default mic is still the one she listens on.

## Her Discord (text)

Her own bot account, off until you switch it on. Like Z-Waif's Discord module, with more manners:

- **DMs:** she always replies. She isn't given the earlier DM messages (what's said in a DM is
  already in her own conversation and memory).
- **Server chats:** she replies only when she's **@mentioned** herself (a reply to her message with the
  ping on counts too). @everyone, @here and role mentions don't. When she does, she first reads the last 10 messages there
  (`discord.history_messages`), pictures included, so she knows what's going on.
- **She always knows who's talking:** every message reaches her as "Sam messages you on Discord
  (#general on Sam's Den): ...", and her log records Sam as the speaker.
- **Pictures:** shrunk to fit (`discord.image_max_side`, 768), at most `discord.max_images` (3) per
  reply, the message's own first. Seen for that reply only, never saved. Other files are named but
  not opened.
- **DMs** get her reply exactly as she wrote it, *narration* and [tags] included. **Servers** get just
  her words: *narration* and [tags] are taken out (a reply that was only narration isn't posted).
  A typing indicator shows while she writes. She can't ping anyone (@everyone included).
- She answers only while **Talk to her** is open, one message at a time with everything else, and not
  while she's resting. Her Discord replies are never spoken out loud here.
- **Commands (DMs only, from you):** put your Discord username (or user id) in `discord.owners`
  (empty = those in `dm_users`). Then in a DM: `/help` lists them; `/allow_newlines`,
  `/disallow_newlines` (or `/cut_newlines`) and `/newline` set whether she can write new lines (saved, like
  Settings -> New lines); `/reset` soft reset; `/rebake`; `/wake`; `/stop`; `/status`. Any other `/command`
  from you gets the list. Anyone else's `/message`, and anything in a server chat, is just a message to her.

**Setting it up:**
1. In the Discord Developer Portal, open her application -> **Bot**: switch on **Message Content
   Intent**, then **Reset Token** and copy it.
2. In `config\config.json`, under `"discord"`: paste it into `"token"` and set `"enabled": true`.
   Keep the token secret: anyone with it can be her on Discord.
3. Invite her to your server (OAuth2 -> URL Generator -> scope **bot**, permissions **View Channels**,
   **Send Messages**, **Read Message History**), and run install.bat once (it adds discord.py).
4. Start Z-Arc and pick Talk to her. It says "Discord: logged in as ..." when she's connected.

Optional limits: `discord.channels` (only these server channels), `discord.dm_users` (only these people
may DM her). Discord itself is the only thing contacted, and only while the module is on.

### Camera preview and "Show her this"

The camera button in her interface's header opens a live preview of her camera (in manual or auto mode;
private keeps it closed). Line the camera up, then tap **Show her this**: that picture goes with your
next message, typed or spoken ("Sam shows you this, from your camera"), the way Z-Waif's camera key
did. A bar above the text box says a picture is waiting; ✕ there drops it. The preview keeps the camera
open while it's showing, so her own [look] is instant then too. Nothing is saved.

**The + in the chat box** shows her a picture too: **Take a picture** (opens the camera preview above),
**Clipboard** (whatever picture you copied: a screenshot, an image from a web page), or **Upload** (a picture
file). Pasting a picture into the chat box with Ctrl+V does the same as Clipboard. It goes with your next
message, typed or spoken, with a small preview in the bar above the text box (✕ drops it). These work
whatever the camera mode is, private too, since you chose the picture. The page shrinks it to 1024 pixels on
its longest side; it's kept in memory only, and only "Sam showed you a picture" goes in her history.

**Her interface holds the camera** (Settings → **Camera through**: "Her interface", the default;
`camera.source`). While her interface is open, the page opens the camera itself, the same way the
Windows Camera app does: the graphics chip decodes the video, so the preview is smooth live video and
the camera stays awake and quick. Whenever she needs a picture (auto mode, her [look], Show her this,
`/camera test`), Z-Arc asks the page and it sends a still from that live video, in memory only, about a
tenth of a second later. When the window is closed, or minimised for more than 20 seconds, it lets go and
Z-Arc's own reader takes over (also kept awake), so pictures still work without the page; when the window
comes back, the page takes the camera again. **The first time**, Edge asks whether 127.0.0.1 may use
your camera: choose Allow (it remembers). With more than one camera, a picker appears in the preview.
"Z-Arc's reader" in that setting always uses Z-Arc's own reader (the older, slower way). With two
windows of her interface open, the first one keeps the camera.

**Keep the camera awake** (Settings, on by default; `camera.keep_awake`): whenever the camera isn't
private it stays open, even without the preview, so its focus and exposure are already settled and
every picture is instant. Its light stays on while it's awake. "Sleeps when idle" opens it for a look
and closes it a minute later instead. Private always closes it.

**Unplugging and plugging back in** is fine: when the camera disappears, the chat window says so, and
Z-Arc keeps checking every few seconds; when it's back, it reconnects by itself ("Camera: reconnected.").
Some cameras, pulled out and put back, keep "sending" a frozen or black picture instead of an error; a
picture that's identical for 4 seconds, or goes black after showing something, counts as lost too and the
camera is reopened (a lens cover alone never triggers this). If the preview is ever black or stuck anyway,
**Reconnect** in the preview (or `/camera reconnect`) starts the camera afresh, trying the other way of
asking Windows for it if the first doesn't work.

**Frame rate (Z-Arc's reader):** the camera is asked for compressed frames (`camera.fourcc` "MJPG") at
`camera.fps` 30; over USB, uncompressed 720p is often stuck at 5-10 frames a second. Her interface asks
for `camera.width` x `camera.height` at `camera.fps` too, and the browser picks the best way itself.

**Auto mode pictures are taken when your message starts:** as you start talking, or as you start typing
in her interface, so she sees what you were talking about, not what's there after you've finished.
A picture asked for while it's out just doesn't come, and she's told the camera isn't working. With
several cameras, `camera.device` picks which (0 = the first Windows lists).

## Hearing

**After updating to this build, run install.bat once.** It adds the hearing packages (OpenVINO,
the mic library, the hotkey library) and downloads Silero VAD (2 MB) and Whisper large-v3-turbo
for OpenVINO (about 0.8 GB, Intel's own conversion). Everything already installed is reused, and
if hearing can't be installed, typing to her keeps working as before.

**Listening, as in Z-Waif:**

| | Hotkey | Command | What it does |
|---|---|---|---|
| Mic | Right Ctrl | `/mic` | A toggle: press to start recording, press again to stop and send. |
| Semi-auto | Q | `/semi` | The continual mode. Turning it on doesn't record yet: start the first message with Right Ctrl (or just type), and after each of her replies the mic comes back on by itself, so you only press Right Ctrl to send. Two blank recordings in a row (nothing but noise) turn it off. With **Transcribe: Only when someone's talking** (Settings, on by default, `voice.speech_gate`), each piece is checked for a voice first (Silero VAD): a piece with nobody talking never reaches Whisper, so silence can't turn into "thank you", and quiet stretches don't count as blanks. Seven quiet recordings in a row (no one talking at all) do turn semi-auto off (`voice.quiet_limit`, 0 = never); anyone talking starts the count again. |
| Name gate | | `/spoken` | She answers only when you say her name. Anything else she overhears, remembers, and murmurs to herself about (shown dimmed); in semi-auto the mic comes straight back on. **Off by default** (`attention.name_gate`): she answers everything. Turned on, it covers the mic and semi-auto; add `"typed"` to `attention.gate_on` to cover typing too. |

**You can always see the mic:** the typing prompt reads `Sam [RECORDING]>` while it's on and
`Sam [SEMI]>` while semi-auto is waiting to switch it on, and the window title says the same.
| Hotkeys lock | `` ` `` then `\` | `/hotkeys` | Hotkeys are **locked when Z-Arc starts**. Tap `` ` `` (the ~ key) then `\` within a second to unlock or lock them again. Lock them while you type, or Q will toggle semi-auto. |

The keys live in `config\keybinds.json`, in Z-Waif's own format, so your Z-Waif `Keybinds.json` can
be copied over. Z-Waif keys Z-Arc doesn't have yet are skipped (it says which).

**How a spoken turn works.** Nothing decides for you when you've started or stopped: the mic is
switched by hand. (Silero VAD is installed but not used for now.) While you record, every
`voice.chunk_s` seconds (the chunk cutoff, 30 by default) the recording is cut into a piece, at its quietest moment so words
aren't split. Each piece is read into her context straight away, and Whisper transcribes it in the
background, given the words before it as context. That's Z-Waif's chunky transcription.
When you press send, only the last piece is left: Whisper finishes it at the same time as it's read
in to her, and the pieces' words are joined. She then gets:

```
(It's Thursday night, October 29, 2026, 2:52 AM.)

Sam says: <your voice>
(Something you know about Jarod: ...)
(The words, as you caught them: "Aria, I'm heading to Jarod's house")
```

She hears your actual voice (tone and all) for that one reply. Afterwards **the audio is gone**:
only the words stay in her context and her log, as "Sam says to you: ...". **No audio is ever
saved to disk.** Her name, yours and your lorebook's names are passed to Whisper as spelling hints
(`voice.name_hints`), so it writes "Jarod", not "Jared".

**No phoning home.** OpenVINO's Python package normally sends a usage report to Google Analytics
every time it's loaded. Z-Arc blocks that before OpenVINO loads, and also writes OpenVINO's own
opt-out file for this computer (`%LOCALAPPDATA%\Intel Corporation\openvino_telemetry`), which quiets
it for Z-Waif too. Self-check **H4** proves it: it loads OpenVINO with every network call trapped.

**Settings** (`voice` in config.json): `whisper_device` (`auto` = an Intel NPU if there is one, else the CPU), `whisper_chunky`
(Z-Waif's chunky transcription; false = one pass over the whole recording when you send), `blank_limit`, `chunk_s`, `max_utterance_s` (a mic left on and
forgotten is sent after this long, 120 s), `enabled` (false turns hearing off entirely),
`language` (`""` = detect it and keep it: Japanese stays Japanese; a code like `"en"` forces one, and
forcing English on foreign speech makes Whisper translate), `audio_tokens_per_s` (what a second of
your voice costs her context, ~30). `carry_context` (false: Whisper doesn't get the previous piece's words;
that spread its repeat loops and nudged foreign speech toward English). Whisper's repeat loops
("I'm sorry. I'm sorry. I'm sorry.") are collapsed to one, and a piece that's nothing but a loop is
dropped; `/hearing` shows how many were caught, and the language Whisper is using. `/lang ja`, `/lang en`, `/lang auto` switch Whisper's language while you chat
(handy for a Japanese show). The name hints (your name, hers and the lorebook's) are sent only while
Whisper is writing English (`/lang en`, or auto once the session has settled into English): they're
English text, and Whisper follows the language of its context. On the NPU, auto keeps whichever
language it hears first for the whole session, so `/lang` is how you switch.

**Room for your voice:** two minutes of audio is ~3,600 tokens, so with hearing on her working limit
leaves room for one full-length message (`max_utterance_s`) plus her reply. With a 14,080-token
context that puts the limit near 8,900. A shorter `max_utterance_s` (60) gives her more room for
conversation; a bigger `server.ctx_size` gives more of both, if memory allows. If a message still
wouldn't fit, she gets the words without the audio that once and tidies up. The name
gate moved to its own section, `attention` (`name_gate`, `gate_on`, `name_spellings`,
`overheard_note`), because it covers every way of reaching her, not just the mic; your values moved
with it.

## Updating

Close Z-Arc, then drag a new Z-Arc zip onto **update.bat** (it waits if Z-Arc is still running). It replaces the program and leaves `config\` (persona,
lorebook, settings) and `data\` (her log and memories) untouched, saving the old code into
`data\backups\` first in case you want it back. New config files from a later build are added;
yours are never overwritten. The build you have is in `VERSION`, and shows at the top when Z-Arc starts.

Doing it by hand works too: copy everything across except the `config` folder.

## Only one Z-Arc at a time

Z-Arc won't start twice. Two copies would both hear your microphone, both answer (her voice twice, one
cutting in before you've finished), and both write to her log. A second copy now says "Z-Arc is already
running" and stops before touching anything. update.bat waits too, until Z-Arc is closed.

**check_log.bat** takes a read-only look at a day of her log (today, or `check_log.bat 2026-11-27`):
how many entries, whether any line is damaged, when Z-Arc started, and anything you said that was
written twice close together (what two copies leave behind). It changes nothing.

Her log is safe against two writers: each entry is one whole line, added to the end of the file and
saved to disk straight away, so two copies add lines side by side and nothing already there is touched.
Her state files are swapped in whole, never half-written. And Z-Arc's first start each day zips
`data\` into `data\backups\` before anything else.

## Closing Z-Arc

**Closing her interface window closes Z-Arc too** (Settings → Closing this window; `display.close_with_window`
"on"). About 5 seconds after the window is gone, her voice stops, a reply in progress stops where it is,
anything she's saving (a memory, a tidy-up) is finished first, llama-server shuts down, and the console
window closes itself. Reloading the page doesn't count, and neither does the computer sleeping. Once
she's done saving, nothing can hold the console open for more than 20 seconds. Each closing step is noted
in `data\run\closing.txt`, so if it ever sticks, that file shows where.

Quit with **Q** from the menu so llama-server shuts down cleanly. Closing the console window with
the X works too: the server is tied to Z-Arc at the operating-system level, so Windows stops it
either way. If an older leftover is still holding the port, Z-Arc stops it on the next start, or
tells you exactly which process to end if it can't (one started with administrator rights can only
be stopped by an administrator).

## If the server won't start

Run **repair.bat**. It re-installs llama.cpp only; your model files, persona, memories and
conversation log are untouched. Downloads do occasionally arrive damaged, which shows up as a
Windows "Bad Image" error about a `.dll` in `bin\llama-vulkan\`. Repair re-checks every download
and will reuse a working build from another Z-Arc folder if it finds one.

## Importing Z-Waif history

Everything comes in **word for word**; nothing is rewritten or summarized.

- **Order:** chat logs are imported the way Z-Waif itself read them: `Logs\ChatLog*` files by name
  (ChatLog-2 before ChatLog-10), then `LiveLog.json` last. If your ChatLog names don't sort oldest
  first, rename them before importing. Importing the whole folder at once is best, since
  history order follows import order.
- **Timestamps:** kept where Z-Waif recorded them. Older entries have none, and none is invented;
  they're simply undated, in their place in the order.
- **Duplicates:** every entry is fingerprinted. Overlapping logs, or importing an updated LiveLog
  later, only bring in what's new.
- **Skipped:** `[System D]` soft-reset entries. Other Z-Waif system messages (alarms, camera,
  new-log markers) are kept and marked as system messages.

## The self-check

Z-Arc writes Gemma's prompt format itself, rather than letting the server's template do it, so
every request extends the last one exactly and the cache always lines up. The self-check confirms
this against the real model:

| Check | What it confirms |
|---|---|
| C1 Format | our prompt matches the model's own template, character for character |
| C2 Tokens | the start token is added once, and turn markers are single tokens |
| C3 Cache | a follow-up only reads the new words |
| C4 Thinking | her reasoning is separated from her reply, and the answer is right |
| C5 No break | the turn after a thinking turn still reuses the cache |
| C6 Careful | what careful mode costs in time, and whether it improves her answers |
| H1 Hearing | audio sent through our raw prompts reaches her: she repeats a word she only heard |
| H2 Whisper | Whisper transcribes the clip, on which device, and how fast |
| H3 Gather | your voice read in early is reused, so only the newest piece is read when you stop |
| H4 Privacy | loading OpenVINO makes no network attempt, and its telemetry module never loads |
| S1 Voice | Kokoro speaks a line with her effects: how fast (RTF under 1 keeps up), and 0 network attempts |

H1-H3 use a short clip spoken by the built-in Windows voice (made in memory, then discarded).

## How a turn works

Each message reaches her as her own awareness plus what you said:

```
(It's Tuesday night, October 27, 2026, 9:53 PM.)
(It's been about 2 days since you last talked.)
(A memory comes back to you, from Oct 25: ... Only bring it up if it matters to what's being said.)
(Something you know about Jarod: ...)
(Your thoughts from a little while ago: ...)

Sam types to you: ...
```

- The time appears every 15 minutes or so; the gap note appears after a long break.
- **Memories** come to mind on their own through keyword recall over all past exchanges and
  memories (rebuilt from the log on every start). Rare words count far more than common ones, and
  memories she wrote herself count a little more (`memory.episode_boost`, 1.15). One per turn
  (`memory.recall_max`), each at most once per epoch. **How much comes depends on how well it
  matched** (`memory.tiers`; `/mem` shows each memory's score and tier):
  - below `faint` (9): nothing.
  - `faint`: a tip-of-the-tongue feeling, just its main words: *(Faint memory exists for drywall,
    working, and dust. Use [recall] to see more.)* The wording is `memory.faint_note` (`{about}` = the
    words, `{when}` = "about 2 years ago" if you want it in).
  - `medium` (13): the parts around the words that brought it up (`excerpt_window_words` either side).
  - `strong` (18): all of it.
  Medium and strong end with `memory.recall_hint`. Dates read
  the way people say them: "last week", "about 3 months ago", "about 2 years ago".
  `memory.recall_placement`: `"this_turn_only"` lets her see it for one reply, then takes it back out
  (re-read in the background while you type); `"in_chat"` leaves it in her context until she tidies up.
- **`/recalltoggle`** switches memories off and on while you chat: both those that come to mind and
  her `[recall]` lookups (`/recalltoggle auto` or `/recalltoggle lookups` for just one). Lasts until restart;
  `memory.auto_recall` and `memory.lookups` keep it. Her memories are untouched either way.
- **She can remember on purpose**, mid-reply, with her `[recall]` cue:
  - `[recall]`: more of the memory that came to mind this turn (the whole of a faint or partial
    one); if none did, whatever's being talked about (your message and what she's said so far).
  - `[recall: drywall]`: something specific (up to `memory.called_max`, 3, memories).
  - `[recall: last]`: the memory from her previous turn, so if she mentions one you can ask for
    more and she can pull it up.
  - add `deep` for the conversation around it, three exchanges in all: `[recall: deep]`,
    `[recall: last deep]` (`memory.deep_window`). Her own memories (episodes) come back whole.
  When the tag closes, Z-Arc stops her right there, adds what she remembers to *her* turn (as a
  tool response: context for her only, never shown or spoken), and she carries on from that exact
  point. Only the memory itself is read (the rest is cached), so the pause is a fraction of a
  second, mostly hidden behind the sentence she's already speaking. The chat shows
  *(remembering... 1 found)* where it happened; `/mem` shows what came back. What she looks up
  stays in her context: she asked for it. One lookup per reply (`memory.max_lookups`); any more
  `[recall]`s in that reply are hidden and taken out before it's saved (new replies only), so a
  spam of them never becomes something she re-reads and copies. A memory she already looked up
  this epoch isn't given in full again. (`memory.lookup_cooldown_turns` can make
  her wait turns between lookups; 0 by default.)
- **Lorebook** entries come to mind when their keywords are mentioned.
- **Her thoughts** come from the quiet reflection she can write after each rebake (off by default).

**Epochs and rebakes.** Between rebakes the prompt only grows at the end, so replies stay fast.
After 30 exchanges (or when the context is 70% full) she rebakes in the background:

1. She writes a memory of the epoch in her own words.
2. A fresh epoch starts with her newest memories in the system prompt and the last 6 exchanges
   carried over word for word.
3. The new epoch is read into the cache in the background, so your next message is fast again.

**Thinking.** Z-Arc doesn't use a separate thinking mode. This model decides for itself whether
to reason, and in practice it doesn't. If it ever does mark reasoning (`<|channel>thought ...
<channel|>` or `<think>...</think>`), it is still caught, kept out of her words, logged as its own
entry, and shown dimmed after a `(thinking)` label.

`/think` turns on **careful mode**: each message carries a note asking her to take a moment over
her answer (`conversation.think_harder_note`; `""` removes it). Nothing else about the turn changes.

**Reading the chat.** Plain text is what she actually says. Dimmed text is not speech: either
reasoning the model marked for itself (shown after a `(thinking)` label) or her own
`*asterisk narration*`, a habit carried over from Z-Waif. Narration is dimmed inline so you can
tell at a glance what she said from what she was doing or thinking.

**Her reasoning stays out of the conversation.** Only what she actually said is kept in the
history she re-reads. Left in, her reasoning piles up and she starts echoing her own earlier
thinking back at you.

**Between-conversation thoughts are off by default.** Turn on `epoch.reflect_after_rebake` if you
want her to write a private thought each time she tidies up, which then reaches her next reply.

Her thinking is kept out of what she said. Each piece of reasoning is its own entry in the log
(`"type": "thought"`, with `"kind": "before_reply"` or `"reflection"`), linked to the turn it belongs to.

**Her private thoughts (optional).** With `epoch.reflect_after_rebake` on, she takes a quiet moment
after each rebake and writes a few sentences to herself. You'll see it in the chat when it happens,
`/thoughts` lists recent ones, and the newest reaches her as "(Your thoughts from a little while
ago: ...)" on her next reply.

## Keeping her on track

**Newline cut** (Z-Waif's, on by default): she stops at the end of her first line, which keeps
replies short and stops long runs of *narration*. `/newline` toggles it while you chat;
`conversation.newline_cut` sets where it starts. If her reply would be empty (she opened with a
blank line), she's asked again without the cut.

**Soft reset** (`/reset`, or the Soft Reset hotkey, R by default). Her loops feed on themselves:
the conversation she re-reads is full of her own recent replies, and she copies their style. A
soft reset has her write a memory of the stretch (so she keeps what happened), then starts a fresh
epoch **without** re-reading any of it word for word (so the pattern is gone). Unlike Z-Waif's
scripted [System D] exchanges, nothing is added to her history.

**Loop guard** (on by default): when 3 replies in a row (`conversation.loop_guard`) are mostly
*asterisk narration* (`loop_guard_share`, 0.5), she does a soft reset by herself in the
background, and the chat says so. `loop_guard: 0` turns it off.

**DRY sampler** (on by default, `sampling.dry_multiplier` 0.8): llama.cpp's "don't repeat yourself"
penalty. A phrase she's already used in the conversation gets less likely the longer the copy runs
(beyond `dry_allowed_length`, 2 tokens), over the last `dry_penalty_last_n` (4096) tokens. It's the
sampler made for a small model falling into its own patterns. Raise to 1.0-1.2 if she still copies
herself; 0 turns it off. `xtc_probability` (0.3-0.5 to try) sometimes skips her most predictable
word, for more varied phrasing. Anything in `sampling` goes straight to the server.

## Chat commands

`/mic`, `/semi`, `/spoken`, `/hearing`, `/hotkeys` for listening (see Hearing above) ·
`/speak`, `/stop`, `/voice` for her voice (see Her voice above) ·
`/camera` her camera's mode, `/camera test` (see Her camera above) · `/reset` soft reset · `/newline` newline cut ·
`/think` toggles careful mode · `/mem` shows what came to mind last turn, each memory in full ·
`/sent` shows everything she was sent last turn and everything she generated, raw (`/sent last`
for just your last message) · `/memories` lists her
memories · `/rebake` writes a memory now · `/reload` re-reads persona.md · `/stats` shows speed and
context · `/back` returns to the menu. Ctrl+C while she's writing stops her.

## Where things live

| Path | What | Safe to delete? |
|---|---|---|
| `config\persona.md` | who she is, written to her in second person | no |
| `config\lorebook.json` | facts that come to mind on keywords | no |
| `config\keybinds.json` | hotkeys, in Z-Waif's format | rebuilt with defaults |
| `config\voices\` | her custom voices (`.pt`) and saved voice profiles | no |
| `config\config.json` | settings (created on first run) | rebuilt with defaults |
| `config\body\`, `config\motions\` | her models, faces, backgrounds; her motions and their names | no |
| `data\log\` | **every conversation, append-only (the source of truth)** | **never** |
| `data\memory\episodes.jsonl` | her memories, including imported Z-Waif summaries | **never** |
| `data\state\` | current epoch and import index | rebuilt if lost |
| `data\backups\` | a daily zip of the above (last 14 kept) | old ones, yes |
| `venv-voice\`, `models\hf\` | her voice's environment and Kokoro | reinstalled by install.bat |
| `data\run\` | server logs, voice worker log, self-check results, `last_sent.json`/`.txt` (the last request, overwritten each turn) | yes |

Copy the whole `data\` folder to another drive now and then.

## Settings (config\config.json)

Any setting a new build introduces is written into your `config.json` on the next start, with its
default value, and Z-Arc tells you which ones were added. When a build changes a default, your file
follows it only if you'd left that setting at the old default; anything you chose yourself is never
changed. Z-Arc says which ones moved.

- `companion_name`, `user_name`: the names used in her prompts
- `sampling.temperature`: 1.0 is Google's default; try 0.7 if replies wander
- `epoch.rebake_every_exchanges`, `epoch.carry_exchanges`: how often she rebakes, and how much she keeps word for word
- `epoch.carry_max_share` (0.25): the most of her working limit the carried exchanges may fill
  (long spoken messages are dropped oldest first). `epoch.min_exchanges_between` (3): tidying up
  for a full context waits this many exchanges after the last time, so it can't loop. Her context
  is measured without your audio, which only stays for the one reply.
- `memory.summary_episodes`: how many recent memories sit in her system prompt
- `memory.tiers`: the scores where a memory comes to mind faintly, partly, or whole (see How a turn
  works). If she brings up the past too often, raise them; `/mem` shows the scores she's getting.
- `memory.recall_placement`, `memory.recall_hint`, `memory.faint_note`: whether a memory stays, and
  the reminders on it. Her own lookups: `called_max`, `called_min_score`, `deep_window`, `max_lookups`.
- `conversation.think_harder_note`: the nudge `/think` adds to a turn (`""` removes it)
- `conversation.thinking`: start in careful mode
- `conversation.max_thinking_tokens`: how much reasoning she may do before answering
- `epoch.max_context_tokens`: a hard ceiling on the live conversation (0 = use the fraction).
  Lower it (say 8000) to keep her sharper and faster; she tidies up when she reaches it.
- `server.ctx_size`: how much context the model loads with. **This is what reserves memory**, so
  lower it (16384, 8192) if memory is tight.
- `server.extra_args`: keeps `--swa-full` (it halved short-turn latency)
- `speech.*`: her voice (see Her voice above). Note `voice.*` is hearing, `speech.*` is her voice.

## Lorebook format

```json
[
  {"name": "Basement", "keys": ["basement", "drywall"], "text": "Sam is renovating the basement..."}
]
```
Edits are picked up automatically, with no restart needed.
