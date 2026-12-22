"""Her brain: one model, picked in first-run setup from a short list (CATALOG), and changeable later
(the menu's Setup, or her Settings tab's "Change her brain").

Everything about the chosen model lives in config.json's "model" section: which catalogue entry it is
("choice"), its files (repo, file, mmproj_repo, mmproj_file, filled in from the catalogue), where they are
on disk (path, mmproj_path, filled in when they're downloaded), and its context size.

Why these six. Every one is Gemma 4, so her memories, history and everything else carry over if you switch.
  E4B   small and quick. Its encoder (the mmproj) holds both its eyes and its ears: it hears your actual
        voice, not just Whisper's transcript. (The 12B hears with the model itself.)
  12B   clearly smarter, slower to answer, more memory. Google trained its 4-bit weights to be run at 4-bit
        ("quantization-aware"), so the 4-bit 12B keeps nearly all of its 8-bit quality.
  Uncensored versions have had their refusals trained out. They're freer (they'll go wherever the
  conversation goes), and also a bit dumber: removing refusals costs some smarts and steadiness.

Memory, measured (llama.cpp with --swa-full, which Z-Arc uses: it halved her reply latency):
  E4B context: 1,792 MiB at 32,768 tokens, 16-bit cache   -> 0.0547 MiB a token
  12B context: about 4.6 GB at 14,080 tokens, 16-bit cache -> about 0.33 MiB a token, so the 12B runs an
               8-bit cache (-ctk q8_0 -ctv q8_0): about 0.17 MiB a token, about 2.4 GB at 14,080 tokens.
Weights, read from each file's own tensor list: llama.cpp keeps Gemma's per-layer embedding table (the
E4B's "PLE", 2-3 GB of it) in RAM and puts the rest on the graphics card (gpu_gb). The token embedding
goes to both: it's also her output layer. So the E4B needs far less graphics memory than its file size.
"""

GB = 1000 ** 3
MIB = 1024 ** 2

# E4B's encoder from llama.cpp's own reference repo: the f16 copies garble audio, the BF16 one doesn't.
_E4B_ENC = ("ggml-org/gemma-4-E4B-it-GGUF", "mmproj-gemma-4-E4B-it-BF16.gguf", 0.99)

CATALOG = [
    {"id": "e4b-q4", "family": "E4B", "label": "Gemma 4 E4B · 4-bit", "uncensored": False,
     "blurb": "Small and quick. The lightest choice: for 8 GB graphics cards and handhelds.",
     "repo": "unsloth/gemma-4-E4B-it-GGUF", "file": "gemma-4-E4B-it-Q4_K_M.gguf", "gb": 4.98, "gpu_gb": 3.02, "ram_gb": 1.94,
     "enc": _E4B_ENC, "kv_mib": 0.0547, "kv_args": [], "overhead_gb": 0.6},
    {"id": "e4b-q8", "family": "E4B", "label": "Gemma 4 E4B · 8-bit", "uncensored": False,
     "blurb": "The same small model at full quality: steadier and a little sharper than 4-bit.",
     "repo": "ggml-org/gemma-4-E4B-it-GGUF", "file": "gemma-4-E4B-it-Q8_0.gguf", "gb": 8.03, "gpu_gb": 5.02, "ram_gb": 2.99,
     "enc": _E4B_ENC, "kv_mib": 0.0547, "kv_args": [], "overhead_gb": 0.6},
    {"id": "e4b-unc-q4", "family": "E4B", "label": "Gemma 4 E4B Uncensored · 4-bit", "uncensored": True,
     "blurb": "HauhauCS's uncensored E4B, light.",
     "repo": "HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive",
     "file": "Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q4_K_P.gguf", "gb": 5.37, "gpu_gb": 3.04, "ram_gb": 2.31,
     "enc": _E4B_ENC, "kv_mib": 0.0547, "kv_args": [], "overhead_gb": 0.6},
    {"id": "e4b-unc-q8", "family": "E4B", "label": "Gemma 4 E4B Uncensored · 8-bit", "uncensored": True,
     "blurb": "HauhauCS's uncensored E4B at full quality. What Z-Arc's first companion ran on for months.",
     "repo": "HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive",
     "file": "Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q8_K_P.gguf", "gb": 8.13, "gpu_gb": 5.12, "ram_gb": 2.99,
     "enc": _E4B_ENC, "kv_mib": 0.0547, "kv_args": [], "overhead_gb": 0.6},
    {"id": "12b-unc-q4", "family": "12B", "label": "Gemma 4 12B Uncensored · 4-bit", "uncensored": True,
     "blurb": "The bigger brain, uncensored gently with Heretic (MMLU 74.5% -> 74.2%), on Google's "
              "quantization-aware 4-bit weights.",
     "repo": "llmfan46/gemma-4-12B-it-qat-q4_0-uncensored-heretic-GGUF",
     "file": "gemma-4-12B-it-qat-q4_0-uncensored-heretic-Q4_0.gguf", "gb": 7.60, "gpu_gb": 7.58, "ram_gb": 0.83,
     "enc": ("llmfan46/gemma-4-12B-it-qat-q4_0-uncensored-heretic-GGUF",
             "gemma-4-12B-it-qat-q4_0-uncensored-heretic-mmproj-BF16.gguf", 0.18),
     "kv_mib": 0.174, "kv_args": ["-ctk", "q8_0", "-ctv", "q8_0"], "overhead_gb": 0.8},
    {"id": "12b-q8", "family": "12B", "label": "Gemma 4 12B · 8-bit", "uncensored": False,
     "blurb": "The smartest choice, at full quality. Needs a big graphics card (16 GB or more).",
     "repo": "ggml-org/gemma-4-12B-it-GGUF", "file": "gemma-4-12B-it-Q8_0.gguf", "gb": 12.67, "gpu_gb": 12.65, "ram_gb": 1.07,
     "enc": ("ggml-org/gemma-4-12B-it-GGUF", "mmproj-gemma-4-12B-it-BF16.gguf", 0.18),
     "kv_mib": 0.174, "kv_args": ["-ctk", "q8_0", "-ctv", "q8_0"], "overhead_gb": 0.8},
]
CONTEXTS = [8192, 12288, 16384, 24576, 32768]
TARGET_SHARE = 0.70            # suggested: use at most 70% of the graphics memory (the rest: Windows, her body, the browser)

