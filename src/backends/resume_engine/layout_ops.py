"""
Ajustes livres ("ops"): descrevem, de forma declarativa e validada, mudanças em parágrafos do currículo gerado
que o motor não tem como botão. A IA não executa código: ela só escolhe ONDE (seção, tipo de linha, trecho de
texto) e O QUE mudar (formatação de parágrafo/trecho, texto, marcador, linha, ocultar, inserir).

  {"label": "...", "section": "<id>"|"*", "role": "heading|title|desc|text|any", "contains": "texto", "nth": 1,
   "set": {...}}  ou  {..., "insert": {"where": "after"|"before", "text": "...", "rule": true}}
"""

import copy
import re
import unicodedata

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph

ROLES = ("heading", "title", "desc", "text", "any")
BOOL_RUN = ("bold", "italic", "underline", "strike", "uppercase")
BOOL_PARA = ("keep_with_next", "page_break_before", "hide")
BULLET_CHARS = {"•", "-", "▪", "–", "⇨", "➢", "→", "*", "none"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NUMS = {  # campo: (mínimo, máximo)
    "size": (4, 96), "indent": (0, 120), "hanging": (0, 40), "space_before": (0, 80), "space_after": (0, 80),
    "line_height": (0.8, 2.5),
}


def _plain(text) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text).strip().lower()


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def _rule_spec(value):
    if value is None:
        return None
    if isinstance(value, dict):
        color = value.get("color") if HEX.match(str(value.get("color", ""))) else "#000000"
        width = value.get("width", 0.75)
        width = min(max(float(width), 0.25), 6) if isinstance(width, (int, float)) and not isinstance(width, bool) else 0.75
        return {"color": color, "width": width}
    return False


def sanitize_ops(raw) -> list:
    """Descarta tudo que não for do esquema (nunca confia na saída da IA)."""
    ops = []
    if not isinstance(raw, list):
        return ops
    for item in raw[:30]:
        if not isinstance(item, dict):
            continue
        op = {"label": _text(item.get("label"), 120) or "Ajuste personalizado",
              "section": _text(item.get("section"), 80) or "*",
              "role": item.get("role") if item.get("role") in ROLES else "any"}
        if _text(item.get("contains"), 80):
            op["contains"] = _text(item.get("contains"), 80)
        nth = item.get("nth")
        if isinstance(nth, int) and not isinstance(nth, bool) and nth != 0 and abs(nth) <= 50:
            op["nth"] = nth

        spec = item.get("set") if isinstance(item.get("set"), dict) else {}
        clean = {}
        for key in BOOL_RUN + BOOL_PARA:
            if isinstance(spec.get(key), bool):
                clean[key] = spec[key]
        for key, (lo, hi) in NUMS.items():
            value = spec.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                clean[key] = round(min(max(float(value), lo), hi), 2)
        for key in ("color", "fill", "highlight"):
            if HEX.match(str(spec.get(key, ""))):
                clean[key] = spec[key].lower()
        if isinstance(spec.get("font"), str) and 1 < len(spec["font"].strip()) <= 40:
            clean["font"] = spec["font"].strip()
        if spec.get("align") in ("left", "center", "right", "justify"):
            clean["align"] = spec["align"]
        for key in ("prefix", "suffix"):
            if _text(spec.get(key), 60):
                clean[key] = spec[key][:60]
        replace = spec.get("replace")
        if isinstance(replace, dict) and _text(replace.get("find"), 80):
            clean["replace"] = {"find": _text(replace["find"], 80), "with": str(replace.get("with", ""))[:80]}
        if spec.get("bullet") in BULLET_CHARS:
            clean["bullet"] = spec["bullet"]
        for key in ("border_top", "border_bottom"):
            if key in spec:
                value = _rule_spec(spec[key])
                if value is not False:
                    clean[key] = value
        if clean:
            op["set"] = clean
        insert = item.get("insert")
        if isinstance(insert, dict) and insert.get("where") in ("after", "before") and (
                _text(insert.get("text"), 200) or insert.get("rule") is True):
            op["insert"] = {"where": insert["where"], "text": _text(insert.get("text"), 200),
                            "rule": bool(insert.get("rule")), "bold": bool(insert.get("bold")),
                            "size": round(min(max(float(insert["size"]), 4), 40), 1)
                            if isinstance(insert.get("size"), (int, float)) and not isinstance(insert.get("size"), bool) else None}
        if "set" in op or "insert" in op:
            ops.append(op)
    return ops


