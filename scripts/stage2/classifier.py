"""Stage 2 failure classifier (v2). FROZEN once results/stage2/classifier.sha256
is written; see PREREGISTRATION_STAGE2.md.

Classifies one Eval B phrase against one article's extracted passages. Input
is library-agnostic: an ordered list of passages {page, chunk, text}, the
article's chars-per-page, and the corpus vocabulary from the publisher XML.

Rules, first match wins. "Contiguous" means the phrase's token sequence
(lowercase \\w+) appears unbroken.
  no_text_layer               article averages < 200 non-whitespace chars/page
  intact                      contiguous inside one passage (not a failure)
  chunk_boundary              contiguous in the article's stream, but only
                              across a passage boundary
  garbled:ligature_or_unicode contiguous after NFKC
  garbled:line_end_hyphenation contiguous after NFKC + joining "word- word"
                              (also soft hyphen, U+2010, U+2011)
  garbled:spacing             letters/digits match after deleting spaces and
                              punctuation and folding diacritics
  garbled:glyph               individual characters substituted or dropped:
                              aligns except <= 2 tokens substituted by a near
                              form (PGC1α->PGC1, β->b) or a dropped 1-2 char
                              token; or, in the best-aligned window, every
                              unmatched phrase token is a substring of the
                              window's letters/digits (mean±standard ->
                              "mean6standard")
  garbled:encoding            article's words < 50% recognisable
  garbled:encoding_partial    the region where the phrase aligns best (window
                              +- 10 tokens, >= 10 words) is < 60% recognisable
                              (a font with a broken encoding)
  table_figure                phrase from a table row / caption, not resolved above
  -- v2: positive evidence for interruption --
  The phrase is cut into maximal fragments, each >= 2 tokens and contiguous
  somewhere in the (NFKC, de-hyphenated) stream, greedily from the left.
  If fragments cover >= 80% of the phrase's tokens:
    inserted_text             fragments in order, every gap <= 20 tokens
                              (running header/footer, line numbers, footnote)
    reading_order             otherwise: gap > 20 tokens or out of order
                              (column interleaving, a table, figure or sidebar
                              placed mid-sentence)
  not_in_pdf_text             residual: the text is not in the extracted
                              stream in recognisable form (XML and PDF wording
                              differ, or the content is missing)

Manual-label convention (used for the held-out validation): when several
garbling defects co-occur, the label is the last normalisation needed in the
order above (ligature < hyphenation < spacing < glyph < encoding), which is
what the rules return.
"""
import bisect, difflib, re, unicodedata
from collections import defaultdict

TOK = re.compile(r"\w+")
HYPH = re.compile(r"(\w)[-­‐‑]\s+(\w)")
FRAG_MIN, COVER_MIN, GAP_MAX = 2, 0.8, 20

def raw_toks(s): return TOK.findall(s.lower())
def nfkc(s): return unicodedata.normalize("NFKC", s)
def dehyph(s): return HYPH.sub(r"\1\2", s)
def fold(s): return "".join(c for c in unicodedata.normalize("NFKD", s) if unicodedata.category(c) not in ("Mn", "Sk"))
def alnum(s): return "".join(TOK.findall(fold(nfkc(s)).lower())).replace("_", "")
def contains(hay, needle): return (" " + " ".join(needle) + " ") in (" " + " ".join(hay) + " ")

def find(hay, needle):
    s = (" " + " ".join(hay) + " ").find(" " + " ".join(needle) + " ")
    return -1 if s < 0 else (" " + " ".join(hay))[:s + 1].count(" ")

def recognisable(text, vocab):
    w = [t for t in raw_toks(text) if t.isalpha() and len(t) >= 3]
    return (sum(1 for t in w if t in vocab) / len(w), len(w)) if w else (1.0, 0)

def glyph_match(P, stream, pos):
    L = len(P); cands = set()
    for j, t in enumerate(P[:3]):
        for i in pos.get(t, []): cands.add(max(0, i - j))
    for st in cands:
        win = stream[st:st + L + 2]
        ops = [o for o in difflib.SequenceMatcher(a=P, b=win, autojunk=False).get_opcodes() if o[0] != "equal"]
        if ops and ops[-1][0] == "insert" and ops[-1][1] == L: ops = ops[:-1]
        if ops and ops[0][0] == "insert" and ops[0][2] == 0: ops = ops[1:]
        if not ops or len(ops) > 2: continue
        ok = True
        for tag, i1, i2, j1, j2 in ops:
            a, b = "".join(P[i1:i2]), "".join(win[j1:j2])
            if tag == "replace" and i2 - i1 <= 2 and j2 - j1 <= 2 and \
                    (difflib.SequenceMatcher(a=a, b=b).ratio() >= 0.6 or (len(a) <= 2 and len(b) <= 2)):
                continue
            if tag == "delete" and i2 - i1 == 1 and len(a) <= 2:
                continue
            ok = False; break
        if ok: return True
    return False

def best_window(P, stream):
    """Start of the len(P)+4 window with most phrase tokens, and that count."""
    Ps = set(P); W = len(P) + 4; best = (0, 0)
    for s in range(0, max(1, len(stream) - W + 1)):
        c = len(Ps & set(stream[s:s + W]))
        if c > best[0]: best = (c, s)
    return best[1], best[0], W

