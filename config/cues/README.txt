Her cues: one folder per [tag] she can use. Z-Arc reads them when it starts (and at /reload).

  config\cues\excited\cue.json      a feeling: shades her voice from that sentence on
  config\cues\laugh\cue.json        a sound: known now; a clip goes in this folder with the soundboard
  config\cues\rest\cue.json         an action: backed by Z-Arc's code ([rest: why])

cue.json:
  "kind"        feeling | sound | action
  "enabled"     false switches a cue off (better than deleting the folder: an update would bring
                a deleted built-in cue back)
  "synonyms"    other ways she might write it: ["giggles", "chuckle"]
  "exact"       true: only the tag itself or a synonym triggers it ([rest]); false: it also counts
                when named inside a longer tag ([an excited tone] = [excited]). Actions default to true.
  "voice"       feelings only: {"speed": 1.08, "pitch": 1.0, "volume": 1.0}
                speed is a multiplier, pitch in semitones, volume in dB, on top of her own voice
  "emote"       for the Unity body, later
  "hint"        optional: a line in her system prompt about this cue ({user} = your name)

A new feeling of your own: copy a folder, rename it (the folder name is the tag: config\cues\sleepy
means [sleepy]), change "voice" and "synonyms", then /reload in chat. With cues.cue_hints set to
"Automatic" in config.json, her system prompt lists it for her; "Manual" means you write that
section yourself in persona.md.

Longer tags count unless a cue is exact: [an excited tone] works as [excited], [speaking softly] as
[soft] (a word after "not", "no" or "without" is ignored). [rest] is exact, so [takes a break]
never puts her to rest.

/cues in chat shows them all, and any tags she used that have no folder yet.
