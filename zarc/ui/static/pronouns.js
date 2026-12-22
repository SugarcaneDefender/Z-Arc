// Her, him or them in Z-Arc's own wording on screen: the same rules as zarc/pronouns.py (keep the two in step).
// Only Z-Arc's wording is changed: never conversation text, memories, the card or the lorebook (anything
// inside an element marked data-raw, and anything typed into a box).
(function () {
  const FORMS = {
    he: { she: "he", pos: "his", obj: "him", hers: "his", self: "himself" },
    they: { she: "they", pos: "their", obj: "them", hers: "theirs", self: "themself" },
  };
  const OBJECT_NEXT = new Set(("to and or a an the that this these those what when where while if as at in on for from with " +
    "by about up down out off back again too so but now then know once feel go be more less anything something nothing how " +
    "why who which than into over through until before after yet also later here there whether away around right straight one " +
    "some all any every each is was are were will would can could should might must has have had does did do doesn't don't " +
    "isn't won't can't speak say tell see hear think far close closer awake asleep alone warm quiet partway halfway").split(" "));
  // after "her", always hers: "her first line", "her own voice", "her next reply"
  const OWNER_NEXT = new Set("first last next own new old other whole usual only best favourite favorite very main little recent latest".split(" "));
  const OBJECT_AFTER = new Set("let lets letting make makes made help helps helped hear hears heard watch watches".split(" "));
  const ADVERBS = "also|still|only|always|never|just|really|usually|sometimes|often|then|now|already|even|simply|quietly|actually|probably|rarely";
  const MODALS = new Set(["can", "will", "would", "could", "should", "might", "must", "may"]);
  const IRREGULAR = { is: "are", was: "were", has: "have", does: "do", "doesn't": "don't", "isn't": "aren't", "wasn't": "weren't", "hasn't": "haven't", goes: "go" };
  const PARTICIPLE = /^\s+(been|got|gotten|had|gone|written|done|said|made|found|lost|heard|thought|felt)\b/i;
  const caseLike = (src, w) => src.length > 1 && src === src.toUpperCase() ? w.toUpperCase() : (src[0] === src[0].toUpperCase() ? w[0].toUpperCase() + w.slice(1) : w);
  function plural(w) {
    const low = w.toLowerCase();
    if (IRREGULAR[low]) return caseLike(w, IRREGULAR[low]);
    if (low.length > 3 && low.endsWith("ies")) return w.slice(0, -3) + "y";
    if (low.length > 3 && /(ss|sh|ch|x|zz|o)es$/.test(low)) return w.slice(0, -2);
    if (low.length > 2 && low.endsWith("s") && !low.endsWith("ss") && !low.endsWith("us")) return w.slice(0, -1);
    return w;
  }
  function swap(text, p) {
    const f = FORMS[p];
    if (!f || !text || !/\b(she|her)/i.test(text)) return text;
    const re = /\b(she's|she'd|she'll|she|herself|hers|her)\b/gi;
    let out = "", pos = 0, m;
    while ((m = re.exec(text))) {
      if (m.index < pos) continue;
      const word = m[0], low = word.toLowerCase(), after = text.slice(m.index + word.length);
      out += text.slice(pos, m.index);
      pos = m.index + word.length;
      if (low === "she's") out += caseLike(word, p === "they" ? (PARTICIPLE.test(after) ? "they've" : "they're") : "he's");
      else if (low === "she'd" || low === "she'll") out += caseLike(word, f.she + low.slice(3));
      else if (low === "she") {
        out += caseLike(word, f.she);
        if (p === "they") {
          const mm = after.match(new RegExp("^((?:\\s+(?:" + ADVERBS + "))*)(\\s+)([A-Za-z']+)"));
          if (mm && !MODALS.has(mm[3].toLowerCase())) { out += mm[1] + mm[2] + plural(mm[3]); pos += mm[0].length; re.lastIndex = pos; }
        }
      }
      else if (low === "herself") out += caseLike(word, f.self);
      else if (low === "hers") out += caseLike(word, f.hers);
      else {
        const nxt = after.match(/^\s*([A-Za-z'-]+)/), ends = /^\s*($|[.,;:!?()[\]"'—–-]|\n)/.test(after);
        const prev = text.slice(0, m.index).match(/([A-Za-z']+)\s*$/);
        const owner = !!(nxt && OWNER_NEXT.has(nxt[1].toLowerCase()));
        const obj = !owner && (ends || (nxt && OBJECT_NEXT.has(nxt[1].toLowerCase()))
          || (prev && OBJECT_AFTER.has(prev[1].toLowerCase()) && nxt && !nxt[1].toLowerCase().endsWith("s")));
        out += caseLike(word, obj ? f.obj : f.pos);
      }
    }
    return out + text.slice(pos);
  }
  let current = "she", observer = null;
  // Hers and yours, never re-worded: the message log, memories and notes (.quote), prompts as sent (pre.raw),
  // matched words (.kw), the card's Her view, and anything typed into a box.
  const SKIP = "textarea, input, [data-raw], [contenteditable], script, style, .quote, pre.raw, .kw, #card-sees";
  // The wording as written (before any swap) and what was last written in its place, so a change of mind
  // (Him, then Them, then Her) always starts from the original, and new text the page puts in is noticed.
  const ORIG = new WeakMap(), WROTE = new WeakMap();
  function fixText(node, value, set) {
    if (WROTE.get(node) !== value) ORIG.set(node, value);       // new wording from the page itself
    const t = swap(ORIG.get(node), current);
    WROTE.set(node, t);
    if (t !== value) set(t);
  }
  function fixNode(node) {
    if (node.nodeType === 3) {
      const el = node.parentElement;
      if (!el || el.closest(SKIP)) return;
      fixText(node, node.nodeValue, t => { node.nodeValue = t; });
      return;
    }
    if (node.nodeType !== 1) return;
    const box = node.matches("textarea, input");          // what's typed in it is yours; its hint isn't
    if (node.closest(SKIP) && !(box && !node.parentElement.closest(SKIP.replace("textarea, input, ", "")))) return;
    for (const a of ["title", "placeholder", "aria-label"]) {
      const v = node.getAttribute(a);
      if (!v) continue;
      if (!node.__zp) node.__zp = {};
      if (node.__zp[a] === undefined || node.__zp[a].wrote !== v) node.__zp[a] = { orig: v, wrote: v };
      const t = swap(node.__zp[a].orig, current);
      node.__zp[a].wrote = t;
      if (t !== v) node.setAttribute(a, t);
    }
    if (!box) for (const c of node.childNodes) fixNode(c);
  }
  // pronouns.set("he" | "they" | "she"): rewrites the page now, and everything added to it from then on.
  window.pronouns = {
    swap: t => swap(t, current),
    set(p) {
      p = FORMS[p] ? p : "she";
      if (p === current) return;
      current = p;
      if (observer) { observer.disconnect(); observer = null; }
      fixNode(document.body);                        // (back to "she": the original wording comes back)
      if (p === "she") return;
      observer = new MutationObserver(list => {
        for (const r of list) {
          if (r.type === "characterData") fixNode(r.target);
          else if (r.type === "attributes") fixNode(r.target);
          else r.addedNodes.forEach(fixNode);
        }
      });
      observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["title", "placeholder", "aria-label"] });
    },
  };
})();