# ------------------------------------------------------------------ localizar parágrafos

def paragraph_role(p: Paragraph, tags: dict) -> str:
    if tags.get(("role", id(p._p))) == "heading":
        return "heading"
    runs = p.runs
    if runs and runs[0].text.endswith("\t") and len(runs[0].text.strip()) <= 2:
        return "desc"  # linha com marcador
    if p.paragraph_format.keep_with_next and any(r.bold for r in runs):
        return "title"
    return "text"


def all_paragraphs(doc):
    return [Paragraph(p, doc._body) for p in doc.element.body.iter(qn("w:p"))]


def select(doc, op, tags) -> list:
    found = []
    for p in all_paragraphs(doc):
        text = p.text.strip()
        if not text:
            continue
        sid = tags.get(id(p._p), "header")
        if op["section"] != "*" and sid != op["section"]:
            continue
        role = paragraph_role(p, tags)
        if op["role"] == "desc" and role not in ("desc", "text"):
            continue
        if op["role"] not in ("any", "desc") and role != op["role"]:
            continue
        if op.get("contains") and _plain(op["contains"]) not in _plain(text):
            continue
        found.append(p)
    nth = op.get("nth")
    if nth and found:
        index = nth - 1 if nth > 0 else nth
        found = [found[index]] if -len(found) <= index < len(found) else []
    return found


def outline(doc, tags, limit=60) -> list[str]:
    lines, seen = [], {}
    for p in all_paragraphs(doc):
        if not p.text.strip():
            continue
        key = (tags.get(id(p._p), "header"), paragraph_role(p, tags))
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= 3:  # poucos exemplos de cada tipo, para caber todas as seções no prompt
            lines.append(f"{key[0]} | {key[1]} | {p.text.strip()[:60]}")
        if len(lines) >= limit:
            break
    return lines


# ------------------------------------------------------------------ aplicar

def _rgb(color):
    return color.lstrip("#").upper()


def _set_border(p, side, spec):
    pPr = p._p.get_or_add_pPr()
    borders = pPr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        pPr.append(borders)
    for old in borders.findall(qn(f"w:{side}")):
        borders.remove(old)
    if spec:
        el = OxmlElement(f"w:{side}")
        for attr, value in (("val", "single"), ("sz", str(max(int(spec["width"] * 8), 2))), ("space", "1"), ("color", _rgb(spec["color"]))):
            el.set(qn(f"w:{attr}"), value)
        borders.append(el)


