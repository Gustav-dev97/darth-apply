"""
Desenha o currículo (DOCX) a partir do layout medido pelo layout_extractor.
"""

import base64
import io
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from types import SimpleNamespace

from .builder import _format_date, _format_range

ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
DEFAULT_TITLES = {
    "summary": "Resumo", "objective": "Objetivo", "experience": "Experiência",
    "projects": "Projetos", "education": "Formação", "courses": "Cursos",
    "skills": "Habilidades", "languages": "Idiomas", "awards": "Prêmios", "volunteer": "Voluntariado",
}
# "Idiomas"/"Línguas"/"Languages" sozinhos; "Linguagens de programação" NÃO é idioma
LANGUAGE_CATEGORY = re.compile(r"^\s*(?:idiomas?|l[ií]nguas?(?: estrangeiras)?|languages?|spoken languages)\s*$", re.I)
# de qual seção do modelo uma seção nova deve herdar a aparência (a mais parecida primeiro)
PREFERRED = {
    "skills": ("languages", "courses"), "languages": ("skills", "courses"), "awards": ("courses", "education"),
    "volunteer": ("experience", "projects"), "projects": ("experience", "volunteer"),
    "experience": ("projects", "volunteer"), "courses": ("education", "awards"), "education": ("courses", "awards"),
    "summary": ("objective",), "objective": ("summary",),
}
GROUPS = {
    "work": {"experience", "projects", "volunteer"},
    "study": {"education", "courses", "awards"},
    "side": {"skills", "languages", "contact", "summary", "objective"},
}


def _plain_word(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower().strip()


def _is_language(skill) -> bool:
    """Idioma falado? Decide pelo nome do item (Inglês, Espanhol...) e só então pela categoria."""
    from .layout_extractor import HUMAN_LANGUAGES, PROGRAMMING

    name = _plain_word(getattr(skill, "name", ""))
    first = re.split(r"[\s\-–:(,/]+", name, maxsplit=1)[0]
    if first in HUMAN_LANGUAGES:
        return True
    return bool(LANGUAGE_CATEGORY.match(getattr(skill, "category", "") or "")) and name not in PROGRAMMING \
        and first not in PROGRAMMING


def _pick(item, *names, default=""):
    for name in names:
        value = item.get(name) if isinstance(item, dict) else getattr(item, name, None)
        if value:
            return value
    return default


def _spoken_languages(profile) -> list[str]:
    """Idiomas do perfil: campo próprio (quando existir) + itens de habilidades que são idiomas."""
    result = []
    for item in getattr(profile, "languages", None) or []:
        if isinstance(item, str):
            result.append(item)
        else:
            name = _pick(item, "name", "language", "idioma")
            level = _pick(item, "level", "proficiency", "nivel")
            if name:
                result.append(f"{name} - {level}" if level else name)
    result += [s.name for s in (profile.skills or []) if _is_language(s)]
    return list(dict.fromkeys(result))


def _extra_items(profile, key: str) -> list:
    """Prêmios e voluntariado (campos que a aplicação ainda vai ganhar); vazio se não existirem."""
    attrs = {"awards": ("awards", "prizes"), "volunteer": ("volunteer_work", "volunteering", "volunteers", "volunteer")}[key]
    for attr in attrs:
        items = getattr(profile, attr, None)
        if items:
            return list(items)
    return []


# ---------------------------------------------------------------- fontes

SCRIPT_FONT = re.compile(r"script|cochocib|brush|hand|cursive|calligra|signature", re.I)
SERIF_FONT = re.compile(
    r"perpetua|times|georgia|garamond|cambria|antiqua|palatino|minion|serif|didot|baskerville|bodoni|"
    r"playfair|merriweather|caslon|rockwell|constantia|bell mt|elephant|lora|bitter", re.I
)
MONO_FONT = re.compile(r"mono|courier|consol|code", re.I)
# fontes que existem em qualquer Windows com Office; usadas quando não dá para listar as instaladas
CORE_FONTS = {
    "arial", "arial black", "arial narrow", "calibri", "cambria", "candara", "comic sans ms", "consolas",
    "constantia", "corbel", "courier new", "franklin gothic book", "garamond", "georgia", "impact",
    "lucida sans", "lucida sans unicode", "palatino linotype", "book antiqua", "segoe ui", "segoe script",
    "tahoma", "times new roman", "trebuchet ms", "verdana", "century gothic", "gill sans mt", "symbol",
}
_INSTALLED: set | None = None


def _installed_fonts() -> set:
    """Famílias de fonte instaladas neste computador (vazio se não der para listar)."""
    global _INSTALLED
    if _INSTALLED is not None:
        return _INSTALLED
    names: set[str] = set()
    try:
        import winreg  # Windows

        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                    for i in range(winreg.QueryInfoKey(key)[1]):
                        names.add(re.sub(r"\s*\((TrueType|OpenType)\)$", "", winreg.EnumValue(key, i)[0]).lower())
            except OSError:
                pass
    except ImportError:
        try:
            import subprocess

            out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10).stdout
            names = {f.strip().lower() for line in out.splitlines() for f in line.split(",")}
        except Exception:
            pass
    _INSTALLED = names
    return names


def _safe_font(name: str) -> str:
    """Mantém a fonte do modelo se ela existir aqui; senão troca por uma parecida (o LibreOffice cairia em serifada)."""
    if not name:
        return name
    lower = name.lower()
    installed = _installed_fonts()
    if lower in CORE_FONTS or any(n == lower or n.startswith(lower + " ") for n in installed):
        return name
    if SCRIPT_FONT.search(name):
        return "Segoe Script"
    if MONO_FONT.search(name):
        return "Courier New"
    if SERIF_FONT.search(name) and "sans" not in lower:
        return "Georgia"
    return "Calibri" if "aptos" in lower else "Arial"


# ---------------------------------------------------------------- primitivas

def _el(tag: str, **attrs):
    element = OxmlElement(f"w:{tag}")
    for key, value in attrs.items():
        element.set(qn(f"w:{key}"), str(value))
    return element


def _twips(points: float) -> int:
    return int(round(points * 20))


# Compressão usada só quando o currículo passa um pouco de uma página (ver build_from_layout)
_SCALE = {"font": 1.0, "space": 1.0}
# registro (por geração) dos blocos desenhados: usado para empurrar entradas/seções para a página seguinte
_REC: list = []
_CUR = {"column": None, "sid": "header"}
_TAG: dict = {}   # id(parágrafo) -> id da seção (e papel), para os ajustes livres (layout_ops)
_TAG_KEEP: list = []  # mantém os parágrafos vivos para que o id() continue valendo


def _para(box, align="left", before=0, after=0, pitch=None, indent=0, hanging=0, right=0):
    p = box.add_paragraph()
    _TAG[id(p._p)] = _CUR.get("sid", "header")
    _TAG_KEEP.append(p)
    p.alignment = ALIGN[align]
    f = p.paragraph_format
    space = _SCALE["space"]
    f.space_before, f.space_after = Pt(max(before, 0) * space), Pt(max(after, 0) * space)
    if pitch:
        f.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
        f.line_spacing = Pt(pitch * _SCALE["font"])
    if indent or hanging:
        f.left_indent = Pt(indent + hanging)
        f.first_line_indent = Pt(-hanging)
    if right:
        f.right_indent = Pt(right)
    return p


def _run(p, text, fmt, **override):
    s = {**fmt, **override}
    run = p.add_run(text)
    font = run.font
    if s.get("font"):
        family = _safe_font(s["font"])
        font.name = family
        rfonts = run._r.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
            rfonts.set(qn(f"w:{attr}"), family)
    if s.get("size"):
        font.size = Pt(round(s["size"] * _SCALE["font"] * 2) / 2)  # o Word só aceita meios pontos
    run.bold = bool(s.get("bold"))
    run.italic = bool(s.get("italic"))
    run.underline = bool(s.get("underline"))
    if s.get("color"):
        font.color.rgb = RGBColor.from_string(s["color"].lstrip("#").upper())
    return run


