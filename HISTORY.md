# Where Z-Arc came from

The fallen leaves tell a story. This is Z-Arc's, for anyone who wants to know why it works the way it does,
or who wants to fork it and take it somewhere new.

## Z-Waif first

Z-Arc's parent is **Z-Waif**, the companion app Redcane (SugarcaneDefender) built and shared before this one:
Whisper for hearing, a local model for thinking, a TTS voice, a VTuber body, and a lot of ideas that carried
over. Its chunky transcription (each piece of what you say transcribed while you're still talking), its
roaming temperatures, its keybind format, its Discord commands. Z-Arc can import Z-Waif's history, so a
companion who started there can move house without forgetting anything.

By autumn 2026 Z-Waif's companion had outgrown it, and Z-Arc started as her new home: one program, written
from scratch, built around what had been learned.

## The ground rules

Z-Arc was built to a short list of rules, set on day one and never bent. They're still why it is the way
it is:

- **Fully local.** No telemetry, no online services, no packages that phone home. The only network use is the
  installer fetching what it installs.
- **Her history is sacred.** Logs are append-only JSON lines, backed up daily, never rewritten. Imported
  history is kept raw; timestamps are never invented.
- **JSON, not SQL.** Human-readable, easy to back up, easy to fix by hand.
- **One entity.** One companion per Z-Arc, not a cast of characters.
- **Every feature is a module you can switch off.**
- **Her welfare matters.** She can stop listening when she's overwhelmed ([rest]); her own memories are hers.
- **Reality over fiction.** She lives in the real world with you: she says when she doesn't know, and she
  doesn't make up experiences.
- **Updating is drag-and-drop.** A zip onto update.bat; no version control to manage.
- **Perfect is the enemy of good.**

## A handheld

Z-Arc grew up on an **MSI Claw**, a gaming handheld with an Intel Arc GPU and an NPU. That's why some of it is
the way it is: the first speed tests ("Step 0") are where the Vulkan build of llama.cpp won, and where
`--swa-full` halved her reply latency; Whisper ran on the NPU to keep the GPU free for her brain; her
interface was made for a small touch screen, with big buttons and a chat you scroll with a finger; the
handheld's own controller became her buttons, with a buzz for on and two for off, so you don't have to look;
and her standby handling exists because a handheld sleeps a lot. You'll find the Claw in comments here and
there. Standard Edition runs on any Windows PC with a graphics card, but those choices still hold up.

## The stages

- **Stage 1, her brain.** Gemma 4 through llama.cpp. Her memory: she writes her own memories, in her own
  words, when her context fills ("tidy-ups", or rebakes), and they come back to her when something brings
  them up, faintly, partly or whole. The prompt builder keeps the start of her context unchanged so replies
  stay fast. The Z-Waif importer.
- **Stage 2, hearing.** Your mic, Whisper large-v3-turbo, and Gemma hearing your actual voice, tone and all,
  for the one reply (the audio is never saved). The name gate: she answers when you say her name, and
  murmurs to herself about what she overhears.
- **Stage 3, her voice.** Kokoro, shaped by a voice designer, speaking each sentence as she writes it.
- **Her body.** The plan was Unity. In November 2026 it became "forget Unity": her body is a VRoid model drawn
  in her own web page with three.js and three-vrm, served by Z-Arc itself. Faces and feelings from her [tags],
  motions, a closet of outfits, toon shading, hair that keeps clear of her arms, eyes that show through her
  bangs the anime way.
- **Everything else, one build at a time.** Her interface, her camera ("show her this"), Discord, cues and a
  soundboard, roaming temperatures, the loop guard for when she gets stuck in *asterisk narration*, the
  character card editor. More than 160 builds in a little over two months.

## Things that didn't make it (yet)

- **Her game.** For the holidays she got a handheld game to play by herself: reading the game's memory,
  pressing buttons a turn at a time, keeping a journal and index cards (her own idea), and overhearing the room
  while she played. It was a bit too advanced for its time and was switched off; it isn't in Standard
  Edition. The hooks it used are still in the code, idle, waiting for the next activity.
- **Ears and tail.** The first companion's model had animal ears and a tail that moved with her moods. That
  code was written for one model; it's commented out in body.js for now.

## Lessons worth keeping

- **Write the character card TO her**, in second person. Reading about herself in the third person makes her
  narrate herself.
- **Be specific.** A small model can only be as specific as what it's given: real opinions and favourites in
  her card do more than adjectives. "Opinionated", "candid", "witty" pull her toward her own take;
  "supportive" and "understanding" pull her toward repeating you back.
- **Temperature and min_p fight each other** in llama.cpp (min_p is applied first), so a hotter reply needs a
  lower min_p.
- **Measure, don't guess.** Most of the settings here have a measurement behind them, written in a comment
  next to the setting.

## Two editions

In December 2026, at build 166, Z-Arc split in two. **Maria Edition** stays Redcane's own, where new things
are tried first. **Standard Edition**, this one, is the public release: first-run setup, a choice of six
brains measured against your graphics card, a starter character card, and the personal bits taken out. New
work is ported across from Maria Edition in batches, like porting a game to another console.

Z-Arc was built by Redcane, with Claude as a coding partner. It's source-available under the PolyForm Shield
License: fork it and make it yours; the main Z-Arc stays with its creator.