def occurrences(hay, needle, cap=50):
    s, out, n = " " + " ".join(hay) + " ", [], " " + " ".join(needle) + " "
    k = s.find(n)
    while k >= 0 and len(out) < cap:
        out.append(s[:k + 1].count(" ") - 1); k = s.find(n, k + 1)
    return out

def fragments(P, stream):
    """Greedy left-to-right maximal fragments of P (>= FRAG_MIN tokens) that are
    contiguous somewhere in stream. Each fragment's position is then chosen
    among its occurrences to minimise the total gap between consecutive
    fragments (so a common opening like "the overall" is placed next to the
    rest of its sentence, not at its first occurrence in the article).
    Both left-greedy and right-greedy segmentations are tried; the one with
    more coverage, then the smaller total gap, is kept.
    Returns [(phrase_start, length, stream_pos)]."""
    def left_greedy():
        spans, i = [], 0
        while i < len(P):
            hit = None
            for j in range(len(P), i + FRAG_MIN - 1, -1):
                occ = occurrences(stream, P[i:j])
                if occ: hit = (i, j - i, occ); break
            if hit: spans.append(hit); i += hit[1]
            else: i += 1
        return spans
    def right_greedy():
        spans, j = [], len(P)
        while j > 0:
            hit = None
            for i in range(0, j - FRAG_MIN + 1):
                occ = occurrences(stream, P[i:j])
                if occ: hit = (i, j - i, occ); break
            if hit: spans.insert(0, hit); j = hit[0]
            else: j -= 1
        return spans
    best = None
    for spans in (left_greedy(), right_greedy()):
        placed = place(spans)
        if not placed: continue
        cov = sum(f[1] for f in placed)
        gap = sum(abs(placed[k + 1][2] - (placed[k][2] + placed[k][1])) for k in range(len(placed) - 1))
        if best is None or (cov, -gap) > (best[0], -best[1]): best = (cov, gap, placed)
    return best[2] if best else []

def place(spans):
    if not spans: return []
    # dynamic programme over occurrence choices, cost = sum of |gaps|
    prev = {o: (0, [o]) for o in spans[0][2]}
    for k in range(1, len(spans)):
        cur = {}
        for o in spans[k][2]:
            best = None
            for po, (cost, path) in prev.items():
                c = cost + abs(o - (po + spans[k - 1][1]))
                if best is None or c < best[0]: best = (c, path + [o])
            cur[o] = best
        prev = cur
    path = min(prev.values())[1]
    return [(spans[k][0], spans[k][1], path[k]) for k in range(len(spans))]

def classify(phrase, unit_type, passages, chars_per_page, vocab):
    """passages: list of {'page','chunk','text'} for ONE article (any order)."""
    ps = sorted(passages, key=lambda p: (p["page"], p["chunk"]))
    if not ps or chars_per_page < 200: return "no_text_layer"
    P = raw_toks(phrase)
    toks_by_p = [raw_toks(p["text"]) for p in ps]
    if any(contains(t, P) for t in toks_by_p): return "intact"
    stream = [t for t in toks_by_p for t in t]
    if contains(stream, P): return "chunk_boundary"
    full = "\n".join(p["text"] for p in ps)
    if contains(raw_toks(nfkc(full)), raw_toks(nfkc(phrase))): return "garbled:ligature_or_unicode"
    norm = raw_toks(dehyph(nfkc(full)))
    Pn = raw_toks(dehyph(nfkc(phrase)))
    if contains(norm, Pn): return "garbled:line_end_hyphenation"
    if len(alnum(phrase)) >= 20 and alnum(phrase) in alnum(full): return "garbled:spacing"
    pos = defaultdict(list)
    for i, t in enumerate(norm): pos[t].append(i)
    if Pn and glyph_match(Pn, norm, pos): return "garbled:glyph"
    s, c, W = best_window(Pn, norm)
    if c >= max(2, len(Pn) // 2):
        win = alnum(" ".join(norm[s:s + W]))
        miss = [t for t in Pn if t not in set(norm[s:s + W])]
        if miss and all(t in win for t in miss): return "garbled:glyph"
    art_rec = recognisable(full, vocab)[0]
    if art_rec < 0.5: return "garbled:encoding"
    # local encoding check: recognisable share in the region where the phrase
    # aligns best (window +- 20 tokens), not the whole passage
    region = " ".join(norm[max(0, s - 10):s + W + 10])
    rec, n = recognisable(region, vocab)
    if n >= 10 and rec < 0.6: return "garbled:encoding_partial"
    if unit_type in ("table_row", "caption"): return "table_figure"
    fr = fragments(Pn, norm)
    covered = sum(f[1] for f in fr)
    if Pn and covered / len(Pn) >= COVER_MIN and len(fr) >= 2:
        in_order = all(fr[i + 1][2] > fr[i][2] for i in range(len(fr) - 1))
        gaps = [fr[i + 1][2] - (fr[i][2] + fr[i][1]) for i in range(len(fr) - 1)]
        if in_order and all(0 <= g <= GAP_MAX for g in gaps): return "inserted_text"
        return "reading_order"
    return "not_in_pdf_text"
