"""Roaming temperatures (from Z-Waif): each of her replies draws a sampling tier at random, so she now and
then answers a little warmer or wilder than usual. Mostly Temperate; sometimes Tempered; rarely Blazing,
which also breaks her out of loops. The whole reply (continuations after a [recall] or [look] included)
uses the one tier. Her memories and tidy-ups keep the plain `sampling` settings.

How it's drawn (roam.draw):
- "bag" (default), "Grab 100", like Tetris pieces: each tier gets its share of 100 slots by its odds, the bag
  is shuffled, and each reply takes the next one; an empty bag is refilled and shuffled again. So the rates
  are guaranteed (exactly 90/8/2 in every 100 replies) and only the order is random. The bag is kept in
  data/state/roam_bag.json after every draw (not in config), so closing Z-Arc never loses its place; changing
  the tiers or their odds starts a fresh bag.
- "random": each reply drawn on its own by its odds.
Both use the operating system's own randomness (secrets.SystemRandom), not a seeded generator.

config "roam": {"enabled": "on"|"off", "draw": "bag"|"random", "tiers": [{"name", "odds", "sampling": {...}}, ...],
                "heat_tier": name, "heat_replies": n}
The loop guard can "heat up" instead of a soft reset: her next heat_replies replies use heat_tier.
"""
import secrets

from ..jsonio import read_json, write_json
from ..paths import STATE_DIR

_rng = secrets.SystemRandom()
BAG_PATH = STATE_DIR / "roam_bag.json"
BAG_SIZE = 100
_bag = None                     # {"sig": [[name, odds], ...], "left": [name, ...]}


def enabled(cfg: dict) -> bool:
    return str((cfg.get("roam") or {}).get("enabled", "on")).lower() in ("on", "true", "1", "yes")


def tiers(cfg: dict) -> list:
    out = []
    for t in (cfg.get("roam") or {}).get("tiers") or []:
        try:
            odds = float(t.get("odds", 0))
        except (TypeError, ValueError):
            continue
        if odds > 0 and isinstance(t.get("sampling"), dict):
            out.append({"name": str(t.get("name") or f"tier {len(out) + 1}"), "odds": odds,
                        "sampling": dict(t["sampling"])})
    return out


def find(cfg: dict, name: str) -> dict | None:
    for t in tiers(cfg):
        if t["name"].lower() == str(name).lower():
            return t
    return None


def mode(cfg: dict) -> str:
    return "random" if str((cfg.get("roam") or {}).get("draw", "bag")).lower() == "random" else "bag"


def shares(ts: list) -> dict:
    """Each tier's slots in a bag of 100, by its odds (any total; largest remainders get the leftovers;
    a tier with any odds gets at least one slot)."""
    total = sum(t["odds"] for t in ts) or 1
    raw = {t["name"]: t["odds"] * BAG_SIZE / total for t in ts}
    out = {n: max(1, int(v)) for n, v in raw.items()}
    while sum(out.values()) < BAG_SIZE:
        n = max(raw, key=lambda k: raw[k] - out[k]); out[n] += 1
    while sum(out.values()) > BAG_SIZE:
        n = max((k for k in out if out[k] > 1), key=lambda k: out[k] - raw[k]); out[n] -= 1
    return out


def _sig(ts: list) -> list:
    return [[t["name"], t["odds"]] for t in ts]


def _load_bag(ts: list) -> dict:
    global _bag
    if _bag is None:
        b = read_json(BAG_PATH, default=None)
        _bag = b if isinstance(b, dict) and isinstance(b.get("left"), list) else {"sig": [], "left": []}
    if _bag.get("sig") != _sig(ts):                 # tiers or odds changed: a fresh bag
        _bag = {"sig": _sig(ts), "left": []}
    return _bag


def draw(cfg: dict) -> dict | None:
    """A tier for one reply (from the bag, or by its odds when roam.draw is "random"), or None when roaming is off."""
    ts = tiers(cfg)
    if not enabled(cfg) or not ts:
        return None
    if mode(cfg) == "random":
        return _rng.choices(ts, weights=[t["odds"] for t in ts], k=1)[0]
    bag = _load_bag(ts)
    names = {t["name"]: t for t in ts}
    bag["left"] = [n for n in bag["left"] if n in names]
    if not bag["left"]:
        bag["left"] = [n for n, k in shares(ts).items() for _ in range(k)]
        _rng.shuffle(bag["left"])
    name = bag["left"].pop(0)
    try:
        write_json(BAG_PATH, bag)
    except OSError:
        pass                                        # (an unsaved bag only means a fresh one next start)
    return names[name]


def describe(cfg: dict) -> str:
    """For the Settings tooltip: the odds as set in config.json, and what's left in the current bag."""
    ts = tiers(cfg)
    if not ts:
        return "No tiers are set (config.json, \"roam\" -> \"tiers\")."
    total = sum(t["odds"] for t in ts) or 1
    odds = ", ".join("%s %g%%" % (t["name"], round(t["odds"] * 100 / total, 2)) for t in ts)
    if mode(cfg) == "random":
        return f"Each reply is drawn on its own by its odds: {odds}."
    sh, bag = shares(ts), _load_bag(ts)
    left = {t["name"]: bag["left"].count(t["name"]) for t in ts}
    n = sum(left.values())
    each = ", ".join("%d %s" % (sh[t["name"]], t["name"]) for t in ts)
    rest = ", ".join("%d %s" % (left[t["name"]], t["name"]) for t in ts)
    text = ("Drawn from a bag of 100, shuffled (like Tetris pieces): exactly " + each
            + " in every 100 replies, in random order. Odds as set: " + odds + ".")
    return text + (" Left in this bag: " + rest + " (" + str(n) + " of 100)." if n else " A fresh bag starts with her next reply.")
