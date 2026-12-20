#!/usr/bin/env python3
"""Build reader texts from Akkadian sources (one tablet = one text).

    scripts/build_akkadian.py ebl   <slug> --text L/1/8 --stage "Standard Babylonian" --chapter - --ms 1
    scripts/build_akkadian.py oracc <slug> --project aemw/amarna --id P270914
    scripts/build_akkadian.py cdli  <slug> --id 349970

ebl    electronic Babylonian Library corpus (LMU Munich): one manuscript of a chapter is
       taken as the base tablet; the per-line English translation and lemmatisation are eBL's.
oracc  an ORACC project text: signs, lemmata and glosses from the project's JSON, the
       translation from the project's HTML edition (kept in ORACC's own line groups).
cdli   a CDLI artifact whose ATF carries interlinear "#tr.en:" translations.

Raw sources are cached under data/sources/{ebl,oracc,cdli}/ and reused on later runs.
Common options: --title, --period, --label, --check (report only, write nothing).
"""
import argparse
import collections
import html as htmllib
import io
import json
import re
import ssl
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_text import ROOT, SUB, SignList  # noqa: E402
from source_info import atf_info, source_info  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (cuneiform-reader build script)"}
SRC = ROOT / "data/sources"


def http_get(url, accept=None, insecure=False):
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    ctx = ssl._create_unverified_context() if insecure else None
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120, context=ctx) as r:
        return r.read()


def cached(path, fetch):
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(fetch())
    return path


# ----------------------------------------------------------------------------
# Signs
# ----------------------------------------------------------------------------

TENS = {1: "1(u)", 2: "2(u)", 3: "3(u)", 4: "4(u)", 5: "5(u)"}


