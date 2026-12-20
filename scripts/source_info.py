#!/usr/bin/env python3
"""The reader's footer: a text's source as plain label / value rows.

source_info(source) turns a text's `source` record into `[[label, [segment, ...]], ...]`, where a
segment is a string or {"text", "href"}. Both builders call it; run this file directly to refresh
the rows in every data/texts/*.json without rebuilding.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def atf_info(atf):
    """`#info: Label | value` header lines of a hand-keyed ATF file."""
    rows = []
    for label, value in re.findall(r"^#info:\s*(.*?)\s*\|\s*(.*?)\s*$", atf, re.M):
        if re.fullmatch(r"https?://\S+", value):
            rows.append([label, [{"text": re.sub(r"^https?://([^/]+).*$", r"\1", value), "href": value}]])
        else:
            rows.append([label, [value]])
    return rows


def source_info(src):
    if "etcsl" in src:
        n = src["etcsl"]
        return [
            ["Text", [{"text": f"ETCSL c.{n}", "href": src["transliteration"]},
                      ", composite of Old Babylonian manuscripts"]],
            ["Translation", [{"text": f"ETCSL t.{n}", "href": src["translation"]}]],
            ["Publisher", ["The Electronic Text Corpus of Sumerian Literature, University of Oxford"]],
            ["Licence", ["© ETCSL project, non-commercial use"]],
            ["Line division", ["Paragraph translation divided by line, wording unchanged"
                               if src.get("alignment") == "per-line" else "By ETCSL paragraph"]],
        ]
    kind = src.get("kind")
    if kind == "atf":
        return src.get("info") or []
    link = src["credit"][1]
    rest = "".join(c for c in src["credit"][2:] if isinstance(c, str))
    rows = []
    if kind == "oracc":
        m = re.match(r", (.*?) on ORACC(?:, (.*?))? \(CC BY-SA 3\.0\)\. ", rest)
        rows.append(["Source", [link, f", {m.group(1)} on ORACC"]])
        ed = re.match(r"Edition by (.*?)\.", m.group(2) or "")
        if ed:
            rows.append(["Edition", [ed.group(1)]])
        rows.append(["Licence", ["CC BY-SA 3.0"]])
        tab = re.search(r"Tablet: (.*?)\. $", rest)
        if tab:
            rows.append(["Tablet", [tab.group(1)]])
        rows.append(["Line division", ["Edition's line groups divided by line, wording unchanged"
                                       if src.get("alignment") == "per-line" else "Edition's line groups"]])
    elif kind == "ebl":
        rows.append(["Source", [link, ", electronic Babylonian Library, LMU Munich"]])
        m = re.search(r"; edition by (.*?)(?:, revised by (.*?))?(?:; English translation by (.*?))?\. The signs", rest)
        if m and m.group(1):
            rows.append(["Edition", [m.group(1) + (f"; revised by {m.group(2)}" if m.group(2) else "")]])
        if m and m.group(3):
            rows.append(["Translation", [m.group(3)]])
        tab = re.search(r"one tablet, (.*?), not a composite", rest)
        if tab:
            rows.append(["Tablet", [tab.group(1) + "; lines it lacks supplied from other manuscripts, marked"]])
    elif kind == "cdli":
        rows.append(["Source", [link, ", Cuneiform Digital Library Initiative"]])
        rows.append(["Transliteration, translation", ["CDLI record"]])
        tab = re.search(r"; tablet (.*?)\. CDLI", rest)
        if tab and tab.group(1).strip(" —"):
            rows.append(["Tablet", [tab.group(1).strip(" —")]])
        rows.append(["Word glosses", ["None in the CDLI record"]])
    return rows


def main():
    for path in sorted((ROOT / "data" / "texts").glob("*.json")):
        doc = json.loads(path.read_text("utf-8"))
        src = doc["source"]
        if src.get("kind") == "atf":
            atfs = [p for p in (ROOT / "data" / "sources").rglob("*.atf")
                    if src.get("url") and src["url"] in p.read_text("utf-8")]
            if atfs:
                src["info"] = atf_info(atfs[0].read_text("utf-8"))
        src["info"] = source_info(src)
        path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(path.stem, len(src["info"]), "rows")


if __name__ == "__main__":
    sys.exit(main())
