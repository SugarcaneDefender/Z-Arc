"""config.json: loaded with defaults filled in for any missing keys."""

import copy

from .jsonio import read_json, write_json
from .paths import CONFIG_PATH

DEFAULTS = {
    "companion_name": "",           # set in first-run setup
    "user_name": "",                # set in first-run setup
    "companion_pronouns": "she",    # "she", "he" or "they" (setup: Her, Him or Them); {pronouns} in her card

    # llama.cpp build: install.bat picks it for your graphics card (setup_assets.py explains): "cuda" for
    # NVIDIA, "vulkan" for AMD and Intel (and as NVIDIA's fallback). "auto" installs that; or list your own,
    # e.g. ["vulkan", "rocm"] to try AMD's ROCm build too. "backend" is the one in use.
    "backend": "vulkan",
    "install_backends": "auto",
    "llama_cpp_release": "",           # empty = newest build, or pin e.g. "b11889"

    # Her brain: picked in first-run setup from zarc/llm/brains.py's list (six Gemma 4 models), which fills
    # this in. Change it later with the menu's Setup. Everything below is set by setup; path and mmproj_path
    # are where the files ended up (models\ unless you pointed setup at copies you already had).
    "model": {
        "choice": "",                  # which brain in the list (e.g. "e4b-q8"); "" = not picked yet
        "label": "",
        "repo": "", "file": "",        # the model file on Hugging Face
        "mmproj_repo": "", "mmproj_file": "",   # its encoder: her eyes (and, for the E4B, her ears)
        "path": "",
        "mmproj_path": "",
        "ctx_size": 0,                 # 0 = server.ctx_size; setup picks the largest that fits your graphics memory
        "extra_args": [],              # llama-server arguments for this brain only (the 12B's 8-bit cache)
    },
    "first_run_done": False,           # setup (names, brain, card) finished once
    "terms_accepted": "",              # when the "your use is your responsibility" notice was accepted (version, time)

    "server": {
        "host": "127.0.0.1",
        "port": 8077,
        # How much context the model is loaded with. This is what reserves memory up front,
        # so lower it (16384, 8192) if memory is tight. It is the ceiling, not the target.
        "ctx_size": 32768,
        "gpu_layers": 99,
        # --swa-full halved short-turn latency in Step 0 (0.59 s -> 0.30 s).
        "extra_args": ["--swa-full"],
        "load_timeout_s": 900,
    },

    # Google's recommended Gemma 4 settings. Try temperature 0.7 if replies wander.
    # Passed straight to llama-server. The DRY sampler ("don't repeat yourself") makes her less likely
    # to copy phrases she's already used anywhere in the conversation, the main way a small model
    # falls into its own patterns: a repeat longer than dry_allowed_length tokens gets a penalty that
    # grows the longer it runs. dry_multiplier 0 turns it off; 0.8 is the usual strength. XTC
    # (xtc_probability, e.g. 0.3) sometimes skips her most predictable word choice; off by default.
    # Roaming temperatures (as in Z-Waif): each of her replies draws a tier by its odds, true random. The
    # tier's settings replace `sampling` for that reply only (memories and tidy-ups keep `sampling`).
    # Temperate is her everyday voice; Tempered a little warmer; Blazing a little wild, a breakout from loops.
    # llama.cpp applies min_p BEFORE temperature (top_k, top_p, min_p, xtc, then temperature), so a hotter tier
    # needs a LOWER min_p to open up: raising both cancels out (measured: 1.27 with min_p .12 allowed fewer words
    # than Temperate). Any llama.cpp sampling key works in a tier, e.g. "xtc_probability": 0.5, "xtc_threshold": 0.1.
    "roam": {
        "enabled": "on",
        "draw": "bag",                   # "bag": Grab 100, like Tetris pieces (exact rates per 100 replies, random order,
                                         # kept in data/state/roam_bag.json); "random": each reply drawn on its own
        "tiers": [
            {"name": "Temperate", "odds": 90,
             "sampling": {"temperature": 1.0, "top_p": 1.0, "min_p": 0.07, "top_k": 48}},
            {"name": "Tempered", "odds": 8,
             "sampling": {"temperature": 1.2, "top_p": 1.0, "min_p": 0.05, "top_k": 64}},
            {"name": "Blazing", "odds": 2,
             "sampling": {"temperature": 1.5, "top_p": 1.0, "min_p": 0.03, "top_k": 72}},
        ],
        "heat_tier": "Blazing",          # what "heat up" (conversation.loop_guard_action) switches her to
        "heat_replies": 3,               # for this many replies
    },

    "sampling": {"temperature": 1.0, "top_p": 0.95, "top_k": 64,
                 "dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 2, "dry_penalty_last_n": 4096,
                 "xtc_probability": 0.0, "xtc_threshold": 0.1},

    "conversation": {
        # Who's talking at the mic and keyboard (Settings): "me" (user_name), "other" (speaker_name, e.g. a
        # friend on the mic) or "none" (no names: she hears "You hear: ..." with no name, and the chat shows no names).
        "speaker": "me",
        "speaker_name": "",
        "max_reply_tokens": 700,
        # Soft landing: once she's written this share of her reply limit, she's nudged to finish (the
        # end of her message is made more likely, so she closes at the next natural spot instead of being
        # cut off at the limit). 100 = off. Strength: how hard the nudge is (about 3 gentle, 8 firm); it
        # doubles (up to 30) for the last tenth of her limit, so she nearly always closes herself.
        "wrap_up_at_percent": 70,
        "wrap_up_strength": 6,
        # Gemma 4 reasons before it speaks on every turn. This shows that reasoning in the
        # terminal rather than hiding it; /think toggles it while you chat.
        "thinking": False,
        "max_thinking_tokens": 800,    # how much reasoning she may do before answering
        # Added to a turn when thinking is on, so the toggle changes how she answers and not
        # only what you see. Set to "" to leave it to the prefill alone.
        "think_harder_note": "(Worth a moment's thought. Work it out first, then just answer "
                             "normally - no need to explain your reasoning unless asked.)",
        # How her turn opens in careful mode. "" (the default) opens it exactly like any other
        # turn: no separate thinking mode, she just gets the note above. Forcing a reasoning
        # channel from here proved unreliable with this model.
        "thinking_prefill": "",
        # Z-Waif's Newline Cut: she stops at the end of her first line (the only stop string she has: "\n").
        # Off: she can write new lines. Settings -> New lines, or /newline while you chat.
        "newline_cut": False,
        # Take asterisks out of her replies as they arrive, before anything sees them (screen, voice,
        # log, her context): "off", "strip" (just the * characters; the words stay and are spoken),
        # or "drop" (the words between them go too). /asterisks switches it while you chat.
        "asterisk_filter": "off",
        "asterisk_keep": 0,            # her first N asterisk pairs per reply pass untouched (/asterisks 4)
        # The loop guard: when this many replies in a row are mostly *asterisk narration*, she does
        # a soft reset by herself (/reset does one by hand). 0 turns the guard off.
        "loop_guard": 3,
        "loop_guard_share": 0.5,       # "mostly" = at least this share of the reply is in asterisks
        # When the loop guard finds her stuck in *asterisks*: "reset" (a soft reset: a memory, then a fresh
        # start), "heat" (her next roam.heat_replies replies at roam.heat_tier, to break out) or "off".
        "loop_guard_action": "reset",
        "ban_thought_markers": "on",    # she can never produce thought-channel markers (thinking mode is off for good)
        "time_note_every_min": 15,     # how often she is reminded of the time
        "gap_note_after_min": 120,     # mention "it's been N hours/days" after this long a gap
    },

    "memory": {
        "summary_episodes": 3,         # how many recent memories sit in her system prompt
        "auto_recall": True,           # memories come to mind on their own (/recalltoggle auto)
        "lookups": True,               # she can look memories up with [recall] (/recalltoggle lookups)
        "recall_max": 1,               # memories that can come to mind on their own per turn
        # How strongly a memory must match (its score; /mem shows it) to come to mind by itself, and
        # how much of it comes. Rare words count far more than common ones (BM25).
        #   below "faint"   nothing
        #   "faint"         a tip-of-the-tongue feeling: what it was about and when, no details
        #   "medium"        the parts around the words that brought it up
        #   "strong"        all of it
        "tiers": {"faint": 9.0, "medium": 13.0, "strong": 18.0},
        "episode_boost": 1.15,         # memories she wrote herself count a little more than raw exchanges
        "excerpt_window_words": 12,    # "medium": words kept either side of each match
        # A faint memory, as she sees it. {about} = its main words, {when} = "about 2 years ago".
        "faint_note": "Faint memory exists for {about}. Use [recall] to see more.",
        # When she looks something up herself ([recall: topic]): how many memories come back, and how
        # weak a match still counts (a topic is often one word, so this is lower than the tiers).
        "called_max": 3,
        "called_min_score": 1.0,
        "deep_window": 1,              # [recall: deep]: exchanges either side (1 = three in all)
        "max_lookups": 1,              # lookups she can make in one reply
        # Turns her next lookup waits after one (a [recall] in between gets "nothing more comes back
        # right now"). 0 = no wait: max_lookups alone keeps her to one per reply.
        "lookup_cooldown_turns": 0,
        # Where a memory goes once it has come to mind:
        #   "in_chat"        - into your message, where it stays in her context until she tidies up
        #   "this_turn_only" - she sees it for this one reply, then it is taken back out
        # (What she looks up herself always stays: she asked for it.)
        "recall_placement": "in_chat",
        # Added to the end of every memory she's given. "" leaves it off.
        "recall_hint": "Only bring it up if it matters to what's being said.",
        "lore_max": 3,
    },

    "epoch": {
        # Rebake (write a memory, trim history, refresh) after this many exchanges...
        "rebake_every_exchanges": 30,
        # ...or when the context is this full.
        "rebake_at_context_fraction": 0.7,
        # A hard ceiling in tokens on the live conversation, whichever comes first.
        # 0 = no extra limit. Lower it (e.g. 8000) to keep her sharper and faster.
        "max_context_tokens": 0,
        "carry_exchanges": 6,          # recent exchanges kept word-for-word after a rebake...
        # ...but together they may fill at most this share of the working limit, so long spoken
        # messages don't leave her fresh start already nearly full (which made her tidy up every turn).
        "carry_max_share": 0.25,
        # If her fresh start is itself already at the working limit, tidying up for space waits at
        # least this many exchanges each time, so it can never loop.
        "min_exchanges_between": 3,
        "episode_max_tokens": 450,
        # Off by default: when on, she writes a private thought each time she tidies up, which
        # then reaches her next reply. Pleasant, but it makes her wander.
        "reflect_after_rebake": False,
        "reflection_max_tokens": 160,
    },

    "voice": {
        "enabled": True,               # load hearing when Z-Arc starts (if it's installed)
        "whisper_model": "",           # filled in by install.bat
        "whisper_device": "auto",      # auto = the NPU, then the CPU. Or "NPU", "CPU", "GPU"
        # Z-Waif's chunky transcription: each piece is transcribed while you're still talking, so
        # only the last is left when you send. Off = one pass over the whole recording at the end
        # (never falls behind, but a long message takes longer to come back).
        "whisper_chunky": True,
        # "" = detect the language of what's said and keep it (Japanese stays Japanese). Set a code
        # ("en", "ja") to force one; forcing "en" on foreign speech makes Whisper translate it.
        "language": "",
        # Roughly how many tokens a second of your voice costs her (Gemma's audio encoder; measured
        # ~30 on an Intel Arc handheld). Used to keep room for a full-length spoken message in her context.
        "audio_tokens_per_s": 30,
        # Give Whisper the previous piece's last words as context. Off: it spreads Whisper's repeat
        # loops from piece to piece and nudges foreign speech toward English.
        "carry_context": False,
        "name_hints": True,            # tell Whisper how names are spelled: hers, yours, the lorebook's
        # Silero VAD is installed (filled in by install.bat) but not used for now: the mic is
        # switched by hand, with Right Ctrl or /mic.
        "vad_model": "",
        # The speech gate: each recorded piece is checked with Silero VAD first, and a piece with no one
        # talking in it (at least speech_min_ms) never goes to Whisper. Whisper "hears" words in silence
        # and room noise ("thank you", "you"); this stops that. Quiet stretches don't count as blanks.
        "speech_gate": "on",           # "on" / "off"
        "speech_min_ms": 250,
        "speech_threshold": 0.5,
        "min_speech_ms": 300,          # a recording shorter than this (a double tap) isn't sent
        "max_utterance_s": 120,        # a mic left on and forgotten is sent after this long
        # The chunk cutoff: while you record, your voice is cut into pieces this long (at the quietest
        # moment in the last 1.5 s, so a piece never runs over). Each is read in to her and transcribed
        # straight away. 30 s matches Whisper's own window; shorter means less left to do when you send.
        "chunk_s": 30.0,
        # What Whisper "hears" in silence and noise. A transcript that is only one of these is ignored.
        "ignore_transcripts": ["you", "thank you for watching", "thanks for watching",
                               "thank you for watching!", "subtitles by the amara.org community"],
        "blank_limit": 2,              # semi-auto turns itself off after this many blank recordings in a row
        "quiet_limit": 7,              # ... or this many quiet ones (no one talking, the speech gate); 0 = never
    },

    # A gamepad as buttons (gamepad/XInput mode). Works in any window. Actions: mic,
    # semi, name_gate, interrupt, reset, wake, speak, lang, camera. Buttons: A B X Y LB RB START BACK DPAD_UP ...
    "controller": {
        "enabled": True,
        "buttons": {"A": "mic", "X": "semi", "Y": "name_gate", "B": "interrupt", "DPAD_DOWN": "lang",
                    "DPAD_UP": "camera"},
        "rumble": True,                # one buzz = switched on, two short ones = switched off
    },
    "hotkeys": {
        "enabled": True,               # keys are in config\\keybinds.json, in Z-Waif's format
        "locked_at_start": True,       # as in Z-Waif: tap ` then \\ quickly to unlock
    },
    # Who she answers. The name gate (Z-Waif's "speak only when spoken to"): she answers only when her
    # name is said, and otherwise just overhears it and murmurs to herself. /spoken toggles it.
    "attention": {
        "name_gate": False,            # off: she answers everything (on: only when her name is said)
        # Where the gate applies: "mic" (Right Ctrl / /mic), "semi" (semi-auto), "typed" (typing to her).
        # Later modules (Discord, the body...) add their own names here.
        "gate_on": ["mic", "semi"],
        "name_spellings": [],   # how Whisper (or you) might write her name
        "overheard_note": "(This wasn't said to you; you're just overhearing it. Anything you say back is "
                          "only to yourself.)",
    },
    # How her words look in the chat. Colours: gray, silver, offwhite, slate, lavender, sky, mint,
    # peach, cyan, magenta, yellow... ("silver bold" works too).
    "display": {
        "tag_color": "silver",         # her [tags]
        # A pulse wave of her voice in your browser: http://127.0.0.1:<pulse_port>/pulse (this computer only)
        "pulse": True,
        "pulse_port": 8079,
        "pulse_color": "#9d3cff, #ff2a6a",   # your own colours (pulse_palette "custom"): one, or several to blend
        "pulse_palette": "aqua",       # aqua, lime, aurora, ocean, sunset, sakura, ember, classic (night) or custom
        "pulse_look": "aero",          # "aero" (glass, reflection, bubbles) or "classic" (black, sparks)
        "theme": "aero",               # her interface: "aero" (Default: dark glass, blue), "orange" (Dorfic) or "silver" (Silver)
        "bubbles": "moving",           # the chat's glass bubbles (aero looks): "moving", "calm" (pause while she works), "still", "off"
        # Her interface: http://127.0.0.1:<pulse_port>, a full-screen page with her chat log (scroll it
        # with your finger), the pulse wave, buttons and a box to type to her. This computer only.
        "face": True,
        "face_open": "app",            # when Z-Arc starts: "app" (its own window, no browser bars), "browser", "off"
        "layout": "auto",               # her interface: "auto" (fits the window), "trifold" (her full screen, chat and buttons over her space) 
        "light": "studio",             # her lighting (the Closet): studio, soft, warm, night, neon, dramatic, space (matches her background)
        "light_level": 100,             # its brightness, in % (40-160)
        "bg_brightness": 100,           # her background (the Closet): brightness, contrast, colour in %; blur in px
        "bg_contrast": 100,
        "bg_saturation": 100,
        "bg_blur": 0,
        "detail": "1.5",                # how finely her body is drawn: 1, 1.5 or 2 x (smoother edges, more work for the GPU)
        "soften": 0,                    # a slight blur over her body, 0-10 (tenths of a pixel)
        "lens": 15,                     # her camera's field of view in degrees (1-40): lower = flatter, like VRoid Studio
        "brows": 4,                     # cm her eyebrows are drawn over her bangs (Umamusume style); 0 = off
        "outlines": 2,                  # her outline thickness, x the model's own (VRoid's are a hairline from here)
        "hair_outlines": 1.25,          # her hair's outlines (thinner: thick ones turn bang tips into dark wedges)
        "eye_reach": 2,                 # how soon her eyes reach their full turn toward you (1 = the model's own)
        "head_follow": "on",            # "on": her head turns to you as well as her eyes; "off": only her eyes
        "shadows": "on",                # soft shadows from her main light (her chin on her neck, her hair on her face)
        "shadow_strength": 70,          # % how dark her shadows are
        "shadow_soft": 7,               # 1 (crisp) to 12 (very soft)
        "light_side": 0,                # degrees her main light comes from her side (- left, + right)
        "light_height": 50,             # degrees above her
        "contour": 45,                  # % face contouring: a soft rosy shade where her face turns away from you (0 = off)
        "contour_width": 5,             # 0 (just her outer edge) to 10 (reaches well into her cheeks)
        "eyes_through": "off",          # her eyes, lashes and eyeliner show through her bangs (the anime way): "on"/"off"
        "eyes_through_pct": 50,         # % how strongly they show through
        "long_hair_arms": "through",    # her very long hair (over 40 cm): "through" falls past her arms (still not her
                                        # hands); "drape" rests over them
        "hair_guard": "on",             # "on": her long hair is kept clear of her arms and body as she moves (it drapes over
                                        # an arm swung back instead of passing through); "off": the model's own physics only
        "shading": 100,                 # % toon shading: how much of her goes into her shade colours as she turns from
                                        # the light (100 = the model as made, 0 = all lit). Separate from shadows.
        "nose": "original",             # her nose, drawn by Z-Arc over the model's own (the file is never changed): "uma" (a fine
                                        # Umamusume stroke), "dot", "side" (a soft shadow on one side), "none", "original" (the model's)
        "nose_strength": 100,           # % how dark the drawn nose is
        "nose_size": 100,               # % its size
        "nose_y": 0,                    # moves it up (+) or down (-), -10 to 10
        "rim": "on",                    # a thin coloured glow on her edges, from the side away from her main light
        "rim_strength": 50,             # % how bright it is
        "rim_color": "lilac",           # lilac, sky, rose, warm, white, mint, or any "#rrggbb"
        "rim_width": 5,                 # 1 (a hairline) to 10 (a wide sheen)
        "ears": "off",                  # animal ears: off in Standard Edition (the code is commented out in body.js findParts)
        "tail": "off",                  # a tail: off in Standard Edition, as ears
        "tail_gravity": "0.45",         # how much her tail hangs (0 = holds its modelled curve; "model" = what VRoid set)
        "ear_physics": "model",          # "firm": her ears' own sway made stiff (Z-Arc moves them); "model": as VRoid set it
        "start_talking": "on",         # "on": Z-Arc goes straight into Talk to her at start (/back for the menu)
        "close_with_window": "on",     # "on": closing her interface window closes Z-Arc too (after about 8 s)
        "face_font_px": 16,            # text size (also a slider in her Settings tab)
        "face_history_page": 80,       # messages loaded at a time as you scroll back
        # Her body: a VRM model (from VRoid Studio) in config\body, drawn in her interface instead of the pulse
        # wave. "auto": use one if it's there; "off": pulse wave only. body_model picks a file if there are several.
        "body": "auto",
        "body_model": "",
        "background": "",              # her space's background: a picture in config\backgrounds (her Settings tab)
        # The Info tab shows the last few turns in full, with the audio and pictures sent. They're kept in
        # memory only (never saved to disk) and dropped as newer turns come in. 0 = keep nothing.
        "info_keep_turns": 5,
    },
    # Her cues: [tags] she writes that do something. Each one is a folder in config\cues\ (add,
    # edit, or switch off with "enabled": false there). Feelings shade her voice; [rest] lets her stop listening.
    "cues": {
        # "Automatic": her system prompt gets a short section listing every enabled cue (it grows as
        # you add folders). "Manual": nothing is added; write your own in persona.md.
        "cue_hints": "Automatic",
        "voice_shading": True,
        # A feeling or sound named inside a longer tag counts: [an excited tone] = [excited]. Actions
        # like [rest] only ever trigger from their own tag.
        "match_words": True,
    },
    # Her soundboard: [soundboard: name] plays config\soundboard\<name>.wav mid-reply. /soundboard
    # turns it on or off while you chat (and tells her); when on, her prompt lists her sounds.
    "soundboard": {
        "enabled": False,
        "gain_db": -3.0,               # loudness of the sounds against her voice
        "max_per_reply": 2,            # sounds she can play in one reply
    },
    # Her camera. D-pad up (or /camera) cycles private -> manual -> auto. Nothing is ever saved: a
    # picture is seen for one reply, then dropped (her context keeps only a note that she looked).
    "camera": {
        "mode": "private",             # private: no looks | manual: she writes [look] when she wants to see |
                                       # auto: every message you send comes with a picture
        "source": "interface",         # "interface": while her interface is open, the page holds the camera
                                       # (like the Windows Camera app: smooth, quick) and hands Z-Arc stills;
                                       # Z-Arc's own reader takes over when it's closed. "python": always Z-Arc's.
        "browser_device": "",          # her interface: part of the camera's name to use ("" = the one picked
                                       # in the preview, else the first). The settings below are for both
                                       # unless they say "Z-Arc's reader".
        "device": 0,                   # Z-Arc's reader: which camera (0 = the first one Windows lists)
        "backend": "dshow",            # Z-Arc's reader: how Windows is asked for it: "dshow" (quick to open), "msmf" or "any"
        "fourcc": "MJPG",              # ask for compressed frames (much faster over USB); "" to let the camera pick
        "fps": 30,
        "width": 1280,                 # what the camera is asked for...
        "height": 720,
        "max_side": 768,               # ...and the largest side of the picture she gets (smaller = cheaper)
        "jpeg_quality": 85,
        "rotate": 0,                   # 0, 90, 180, 270 (for a camera mounted sideways or upside down)
        "mirror": False,
        "warmup_frames": 8,            # pictures skipped after it opens (the first ones are dark)
        "keep_awake": "on",            # "on": the camera stays open whenever it isn't private, so focus and
                                       # exposure are settled and pictures are instant (its light stays on)
        "keep_open_s": 60,             # with keep_awake off, manual: how long it stays open after a look
        "auto_wait_s": 2.0,            # auto: how long a message waits for a picture before going without
        "max_looks_per_reply": 1,
        "image_tokens": 300,           # room kept for a picture in her context (auto)
    },
    # Her Discord module: text chat through her own bot account. Off until you switch it on.
    "discord": {
        "enabled": False,
        # Her bot's token: Discord Developer Portal -> her application -> Bot -> Reset Token. Keep it secret
        # (anyone with it can be her on Discord). Also switch on Bot -> Message Content Intent there.
        "token": "",
        # In DMs she always replies. In server chats she replies only when she's @mentioned herself
        # (@everyone, @here and role mentions don't count).
        "history_messages": 10,        # earlier messages she reads in a server chat (DMs: none)
        "channels": [],                # server channels she may answer in, by name or id ([] = any she can see)
        "dm_users": [],                # who may DM her, by name or id ([] = anyone who shares a server with her)
        # Who can use the /commands (/help lists them), in a DM only: Discord usernames or user ids (not
        # display names, which anyone can copy). [] = those in dm_users; both empty = commands off.
        # Anyone else's /message just goes to her as a message.
        "owners": [],
        "images": True,                # she sees pictures in the messages (shrunk; seen for that reply, never saved)
        "max_images": 3,               # at most this many pictures per reply (the message's own come first)
        "image_max_side": 768,
    },
    # Her voice (Stage 3). ("voice" above is hearing: what she hears from you.)
    "speech": {
        "enabled": True,
        "voice": "af_heart",           # a Kokoro preset, a custom voice in config\voices ("my_voice.pt"),
                                       # or a blend ("my_voice.pt:0.7+af_heart:0.3")
        "speed": 1.0,
        # Where Kokoro runs: "auto" = the graphics card when install.bat could set that up (NVIDIA, or AMD
        # Radeon RX 7000/9000 and Ryzen AI Max through ROCm), else the CPU. "cpu" keeps it off the GPU.
        "device": "auto",
        "fx": {},                      # voice designer effects, e.g. {"pitch": 2, "robot": 0.3, "eq": "radio"}
        "profile": "",                 # or a profile saved by the voice test's /save (copy the .json to
                                       # config\voices), e.g. "voices/my_voice.json": replaces voice, speed, fx
        "output_device": "",           # "" = the Windows default; or part of a device's name ("Headphones")
        "mirror_device": "",           # a second copy of her voice, e.g. "CABLE Input" (a virtual audio
                                       # cable, for a VTuber model's lip sync). "" = none
        "sentence_gap_ms": 120,        # the pause between her sentences (0 = run them together)
        "trim_silence": True,          # trim the silence Kokoro pads each sentence with first...
        "trim_keep_ms": 80,            # ...keeping this much before the first sound (raise it if word
                                       # beginnings get clipped)
        "wake_ms": 60,                 # silence before the first sentence after a pause, for outputs
                                       # that swallow the start while waking up (Bluetooth: try 200)
        # A word in asterisks inside a sentence ("that's *so* cool") is emphasis, so it's spoken (and
        # shown bold); lone action words (*smiles*) stay narration. Up to this many words; 0 = off.
        "emphasis_words": 1,
        "speak_after_colon": True,     # asterisks right after a colon ("it's: *really* big deal") are spoken
        "speak_asides": False,         # also say out loud what she murmurs to herself when overhearing
        "pause_mic_while_speaking": True,   # the mic drops sound while she talks, so she doesn't hear herself
        "stop_when_you_talk": True,    # sending a message, or turning the mic on, cuts her off
        "python": "",                  # the voice environment's python.exe ("" = venv-voice in this folder)
    },

    "backups": {"keep_days": 14},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


# Settings that later measurements showed to be pointless. Removed from config.json on load.
OBSOLETE = [("conversation", "skip_reasoning"), ("memory", "recall_cooldown_turns"),
            ("cues", "styles"), ("cues", "rest"),
            ("memory", "recall_excerpt"), ("memory", "faint_hint"),
            ("discord", "reply_to_names"), ("discord", "speak_replies")]
                                               # recall_excerpt/faint_hint: replaced by memory.tiers; styles/rest: now
                                               # config\cues\<name>\cue.json; reply_to_names: servers need an @mention;
                                               # speak_replies: her Discord replies are never spoken

# Defaults that changed after release: (path, old default, new default). At start, a config.json still holding
# the old default exactly is moved to the new one, so a value you never chose follows the improvements, and a
# value you did choose is left alone. Standard Edition starts with none.
RETUNED = []


def retune(cfg: dict, user: dict) -> list:
    moved = []
    for path, old, new in RETUNED:
        spot, theirs = cfg, user
        for p in path[:-1]:
            spot = spot.get(p, {})
            theirs = theirs.get(p, {}) if isinstance(theirs, dict) else {}
        key = path[-1]
        if isinstance(theirs, dict) and key in theirs and theirs[key] == old and spot.get(key) == old:
            spot[key] = new
            short = lambda v: (repr(v) if len(repr(v)) <= 40 else "(updated)")
            moved.append(f"{'.'.join(path)} {short(old)} -> {short(new)}" if len(repr(old)) <= 40
                         else f"{'.'.join(path)} (updated to this build's defaults)")
    return moved


def drop_obsolete(cfg: dict) -> list:
    gone = []
    for *parents, key in OBSOLETE:
        spot = cfg
        for p in parents:
            spot = spot.get(p) if isinstance(spot, dict) else None
            if spot is None:
                break
        if isinstance(spot, dict) and key in spot:
            del spot[key]
            gone.append(".".join(parents + [key]))
    return gone


def missing_keys(base: dict, user: dict, path: str = "") -> list:
    out = []
    for key, value in base.items():
        where = f"{path}{key}"
        if key not in user:
            out.append(where)
        elif isinstance(value, dict) and isinstance(user[key], dict):
            out += missing_keys(value, user[key], where + ".")
    return out


# Settings that moved to another section: (old section, key, new section). Your value moves with it.
MOVED = [("voice", "name_gate", "attention"), ("voice", "name_spellings", "attention"),
         ("voice", "overheard_note", "attention")]


# Settings renamed in place: (section, old key, new key, how the value translates).
RENAMED = [("cues", "enabled", "cue_hints", lambda v: "Automatic" if v else "Manual")]
# Settings folded into another: (section, old key, new section, new key, translate). Your value moves.
FOLDED = [("memory", "recall_min_score", "memory", "tiers", lambda v, cur: {**cur, "faint": float(v)})]


def move_settings(cfg: dict, user: dict) -> list:
    moved = []
    for section, old, nsec, nkey, translate in FOLDED:
        if old in (user.get(section) or {}):
            cfg[nsec][nkey] = translate(cfg[section].pop(old), cfg[nsec].get(nkey) or {})
            moved.append(f"{section}.{old} -> {nsec}.{nkey}")
        else:
            (cfg.get(section) or {}).pop(old, None)
    for section, old, new, translate in RENAMED:
        if old in (user.get(section) or {}):
            cfg[section][new] = translate(cfg[section].pop(old))
            moved.append(f"{section}.{old} -> {section}.{new}")
        else:
            (cfg.get(section) or {}).pop(old, None)
    for old, key, new in MOVED:
        if key in (user.get(old) or {}):
            cfg[new][key] = cfg[old].pop(key)
            moved.append(f"{old}.{key} -> {new}.{key}")
        else:
            (cfg.get(old) or {}).pop(key, None)
    return moved


def load() -> dict:
    """Loads config.json, filling in anything missing and writing the new settings back,
    so every available setting is always visible in the file and ready to edit."""
    user = read_json(CONFIG_PATH)
    if user is None:
        cfg = copy.deepcopy(DEFAULTS)
        save(cfg)
        return cfg
    cfg = _merge(DEFAULTS, user)
    moved = move_settings(cfg, user)
    added = missing_keys(DEFAULTS, user)
    removed = drop_obsolete(cfg)
    retuned = retune(cfg, user)
    if added or removed or retuned or moved:
        save(cfg)
        cfg["_settings_added"] = added    # main.py mentions these once, then drops the keys
        cfg["_settings_removed"] = removed
        cfg["_settings_retuned"] = retuned + [f"moved {m}" for m in moved]
    return cfg


def save_setting(cfg: dict, path: tuple, value) -> None:
    """Changes one setting now and in config.json, leaving everything else in the file as it is
    (runtime toggles like /asterisks stay "until restart", as they say)."""
    spot = cfg
    for p in path[:-1]:
        spot = spot.setdefault(p, {})
    spot[path[-1]] = value
    user = read_json(CONFIG_PATH) or {}
    spot = user
    for p in path[:-1]:
        spot = spot.setdefault(p, {})
    spot[path[-1]] = value
    write_json(CONFIG_PATH, user)


def save(cfg: dict) -> None:
    write_json(CONFIG_PATH, {k: v for k, v in cfg.items() if not k.startswith("_")})
