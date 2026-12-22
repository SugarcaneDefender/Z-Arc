"""Recall: keyword search (BM25) over past exchanges and episodes.

Rebuilt from the event log and episodes on every start, so importing history (or editing
memories) is picked up automatically. Later stages can add embeddings on the NPU; this
gives a solid, explainable baseline with no extra models.
"""

import math
import re
from collections import Counter, defaultdict

STOPWORDS = set("""
a about above after again against all am an and any are aren't as at be because been before
being below between both but by can can't cannot could couldn't did didn't do does doesn't
doing don't down during each few for from further get got gonna had hadn't has hasn't have
haven't having he he'd he'll he's her here here's hers herself him himself his how how's i
i'd i'll i'm i've if in into is isn't it it's its itself just let's like me more most mustn't
my myself no nor not now of off oh ok okay on once only or other ought our ours ourselves out
over own really right same she she'd she'll she's should shouldn't so some such than that
that's the their theirs them themselves then there there's these they they'd they'll they're
they've this those through to too um uh under until up very was wasn't we we'd we'll we're
we've well were weren't what what's when when's where where's which while who who's whom why
why's will with won't would wouldn't yeah yes you you'd you'll you're you've your yours
yourself yourselves maybe think know going thing things something also still even much
talk talks talked talking say says said saying tell tells told telling ask asks asked asking
mean means meant stuff lot bit way ways kind sort guess suppose wonder wondering recently
lately today tonight yesterday tomorrow now then soon later while bit okay yeah haha lol
want wants wanted need needs needed like liked likes feel feels felt look looks looked
remember remembers remembered forget forgot talkin gonna wanna gotta
""".split())

WORD = re.compile(r"[a-z0-9][a-z0-9'\-]*")


def norm(word: str) -> str:
    """One word reduced the way terms() reduces it, so matches can be found in the original text."""
    m = WORD.search(word.lower())
    if not m:
        return ""
    w = m.group(0).strip("'-")
    return w[:-2] if w.endswith("'s") else w


def excerpt(text: str, hits, window: int = 12) -> str:
    """Just the parts of text around the matched words, with a few words either side.

    Overlapping stretches are joined; gaps are marked with an ellipsis. Returns "" when none
    of the words appear (the caller then falls back to the start of the text).
    """
    words = text.split()
    hits = set(hits)
    at = [i for i, w in enumerate(words) if norm(w) in hits]
    if not at:
        return ""
    spans = []
    for i in at:
        lo, hi = max(0, i - window), min(len(words), i + window + 1)
        if spans and lo <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], hi)
        else:
            spans.append([lo, hi])
    pieces = [" ".join(words[lo:hi]) for lo, hi in spans]
    out = " ... ".join(pieces)
    if spans[0][0] > 0:
        out = "..." + out
    if spans[-1][1] < len(words):
        out += "..."
    return out


def terms(text: str) -> list:
    out = []
    for w in WORD.findall(text.lower()):
        w = w.strip("'-")
        if len(w) < 3 or w in STOPWORDS:
            continue
        if w.endswith("'s"):
            w = w[:-2]
        out.append(w)
    return out


class Recall:
    def df_weight(self, term: str, n: int) -> float:
        return math.log(1 + (n - self.df[term] + 0.5) / (self.df[term] + 0.5))

    K1 = 1.4
    B = 0.75

    def __init__(self):
        self.docs = {}                  # id -> {"kind", "text", "ts", "event_ids"}
        self.tf = {}                    # id -> Counter
        self.df = defaultdict(int)
        self.total_len = 0

    def add(self, doc_id: str, kind: str, text: str, ts: str, event_ids=(), **meta) -> None:
        if doc_id in self.docs or not text.strip():
            return
        counts = Counter(terms(text))
        if not counts:
            return
        self.docs[doc_id] = {"kind": kind, "text": text, "ts": ts, "event_ids": list(event_ids), **meta}
        self.tf[doc_id] = counts
        for t in counts:
            self.df[t] += 1
        self.total_len += sum(counts.values())

    def search(self, query: str, limit: int = 3, min_score: float = 0.0, exclude=(), min_terms: int = 2,
               boost: dict | None = None):
        """BM25: each matched word counts by how rare it is across all her memories (its IDF), so a
        rare word like "drywall" weighs far more than a common one. boost multiplies the score by kind,
        e.g. {"episode": 1.15}: a memory she wrote herself counts a little more than a raw exchange."""
        boost = boost or {}
        q = set(terms(query))
        n = len(self.docs)
        if not q or not n:
            return []
        avg = self.total_len / n
        exclude = set(exclude)
        scored = []
        for doc_id, counts in self.tf.items():
            if doc_id in exclude:
                continue
            hits = q.intersection(counts)
            if len(hits) < min(min_terms, len(q)):
                continue
            dl = sum(counts.values())
            score = 0.0
            for t in hits:
                idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                f = counts[t]
                score += idf * f * (self.K1 + 1) / (f + self.K1 * (1 - self.B + self.B * dl / avg))
            score *= float(boost.get(self.docs[doc_id]["kind"], 1.0))
            if score >= min_score:
                scored.append((score, doc_id, sorted(hits, key=lambda t: -self.df_weight(t, n))))
        scored.sort(reverse=True)
        return [{"id": d, "score": round(s, 2), "hits": h, **self.docs[d]} for s, d, h in scored[:limit]]