# One brain in Standard Edition. (Maria Edition had two, switched in Settings; the names stay so the rest of
# Z-Arc reads the same.)
BRAINS = {"main": {"section": "model", "label": "Her brain", "short": "Her brain", "sizes": ""}}
DEFAULT = "main"


def entry(choice_id: str):
    return next((e for e in CATALOG if e["id"] == choice_id), None)


def choice(cfg: dict) -> str:
    return DEFAULT


def section_name(cfg: dict, brain: str | None = None) -> str:
    return "model"


def model(cfg: dict, brain: str | None = None) -> dict:
    return cfg.setdefault("model", {})


def label(cfg: dict, brain: str | None = None) -> str:
    m = model(cfg)
    e = entry(str(m.get("choice") or ""))
    return m.get("label") or (e["label"] if e else "her brain (not picked yet)")


def ctx_size(cfg: dict) -> int:
    own = int(model(cfg).get("ctx_size") or 0)
    return own if own > 0 else int(cfg["server"]["ctx_size"])


def extra_args(cfg: dict) -> list:
    return [str(a) for a in (cfg["server"].get("extra_args") or [])] + \
           [str(a) for a in (model(cfg).get("extra_args") or [])]


def installed(cfg: dict, brain: str | None = None) -> bool:
    from pathlib import Path
    m = model(cfg)
    return bool(m.get("choice") or m.get("file")) and \
        all(m.get(k) and Path(m[k]).is_file() for k in ("path", "mmproj_path"))


def estimate(e: dict, ctx: int) -> dict:
    """What the brain takes on the graphics card once running, in GB: its weights (the part that goes there),
    its encoder, its context and working room."""
    kv = e["kv_mib"] * ctx * MIB / GB
    parts = {"model": e["gpu_gb"], "encoder": e["enc"][2], "context": round(kv, 2), "working": e["overhead_gb"]}
    parts["total"] = round(sum(parts.values()), 2)
    return parts


def best_context(e: dict, budget_gb: float) -> int:
    """The largest context that keeps the brain within the suggested share (at least 8,192 tokens)."""
    fit = [n for n in CONTEXTS if estimate(e, n)["total"] <= budget_gb * TARGET_SHARE]
    return max(fit) if fit else CONTEXTS[0]


def suggest(budget_gb: float) -> str:
    """The suggestion for this much graphics memory: the biggest brain that fits within 70% with a
    comfortable context (12k for a 12B, which is about what it ran with on its first home; 16k for an E4B).
    Plenty of room: the 8-bit 12B; room for a 12B: the uncensored 4-bit one (on Google's quantization-aware
    weights it loses little); otherwise the E4B, at 8-bit if it fits, else 4-bit."""
    for cid in ("12b-q8", "12b-unc-q4", "e4b-q8", "e4b-q4"):
        need = 12288 if cid.startswith("12b") else 16384
        if estimate(entry(cid), need)["total"] <= budget_gb * TARGET_SHARE:
            return cid
    return "e4b-q4"


def apply(cfg: dict, choice_id: str, ctx: int) -> bool:
    """Makes a catalogue entry her brain (files are found or downloaded by setup_assets). Returns whether
    the files changed (a different model to download)."""
    e = entry(choice_id)
    if not e:
        raise ValueError("unknown brain: " + str(choice_id))
    m = model(cfg)
    changed = m.get("file") != e["file"] or m.get("mmproj_file") != e["enc"][1]
    m.update({"choice": e["id"], "label": e["label"], "repo": e["repo"], "file": e["file"],
              "mmproj_repo": e["enc"][0], "mmproj_file": e["enc"][1],
              "ctx_size": int(ctx), "extra_args": list(e["kv_args"])})
    if changed:
        m["path"], m["mmproj_path"] = "", ""
    return changed
