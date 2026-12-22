Her body goes here: one VRM model (.vrm), for example exported from VRoid Studio (free).

  1. Put the .vrm file in this folder.
  2. Restart Z-Arc (or reload her interface). She appears where her pulse wave was.

If there are several .vrm files, display.body_model in config.json picks one by file name; otherwise
the first one is used. Settings -> Her body -> Pulse only switches back to the pulse wave.

What she does with it: breathes and sways, blinks, looks at you, moves her mouth with her voice, shows
her feelings ([happy], [sad], [excited]...) on her face, and closes her eyes while she rests. A cue's
"emote" in config\cues\<name>\cue.json changes which expression a feeling shows, e.g. "happy:0.6" or
"happy:0.8,surprised:0.3" (VRM's expressions: happy, angry, sad, relaxed, surprised).

The model stays on this computer; it's only read by her interface.