class Signs:
    """Reading -> OSL sign, for Akkadian transliteration conventions."""

    def __init__(self):
        self.sl = SignList(SRC / "osl/osl.asl", SRC / "osl/ogsl-sl.json")
        self.used = {}
        self.unresolved = collections.Counter()

    def _record(self, name, glyph=None):
        if not name or name in self.used:
            return
        s = self.sl.signs.get(name)
        if s:
            self.used[name] = {"u": s["u"] or glyph, "uname": s["uname"], "values": s["values"][:12]}
        else:
            self.used[name] = {"u": glyph, "uname": None, "values": []}

    def lookup(self, value):
        """value: a reading such as 'ša₂', 'GI₄', 'd', '|A.AN|' -> sign name or None."""
        v = SignList.normalize(value)
        for cand in (v, v.lower()):
            name = self.sl.index.get(cand)
            if name:
                break
        else:
            name = self.sl.by_name(v) or self.sl.by_name(v.upper())
        if name is None and v.lower() in ("m", "f"):
            name = {"m": "DIŠ", "f": "SAL"}[v.lower()]
            name = name if name in self.sl.signs else None
        self._record(name)
        return name

    def sign(self, value, **flags):
        name = self.lookup(value)
        rec = {"v": value, "n": name, "u": self.sl.glyph(name)}
        rec.update({k: v for k, v in flags.items() if v})
        if name is None:
            self.unresolved[value] += 1
        return rec

    def known(self, value, name, glyph, **flags):
        """A sign the source already identified (ORACC gives sign name and glyph)."""
        n = self.sl.by_name(name) if name else None
        if n is None and name:
            n = name
        self._record(n, glyph)
        rec = {"v": value, "n": n, "u": (self.sl.glyph(n) if n in self.sl.signs else None) or glyph}
        rec.update({k: v for k, v in flags.items() if v})
        return rec

    def number(self, text, **flags):
        """A numeral written with digits -> one sign per tens/units group."""
        out = []
        if re.fullmatch(r"\d+", text) and 0 < int(text) < 60:
            n = int(text)
            parts = ([TENS[n // 10]] if n >= 10 else []) + ([f"{n % 10}(diš)"] if n % 10 else [])
            for i, p in enumerate(parts):
                name = self.lookup(p)
                if name and not self.sl.glyph(name):
                    name = self.lookup(p.upper()) or name
                rec = {"v": text if i == 0 else "", "n": name, "u": self.sl.glyph(name), "k": "num"}
                rec.update({k: v for k, v in flags.items() if v})
                out.append(rec)
            if all(r["u"] for r in out):
                return out
        rec = self.sign(text, **flags)
        rec["k"] = "num"
        return [rec]


def gap(**flags):
    r = {"v": "…", "n": None, "u": None, "k": "gap"}
    r.update({k: v for k, v in flags.items() if v})
    return r


def unclear(**flags):
    r = {"v": "x", "n": None, "u": None, "k": "x"}
    r.update({k: v for k, v in flags.items() if v})
    return r


def blank_word(signs):
    return {"t": "".join("…" if s["k"] == "gap" else "x" for s in signs) if len(signs) == 1
            else " ".join("…" if s["k"] == "gap" else "x" for s in signs),
            "lemma": "", "pos": "", "gloss": "", "signs": signs}


# ----------------------------------------------------------------------------
# eBL
# ----------------------------------------------------------------------------

EBL = "https://www.ebl.lmu.de"


def ebl_clean(s):
    """Strip eBL inline markup: @i{...}, @akk{...}, @bib{...}."""
    s = re.sub(r"@bib\{[^}]*\}", "", s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"@\w+\{([^{}]*)\}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def ebl_value(tok, upper=False):
    name = tok.get("name") or tok.get("cleanValue") or ""
    sub = tok.get("subIndex")
    v = name + ("ₓ" if sub is None and tok.get("type") != "Number" else
                (str(sub).translate(SUB) if sub and sub != 1 else ""))
    return v.upper() if upper else v


def ebl_word_signs(tok, signs, det=False):
    out = []
    for p in tok.get("parts", []):
        ty = p.get("type")
        if p.get("erasure") == "ERASED":
            continue
        enc = p.get("enclosureType") or []
        fl = p.get("flags") or []
        flags = {"det": det,
                 "dmg": "r" if "BROKEN_AWAY" in enc else ("d" if "#" in fl else None),
                 "ins": "ACCIDENTAL_OMISSION" in enc or "INTENTIONAL_OMISSION" in enc,
                 "extra": "REMOVAL" in enc,
                 "q": "".join(c for c in fl if c in "?!")}
        if ty == "Determinative":
            out.extend(ebl_word_signs(p, signs, det=True))
        elif ty in ("Variant", "LinguisticGloss", "PhoneticGloss"):
            if ty == "Variant":
                out.extend(ebl_word_signs({"parts": p.get("tokens", p.get("parts", []))[:1]}, signs, det))
            else:
                out.extend(ebl_word_signs(p, signs, det=True))
        elif ty == "Reading":
            out.append(signs.sign(ebl_value(p), **flags))
        elif ty == "Logogram":
            out.append(signs.sign(ebl_value(p, upper=True), **flags))
        elif ty == "Number":
            out.extend(signs.number(p.get("name") or p["cleanValue"], **flags))
        elif ty in ("CompoundGrapheme", "Grapheme"):
            out.append(signs.sign(p.get("cleanValue") or p["value"], **flags))
        elif ty == "UnclearSign":
            out.append(unclear(dmg=flags["dmg"]))
        elif ty in ("UnidentifiedSign",):
            out.append(unclear(dmg=flags["dmg"]))
        elif ty == "UnknownNumberOfSigns":
            out.append(gap(dmg=flags["dmg"]))
        elif p.get("parts"):
            out.extend(ebl_word_signs(p, signs, det))
    return out


def build_ebl(args, signs):
    genre, cat, idx = args.text.split("/")
    q = urllib.parse.quote
    base = f"{EBL}/api/texts/{genre}/{cat}/{idx}"
    key = f"{genre}.{cat}.{idx}"
    text = json.loads(cached(SRC / f"ebl/{key}.json", lambda: http_get(base)).read_text("utf-8"))
    chap_file = SRC / f"ebl/{key}.{args.stage.replace(' ', '_')}.{args.chapter}.json"
    chap = json.loads(cached(chap_file, lambda: http_get(
        f"{base}/chapters/{q(args.stage)}/{q(args.chapter)}")).read_text("utf-8"))

    words_path = SRC / "ebl/words.json"
    words = json.loads(words_path.read_text("utf-8")) if words_path.exists() else {}

    def word_info(lemma_id):
        if lemma_id not in words:
            try:
                w = json.loads(http_get(f"{EBL}/api/words/{q(lemma_id)}"))
                words[lemma_id] = {"lemma": " ".join(w.get("lemma", [])), "pos": ", ".join(w.get("pos", [])),
                                   "gloss": w.get("guideWord", "")}
            except Exception as e:  # dictionary entry missing: keep the lemma id itself
                print(f"  (no eBL dictionary entry for {lemma_id}: {e})")
                words[lemma_id] = {"lemma": re.sub(r" [IVX]+$", "", lemma_id), "pos": "", "gloss": ""}
        return words[lemma_id]

    mss = {m["id"]: m for m in chap["manuscripts"]}
    base_ms = mss[args.ms]

    def ms_name(m):
        return m["museumNumber"].replace(".", " ") if isinstance(m["museumNumber"], str) else str(m["museumNumber"])

    lines, chunks = [], []
    for ln in chap["lines"]:
        cands = [(v, m) for v in ln["variants"] for m in v["manuscripts"]]
        if not cands:
            continue
        variant, ms = next(((v, m) for v, m in cands if m["manuscriptId"] == args.ms), cands[0])
        rec_tokens = variant.get("reconstructionTokens") or []
        out_words = []
        for tok in ms["atfTokens"]:
            ty = tok.get("type")
            if ty in ("Word", "LoneDeterminative"):
                sg = ebl_word_signs(tok, signs, det=(ty == "LoneDeterminative"))
                if not sg:
                    continue
                w = {"t": tok["cleanValue"], "lemma": "", "pos": "", "gloss": "", "signs": sg}
                ids = tok.get("uniqueLemma") or []
                if ids:
                    infos = [word_info(i) for i in ids]
                    w["lemma"] = " + ".join(i["lemma"] for i in infos)
                    w["pos"] = infos[0]["pos"]
                    w["gloss"] = "; ".join(i["gloss"] for i in infos if i["gloss"])
                    if any(i["pos"] in ("DN", "PN", "GN", "RN", "TN", "WN") for i in infos) or \
                            w["lemma"][:1].isupper():
                        w["proper"] = True
                al = tok.get("alignment")
                if al is not None and al < len(rec_tokens) and rec_tokens[al].get("type") == "AkkadianWord":
                    w["norm"] = re.sub(r"[\[\]()?]", "", rec_tokens[al]["cleanValue"])
                out_words.append(w)
            elif ty == "UnclearSign":
                enc = tok.get("enclosureType") or []
                out_words.append(blank_word([unclear(dmg="r" if "BROKEN_AWAY" in enc else None)]))
            elif ty == "UnknownNumberOfSigns":
                enc = tok.get("enclosureType") or []
                out_words.append(blank_word([gap(dmg="r" if "BROKEN_AWAY" in enc else None)]))
        # Merge runs of loose x signs into one pseudo-word so the line reads "x x x".
        merged = []
        for w in out_words:
            if not w["lemma"] and all(s.get("k") in ("x", "gap") for s in w["signs"]) and merged \
                    and not merged[-1]["lemma"] and all(s.get("k") in ("x", "gap") for s in merged[-1]["signs"]):
                merged[-1] = blank_word(merged[-1]["signs"] + w["signs"])
            else:
                merged.append(w)
        lid = ln["number"]
        line = {"words": merged, "id": lid, "label": lid, "para": lid}
        norm = variant.get("reconstruction", "").split("\n")[0]
        norm = re.sub(r"%\w+\s*", "", norm)
        norm = re.sub(r"\(\|+\)|\|+", " ", norm)
        norm = re.sub(r"\s+", " ", norm).strip()
        if norm:
            line["norm"] = norm
        notes = []
        where = " ".join(ms.get("labels", []) + [ms.get("number", "")]).strip()
        if ms["manuscriptId"] != args.ms:
            m = mss[ms["manuscriptId"]]
            notes.append(f"Not on {ms_name(base_ms)}; this line is from {ms_name(m)} ({m['provenance']}), {where}.")
        else:
            line["src"] = where
        for n in re.findall(r"#note:\s*(.*)", ms.get("atf", "")):
            notes.append(ebl_clean(n))
        if notes:
            line["notes"] = notes
        lines.append(line)
        m = re.search(r"#tr\.en[^:]*:\s*(.*)", ln.get("translation") or "")
        chunks.append({"lines": [lid], "para": lid, "text": ebl_clean(m.group(1)) if m else ""})

    words_path.write_text(json.dumps(words, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")

    rec = chap.get("record", {})
    people = lambda role: ", ".join(f"{a['prefix']} {a['name']}" for a in rec.get("authors", []) if a["role"] == role)
    translators = ", ".join(f"{a['prefix']} {a['name']}" for a in rec.get("translators", []) if a.get("language") == "en")
    url = f"{EBL}/corpus/{genre}/{cat}/{idx}/{q(args.stage)}/{q(args.chapter)}"
    stage = args.stage + ("" if args.chapter == "-" else " " + args.chapter)
    credit = [
        "Akkadian text, lemmatisation and translation: ",
        {"text": f"eBL {genre} {'I' * int(cat)}.{idx} {text['name']}, {stage}", "href": url},
        ", electronic Babylonian Library, LMU Munich"
        + (f"; edition by {people('EDITOR')}" if people("EDITOR") else "")
        + (f", revised by {people('REVISION')}" if people("REVISION") else "")
        + (f"; English translation by {translators}" if translators else "")
        + f". The signs are those of one tablet, {ms_name(base_ms)} ({base_ms['provenance']}, {base_ms['period']})"
        + ", not a composite; lines the tablet lacks are taken from the other manuscripts and marked. "
    ]
    return {
        "title": args.title or re.sub(r"\*", "", text["name"]),
        "language": "Akkadian",
        "source": {"kind": "ebl", "label": f"eBL {genre} {'I' * int(cat)}.{idx} · {ms_name(base_ms)}",
                   "url": url, "credit": credit, "alignment": "per-line"},
        "lines": lines, "chunks": chunks,
    }


# ----------------------------------------------------------------------------
# ORACC
# ----------------------------------------------------------------------------

ORACC = "https://oracc.museum.upenn.edu"


def oracc_break(node):
    b = node.get("break")
    return "r" if b == "missing" else ("d" if b == "damaged" else None)


def oracc_gdl(nodes, signs, det=False):
    out = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        flags = {"det": det, "dmg": oracc_break(n),
                 "q": ("?" if n.get("queried") else "") + ("!" if n.get("remarked") else "")}
        if "det" in n:
            out.extend(oracc_gdl(n.get("seq", []), signs, det=True))
        elif n.get("gg") in ("diszless",) or "sexified" in n:
            inner = [g for g in n.get("group", []) if "v" in g or "s" in g]
            for i, g in enumerate(inner):
                f = dict(flags, dmg=oracc_break(g) or flags["dmg"])
                r = signs.known(n.get("form", g.get("v", "")) if i == 0 else "", g.get("gdl_sign"), g.get("utf8"), **f)
                r["k"] = "num"
                out.append(r)
        elif "group" in n:
            out.extend(oracc_gdl(n["group"], signs, det))
        elif "seq" in n:
            out.extend(oracc_gdl(n["seq"], signs, det))
        elif "x" in n:
            out.append(gap(dmg=flags["dmg"]) if n["x"] == "ellipsis" else unclear(dmg=flags["dmg"]))
        elif "v" in n or "s" in n or "n" in n:
            value = n.get("v") or n.get("s") or n.get("form") or ""
            if value in ("x", "X"):
                out.append(unclear(dmg=flags["dmg"]))
                continue
            if n.get("qualified") and isinstance(n["qualified"], list):
                # value(SIGN): the sign is given explicitly
                q = next((g for g in n["qualified"] if g.get("gdl_sign")), n)
                out.append(signs.known(value, q.get("gdl_sign"), q.get("utf8"), **flags))
            elif n.get("gdl_sign") or (n.get("utf8") and n.get("utf8") != "X"):
                out.append(signs.known(value, n.get("gdl_sign"), n.get("utf8"), **flags))
            elif re.fullmatch(r"\d+", value):
                out.extend(signs.number(value, **flags))
            else:
                out.append(signs.sign(value, **flags))
    return out


def oracc_translation(page):
    """[(start line ref, text)] from an ORACC HTML edition."""
    units = []
    for m in re.finditer(r'<td[^>]*class="[^"]*\bxtr\b[^"]*"[^>]*>(.*?)</td>', page, re.S):
        ref = re.search(r'data-tlit-id="([^"]+)"', m.group(0))
        body = re.sub(r'<span class="xtr-label">.*?</span>', "", m.group(1), flags=re.S)
        body = re.sub(r'<span class="marker">.*?</span>', "", body, flags=re.S)
        text = htmllib.unescape(re.sub(r"<[^>]+>", "", body))
        text = re.sub(r"\s+", " ", text).strip()
        if ref and text:
            units.append((ref.group(1), text))
    return units


def apply_alignment(slug, lines, units):
    """Cut the edition's translation units into per-line chunks using data/alignments/<slug>.json.

    Each unit's pieces must reassemble into the unit's text word for word (square brackets,
    which mark restorations, are ignored as characters but their contents are compared).
    Returns (chunks, True) or (units, False) when there is no alignment or it does not verify.
    """
    path = ROOT / f"data/alignments/{slug}.json"
    if not path.exists():
        return units, False
    words = lambda t: re.findall(r"[^\W_]+(?:['’][^\W_]+)*", re.sub(r"[\[\]⸢⸣]", "", t).lower().replace("’", "'"))
    unit_of = {i: n for n, u in enumerate(units) for i in u["lines"]}
    order = {ln["id"]: n for n, ln in enumerate(lines)}
    chunks, seen, problems = [], set(), []
    for ch in json.loads(path.read_text("utf-8"))["chunks"]:
        ids = [str(i) for i in (ch["lines"] if isinstance(ch["lines"], list) else [ch["lines"]])]
        bad = [i for i in ids if i not in unit_of]
        if bad:
            problems.append(f"unknown line id(s) {bad}")
            continue
        if len({unit_of[i] for i in ids}) > 1:
            problems.append(f"chunk {ids} crosses translation units")
        for i in ids:
            if i in seen:
                problems.append(f"line {i} covered twice")
            seen.add(i)
        chunks.append({"lines": ids, "para": units[unit_of[ids[0]]]["para"], "text": ch["text"]})
    missing = [i for i in order if i not in seen]
    if missing:
        problems.append(f"lines not covered: {missing}")
    chunks.sort(key=lambda c: order[c["lines"][0]])
    for n, u in enumerate(units):
        got = words(" ".join(c["text"] for c in chunks if unit_of[c["lines"][0]] == n))
        want = words(u["text"])
        if got != want:
            import difflib
            diff = [d for d in difflib.ndiff(want, got) if d[0] in "+-"]
            problems.append(f"unit starting at line {u['lines'][0]} differs from the edition: " + " ".join(diff[:30]))
    for pr in problems:
        print("  WARNING: alignment:", pr)
    if problems:
        print("  alignment NOT applied")
        return units, False
    print(f"  alignment ok: {len(chunks)} chunks for {len(lines)} lines")
    return chunks, True


def build_oracc(args, signs):
    proj = args.project
    pkey = proj.replace("/", "-")
    zpath = cached(SRC / f"oracc/{pkey}.zip", lambda: http_get(f"{ORACC}/json/{pkey}.zip", insecure=True))
    with zipfile.ZipFile(zpath) as z:
        doc = json.loads(z.read(f"{proj}/corpusjson/{args.id}.json"))
        cat = json.loads(z.read(f"{proj}/catalogue.json"))["members"][args.id]
        meta = json.loads(z.read(f"{proj}/metadata.json"))["config"]
    page = cached(SRC / f"oracc/{pkey}/{args.id}.html",
                  lambda: http_get(f"{ORACC}/{proj}/{args.id}/html", insecure=True)).read_text("utf-8")

    lines, by_ref = [], {}
    cur = None
    surface = ""

    def walk(n):
        nonlocal cur, surface
        if n.get("node") == "d":
            if n.get("type") == "line-start":
                label = re.sub(r"\b0+(\d)", r"\1", n.get("label", "")).strip()
                lid = re.sub(r"[^\w']+", ".", label).strip(".")
                cur = {"words": [], "id": lid, "label": label, "para": lid, "ref": n.get("ref")}
                lines.append(cur)
                by_ref[n.get("ref")] = cur
            elif n.get("type") == "nonx" and lines and n.get("state"):
                note = " ".join(str(n.get(k)) for k in ("extent", "scope", "state") if n.get(k))
                lines[-1].setdefault("notes", []).append("After this line: " + note + ".")
        elif n.get("node") == "l" and cur is not None:
            f = n.get("f", {})
            sg = oracc_gdl(f.get("gdl", []), signs)
            if sg:
                w = {"t": f.get("form") or n.get("frag", ""), "lemma": f.get("cf") or "",
                     "pos": f.get("pos") or "", "gloss": f.get("gw") or "", "signs": sg}
                if w["gloss"] in ("1", "0"):
                    w["gloss"] = ""
                if f.get("norm"):
                    w["norm"] = f["norm"]
                if w["pos"] in ("PN", "DN", "GN", "RN", "TN", "WN", "SN", "EN", "ON", "QN", "MN"):
                    w["proper"] = True
                if f.get("lang") and not f["lang"].startswith("akk"):
                    w["lang"] = f["lang"]
                cur["words"].append(w)
        for c in n.get("cdl", []):
            walk(c)

    walk({"cdl": doc["cdl"]})
    lines = [ln for ln in lines if ln["words"]]

    units = oracc_translation(page)
    order = {ln["ref"]: i for i, ln in enumerate(lines)}
    starts = sorted({order[r] for r, _ in units if r in order})
    text_at = collections.defaultdict(list)
    for r, t in units:
        if r in order:
            text_at[order[r]].append(t)
        else:
            print(f"  (translation unit {r} has no matching line)")
    chunks = []
    if starts and starts[0] != 0:
        starts.insert(0, 0)
    for a, b in zip(starts, starts[1:] + [len(lines)]):
        ids = [ln["id"] for ln in lines[a:b]]
        for ln in lines[a:b]:
            ln["para"] = ids[0]
        chunks.append({"lines": ids, "para": ids[0], "text": " ".join(text_at.get(a, []))})
    if not chunks:
        chunks = [{"lines": [ln["id"] for ln in lines], "para": lines[0]["id"], "text": "", "fallback": True}]
    chunks, aligned = apply_alignment(args.slug, lines, chunks)
    for ln in lines:
        del ln["ref"]

    url = f"{ORACC}/{proj}/{args.id}"
    sender, recipient = cat.get("ancient_author") or "", cat.get("recipient") or ""
    title = args.title or cat.get("designation") or args.id
    credit = [
        "Akkadian text, lemmatisation and translation: ",
        {"text": f"{cat.get('designation', args.id)} ({args.id})", "href": url},
        f", {meta.get('name', proj)} on ORACC"
        + (f", {cat['credits']}" if cat.get("credits") else "")
        + " (CC BY-SA 3.0). "
        + ("The edition translates in groups of lines; these were divided line by line without changing "
           "the wording. " if aligned else "The translation is kept in the edition's own groups of lines. ")
        + (f"Tablet: {cat['mus_no']}. " if cat.get("mus_no") else ""),
    ]
    info = {"sender": sender, "recipient": recipient, "provenience": cat.get("provenience", "")}
    return {
        "title": title, "language": "Akkadian", "info": info,
        "source": {"kind": "oracc", "label": f"{cat.get('designation', args.id)} · {args.id}", "url": url,
                   "credit": credit, "alignment": "per-line" if aligned else "edition"},
        "lines": lines, "chunks": chunks,
    }


# ----------------------------------------------------------------------------
# CDLI (C-ATF)
# ----------------------------------------------------------------------------

CDLI = "https://cdli.earth"


def catf_value(v):
    """C-ATF ASCII -> conventional transliteration: sz -> š, s, -> ṣ, t, -> ṭ, digits -> subscripts."""
    for a, b in (("sz", "š"), ("SZ", "Š"), ("s,", "ṣ"), ("S,", "Ṣ"), ("t,", "ṭ"), ("T,", "Ṭ"),
                 ("s'", "ś"), ("S'", "Ś"), ("j", "ŋ"), ("J", "Ŋ")):
        v = v.replace(a, b)
    v = v.replace("'", "ʾ")
    m = re.fullmatch(r"(\D+?)(\d+|x)", v)
    if m:
        v = m.group(1) + m.group(2).translate(SUB)
    return v


SURFACES = {"obverse": "o", "reverse": "r", "left": "l.e.", "right": "r.e.", "top": "u.e.",
            "bottom": "b.e.", "edge": "e."}


def catf_line(text, signs):
    """One C-ATF text line -> list of words."""
    words = []
    state = {"r": False, "logo": False, "ins": False, "extra": False}
    for raw in text.replace("...", "…").split():
        sg, shown = [], ""
        # tokens: determinatives, brackets, logogram toggles, separators, readings
        for tok in re.findall(r"\{[^}]*\}|<<|>>|[\[\]_<>]|[-.:+]|\([^)]*\)|[^-.:+\[\]_<>{}()]+", raw):
            if tok == "[":
                state["r"] = True; shown += tok
            elif tok == "]":
                state["r"] = False; shown += tok
            elif tok == "_":
                state["logo"] = not state["logo"]
            elif tok == "<<":
                state["extra"] = True
            elif tok == ">>":
                state["extra"] = False
            elif tok == "<":
                state["ins"] = True; shown += tok
            elif tok == ">":
                state["ins"] = False; shown += tok
            elif tok in "-.:+":
                shown += tok
            elif tok.startswith("("):
                # 1(disz)-style counts arrive as "1" + "(disz)"; glue onto the previous sign
                if sg and sg[-1].get("k") == "num":
                    full = sg[-1]["v"] + catf_value(tok)
                    name = signs.lookup(full)
                    sg[-1].update({"v": full, "n": name, "u": signs.sl.glyph(name)})
                    shown += catf_value(tok)
                continue
            else:
                det = tok.startswith("{")
                core = tok.strip("{}")
                if det and "-" in core:
                    # a phonetic gloss written out in full, e.g. AN.NA{a-na-ka-am}
                    for part in core.split("-"):
                        pm = re.fullmatch(r"(.*?)([#?!*]*)", part)
                        val = catf_value(pm.group(1))
                        sg.append(signs.sign(val, det=True, dmg="r" if state["r"] else ("d" if "#" in pm.group(2) else None)))
                    shown += "{" + "-".join(catf_value(re.sub(r"[#?!*]", "", x)) for x in core.split("-")) + "}"
                    continue
                inner_broken = "[" in core or "]" in core
                core = core.replace("[", "").replace("]", "")
                m = re.fullmatch(r"(.*?)([#?!*]*)", core)
                core, marks = m.group(1), m.group(2)
                if not core:
                    continue
                flags = {"det": det, "ins": state["ins"], "extra": state["extra"],
                         "dmg": "r" if (state["r"] or inner_broken) else ("d" if "#" in marks else None),
                         "q": "".join(c for c in marks if c in "?!")}
                if core in ("x", "X"):
                    sg.append(unclear(dmg=flags["dmg"])); val = "x"
                elif core == "…":
                    sg.append(gap(dmg=flags["dmg"])); val = "…"
                elif re.fullmatch(r"\d+", core):
                    sg.extend(signs.number(core, **flags)); val = core
                else:
                    val = catf_value(core)
                    if state["logo"] and not det:
                        val = val.upper()
                    sg.append(signs.sign(val, **flags))
                shown += ("{" + val + "}") if det else val + ("?" if "?" in marks else "")
        if sg:
            words.append({"t": shown, "lemma": "", "pos": "", "gloss": "", "signs": sg})
    return words


def parse_atf(atf, signs):
    lines, chunks = [], []
    surface, cur = "", None
    for raw in atf.splitlines():
        raw = raw.strip()
        if raw.startswith("@"):
            name = raw[1:].split()[0].lower()
            if name in SURFACES:
                surface = SURFACES[name]
            cur = None
            continue
        m = re.match(r"^(\d+'?)\.\s+(.*)$", raw)
        if m:
            label = f"{surface} {m.group(1)}".strip()
            lid = label.replace(" ", ".").replace("..", ".")
            text = re.sub(r"\(\$[^$]*\$\)", "", m.group(2))
            cur = {"words": catf_line(text, signs),
                   "id": lid, "label": label, "para": lid}
            lines.append(cur)
            chunks.append({"lines": [lid], "para": lid, "text": ""})
            continue
        m = re.match(r"^#tr\.(\w+):\s*(.*)$", raw)
        if m and cur is not None:
            if m.group(1) == "en":
                chunks[-1]["text"] = m.group(2).strip()
            elif m.group(1) == "ts":
                cur["norm"] = m.group(2).strip()
            continue
        if raw.startswith("$") and lines:
            lines[-1].setdefault("notes", []).append(raw.lstrip("$ ").strip().capitalize() + ".")
    # Word-level normalisation when the interlinear normalisation has one word per written word.
    for ln in lines:
        nw = ln.get("norm", "").split()
        if nw and len(nw) == len(ln["words"]):
            for w, n in zip(ln["words"], nw):
                w["norm"] = n
    return lines, chunks


def build_cdli(args, signs):
    path = cached(SRC / f"cdli/{args.id}.json",
                  lambda: http_get(f"{CDLI}/artifacts/{args.id}", accept="application/json"))
    art = json.loads(path.read_text("utf-8"))
    art = art[0] if isinstance(art, list) else art
    pnum = "P%06d" % int(args.id)
    lines, chunks = parse_atf(art["inscription"]["atf"], signs)
    url = f"{CDLI}/artifacts/{args.id}"
    desig = re.sub(r"\b0+(\d)", r"\1", art.get("designation", pnum))
    pubs = [p for p in art.get("publications", []) if isinstance(p, dict)]
    credit = [
        "Akkadian text and translation: ",
        {"text": f"CDLI {pnum} ({desig})", "href": url},
        ", Cuneiform Digital Library Initiative. Transliteration, normalisation and the line-by-line "
        "English translation are those of the CDLI record"
        + (f"; tablet {art['museum_no']}" if art.get("museum_no") else "") + ". "
        "CDLI gives no word-by-word glossary for this text, so words show their normalised form only. ",
    ]
    return {
        "title": args.title or desig, "language": "Akkadian",
        "source": {"kind": "cdli", "label": f"{desig} · CDLI {pnum}", "url": url, "credit": credit,
                   "alignment": "per-line"},
        "lines": lines, "chunks": chunks,
    }


def build_atf(args, signs):
    """A hand-keyed edition kept in the repo: data/sources/<file>.atf with #source: header lines."""
    path = SRC / args.file
    atf = path.read_text("utf-8")
    lines, chunks = parse_atf(atf, signs)
    for ln in lines:  # the interlinear line is the editor's own transliteration, not a word-by-word match
        for w in ln["words"]:
            w.pop("norm", None)
    credit = [" ".join(re.findall(r"^#source:\s*(.*)$", atf, re.M)) + " "]
    credit = [re.sub(r"(https?://\S+)", "\\1", credit[0])]
    m = re.search(r"https?://\S+", credit[0])
    if m:
        a, b = credit[0][:m.start()], credit[0][m.end():]
        credit = [a, {"text": "archive.org", "href": m.group(0)}, b]
    return {
        "title": args.title or path.stem, "language": "Akkadian",
        "source": {"kind": "atf", "label": args.label or path.stem, "url": m.group(0) if m else "",
                   "credit": credit, "info": atf_info(atf), "alignment": "per-line"},
        "lines": lines, "chunks": chunks,
    }


# ----------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["ebl", "oracc", "cdli", "atf"])
    ap.add_argument("slug")
    ap.add_argument("--text"); ap.add_argument("--stage"); ap.add_argument("--chapter", default="-")
    ap.add_argument("--ms", type=int, default=1)
    ap.add_argument("--project"); ap.add_argument("--id")
    ap.add_argument("--file"); ap.add_argument("--label")
    ap.add_argument("--title"); ap.add_argument("--period"); ap.add_argument("--group")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    signs = Signs()
    out = {"ebl": build_ebl, "oracc": build_oracc, "cdli": build_cdli, "atf": build_atf}[args.kind](args, signs)
    lines, chunks = out["lines"], out["chunks"]
    nsigns = sum(len(w["signs"]) for ln in lines for w in ln["words"])
    nglyph = sum(1 for ln in lines for w in ln["words"] for s in w["signs"] if s["u"])
    empty = [c["lines"][0] for c in chunks if not c["text"]]
    print(f"{args.slug}: {len(lines)} lines, {nsigns} signs, {nglyph} with glyphs "
          f"({nglyph / max(nsigns, 1):.1%}), {len(signs.used)} distinct signs, {len(chunks)} translation chunks")
    if signs.unresolved:
        print("  unresolved readings:", dict(signs.unresolved.most_common()))
    if empty:
        print("  lines without translation:", empty)
    if args.check:
        return 0

    out["source"]["info"] = source_info(out["source"])
    doc = {"slug": args.slug, "title": out["title"], "language": out["language"], "source": out["source"],
           "stats": {"lines": len(lines), "signs": nsigns, "signs_with_glyph": nglyph,
                     "distinct_signs": len(signs.used)},
           "signs": signs.used, "lines": lines, "paragraphs": [], "chunks": chunks}
    if out.get("info"):
        doc["info"] = out["info"]
    (ROOT / f"data/texts/{args.slug}.json").write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    lib_path = ROOT / "data/library.json"
    lib = json.loads(lib_path.read_text(encoding="utf-8"))
    entry = next((t for t in lib["texts"] if t["slug"] == args.slug), None)
    if entry is None:
        entry = {"slug": args.slug}
        lib["texts"].append(entry)
    first = next(ln for ln in lines if any(s["u"] for w in ln["words"] for s in w["signs"]))
    entry.update({
        "title": out["title"], "language": out["language"], "lines": len(lines),
        "source": out["source"]["label"],
        "incipit": " ".join("".join(s["u"] or "" for s in w["signs"]) for w in first["words"]).strip(),
        "incipit_translit": " ".join(w["t"] for w in first["words"]),
        "incipit_translation": next((c["text"] for c in chunks if first["id"] in c["lines"]), ""),
    })
    if args.period:
        entry["period"] = args.period
    if args.group:
        entry["group"] = args.group
    lib_path.write_text(json.dumps(lib, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