def _apply_set(p: Paragraph, spec: dict):
    f = p.paragraph_format
    if spec.get("hide"):
        for r in list(p._p.findall(qn("w:r"))) + list(p._p.findall(qn("w:hyperlink"))):
            p._p.remove(r)
        f.space_before = f.space_after = Pt(0)
        f.line_spacing = Pt(1)
        return
    runs = p.runs
    if "bullet" in spec and runs and runs[0].text.endswith("\t") and len(runs[0].text.strip()) <= 2:
        if spec["bullet"] == "none":
            p._p.remove(runs[0]._r)
            runs = p.runs
            f.first_line_indent = Pt(0)
        else:
            runs[0].text = spec["bullet"] + "\t"
    elif "bullet" in spec and spec["bullet"] != "none" and runs:
        first = copy.deepcopy(runs[0]._r)
        p._p.find(qn("w:r")).addprevious(first)
        runs = p.runs
        runs[0].text = spec["bullet"] + "\t"
        runs[0].bold = False
        hang = 14
        f.left_indent = Pt((f.left_indent.pt if f.left_indent else 0) + hang)
        f.first_line_indent = Pt(-hang)
    for key, value in (spec.get("replace") and [("replace", spec["replace"])] or []):
        for r in runs:
            if value["find"] in r.text:
                r.text = r.text.replace(value["find"], value["with"])
    if "prefix" in spec and runs:
        target = next((r for r in runs if r.text.strip() and not r.text.endswith("\t")), runs[0])
        target.text = spec["prefix"] + target.text
    if "suffix" in spec and runs:
        runs[-1].text = runs[-1].text + spec["suffix"]
    for r in p.runs:
        for key in ("bold", "italic", "underline", "strike"):
            if key in spec:
                setattr(r.font, "strike" if key == "strike" else key, spec[key])
        if "size" in spec:
            r.font.size = Pt(round(spec["size"] * 2) / 2)
        if "color" in spec:
            from docx.shared import RGBColor
            r.font.color.rgb = RGBColor.from_string(_rgb(spec["color"]))
        if "font" in spec:
            r.font.name = spec["font"]
            rfonts = r._r.get_or_add_rPr().get_or_add_rFonts()
            for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
                rfonts.set(qn(f"w:{attr}"), spec["font"])
        if "highlight" in spec:
            rPr = r._r.get_or_add_rPr()
            shd = OxmlElement("w:shd")
            for attr, value in (("val", "clear"), ("color", "auto"), ("fill", _rgb(spec["highlight"]))):
                shd.set(qn(f"w:{attr}"), value)
            rPr.append(shd)
        if spec.get("uppercase") is not None and not (r.text.endswith("\t") and len(r.text.strip()) <= 2):
            r.text = r.text.upper() if spec["uppercase"] else r.text
    if "align" in spec:
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        f.alignment = {"left": A.LEFT, "center": A.CENTER, "right": A.RIGHT, "justify": A.JUSTIFY}[spec["align"]]
    if "indent" in spec:
        hanging = -(f.first_line_indent.pt) if f.first_line_indent and f.first_line_indent.pt < 0 else 0
        f.left_indent = Pt(spec["indent"] + hanging)
    if "hanging" in spec:
        base = (f.left_indent.pt if f.left_indent else 0) - (-(f.first_line_indent.pt) if f.first_line_indent and f.first_line_indent.pt < 0 else 0)
        f.left_indent = Pt(base + spec["hanging"])
        f.first_line_indent = Pt(-spec["hanging"])
    for key in ("space_before", "space_after"):
        if key in spec:
            setattr(f, key, Pt(spec[key]))
    if "line_height" in spec:
        f.line_spacing = spec["line_height"]
    for key in ("keep_with_next", "page_break_before"):
        if key in spec:
            setattr(f, key, spec[key])
    if "fill" in spec:
        pPr = p._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        for attr, value in (("val", "clear"), ("color", "auto"), ("fill", _rgb(spec["fill"]))):
            shd.set(qn(f"w:{attr}"), value)
        pPr.append(shd)
    for key, side in (("border_top", "top"), ("border_bottom", "bottom")):
        if key in spec:
            _set_border(p, side, spec[key])


def _insert(p: Paragraph, insert: dict):
    new = OxmlElement("w:p")
    (p._p.addnext if insert["where"] == "after" else p._p.addprevious)(new)
    para = Paragraph(new, p._parent)
    if insert["rule"]:
        run = para.add_run(" ")
        run.font.size = Pt(2)
        _set_border(para, "bottom", {"color": "#000000", "width": 0.75})
    else:
        run = para.add_run(insert["text"])
        run.bold = insert["bold"]
        if insert.get("size"):
            run.font.size = Pt(insert["size"])
    return para


def apply_ops(doc, ops, tags) -> list[int]:
    """Aplica as ops na ordem. Devolve quantos parágrafos cada uma atingiu (0 = não achou onde aplicar)."""
    hits = []
    for op in ops or []:
        targets = select(doc, op, tags)
        for p in targets:
            if "set" in op:
                _apply_set(p, op["set"])
            if "insert" in op:
                _insert(p, op["insert"])
        hits.append(len(targets))
    return hits
