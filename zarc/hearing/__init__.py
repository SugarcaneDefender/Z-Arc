"""Hearing: mic, voice activity detection, Whisper, and the listening loop (Stage 2).

Importing anything from this package first blocks OpenVINO's usage reporting (see privacy.py),
so no code path can load OpenVINO unguarded, not even a check for whether it's installed.
"""

from . import privacy

privacy.lock_down()