def _link(p, url, text, fmt, **override):
    target = url if re.match(r"^(https?|mailto):", url) else f"https://{url}"
    rel = p.part.relate_to(target, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    anchor = OxmlElement("w:hyperlink")
    anchor.set(qn("r:id"), rel)
    run = _run(p, text, fmt, **override)
    anchor.append(run._r)
    p._p.append(anchor)


def _border(p, side: str, rule: dict, space=1):
    pPr = p._p.get_or_add_pPr()
    borders = pPr.find(qn("w:pBdr"))
    if borders is None:
        borders = _el("pBdr")
        # a ordem dos elementos importa para o Word
        pPr.insert_element_before(
            borders, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind",
            "w:jc", "w:rPr", "w:sectPr", "w:pPrChange",
        )
    borders.append(_el(
        side, val="single", sz=max(2, int(round(rule["width"] * 8))),
        space=int(space), color=rule["color"].lstrip("#"),
    ))
    order = ["top", "left", "bottom", "right"]
    borders[:] = sorted(borders, key=lambda e: order.index(e.tag.split("}")[1]))


# ---------------------------------------------------------------- cabeçalho

def _add_name(box, profile, layout, width):
    style = layout["name"]
    before = style["top"] if layout["columns"] else 0
    line = style["line"]
    right = max(width - line["length"], 0) if line and style["align"] == "left" else 0
    p = _para(box, style["align"], before=before * 0.9, after=4, right=right)
    text = profile.full_name or ""
    text = text.upper() if style["uppercase"] else text
    # nomes longos não podem quebrar em várias linhas gigantes: reduz a fonte até caber (no máximo 45%)
    per_char = 0.72 if text.isupper() else 0.58
    needed = len(text) * style["size"] * per_char * (1.06 if style.get("bold") else 1)
    available = width - right
    if needed > available > 0:
        style = {**style, "size": round(max(style["size"] * available / needed, style["size"] * 0.55), 1)}
    _run(p, text, style)
    if line:
        _border(p, "bottom", line, space=4)


def _template_keys(layout) -> set:
    return {k for s in layout["sections"] for k in s["keys"]}


def _add_headline(box, profile, layout, cell_left=0, cell_width=0):
    style = layout["headline"]
    if not profile.headline:
        return
    if style is None and "objective" in _template_keys(layout):
        return  # o texto já aparece na seção de objetivo
    contact = layout["contact"]
    below_contact = style and contact and style["top"] > contact["top"]
    style = style or {**layout["heading"], "size": layout["heading"]["size"] - 2, "align": "left",
                      "prefix": "", "uppercase": False, "box": None}
    indent = right = 0
    if style["box"] and cell_width:
        indent = max(style["box"]["x0"] - cell_left, 0)
        right = max(cell_left + cell_width - style["box"]["x1"], 0)
    before = 14 if below_contact else 8
    if layout["headline"] and not contact and not layout["columns"]:
        name = layout["name"]  # sem contato no cabeçalho: usa a distância medida abaixo do nome
        before = min(max(style["top"] - (name["top"] + name["size"] * 1.2), 2), 40)
    p = _para(box, style["align"], before=before, after=4)
    if style["box"]:
        p.paragraph_format.left_indent, p.paragraph_format.right_indent = Pt(indent), Pt(right)
        for side in ("top", "left", "bottom", "right"):
            _border(p, side, {"color": style["box"]["color"], "width": 1}, space=3)
    text = profile.headline.upper() if style["uppercase"] else profile.headline
    _run(p, style["prefix"] + text, style)


def _contact_values(profile) -> dict:
    values = {
        "location": [" - ".join(v for v in (profile.city, profile.state) if v)],
        "phone": [profile.phone], "email": [profile.email],
        "linkedin": [], "github": [], "link": [],
    }
    for item in profile.links or []:
        url = item.url or ""
        kind = "linkedin" if "linkedin" in url.lower() else "github" if "github" in url.lower() else "link"
        values[kind].append(url)
    return {kind: [v for v in found if v] for kind, found in values.items()}


def _add_contact(box, profile, layout):
    style = layout["contact"] or {
        **layout["heading"], "size": 10, "bold": False, "lines": [["location"], ["phone", "email"]],
        "icons": {}, "link_color": "#0563c1", "link_underline": True, "show_scheme": True,
        "pitch": 14, "position": "stack", "top": 0,
    }
    values = _contact_values(profile)
    rows = [[(kind, values[kind].pop(0)) for kind in kinds if values[kind]] for kinds in style["lines"]]
    rows += [[(kind, value)] for kind, found in values.items() for value in found]
    first = True
    cols = layout["columns"]
    origin = cols["right"]["x0"] if cols and style["position"] == "right" else layout["page"]["left"]
    # mesma coluna de texto para todas as linhas, com folga depois do maior ícone
    text_x = max((max(i["text_x"], i["x"] + i["size"] + 4) for i in style["icons"].values()), default=origin)
    for row in filter(None, rows):
        before = style["top"] * 0.9 if first and style["position"] == "right" else (6 if first else 0)
        p = _para(box, before=before, pitch=style["pitch"])
        first = False
        icon = style["icons"].get(row[0][0])
        if icon:
            image = io.BytesIO(base64.b64decode(icon["png"]))
            # recuo deslocado: o ícone fica em "x" e o texto após a tabulação em "text_x"
            p.paragraph_format.left_indent = Pt(text_x - origin)
            p.paragraph_format.first_line_indent = Pt(icon["x"] - text_x)
            p.add_run().add_picture(image, width=Pt(icon["size"]))
            _run(p, "\t", style)
        elif style["icons"]:
            p.paragraph_format.left_indent = Pt(max(text_x - origin, 0))
        for position, (kind, value) in enumerate(row):
            if position:
                _run(p, "  •  ", style)
            if kind in ("linkedin", "github", "link"):
                shown = value if style["show_scheme"] else re.sub(r"^https?://(www\.)?", "", value).rstrip("/")
                _link(p, value, shown, style, color=style["link_color"], underline=style["link_underline"])
            else:
                _run(p, value, style)


# ---------------------------------------------------------------- seções

def _leading(body) -> float:
    """Folga que a altura de linha do corpo já acrescenta acima do primeiro texto."""
    return max(body.get("pitch", 0) - body.get("size", 10) * 1.22, 0)


def _heading(box, section, layout, first_before=None, bleed=False):
    title, gaps = section["title"], section.get("gaps", {})
    style = layout["heading"]
    separator = section["rule"] if "rule" in section else style["separator"]
    if separator:
        # a própria linha ocupa alguns pontos, descontados do espaço medido
        line = _para(box, before=gaps.get("rule_before", separator["gap"] * 0.5) - 3)
        _run(line, " ", {"size": 2})
        _border(line, "bottom", separator, space=1)
        if bleed and "x0" in separator and not layout["columns"]:
            # a régua do modelo pode começar fora da margem do texto (ex.: sangrando até a borda)
            page = layout["page"]
            line.paragraph_format.left_indent = Pt(separator["x0"] - page["left"])
            line.paragraph_format.right_indent = Pt(page["width"] - page["right"] - separator["x1"])
        before = gaps.get("before", separator["gap"])
    else:
        before = gaps.get("before", first_before if first_before is not None else style["space_before"])
    after = gaps.get("after", style["space_after"]) - _leading(section["body"])
    if style["line_below"]:
        after -= style["line_below"]["width"] + 1
    p = _para(box, style["align"], before=before, after=after)
    _TAG[("role", id(p._p))] = "heading"
    p.paragraph_format.keep_with_next = True
    _run(p, title, style)
    if style["line_below"]:
        _border(p, "bottom", style["line_below"], space=1)


def _text_para(box, body, bullet="", indent=None, **extra):
    indent = body.get("indent", 0) if indent is None else indent
    hanging = body.get("size", 10) * 1.5 if bullet else 0
    p = _para(box, "justify" if body.get("justify") else "left", pitch=body.get("pitch"),
              indent=indent, hanging=hanging, **extra)
    if bullet:
        _run(p, f"{bullet}\t", body, bold=False, italic=False)
        p.paragraph_format.tab_stops.add_tab_stop(Pt(indent + hanging))
    return p


def _description(box, text, body):
    for line in (text or "").split("\n"):
        cleaned = line.strip().lstrip("•-–*⇨ ").strip()
        if not cleaned:
            continue
        label = re.match(r"^(Tecnologias[^:]{0,20}:)(.*)$", cleaned)
        p = _text_para(box, body, body.get("bullet", ""))
        if label:
            _run(p, label.group(1), body, italic=False)
            _run(p, label.group(2), body, italic=True)
        else:
            _run(p, cleaned, body)


def _atomic(function):
    """Uma entrada (título + descrição) nunca é partida entre duas páginas."""
    def wrapper(box, *args, **kwargs):
        before = len(box.paragraphs)
        function(box, *args, **kwargs)
        added = box.paragraphs[before:]
        for p in added:
            p.paragraph_format.keep_together = True  # nenhum parágrafo é partido entre páginas
        for p in added[:-1]:
            p.paragraph_format.keep_with_next = True
        if added:
            _REC.append({"kind": "entry", "column": _CUR["column"], "first": added[0], "last": added[-1]})
    wrapper.__name__ = function.__name__
    return wrapper


@_atomic
def _entry(box, section, title, date, description, link, location, first):
    body, fmt = section["body"], section["format"]
    style = fmt.get("title") or {**body, "bold": True, "uppercase": False, "bullet": "", "suffix": ""}
    p = _text_para(box, {**body, "justify": False}, style["bullet"], indent=0,
                   before=0 if first else fmt.get("entry_gap", 4))
    p.paragraph_format.keep_with_next = True
    if style["uppercase"]:
        title = title.upper()
    if date and fmt.get("date_first"):
        title = f"{date} – {title}"
    if date and not fmt.get("date_first"):
        _run(p, title, style)
        _run(p, f" ({date})", body, bold=False, italic=False)
        _run(p, style["suffix"], style)
    else:
        _run(p, title + style["suffix"], style)
    if link and fmt.get("link_mode") != "line":
        _run(p, " | ", body, bold=False)
        label = "GitHub" if "github" in link.lower() else "Demo"
        _link(p, link, label, style, color=fmt.get("link_color"), underline=True, bold=False)
    if location:
        _run(_text_para(box, body, indent=body.get("indent", 0)), location, body, italic=True)
    _description(box, description, body)
    if link and fmt.get("link_mode") == "line":
        p = _text_para(box, body, indent=body.get("indent", 0), before=body.get("pitch", 12) * 0.7)
        _run(p, "LINK: (", body, bold=True, italic=False)
        _link(p, link, link, body, color=fmt.get("link_color"), underline=True, bold=True, italic=False)
        _run(p, ")", body, bold=True, italic=False)


@_atomic
def _head_entry(box, section, values, description, first):
    """Entrada cujo cabeçalho tem várias linhas (ex.: empresa / cargo / datas), como no modelo."""
    head = section["format"]["head"]
    started = False
    for line in head["lines"]:
        pieces = [(part, values[part["kind"]]) for part in line["parts"] if values.get(part["kind"])]
        if not pieces:
            continue
        p = _para(box, "left", before=0 if first or started else head["gap"], pitch=line["pitch"])
        p.paragraph_format.keep_with_next = True
        started = True
        for position, (part, text) in enumerate(pieces):
            if position:
                _run(p, part["sep"], line["fmt"])
            _run(p, text.upper() if line["fmt"]["uppercase"] else text, line["fmt"])
    _description(box, description, section["body"])


def _years(start, end, current, sep=" - ") -> str:
    first = str(start.year) if start else ""
    last = "Atual" if current else (str(end.year) if end else "")
    return sep.join(dict.fromkeys(v for v in (first, last) if v))


def _range(item, sep) -> str:
    if not item.start_date:
        return _format_date(item.end_date)
    current = getattr(item, "is_current", False)
    if not item.end_date and not current:
        return _format_date(item.start_date)
    return _format_range(item.start_date, item.end_date, current, sep)


def _labelled(box, section, key, items):
    body, fmt = section["body"], section["format"]
    p = _text_para(box, {**body, "justify": False}, body.get("bullet", ""), indent=0)
    label = fmt.get("labels", {}).get(key)
    if label:
        _run(p, label["text"], body, bold=False, underline=label["underline"])
        _run(p, ": ", body, bold=False)
    _run(p, ", ".join(items), body, bold=True)
    _run(p, ".", body)


def _render(box, key, profile, section, has_languages, width, first):
    body, fmt = section["body"], section["format"]
    skills = list(profile.skills or [])
    languages = _spoken_languages(profile)

    head = fmt.get("head")
    date_style = (head or {}).get("date", {})

    def when(item, one_date=False):
        if one_date:
            return _format_date(item.start_date)
        if date_style.get("years_only"):
            return _years(item.start_date, item.end_date, getattr(item, "is_current", False), date_style["sep"])
        return _range(item, date_style.get("sep", " – "))

    if key == "summary":
        _description(box, profile.summary, body)

    elif key == "objective":
        if section.get("use_summary"):
            _description(box, profile.summary, body)
        else:
            _run(_text_para(box, body), profile.headline, body)

    elif key == "contact":
        values = _contact_values(profile)
        rows = [[(k, values[k].pop(0)) for k in kinds if values[k]] for kinds in fmt.get("contact_lines", [])]
        rows += [[(k, v)] for k, found in values.items() for v in found]
        for row in filter(None, rows):
            p = _text_para(box, {**body, "justify": False}, indent=0)
            for position, (kind, value) in enumerate(row):
                if position:
                    _run(p, "  •  ", body)
                if kind in ("linkedin", "github", "link"):
                    _link(p, value, re.sub(r"^https?://", "", value).rstrip("/"), body, underline=False)
                else:
                    _run(p, value, body)

    elif key == "experience" and head:
        for index, exp in enumerate(profile.experiences):
            _head_entry(box, section, {"A": exp.role, "B": exp.company, "date": when(exp)}, exp.description,
                        first and index == 0)

    elif key == "projects" and head:
        for index, proj in enumerate(profile.projects):
            _head_entry(box, section, {"A": proj.name, "date": when(proj, True)}, proj.description, first and index == 0)

    elif key == "education" and head:
        for index, edu in enumerate(profile.educations):
            course = f"{edu.degree} em {edu.field_of_study}" if edu.field_of_study else edu.degree
            _head_entry(box, section, {"A": course, "B": edu.institution, "date": when(edu)}, "", first and index == 0)

    elif key == "courses" and head:
        for index, course in enumerate(profile.courses):
            done = course.completion_date
            _head_entry(box, section, {"A": course.name, "B": course.institution, "date": str(done.year) if done else ""},
                        "", first and index == 0)

    elif key == "experience":
        for index, exp in enumerate(profile.experiences):
            title = " | ".join(v for v in (exp.role, exp.company) if v)
            _entry(box, section, title, _range(exp, " – "), exp.description, None, exp.location, first and index == 0)

    elif key == "projects":
        for index, proj in enumerate(profile.projects):
            date = _format_date(proj.start_date) if fmt.get("date_first") else ""
            _entry(box, section, proj.name, date, proj.description, proj.link, None, first and index == 0)

    elif key == "education":
        for edu in profile.educations:
            course = f"{edu.degree} em {edu.field_of_study}" if edu.field_of_study else edu.degree
            p = _text_para(box, {**body, "justify": False}, body.get("bullet", ""), indent=0)
            if fmt.get("date_first"):
                dates = _years(edu.start_date, edu.end_date, edu.is_current) if fmt.get("years_only") \
                    else _range(edu, " – ")
                _run(p, f"{dates}: ", body, italic=fmt.get("date_italic"))
                _run(p, f"{edu.institution} - {course}", body, italic=False)
            else:
                _run(p, course, body, bold=True)
                _run(p, f" | {edu.institution} – {_range(edu, ' – ')}", body, bold=False)

    elif key == "courses":
        for course in profile.courses:
            p = _text_para(box, {**body, "justify": False}, body.get("bullet", ""), indent=0,
                           after=3 if fmt.get("date_first") else 0)
            done = course.completion_date
            if fmt.get("date_first"):
                lead = ": ".join(v for v in (str(done.year) if done else "", (course.institution or "").upper()) if v)
                _run(p, lead, body, italic=fmt.get("date_italic"))
                _run(p, f" - {course.name}" if lead else course.name, body, italic=False)
            else:
                label = fmt.get("labels", {}).get("courses")
                if label:
                    _run(p, label["text"], body, bold=False, underline=label["underline"])
                    _run(p, ": ", body, bold=False)
                _run(p, course.name, body, bold=True)
                meta = ", ".join(v for v in (course.institution, str(done.year) if done else "") if v)
                if meta:
                    _run(p, f" – {meta}.", body, bold=False)

    elif key == "awards":
        for item in _extra_items(profile, "awards"):
            if isinstance(item, str):
                title, issuer, when_text, text = item, "", "", ""
            else:
                title = _pick(item, "title", "name")
                issuer = _pick(item, "issuer", "organization", "institution", "company")
                received = _pick(item, "date", "received_at", "year", "awarded_at", default=None)
                when_text = str(getattr(received, "year", received)) if received else ""
                text = _pick(item, "description")
            first_mark = (section["format"].get("title") or {}).get("bullet") if section["format"].get("title") \
                else body.get("title_bullet", body.get("bullet", ""))
            p = _text_para(box, {**body, "justify": False}, first_mark, indent=0)
            _run(p, title, body, bold=True)
            meta = ", ".join(v for v in (issuer, when_text) if v)
            if meta:
                _run(p, f" – {meta}", body, bold=False)
            if text:
                _description(box, text, body)

    elif key == "volunteer":
        for index, item in enumerate(_extra_items(profile, "volunteer")):
            if isinstance(item, str):
                _entry(box, section, item, "", "", None, None, first and index == 0)
                continue
            if isinstance(item, dict):
                item = SimpleNamespace(**{"start_date": None, "end_date": None, "is_current": False, **item})
            if head:
                _head_entry(box, section, {"A": _pick(item, "role", "title", "name"),
                                           "B": _pick(item, "organization", "company", "institution"),
                                           "date": when(item) if _pick(item, "start_date", default=None) else ""},
                            _pick(item, "description"), first and index == 0)
                continue
            title = " | ".join(v for v in (_pick(item, "role", "title", "name"),
                                           _pick(item, "organization", "company", "institution")) if v)
            date = _range(item, " – ") if _pick(item, "start_date", default=None) else ""
            _entry(box, section, title, date, _pick(item, "description"), None, None, first and index == 0)

    elif key == "languages" and languages:
        if fmt.get("grid") and not fmt.get("labels", {}).get("languages"):
            for start in range(0, len(languages), 2):
                p = _text_para(box, {**body, "justify": False}, indent=0)
                p.paragraph_format.tab_stops.add_tab_stop(Pt(width * 0.56))
                for position, language in enumerate(languages[start:start + 2]):
                    if position:
                        _run(p, "\t", body)
                    name, separator, level = language.partition(" - ")
                    _run(p, name, body, bold=bool(separator), italic=False)
                    _run(p, separator + level, body, italic=False)
        else:
            _labelled(box, section, "languages", languages)

    elif key == "skills":
        groups: dict[str, list[str]] = {}
        for skill in skills:
            if has_languages and _is_language(skill):
                continue
            category = skill.category or "Geral"
            if LANGUAGE_CATEGORY.match(category) and not _is_language(skill):
                category = "Outras"  # item que não é idioma dentro de uma categoria de idiomas
            groups.setdefault(category, []).append(skill.name)
        if not groups:
            return
        mode = fmt.get("list_mode", "inline")
        if mode == "columns":
            _skill_columns(box, groups, body, width)
        elif fmt.get("labels", {}).get("skills"):
            _labelled(box, section, "skills", [n for names in groups.values() for n in names])
        elif mode == "list":
            for name in (n for names in groups.values() for n in names):
                _run(_text_para(box, body, body.get("bullet") or "-"), name, body)
        else:
            for category, names in groups.items():
                p = _text_para(box, {**body, "justify": False}, indent=0)
                _run(p, f"{category}: ", body, bold=True)
                _run(p, ", ".join(names), body)


def _skill_columns(box, groups, body, width):
    """Duas colunas feitas com tabulação (tabela aninhada impede a quebra de página)."""
    items = list(groups.items())
    if len(items) == 1:
        category, names = items[0]
        half = (len(names) + 1) // 2
        stacks = [[(category, True), *((n, False) for n in names[:half])],
                  [("", True), *((n, False) for n in names[half:])]]
    else:
        stacks = [[], []]
        for category, names in sorted(items, key=lambda e: -len(e[1])):
            target = min(stacks, key=len)
            target += [(category, True), *((n, False) for n in names)]
    starts = (width * 0.08, width * 0.58)
    for row in range(max(len(s) for s in stacks)):
        p = _para(box, pitch=body.get("pitch"))
        for position, stack in enumerate(stacks):
            if row >= len(stack):
                continue
            text, is_title = stack[row]
            p.paragraph_format.tab_stops.add_tab_stop(Pt(starts[position]))
            _run(p, "\t", body)
            marker = "" if is_title else f"{body.get('bullet') or '-'}  "
            _run(p, marker + text, body, bold=is_title, italic=False)


def _has_data(key, profile) -> bool:
    skills = list(profile.skills or [])
    return bool({
        "summary": profile.summary, "objective": profile.headline or profile.summary,
        "contact": [v for v in (profile.phone, profile.email, profile.city) if v] or list(profile.links or []),
        "experience": profile.experiences, "projects": profile.projects,
        "education": profile.educations, "courses": profile.courses,
        "skills": skills,
        "languages": _spoken_languages(profile),
        "awards": _extra_items(profile, "awards"), "volunteer": _extra_items(profile, "volunteer"),
    }[key])


def _plan_sections(profile, layout, user: bool = True) -> list[dict]:
    """Distribui os dados do perfil nas seções do modelo, sem repetir nem perder nada."""
    template_keys = _template_keys(layout)
    used: set[str] = set()
    planned = []
    for section in layout["sections"]:
        keys = list(section["keys"])
        retitle = False
        if "experience" in keys and "projects" not in template_keys and not _has_data("experience", profile) \
                and _has_data("projects", profile):
            # primeiro emprego: sem experiências, os projetos ocupam o lugar da seção de experiência
            keys = ["projects"]
            retitle = not re.search(r"projet|project", _plain_word(section["title"]))
        keys = [k for k in keys if k not in used and _has_data(k, profile)]
        use_summary = False
        if "objective" in keys and "summary" not in template_keys and profile.summary:
            use_summary = True  # o modelo só tem "Objetivo": ele recebe o resumo do perfil
            used.add("summary")
        used.update(keys)
        if keys:
            title = DEFAULT_TITLES[keys[0]] if layout.get("fallback") else section["title"]
            if retitle:
                title = DEFAULT_TITLES["projects"].upper() if title.isupper() else DEFAULT_TITLES["projects"]
            planned.append({**section, "title": title, "keys": keys, "use_summary": use_summary,
                            "_sid": "|".join(section["keys"])})

    in_header = {"objective"} if "objective" not in template_keys else set()
    if "languages" not in template_keys:
        in_header.add("languages")  # aparecem junto das habilidades
    upper = layout["sections"][0]["title"].isupper()
    for key in DEFAULT_TITLES:
        if key in used or key in in_header or not _has_data(key, profile):
            continue
        # dado sem seção no modelo: cria a seção no lugar mais coerente (perto das parecidas, na mesma coluna)
        group = next(g for g in GROUPS.values() if key in g)
        model = next((s for want in PREFERRED.get(key, ()) for s in layout["sections"] if want in s["keys"]), None)
        model = model or max(layout["sections"], key=lambda s: len(s["keys"]))
        model = {k: v for k, v in model.items() if k not in ("rule", "row", "span", "cols", "x", "use_summary")}
        title = DEFAULT_TITLES[key].upper() if upper else DEFAULT_TITLES[key]
        section = {**model, "title": title, "keys": [key], "gaps": {}, "format": {**model["format"], },
                   "_sid": key}
        if not ({"experience", "projects", "volunteer"} & set(model["keys"]) and key in ("projects", "volunteer")):
            section["format"].pop("head", None)  # o cabeçalho de várias linhas é do tipo de seção original
        if not layout["columns"]:
            section["column"] = "main"
        same_column = [i for i, s in enumerate(planned) if s["column"] == section["column"]]

        def after(keys):
            return max((i for i in same_column if set(planned[i]["keys"]) & set(keys)), default=None)

        if layout.get("grid"):
            at = len(planned)  # grade: não separa seções lado a lado
        elif key in ("summary", "objective") and same_column:
            at = same_column[0]  # apresentação vem antes de tudo
        else:
            anchor = after(PREFERRED.get(key, ())) if key != "skills" else after(("skills", "languages"))
            anchor = anchor if anchor is not None else after(group)
            at = len(planned) if anchor is None else anchor + 1
        planned.insert(at, section)
    return _user_arrange(planned, layout, hide=True) if user else planned


def _user_arrange(planned, layout, hide=True):
    """Aplica as preferências do usuário: títulos, ordem e (se hide) remove as seções ocultas.
    Seções que o usuário nunca viu (dados novos) ficam coladas à seção que as antecede no modelo."""
    prefs = layout.get("prefs") or {}
    if not prefs:
        return planned
    titles, hidden, order = prefs.get("titles", {}), set(prefs.get("hidden", [])), prefs.get("order") or []
    planned = [{**s, "title": titles.get(s["_sid"], s["title"])} for s in planned]
    upper = ((prefs.get("roles") or {}).get("heading") or {}).get("uppercase")
    if upper is not None:  # maiúsculas/minúsculas nos títulos das seções (só nos que o usuário não renomeou)
        planned = [s if s["_sid"] in titles else
                   {**s, "title": s["title"].upper() if upper else (s["title"].capitalize() if s["title"].isupper() else s["title"])}
                   for s in planned]
    if layout.get("columns") and prefs.get("columns"):  # seção movida para a outra coluna
        planned = [{**s, "column": prefs["columns"].get(s["_sid"], s.get("column"))} for s in planned]
    if order and layout.get("grid"):
        planned = _arrange_grid(planned, order)
    elif order:
        groups = []
        for s in planned:
            if s["_sid"] in order or not groups:
                groups.append([s])
            else:
                groups[-1].append(s)
        groups.sort(key=lambda g: order.index(g[0]["_sid"]) if g[0]["_sid"] in order else -1)
        planned = [s for g in groups for s in g]
    return [s for s in planned if s["_sid"] not in hidden] if hide else planned


def _add_sections(box, profile, layout, sections, width, first_before=None, bleed=False, keep=frozenset()):
    has_languages = any("languages" in s["keys"] for s in sections)
    for index, section in enumerate(sections):
        start = len(box.paragraphs)
        _CUR["column"] = section.get("column")
        _CUR["sid"] = section.get("_sid", "header")
        _heading(box, section, layout, first_before if index == 0 else None, bleed=bleed)
        for position, key in enumerate(section["keys"]):
            _render(box, key, profile, section, has_languages, width, position == 0)
        added = box.paragraphs[start:]
        wanted = _plain(section["title"])
        at = next((i for i, p in enumerate(added) if _plain(p.text) == wanted), 0)
        _REC.append({
            "kind": "section", "sid": section.get("_sid"), "column": section.get("column"), "first": added[0],
            "lead": added[at + 1] if at + 1 < len(added) else added[at], "last": added[-1],
        })
        if section.get("_id", index) in keep:
            # seção que ia ser dividida entre páginas começa na página seguinte (o LibreOffice não respeita
            # de forma confiável uma cadeia longa de "manter com o próximo", então a quebra é explícita)
            first = box.paragraphs[start]
            first.paragraph_format.page_break_before = True
            first.paragraph_format.space_before = Pt(0)


ENTRY_ATTR = {"experience": "experiences", "projects": "projects", "education": "educations", "courses": "courses"}


class _One:
    """Perfil com um único item de uma lista (para pôr cada entrada na sua célula)."""

    def __init__(self, profile, attr, item):
        self._profile, self._attr, self._item = profile, attr, item

    def __getattr__(self, name):
        return [self._item] if name == self._attr else getattr(self._profile, name)


def _table(doc, widths, pads):
    table = doc.add_table(rows=1, cols=len(widths))
    table.autofit = False
    table._tbl.tblPr.insert_element_before(
        _el("tblInd", w=0, type="dxa"), "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"
    )
    for grid, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        grid.set(qn("w:w"), str(_twips(width)))
    for cell, width, pad in zip(table.rows[0].cells, widths, pads):
        _cell_setup(cell, width, *pad)
    return table


def _finish_table(doc, table):
    for row in table.rows:
        row._tr.get_or_add_trPr().append(_el("cantSplit"))
        for cell in row.cells:
            _drop_first_empty(cell)
    for element in list(table._tbl.iter(qn("w:keepNext"))):  # impede a quebra de página dentro da célula
        element.getparent().remove(element)


def _arrange_grid(planned, order):
    """Grade: a ordem pedida vale para blocos (linhas) e, dentro de uma linha lado a lado, para a posição
    horizontal: as faixas de posição do modelo são mantidas e redistribuídas na nova ordem."""
    pos = {sid: i for i, sid in enumerate(order)}
    ordered = sorted(planned, key=lambda s: pos.get(s["_sid"], -1)) if all(s["_sid"] in pos for s in planned) else None
    if ordered is None:  # seções novas (que o usuário nunca viu) ficam depois da anterior no modelo
        slot, last = {}, -1
        for s in planned:
            last = pos[s["_sid"]] if s["_sid"] in pos else last + 0.5
            slot[s["_sid"]] = last
        ordered = sorted(planned, key=lambda s: slot[s["_sid"]])
    out, i = [], 0
    while i < len(ordered):
        row, run = ordered[i].get("row"), [ordered[i]]
        while row is not None and i + len(run) < len(ordered) and ordered[i + len(run)].get("row") == row:
            run.append(ordered[i + len(run)])
        i += len(run)
        if len(run) > 1:
            spans = sorted((s["span"] for s in run), key=lambda sp: sp[0])
            run = [{**s, "span": spans[k]} for k, s in enumerate(run)]
        out.extend(run)
    return out


def _add_grid(doc, profile, layout, sections):
    """Modelos com seções lado a lado e entradas em várias colunas."""
    page = layout["page"]
    left, right = page["left"], page["width"] - page["right"]
    has_languages = any("languages" in s["keys"] for s in sections)
    i = 0
    while i < len(sections):
        group = [sections[i]]
        row = sections[i].get("row")
        while row is not None and i + len(group) < len(sections) and sections[i + len(group)].get("row") == row:
            group.append(sections[i + len(group)])
        i += len(group)

        if len(group) > 1:
            _CUR["sid"] = "|".join(group[0]["keys"])
            starts = [max(s["span"][0], left) for s in group]
            widths = [b - a for a, b in zip(starts, starts[1:] + [right])]
            widths[0] += starts[0] - left
            pads = [(starts[0] - left if n == 0 else 0, 8) for n in range(len(group))]
            table = _table(doc, widths, pads)
            for cell, section, width in zip(table.rows[0].cells, group, widths):
                _CUR["sid"] = section.get("_sid", "header")
                _heading(cell, section, layout)
                for position, key in enumerate(section["keys"]):
                    _render(cell, key, profile, section, has_languages, width, position == 0)
            _finish_table(doc, table)
            continue

        section = group[0]
        _CUR["sid"] = section.get("_sid", "header")
        _heading(doc, section, layout, bleed=True)
        keys = section["keys"]
        cols = section.get("cols") or []
        if len(cols) > 1 and keys[0] in ENTRY_ATTR:
            items = [(k, item) for k in keys if k in ENTRY_ATTR for item in getattr(profile, ENTRY_ATTR[k]) or []]
            starts = [max(c, left) for c in cols]
            widths = [b - a for a, b in zip(starts, starts[1:] + [right])]
            widths[0] += starts[0] - left
            rows = -(-len(items) // len(cols))
            table = _table(doc, widths, [(starts[0] - left if n == 0 else 0, 8) for n in range(len(cols))])
            for _ in range(rows - 1):
                table.add_row()
            for r, row_cells in enumerate(table.rows):
                for c, cell in enumerate(row_cells.cells):
                    if r:
                        _cell_setup(cell, widths[c], starts[0] - left if c == 0 else 0, 8)
            for index, (key, item) in enumerate(items):
                r, c = divmod(index, len(cols))
                _render(table.cell(r, c), key, _One(profile, ENTRY_ATTR[key], item), section, has_languages,
                        widths[c], r == 0)
            _finish_table(doc, table)
        else:
            for position, key in enumerate(keys):
                _render(doc, key, profile, section, has_languages, right - left, position == 0)


# ---------------------------------------------------------------- página

def _drop_first_empty(cell):
    first = cell.paragraphs[0]
    if len(cell._tc.findall(qn("w:p"))) > 1 and not first.text and not first._p.findall(qn("w:r")):
        cell._tc.remove(first._p)


def _cell_setup(cell, width, left, right, fill=None, divider=None):
    cell.width = Pt(width)
    tcPr = cell._tc.get_or_add_tcPr()
    if divider:
        borders = _el("tcBorders")
        borders.append(_el("right", val="single", sz=6, space=0, color=divider.lstrip("#")))
        tcPr.append(borders)
    if fill:
        tcPr.append(_el("shd", val="clear", color="auto", fill=fill.lstrip("#")))
    margins = _el("tcMar")
    for side, value in (("top", 0), ("left", left), ("bottom", 0), ("right", right)):
        margins.append(_el(side, w=_twips(value), type="dxa"))
    tcPr.append(margins)


def _cell_height(cell, width) -> float:
    """Altura estimada (pt) do conteúdo de uma célula: linhas × corpo do texto + espaçamentos."""
    total = 0.0
    for p in cell.paragraphs:
        size = max([r.font.size.pt for r in p.runs if r.font.size] or [10])
        chars = max(int(width / (size * 0.5)), 1)
        lines = max(-(-len(p.text) // chars), 1)
        fmt = p.paragraph_format
        total += lines * size * 1.25 + (fmt.space_before.pt if fmt.space_before else 0) + (fmt.space_after.pt if fmt.space_after else 0)
    return total


def _row_height(row, points):
    row._tr.get_or_add_trPr().append(_el("trHeight", val=_twips(points), hRule="atLeast"))


def _two_columns(doc, profile, layout):
    page, cols, band = layout["page"], layout["columns"], layout["band"]
    split = cols["split"]
    widths = [split, page["width"] - split]
    pads = [
        (cols["left"]["x0"], max(split - cols["left"]["x1"] - 8, 8)),
        (max(cols["right"]["x0"] - split, 6), max(page["width"] - cols["right"]["x1"] - 6, 6)),
    ]
    table = doc.add_table(rows=2, cols=2)
    table.autofit = False
    tblPr = table._tbl.tblPr
    tblPr.insert_element_before(
        _el("tblInd", w=0, type="dxa"), "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"
    )
    for grid, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        grid.set(qn("w:w"), str(_twips(width)))

    for r, row in enumerate(table.rows):
        for c, cell in enumerate(row.cells):
            _cell_setup(
                cell, widths[c], *pads[c],
                fill=band["color"] if band and r == 0 else None,
                divider=cols["divider"] if c == 0 else None,
            )
    header_height = band["height"] if band else layout["body_top"] - 10
    _row_height(table.rows[0], header_height)
    # a linha do corpo preenche o resto da página (para a linha divisória descer até o fim). Se o cabeçalho
    # real (nome + contatos empilhados) for mais alto que a faixa do modelo, desconta, senão a linha do
    # corpo não cabe na página 1 e o corpo inteiro cai na página 2.
    body_row = table.rows[1]

    head_left, head_right = table.rows[0].cells
    inner = [widths[i] - sum(pads[i]) for i in range(2)]
    _add_name(head_left, profile, layout, inner[0])
    _add_headline(head_left, profile, layout, pads[0][0], inner[0])
    contact_cell = head_right if (layout["contact"] or {}).get("position") == "right" else head_left
    if "contact" not in _template_keys(layout):
        _add_contact(contact_cell, profile, layout)

    real_header = max(_cell_height(cell, inner[i]) for i, cell in enumerate((head_left, head_right)))
    _row_height(body_row, page["height"] - max(header_height, real_header) - 40)

    sections = _plan_sections(profile, layout)
    for c, column in enumerate(("left", "right")):
        cell = table.rows[1].cells[c]
        own = [s for s in sections if s["column"] == column]
        _add_sections(cell, profile, layout, own, inner[c], first_before=6)
    for row in table.rows:
        for cell in row.cells:
            if len(cell._tc.findall(qn("w:p"))) > 1:
                _drop_first_empty(cell)

    # "manter com o próximo" dentro da tabela impede a quebra de página no meio da coluna
    for element in list(table._tbl.iter(qn("w:keepNext"))):
        element.getparent().remove(element)

    # o Word exige um parágrafo depois da tabela: deixa com altura mínima
    tail = _para(doc)
    tail.paragraph_format.line_spacing = Pt(1)
    _run(tail, " ", {"size": 1})


def _set_background(doc, color: str):
    """Cor de fundo da página (o Word só mostra com displayBackgroundShape)."""
    doc.element.insert(0, _el("background", color=color.lstrip("#")))
    settings = doc.settings.element
    settings.insert_element_before(
        _el("displayBackgroundShape"),
        "w:printPostScriptOverText", "w:printFractionalCharacterWidth", "w:printFormsData", "w:embedTrueTypeFonts",
        "w:embedSystemFonts", "w:saveSubsetFonts", "w:saveFormsData", "w:mirrorMargins", "w:alignBordersAndEdges",
        "w:bordersDoNotSurroundHeader", "w:bordersDoNotSurroundFooter", "w:gutterAtTop", "w:hideSpellingErrors",
        "w:hideGrammaticalErrors", "w:activeWritingStyle", "w:proofState", "w:formsDesign", "w:attachedTemplate",
        "w:linkStyles", "w:stylePaneFormatFilter", "w:stylePaneSortMethod", "w:documentType", "w:mailMerge",
        "w:revisionView", "w:trackRevisions", "w:defaultTabStop", "w:characterSpacingControl", "w:compat",
        "w:themeFontLang", "w:clrSchemeMapping", "w:decimalSymbol", "w:listSeparator",
    )


def _build(profile, style: dict, keep=frozenset(), order=None, spacers=None):
    layout = style["layout"]
    page = layout["page"]
    _REC.clear()
    _TAG.clear()
    _TAG_KEEP.clear()
    _CUR["sid"] = "header"
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = _safe_font(style["font"])
    normal.font.size = Pt(style["body_size"])
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0
    if layout.get("background"):
        _set_background(doc, layout["background"])
    # modo de compatibilidade do Word 2013+: a tabela começa exatamente na margem (no modo 14, que é o
    # padrão do python-docx, o Word e os LibreOffice novos recuam a tabela pela margem interna da 1ª célula)
    for setting in doc.settings.element.iter(qn("w:compatSetting")):
        if setting.get(qn("w:name")) == "compatibilityMode":
            setting.set(qn("w:val"), "15")

    section = doc.sections[0]
    section.page_width, section.page_height = Pt(page["width"]), Pt(page["height"])
    two = bool(layout["columns"])
    # margens nunca negativas: formas que sangram para fora da página davam valores < 0
    section.left_margin = Pt(0 if two else max(page["left"], 0))
    section.right_margin = Pt(0 if two else max(page["right"], 0))
    section.top_margin = Pt(0 if two else max(page["top"], 0))
    section.bottom_margin = Pt(0 if two else max(page["bottom"], 0))
    section.header_distance = section.footer_distance = Pt(0)

    if two:
        # primeira página sem margem no topo; as seguintes ganham um respiro
        section.different_first_page_header_footer = True
        first = section.first_page_header.paragraphs[0]
        first.paragraph_format.line_spacing = Pt(1)
        _run(first, " ", {"size": 1})
        spacer = section.header.paragraphs[0]
        spacer.paragraph_format.space_before = Pt(28)
        _two_columns(doc, profile, layout)
    else:
        width = max(page["width"] - page["left"] - page["right"], 100)
        _add_name(doc, profile, layout, width)
        if "contact" not in _template_keys(layout):
            _add_contact(doc, profile, layout)
        _add_headline(doc, profile, layout)
        sections = _plan_sections(profile, layout)
        for number, planned in enumerate(sections):
            planned["_id"] = number  # identidade da seção, estável mesmo se a ordem mudar
        if order and not layout.get("grid"):
            by_id = {s["_id"]: s for s in sections}
            sections = [by_id[i] for i in order if i in by_id] + [s for s in sections if s["_id"] not in order]
        if layout.get("grid"):
            _add_grid(doc, profile, layout, sections)
            tail = _para(doc)  # o Word exige um parágrafo depois de uma tabela final
            tail.paragraph_format.line_spacing = Pt(1)
            _run(tail, " ", {"size": 1})
        else:
            _add_sections(doc, profile, layout, sections, width, bleed=True, keep=keep)
    _finalize(doc, layout, spacers or {})
    ops = (layout.get("prefs") or {}).get("ops")
    doc._ops_hits = []
    if ops:
        from resume_engine.layout_ops import apply_ops, sanitize_ops

        doc._ops_hits = apply_ops(doc, sanitize_ops(ops), _TAG)
    doc._planned = [s["title"] for s in sections] if not two else []
    doc._ids = [s["_id"] for s in sections] if not two else []
    doc._keys = [set(s["keys"]) for s in sections] if not two else []
    return doc


# ---------------------------------------------------------------- blocos, "começar na página 2" e espaçadores

def _item_matches(text: str, name: str) -> bool:
    t, name = _plain(text), _plain(name)
    return t == name or bool(re.match(rf"^{re.escape(name)}\s*(?:[:|(\-]|$)", t))


def _resolve_pins(layout) -> list[int]:
    """Índices (em _REC) dos blocos que o usuário pediu para começar na página 2."""
    found = []
    for token in (layout.get("prefs") or {}).get("page2", []):
        kind, _, name = token.partition(":")
        for n, rec in enumerate(_REC):
            if (kind == "sec" and rec["kind"] == "section" and rec.get("sid") == name) or \
               (kind == "item" and rec["kind"] == "entry" and _item_matches(rec["first"].text, name)):
                found.append(n)
                break
    return found


def _finalize(doc, layout, spacers):
    from docx.text.paragraph import Paragraph

    order = {id(p): i for i, p in enumerate(doc.element.body.iter(qn("w:p")))}
    pos = lambda rec: order.get(id(rec["first"]._p), 0)
    doc._recs = list(_REC)
    doc._pins = _resolve_pins(layout)
    two, grid = bool(layout["columns"]), bool(layout.get("grid"))
    if doc._pins and not two and not grid:
        # coluna única: quebra de página de verdade, só no primeiro bloco pedido (os seguintes já ficam depois dele)
        rec = _REC[min(doc._pins, key=lambda n: pos(_REC[n]))]
        first = rec["first"]
        first.paragraph_format.page_break_before = True
        first.paragraph_format.space_before = Pt(0)
    for n, height in (spacers or {}).items():
        if n >= len(_REC) or height < 2:
            continue
        first = _REC[n]["first"]
        spacer = OxmlElement("w:p")
        pPr = OxmlElement("w:pPr")
        pPr.append(_el("spacing", before=0, after=0, line=int(min(height, 1500) * 20), lineRule="exact"))
        spacer.append(pPr)
        first._p.addprevious(spacer)
        first.paragraph_format.space_before = Pt(0)


# ---------------------------------------------------------------- paginação

def _soffice() -> str | None:
    import os
    import shutil

    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for path in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ):
        if os.path.exists(path):
            return path
    return None


def _render_pdf(doc, folder) -> str | None:
    """Converte o DOCX em PDF (LibreOffice, perfil próprio para não brigar com outra instância)."""
    import subprocess
    from pathlib import Path

    exe = _soffice()
    if not exe:
        return None
    folder = Path(folder)
    source = folder / "paginacao.docx"
    doc.save(str(source))
    subprocess.run(
        [exe, f"-env:UserInstallation={(folder / 'lo').as_uri()}", "--headless", "--convert-to", "pdf",
         "--outdir", str(folder), str(source)],
        capture_output=True, timeout=120,
    )
    pdf = folder / "paginacao.pdf"
    return str(pdf) if pdf.exists() else None


def _plain(text: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip()


# custo de dividir uma seção entre páginas, em fração da página: só vale empurrá-la inteira para a
# página seguinte se o espaço em branco que isso deixa for menor que isso
SPLIT_PENALTY = 0.40
# (fonte, espaçamento): aperta aos poucos, nunca abaixo de 8 pt
COMPRESSION = [(1.0, 0.85), (0.97, 0.72), (0.94, 0.6), (0.91, 0.5)]
# com "caber em 1 página" o app aperta mais (a fonte nunca passa de 8 pt)
COMPRESSION_HARD = COMPRESSION + [(0.88, 0.4), (0.85, 0.3)]


def _page_text(pdf):
    """Linhas de texto de cada página: (página, topo, base, texto normalizado)."""
    import pymupdf

    with pymupdf.open(pdf) as rendered:
        lines = []
        for number, page in enumerate(rendered):
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    if text:
                        lines.append((number, line["bbox"][1], line["bbox"][3], _plain(text)))
        lines.sort(key=lambda l: (l[0], l[1]))
        return rendered.page_count, rendered[0].rect.height, lines


# seções curtas e "de apoio": podem subir para preencher o fim da página 1, deixando as principais
# (experiência, projetos, voluntariado, prêmios) juntas no começo da página 2
FILLERS = {"education", "courses", "languages", "skills"}


def _next_step(doc, layout, pdf, keep) -> dict | None:
    """Olha o PDF gerado e decide o próximo ajuste de paginação:
    - {"order": [...]}: sobe seções de apoio (formação, cursos, idiomas...) para o espaço que sobra na
      página 1, quando uma seção principal vai começar na página seguinte;
    - {"keep": id}: seção que começa numa página e termina em outra vai inteira para a seguinte, se
      isso não deixar um buraco grande."""
    pages, height, lines = _page_text(pdf)
    if pages < 2:
        return None
    page = layout["page"]
    usable = height - page["top"] - page["bottom"]
    limit = height - page["bottom"]

    starts, cursor = [], 0
    for pos, title in enumerate(doc._planned):
        wanted = _plain(title)
        found = next((i for i in range(cursor, len(lines)) if lines[i][3] == wanted), None)
        if found is None:
            continue
        starts.append((pos, found))
        cursor = found + 1
    if not starts:
        return None
    ends = [s[1] for s in starts[1:]] + [len(lines)]
    infos = []
    for (pos, first), end in zip(starts, ends):
        part = lines[first:end]
        spanned = sorted({l[0] for l in part})
        total = sum(max(l[2] for l in part if l[0] == n) - min(l[1] for l in part if l[0] == n) for n in spanned)
        prev = lines[first - 1] if first else None
        gap = (part[0][1] - prev[2]) if prev and prev[0] == part[0][0] else 18.0
        infos.append({"pos": pos, "id": doc._ids[pos], "keys": doc._keys[pos], "spans": len(spanned),
                      "total": total, "page": part[0][0], "prev": prev, "gap": max(gap, 0.0)})

    # 1) subir seções de apoio para o espaço vazio antes de uma seção principal
    #    (não mexe se o usuário escolheu a ordem das seções: a escolha dele vale mais)
    prefs = layout.get("prefs") or {}
    for n, info in enumerate([] if (prefs.get("order") or prefs.get("no_fill") or prefs.get("page2")) else infos):
        prev = info["prev"]
        if prev is None or info["keys"] <= FILLERS or info["total"] > usable * 0.97:
            continue
        at_top = prev[0] < info["page"]
        if not (info["spans"] >= 2 or at_top):
            continue
        room = limit - prev[2]
        left, chosen = room - usable * 0.04, []
        for later in infos[n + 1:]:
            need = later["total"] + later["gap"]
            if later["keys"] <= FILLERS and later["id"] not in keep and need <= left:
                chosen.append(later["id"])
                left -= need
        remaining = left + usable * 0.04  # espaço que ainda sobraria na página depois de subir as seções
        if chosen and remaining <= usable * SPLIT_PENALTY:
            ids = [i["id"] for i in infos]
            rest = [i for i in ids if i not in chosen]
            at = rest.index(info["id"])
            return {"order": rest[:at] + chosen + rest[at:]}

    # 2) seção dividida entre páginas que cabe inteira na seguinte
    for info in ([] if prefs.get("allow_split") else infos):
        prev = info["prev"]
        if info["spans"] < 2 or info["id"] in keep or prev is None:
            continue
        available = limit - prev[2] - info["gap"]
        if info["total"] <= usable * 0.97 and available <= usable * SPLIT_PENALTY:
            return {"keep": info["id"]}
    return None


def _page_lines_x(pdf):
    """Como _page_text, mas com a posição horizontal: (página, topo, base, texto, x0)."""
    import pymupdf

    with pymupdf.open(pdf) as rendered:
        lines = []
        for number, page in enumerate(rendered):
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    if text:
                        lines.append((number, line["bbox"][1], line["bbox"][3], _plain(text), line["bbox"][0]))
        return rendered.page_count, rendered[0].rect.height, lines


def _same_line(paragraph_text: str, line_text: str) -> bool:
    a, b = _plain(paragraph_text)[:16], line_text[:16]
    return len(b) >= 3 and bool(a) and (line_text.startswith(a) or a.startswith(b))


def _cols_step(doc, layout, pdf, spacers) -> tuple[int, float] | None:
    """Duas colunas: acha, no PDF, um bloco que ficou partido entre páginas (ou um pedido para a página 2)
    e devolve (índice do bloco, altura do espaçador) que o empurra inteiro para a página seguinte."""
    pages, height, lines = _page_lines_x(pdf)
    if not getattr(doc, "_recs", None) or (pages < 2 and not getattr(doc, "_pins", None)):
        return None
    prefs = layout.get("prefs") or {}
    usable, limit = height - 60, height
    split = layout["columns"]["split"] - 2
    order = {id(p): i for i, p in enumerate(doc.element.body.iter(qn("w:p")))}
    for column in ("left", "right"):
        col = [l for l in lines if (l[4] < split) == (column == "left")]
        recs = sorted((n for n, r in enumerate(doc._recs) if r["column"] == column),
                      key=lambda n: (order.get(id(doc._recs[n]["first"]._p), 0), doc._recs[n]["kind"] != "section"))
        placed, cursor = [], 0
        for n in recs:
            rec = doc._recs[n]
            i = next((k for k in range(cursor, len(col)) if _same_line(rec["first"].text, col[k][3])), None)
            if i is None:
                continue
            cursor = i
            lead = next((k for k in range(i, len(col)) if _same_line(rec.get("lead", rec["last"]).text, col[k][3])), i)
            last = next((k for k in range(lead, len(col)) if _same_line(rec["last"].text, col[k][3])), lead)
            placed.append({"n": n, "i": i, "lead": lead, "last": last, "rec": rec})
        pins = [p for p in placed if p["n"] in getattr(doc, "_pins", [])]
        for number, info in enumerate(placed):
            end = next((q["i"] for q in placed[number + 1:] if q["i"] > info["last"]), len(col))
            part = col[info["i"]:end]
            span = sorted({l[0] for l in part})
            total = sum(max(l[2] for l in part if l[0] == s) - min(l[1] for l in part if l[0] == s) for s in span)
            first_line, prev = col[info["i"]], (col[info["i"] - 1] if info["i"] else None)
            same_page_prev = prev is not None and prev[0] == first_line[0]
            room = limit - prev[2] if same_page_prev else 0
            n = info["n"]
            # espaçador que já existe: confere se foi demais (sobrou vazio no topo da página 2) ou de menos
            if n in spacers:
                page_top = min((l[1] for l in lines if l[0] == first_line[0]), default=0)
                if first_line[0] >= 1 and first_line[1] - page_top > 30:
                    return n, max(spacers[n] - (first_line[1] - page_top - 8), 0)
                if first_line[0] == 0 and room > 12:
                    return n, spacers[n] + max(room - 8, 6)
                continue
            wants_p2 = bool(pins) and info is pins[0] and first_line[0] == 0
            split_entry = info["rec"]["kind"] == "entry" and col[info["i"]][0] != col[info["last"]][0]
            orphan = col[info["i"]][0] != col[info["lead"]][0]
            split_sec = (info["rec"]["kind"] == "section" and len(span) >= 2 and not prefs.get("allow_split")
                         and total <= usable * 0.97 and room <= usable * SPLIT_PENALTY)
            if (wants_p2 or split_entry or orphan or split_sec) and total <= usable * 0.97 and same_page_prev:
                if wants_p2 or room > 12:
                    return n, max(room - 8, 4)
    return None


def _overflow(pdf, top) -> tuple[int, float]:
    """Número de páginas e quanto da última página está ocupado (em pontos)."""
    pages, _, lines = _page_text(pdf)
    last = [l for l in lines if l[0] == pages - 1]
    return pages, (max(l[2] for l in last) - top) if last else 0.0


def build_from_layout(profile, style: dict, paginate: bool = True):
    """Gera o DOCX e ajusta a paginação:
    1. se passa só um pouco de uma página, aperta fontes e espaços para caber em uma só;
    2. nenhuma entrada (cargo, projeto, curso) é partida entre páginas;
    3. uma seção que começaria no fim da página e terminaria na outra vai inteira para a seguinte,
       mas só se isso não deixar um buraco grande na página anterior."""
    from .layout_prefs import apply_prefs

    style = apply_prefs(style)  # preferências do usuário por cima do layout medido
    keep: set[int] = set()
    _SCALE.update(font=1.0, space=1.0)
    doc = _build(profile, style, keep)
    layout = style["layout"]
    if not paginate:
        return doc
    try:
        import tempfile

        two = bool(layout["columns"])
        top = 28 if two else layout["page"]["top"]
        usable = layout["page"]["height"] - (60 if two else layout["page"]["top"] + layout["page"]["bottom"])
        with tempfile.TemporaryDirectory() as folder:
            pdf = _render_pdf(doc, folder)
            if not pdf:
                return doc
            pages, used = _overflow(pdf, top)
            rules = layout.get("prefs") or {}
            hard = bool(rules.get("one_page"))
            if pages == 2 and used <= usable * (0.65 if hard else 0.30) and (hard or not rules.get("page2")):
                for font, space in (COMPRESSION_HARD if hard else COMPRESSION):
                    if style["body_size"] * font < 8:
                        continue
                    _SCALE.update(font=font, space=space)
                    trial = _build(profile, style, keep)
                    path = _render_pdf(trial, folder)
                    if path and _overflow(path, top)[0] == 1:
                        return trial
                _SCALE.update(font=1.0, space=1.0)
            if layout.get("grid"):
                return doc
            if two:
                spacers: dict[int, float] = {}
                baseline = doc
                for _ in range(10):
                    pdf = _render_pdf(doc, folder)
                    step = _cols_step(doc, layout, pdf, spacers) if pdf else None
                    if step is None:
                        break
                    spacers[step[0]] = step[1]
                    doc = _build(profile, style, keep, None, spacers)
                if doc is not baseline:
                    final = _render_pdf(doc, folder)
                    if not final or _overflow(final, top)[0] > max(pages, 2):
                        return baseline  # empurrar blocos criou páginas demais: fica com a versão original
                return doc
            original, order = doc, None
            for _ in range(6):
                pdf = _render_pdf(doc, folder)
                step = _next_step(doc, layout, pdf, keep) if pdf else None
                if step is None:
                    break
                if "keep" in step:
                    keep.add(step["keep"])
                else:
                    order = step["order"]
                doc = _build(profile, style, keep, order)
            if doc is not original:
                final = _render_pdf(doc, folder)
                if not final or _overflow(final, top)[0] > pages:
                    return original  # o ajuste piorou: fica com a versão original
    except Exception as e:  # sem LibreOffice ou erro de leitura: segue sem o ajuste
        print(f"[AVISO] Paginação automática ignorada: {e}", flush=True)
    finally:
        _SCALE.update(font=1.0, space=1.0)
    return doc


def ops_overview(profile, style: dict, limit=60) -> list[str]:
    """Resumo do currículo (seção | tipo de linha | texto) para a IA saber onde mexer."""
    from resume_engine.layout_ops import outline

    doc = _build(profile, style)
    return outline(doc, _TAG, limit)
