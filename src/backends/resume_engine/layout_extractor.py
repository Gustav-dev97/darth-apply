"""
Mede o layout de um currículo em PDF e devolve um dicionário usado pelo layout_builder.

As medidas (colunas, fontes, cores, linhas, ícones) vêm do próprio PDF.
Um classificador opcional (LLM) só é chamado para títulos de seção desconhecidos.
"""

import base64
import re
import unicodedata
from collections import Counter
from statistics import median
from typing import Callable

import pymupdf

SECTION_PATTERNS = [
    ("summary", r"resumo|sobre mim|perfil|summary|about me|profile"),
    ("objective", r"^objetivo|^objective"),
    ("experience", r"experiencia|experience|atuacao profissional"),
    ("projects", r"projeto|project|portfolio"),
    ("education", r"formacao academica|^formacao$|educacao|escolaridade|education"),
    ("courses", r"curso|certifica|formacao complementar|courses"),
    ("skills", r"habilidade|conhecimento|competencia|tecnologia|skills|linguagens|ferramentas|tools"),
    ("languages", r"idioma|linguas|languages"),
    ("contact", r"^contato|^contact|^dados pessoais"),
    ("awards", r"premio|award|honra|conquista|reconhecimento|honors|achievement|realizac"),
    ("volunteer", r"voluntari|volunteer|trabalho social|social work"),
]
SECTION_KEYS = [key for key, _ in SECTION_PATTERNS]
SECTION_HELP = {
    "summary": "texto de apresentação/resumo profissional",
    "objective": "objetivo profissional (uma frase)",
    "experience": "empregos e cargos, com empresa e datas",
    "projects": "projetos pessoais ou acadêmicos",
    "education": "cursos de graduação, escola, faculdade",
    "courses": "cursos livres e certificados",
    "skills": "habilidades técnicas, tecnologias e competências",
    "languages": "idiomas FALADOS (inglês, espanhol...) com nível; NÃO são linguagens de programação",
    "contact": "telefone, e-mail, endereço, links",
    "awards": "prêmios, honrarias e reconhecimentos",
    "volunteer": "trabalho voluntário",
}

# idiomas falados (sem acento) e linguagens de programação: evitam confundir "Linguagens" com "Idiomas"
HUMAN_LANGUAGES = {
    "portugues", "ingles", "english", "espanhol", "spanish", "espanol", "frances", "french", "alemao", "german",
    "italiano", "italian", "japones", "japanese", "chines", "chinese", "mandarim", "mandarin", "russo", "russian",
    "arabe", "arabic", "hebraico", "hebrew", "coreano", "korean", "libras", "latim", "latin", "holandes", "dutch",
    "sueco", "polones", "hindi", "turco", "grego", "catalao", "guarani", "portuguese", "esperanto",
}
LANGUAGE_LEVELS = re.compile(
    r"\b(nativo|native|fluente|fluent|avancado|advanced|intermediario|intermediate|basico|basic|iniciante|"
    r"beginner|proficiente|proficient|conversacao|bilingue|bilingual|a1|a2|b1|b2|c1|c2)\b"
)
PROGRAMMING = {
    "java", "javascript", "typescript", "python", "c", "c++", "c#", "php", "ruby", "go", "golang", "rust", "sql",
    "html", "css", "kotlin", "swift", "dart", "scala", "r", "bash", "shell", "perl", "lua", "matlab", "vb", "vba",
    "delphi", "cobol", "assembly", "haskell", "elixir", "node", "nodejs", "react", "vue", "angular", "django",
    "flask", "spring", "docker", "kubernetes", "git", "mysql", "postgresql", "mongodb", "html5", "css3",
}

SYMBOL_FONTS = ("symbol", "wingding", "webding", "dingbat", "cambriamath", "fontawesome")
BULLETS = "•▪■●○◦‣➢➤⇨→»-–—*"
FONT_NAMES = {
    "arialblack": "Arial Black", "arial": "Arial", "calibri": "Calibri",
    "lucidasansunicode": "Lucida Sans Unicode", "lucidasans": "Lucida Sans",
    "timesnewroman": "Times New Roman", "trebuchet": "Trebuchet MS",
    "trebuchetms": "Trebuchet MS", "segoeui": "Segoe UI", "centurygothic": "Century Gothic",
}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"\+?\(?\d[\d\s().\-–—]{7,}\d")
URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|app|dev|io|net|org|br|me)\b\S*", re.I)
YEAR = r"(?:19|20)[\dXx]{2}"  # aceita o 20XX dos modelos do Word
DATE_RE = re.compile(
    rf"^(?:{YEAR}|(?:jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-z]*(?:\s+de)?[/ ]\s*{YEAR}|\d{{2}}/{YEAR})", re.I
)
DATE_WORD_RE = re.compile(r"\b(atual|presente|present|current|hoje|now)\b")
ROLE_RE = re.compile(
    r"\b(?:diretor|director|gerente|manager|analista|analyst|engenheir|engineer|desenvolvedor|developer|designer|"
    r"assistente|assistant|coordenador|coordinator|estagi|intern|consultor|consultant|especialista|specialist|"
    r"tecnico|technician|programador|arquiteto|architect|lider|lead|supervisor|auxiliar|atendente|vendedor|"
    r"flebotomista|professor|medico|enfermeir|redator|editor|produtor|administrador|operador|senior|pleno|junior)"
)
COMPANY_RE = re.compile(
    r"\b(?:ltda|inc|llc|corp\w*|co|company|empresa|healthcare|consultoria|consultores|group|grupo|studio|estudio|"
    r"agency|agencia|solutions|solucoes|tecnologia|technologies|systems|labs|banco|bank|publicacao|sa)\b"
)
DEGREE_RE = re.compile(
    r"\b(?:bacharel|mestre|doutor|tecnolog|gradua|licenciat|mba|pos|ensino|degree|bachelor|master|phd|diploma|"
    r"associado|associate|especializa|tecnico em|curso)"
)
SCHOOL_RE = re.compile(
    r"\b(?:institut|universidad|universit|escola|college|faculdade|school|centro|academia|senai|usp|unicamp)"
)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text).strip(" :").lower()


def match_keys(title: str) -> list[str]:
    found = []
    for key, pattern in SECTION_PATTERNS:
        match = re.search(pattern, _norm(title))
        if match:
            found.append((match.start(), key))
    return [key for _, key in sorted(found)]


def _hex(color) -> str:
    if isinstance(color, int):
        return f"#{color:06x}"
    if len(color) == 1:
        color = color * 3
    return "#" + "".join(f"{round(c * 255):02x}" for c in color[:3])


def _font_name(raw: str) -> str:
    name = raw.split("+")[-1]
    if "arial" in name.lower() and "black" in name.lower():
        return "Arial Black"
    base = re.split(r"[-,]", name)[0]
    base = re.sub(r"(PSMT|PS|MT)$", "", base)
    base = re.sub(r"(BoldItalic|Bold|Italic|Regular)$", "", base)
    if base.lower() in FONT_NAMES:
        return FONT_NAMES[base.lower()]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)


def _is_symbol(span: dict) -> bool:
    return any(s in span["font"].lower() for s in SYMBOL_FONTS)


class Line:
    """Trechos de texto na mesma altura e na mesma coluna."""

    def __init__(self, page: int, column: str, spans: list[dict]):
        self.page, self.column = page, column
        self.spans = sorted(spans, key=lambda s: s["bbox"][0])
        self.x0 = min(s["bbox"][0] for s in self.spans)
        self.x1 = max(s["bbox"][2] for s in self.spans)
        real = [s for s in self.spans if not _is_symbol(s) and s["text"].strip()] or self.spans
        self.y0 = min(s["bbox"][1] for s in real)
        self.y1 = max(s["bbox"][3] for s in real)

        pieces, previous = [], None
        for s in self.spans:
            if previous and s["bbox"][0] - previous["bbox"][2] > 1.5:
                pieces.append(" ")
            if _is_symbol(s):
                glyph = s["text"].strip()
                if len(glyph) == 1 and ord(glyph) < 0xE000:  # símbolo Unicode comum (ex.: ⇨)
                    pieces.append(glyph)
                else:
                    arrow = "wingding" in s["font"].lower() and glyph in ("\uf0f0", "\uf0e8", "\uf0d8")
                    pieces.append("⇨" if arrow else "•" if glyph else " ")
            else:
                pieces.append(s["text"])
            previous = s
        self.text = re.sub(r"\s+", " ", "".join(pieces)).strip()

        self.bullet = ""
        if len(self.text) > 1 and self.text[0] in BULLETS and (self.text[1] == " " or self.text[0] not in "-–—*"):
            self.bullet = self.text[0]
        self.body = self.text[len(self.bullet):].strip()

        weights = Counter()
        for s in real:
            key = (s["font"], round(s["size"], 1), s["color"], s["flags"])
            weights[key] += len(s["text"].strip())
        font, size, color, flags = weights.most_common(1)[0][0]
        self.size = size
        self.fmt = {
            "font": _font_name(font),
            "size": size,
            "color": _hex(color),
            "bold": bool(flags & 16) or "bold" in font.lower(),
            "italic": bool(flags & 2) or "italic" in font.lower(),
        }
        self.upper = self.body.upper() == self.body and any(c.isalpha() for c in self.body)
        first = next((s for s in real if s["text"].strip() and s["text"].strip()[0] not in BULLETS), real[0])
        self.starts_bold = bool(first["flags"] & 16) or "bold" in first["font"].lower()
        self.starts_italic = bool(first["flags"] & 2) or "italic" in first["font"].lower()


def _raw_segments(page) -> list[list[dict]]:
    # Alguns editores (ex.: WPS) fazem negrito contornando o texto, sem usar fonte bold.
    stroked = [pymupdf.Rect(t["bbox"]) for t in page.get_texttrace() if t["type"] == 1]
    segments = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            for s in spans:
                x, y = (s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2
                if any(r.x0 - 0.5 <= x <= r.x1 + 0.5 and r.y0 <= y <= r.y1 for r in stroked):
                    s["flags"] |= 16
            if spans:
                segments.append(spans)
    return segments


def _drawings(page) -> list[dict]:
    result = []
    for d in page.get_drawings():
        fill = None
        if d.get("fill") is not None:
            color = d["fill"]
            alpha = d.get("fill_opacity")
            if alpha is not None and alpha < 1:  # cor translúcida: mistura com o branco da página
                color = tuple(c * alpha + (1 - alpha) for c in (color if len(color) > 1 else color * 3))
            fill = _hex(color)
        stroke = _hex(d["color"]) if d.get("color") is not None else None
        result.append({"rect": d["rect"], "fill": fill, "stroke": stroke, "width": d.get("width") or 0})
    return result


def _find_split(segments, drawings, width, height) -> tuple[float | None, str | None]:
    """Procura a divisão entre duas colunas: primeiro uma linha vertical, depois um vão livre."""
    for d in drawings:
        r = d["rect"]
        if r.width <= 3 and r.height >= height * 0.5 and 0.2 * width < r.x0 < 0.8 * width:
            return (r.x0 + r.x1) / 2, d["fill"] or d["stroke"]
    boxes = [
        (min(s["bbox"][0] for s in g), max(s["bbox"][2] for s in g))
        for g in segments if g[0]["bbox"][1] > height * 0.25
    ]
    for x in range(int(width * 0.28), int(width * 0.72), 3):
        crossing = any(a < x - 2 and b > x + 2 for a, b in boxes)
        left = [a for a, b in boxes if b <= x + 2]
        right = [a for a, b in boxes if a >= x - 2]
        if not crossing and len(left) >= 8 and len(right) >= 8:
            if Counter(round(a / 4) for a in right).most_common(1)[0][1] >= len(right) * 0.4:
                return float(x), None
    return None, None


def _build_lines(page_index: int, segments, split) -> list[Line]:
    groups: list[dict] = []
    ordered = sorted((s for g in segments for s in g), key=lambda s: (s["origin"][1], s["bbox"][0]))
    for span in ordered:
        column = "main" if split is None else ("right" if span["bbox"][0] >= split - 2 else "left")
        for group in reversed(groups[-12:]):
            gap = span["bbox"][0] - group["x1"]
            mid = (span["bbox"][1] + span["bbox"][3]) / 2
            same_row = group["y0"] - 1 <= mid <= group["y1"] + 1
            limit = max(span["size"], group["size"]) * 2
            if group["column"] == column and same_row and -4 <= gap <= limit:
                group["spans"].append(span)
                group["x1"] = max(group["x1"], span["bbox"][2])
                break
        else:
            groups.append({
                "column": column, "spans": [span], "x1": span["bbox"][2], "size": span["size"],
                "y0": span["bbox"][1], "y1": span["bbox"][3],
            })
    lines = [Line(page_index, g["column"], g["spans"]) for g in groups]
    return sorted(lines, key=lambda l: (l.y0, l.x0))


def _align(x0, x1, left, right) -> str:
    centered = abs((x0 + x1) / 2 - (left + right) / 2) <= (right - left) * 0.06
    return "center" if centered and x0 - left > 10 else "left"


def _rule(d: dict, length=None) -> dict:
    r = d["rect"]
    return {
        "color": d["fill"] or d["stroke"] or "#000000",
        "width": round(max(r.height, d["width"], 0.5), 2),
        "length": round(length or r.width, 1),
    }


def _horizontal_rules(drawings, min_width=40) -> list[dict]:
    return [
        d for d in drawings
        if d["rect"].height <= 3 and d["rect"].width >= min_width
        and (d["fill"] or d["stroke"]) not in (None, "#ffffff")
    ]


def _contact_kinds(text: str) -> list[str]:
    found = []
    email = EMAIL_RE.search(text)
    if email:
        found.append((email.start(), "email"))
    rest = EMAIL_RE.sub(lambda m: " " * len(m.group()), text)
    for url in URL_RE.finditer(rest):
        value = url.group().lower()
        kind = "linkedin" if "linkedin" in value else "github" if "github" in value else "link"
        found.append((url.start(), kind))
    phone = PHONE_RE.search(URL_RE.sub(lambda m: " " * len(m.group()), rest))
    if phone:
        found.append((phone.start(), "phone"))
    return [kind for _, kind in sorted(found)]


def _icon_for(page, line: Line, images) -> dict | None:
    """Recorta o ícone (imagem ou símbolo) que fica à esquerda de uma linha de contato."""
    middle = (line.y0 + line.y1) / 2
    candidates = []
    for segment in _raw_segments(page):
        for s in segment:
            rect = pymupdf.Rect(s["bbox"])
            if _is_symbol(s) and -2 <= line.spans[-1]["bbox"][2] - rect.x1 and -6 <= line.x0 - rect.x0 <= 30 \
                    and rect.x0 <= line.x0 + 1 and abs((rect.y0 + rect.y1) / 2 - middle) <= 7:
                candidates.append(rect)
    for box in images:
        rect = pymupdf.Rect(box)
        close = -6 <= line.x0 - rect.x1 <= 24 or abs(rect.x0 - line.x0) < 6
        if rect.width <= 30 and rect.height <= 30 and close and abs((rect.y0 + rect.y1) / 2 - middle) <= 9:
            candidates.insert(0, rect)
    if not candidates:
        return None
    rect = candidates[0]
    png = page.get_pixmap(clip=rect, dpi=300, alpha=False).tobytes("png")
    size = max(min(rect.width, 11.4, line.x0 - rect.x0 - 1.5), 5)  # precisa caber antes do texto
    return {
        "png": base64.b64encode(png).decode(), "size": round(size, 1),
        "x": round(rect.x0, 1), "text_x": round(line.x0, 1),
    }


def _parse_header(page, header: list[Line], name_lines, split, width, drawings, left, right, body_size):
    images = [i["bbox"] for i in page.get_image_info()]
    others = [l for l in header if l not in name_lines]

    contact_lines = [l for l in others if _contact_kinds(l.body)]
    signature = Counter((l.fmt["font"], round(l.size)) for l in contact_lines).most_common(1)
    if signature:
        contact_lines += [
            l for l in others
            if l not in contact_lines and (l.fmt["font"], round(l.size)) == signature[0][0]
            and len(l.body) < 70 and not _norm(l.body).startswith("objetivo")
        ]
    contact_lines.sort(key=lambda l: (l.y0, l.x0))
    headline_lines = [l for l in others if l not in contact_lines]

    contact = None
    if contact_lines:
        icons, kinds_per_line = {}, []
        for line in contact_lines:
            kinds = _contact_kinds(line.body) or ["location"]
            kinds_per_line.append(kinds)
            icon = _icon_for(page, line, images)
            if icon:
                icons.setdefault(kinds[0], icon)
        links = [
            s for l in contact_lines for s in l.spans
            if URL_RE.search(s["text"]) and "@" not in s["text"]
        ]
        link_color = _hex(links[0]["color"]) if links else contact_lines[0].fmt["color"]
        underline = any(
            abs(d["rect"].y0 - s["bbox"][3]) < 4 and abs(d["rect"].x0 - s["bbox"][0]) < 6
            for s in links for d in _horizontal_rules(drawings, 20)
        )
        plain = [l for l in contact_lines if set(_contact_kinds(l.body)) <= {"email", "phone"}]
        base = max(plain or contact_lines, key=lambda l: len(l.body)).fmt
        pitches = [b.y0 - a.y0 for a, b in zip(contact_lines, contact_lines[1:]) if b.y0 - a.y0 > 5]
        position = "right" if split and all(l.x0 >= split - 2 for l in contact_lines) else "stack"
        contact = {
            **base, "position": position, "lines": kinds_per_line, "icons": icons,
            "link_color": link_color, "link_underline": underline,
            "show_scheme": any("http" in l.body for l in contact_lines),
            "top": round(contact_lines[0].y0, 1),
            "pitch": round(median(pitches), 1) if pitches else round(base["size"] * 1.5, 1),
        }

    headline = None
    if headline_lines:
        main = max(headline_lines, key=lambda l: l.size)
        prefix = ""
        match = re.match(r"^\s*(objetivo[^:]{0,25}:\s*)", main.body, re.I)
        if match:
            prefix = match.group(1)
        x0 = min(l.x0 for l in headline_lines)
        x1 = max(l.x1 for l in headline_lines)
        box = None
        frames = [
            d for d in drawings
            if 15 < d["rect"].height < 150 and d["rect"].width < width * 0.9
            and d["rect"].x0 <= x0 + 2 and d["rect"].x1 >= x1 - 2
            and d["rect"].y0 <= main.y0 + 2 and d["rect"].y1 >= main.y1 - 2
        ]
        if frames:
            outer = max(frames, key=lambda d: d["rect"].get_area())
            color = outer["stroke"]
            if not color and len(frames) > 1:  # moldura desenhada como dois retângulos preenchidos
                color = outer["fill"]
            if color:
                box = {"color": color, "x0": round(outer["rect"].x0, 1), "x1": round(outer["rect"].x1, 1)}
        area = (0, split) if split else (left, right)
        headline = {
            **main.fmt, "prefix": prefix, "uppercase": main.upper, "box": box,
            "align": _align(x0, x1, *area), "top": round(main.y0, 1),
        }
    return contact, headline


def _section_format(content: list[Line], column_left: float, column_right: float, body_size, rules, max_pitch=2.2) -> tuple[dict, dict]:
    """Descreve o texto de uma seção (corpo) e o formato das entradas."""
    if not content:
        return {"size": body_size}, {}
    weights = Counter()
    for line in content:
        weights[tuple(sorted(line.fmt.items()))] += len(line.body) if not line.starts_bold else 1
    body = dict(weights.most_common(1)[0][0])
    body["bold"] = False
    pitches = [
        b.y0 - a.y0 for a, b in zip(content, content[1:])
        if a.page == b.page and body["size"] * 0.9 <= b.y0 - a.y0 <= body["size"] * max_pitch
    ]
    body["pitch"] = round(median(pitches), 1) if pitches else round(body["size"] * 1.25, 1)
    full = sum(abs(l.x1 - column_right) < 3 for l in content)
    body["justify"] = len(content) >= 4 and full / len(content) >= 0.4

    bulleted = [l for l in content if l.bullet]
    titles = [l for l in content if l.starts_bold and not _norm(l.body).startswith("link")]
    title = titles[0] if titles else None
    descriptions = [l for l in bulleted if not l.starts_bold and l not in titles]
    common = Counter(l.bullet for l in (descriptions or bulleted)).most_common(1)
    body["bullet"] = common[0][0] if common else ""
    body["indent"] = round(max(0, min((l.x0 for l in (descriptions or bulleted)), default=column_left) - column_left), 1)

    fmt: dict = {"labels": {}}
    first = content[0]
    fmt["date_first"] = bool(DATE_RE.match((title or first).body))
    fmt["years_only"] = bool(re.match(rf"^{YEAR}", (title or first).body))
    fmt["date_italic"] = first.starts_italic
    if title:
        fmt["title"] = {
            **title.fmt, "bold": True, "uppercase": title.upper, "bullet": title.bullet,
            "suffix": ":" if title.body.endswith(":") else "",
        }
        gaps = [
            b.y0 - a.y1 for a, b in zip(content, content[1:])
            if b in titles and a.page == b.page
        ]
        fmt["entry_gap"] = round(min(max(median(gaps), 0), 30), 1) if gaps else 4

    link_lines = [l for l in content if URL_RE.search(l.body) or re.search(r"\|\s*(demo|github|link)", l.body, re.I)]
    if any(_norm(l.body).startswith("link") for l in content):
        fmt["link_mode"] = "line"
    elif link_lines or any("|" in l.body for l in titles):
        fmt["link_mode"] = "inline"
    colored = [s for l in content for s in l.spans if s["color"] not in (0, 0x202124) and re.search(r"http|demo|github|\.\w{2,}", s["text"], re.I)]
    fmt["link_color"] = _hex(colored[0]["color"]) if colored else "#0563c1"

    for line in content:
        label = re.match(r"^(cursos?|idiomas|tecnologias|habilidades|certificado)\s*:", line.body, re.I)
        if label:
            word = _norm(label.group(1))
            key = "courses" if word.startswith(("curso", "certif")) else "languages" if word == "idiomas" else "skills"
            underlined = any(abs(d["rect"].y0 - line.y1) < 4 and abs(d["rect"].x0 - line.x0) < 20 for d in rules)
            fmt["labels"][key] = {"text": label.group(1), "underline": underlined}

    dashes = [l for l in bulleted if len(l.body) < 30]
    starts = Counter(round(l.x0 / 12) for l in dashes)
    if len([c for c in starts.values() if c >= 3]) >= 2:
        fmt["list_mode"] = "columns"
    elif bulleted and median(len(l.body) for l in bulleted) < 30:
        fmt["list_mode"] = "list"
    else:
        fmt["list_mode"] = "inline"
    side_by_side = any(abs(a.y0 - b.y0) < 3 for a, b in zip(content, content[1:]))
    fmt["grid"] = side_by_side
    return body, fmt


def _same_fmt(line: Line, body: dict) -> bool:
    return all(line.fmt[k] == body.get(k) for k in ("font", "size", "color", "italic")) \
        and line.fmt["bold"] == bool(body.get("bold"))


def _is_date(text: str) -> bool:
    return bool(DATE_RE.match(text.strip()) or (len(text) < 40 and DATE_WORD_RE.search(_norm(text))))


def _head_spec(key: str, content: list[Line], breaks: set, body: dict) -> dict | None:
    """Cabeçalho de entrada com várias linhas (ex.: empresa / cargo / datas), medido no PDF."""
    if key not in ("experience", "projects", "education", "courses", "volunteer") or not content:
        return None
    blocks, current = [], []
    for i, line in enumerate(content):
        if current and i in breaks:
            blocks.append(current)
            current = []
        if _same_fmt(line, body):
            if current:
                blocks.append(current)
                current = []
            continue
        if current and (line.page != current[-1].page or line.y0 - current[-1].y1 > current[-1].size * 1.2):
            blocks.append(current)
            current = []
        current.append(line)
    if current:
        blocks.append(current)
    if not blocks or blocks[0][0] is not content[0] or len(blocks[0]) < 2:
        return None

    head = blocks[0]
    if any(l.bullet or re.match(r"^[^\W\d_]+\s*:", l.body) for l in head):
        return None  # lista ou "Rótulo: valor", não é cabeçalho de entrada
    after = content.index(head[-1]) + 1
    follow = content[after] if after < len(content) and after not in breaks and content[after].page == head[-1].page else None
    parts = [[p.strip() for p in re.split(r"\s*\|\s*", l.body) if p.strip()] for l in head]

    primary = {"experience": ROLE_RE, "volunteer": ROLE_RE, "education": DEGREE_RE}.get(key)
    secondary = {"experience": COMPANY_RE, "volunteer": COMPANY_RE, "education": SCHOOL_RE}.get(key)

    def guess(text):
        n = _norm(text)
        if secondary and secondary.search(n):
            return "B"
        if primary and primary.search(n):
            return "A"
        return None

    texts = [t for line in parts for t in line if not _is_date(t)]
    guesses = [guess(t) for t in texts]
    if "A" in guesses:
        fill = ["B"]
    elif "B" in guesses:
        fill = ["A"]
    else:
        fill = ["A", "B", "B", "B"]
    kinds, queue = [], list(fill)
    for g in guesses:
        kinds.append(g or (queue.pop(0) if queue else "B"))
    seen, resolved = set(), []
    for kind in kinds:
        resolved.append(kind if kind not in seen else "skip")
        seen.add(kind)

    date_text = next((t for line in parts for t in line if _is_date(t)), None)
    date = {"years_only": bool(date_text and re.match(rf"^{YEAR}", date_text)), "sep": " – "}
    if date_text:
        found = re.search(rf"{YEAR}\s*([-–—]|\ba\b|\bat[eé]\b|\bto\b)\s*", date_text, re.I)
        if found:
            date["sep"] = f" {found.group(1)} "

    lines, queue = [], list(resolved)
    for i, line in enumerate(head):
        if i + 1 < len(head):
            pitch = head[i + 1].y0 - line.y0
        else:
            pitch = follow.y0 - line.y0 if follow else line.size * 1.25
        items = []
        for position, text in enumerate(parts[i]):
            kind = "date" if _is_date(text) else queue.pop(0)
            items.append({"kind": kind, "sep": " | " if position else ""})
        lines.append({
            "fmt": {**line.fmt, "uppercase": line.upper}, "pitch": round(min(max(pitch, 6), 60), 1), "parts": items,
        })
    starts = [content.index(b[0]) for b in blocks[1:]]
    gaps = [content[i].y0 - content[i - 1].y1 for i in starts if i and i not in breaks and content[i].page == content[i - 1].page]
    gap = round(min(max(median(gaps), 0), 30), 1) if gaps else 12
    return {"lines": lines, "date": date, "gap": gap}


def _plausible(key: str, content: list[Line]) -> bool:
    """Confere se o conteúdo combina com a categoria sugerida (a IA às vezes erra: contato em "Prêmios")."""
    texts = [l.body for l in content if l.body.strip()]
    if key == "contact":
        return bool(texts) and sum(bool(_contact_kinds(t)) for t in texts) >= max(1, len(texts) * 0.6)
    if key == "languages":
        def spoken(text):
            words = set(re.findall(r"[a-z]+", _norm(text)))
            return bool(words & HUMAN_LANGUAGES) or bool(LANGUAGE_LEVELS.search(_norm(text)))
        return bool(texts) and sum(spoken(t) for t in texts) >= max(1, len(texts) * 0.5)
    return True


def _guess_by_content(content: list[Line]) -> list[str]:
    """Título desconhecido: tenta decidir só pelo que está escrito debaixo dele."""
    return [k for k in ("contact", "languages") if content and _plausible(k, content)]


def _describe(line: Line, content, breaks, x0, x1, body_size, rules, classify):
    keys = match_keys(line.body)
    if not keys:
        keys = _guess_by_content(content)
    if not keys and classify:
        sample = "\n".join(l.text for l in content[:6])
        keys = [k for k in classify(line.body, sample) if k in SECTION_KEYS and _plausible(k, content)]
    body, fmt = _section_format(content, x0, x1, body_size, rules, 3.4 if "contact" in keys else 2.2)
    if "courses" in keys:
        extra = [k for k in ("languages", "skills") if k in fmt.get("labels", {}) and k not in keys]
        keys = extra + keys
    if "contact" in keys:
        fmt["contact_lines"] = [_contact_kinds(l.body) or ["location"] for l in content]
    head = _head_spec(keys[0], content, breaks, body) if keys and content else None
    if head:
        fmt["head"] = head
    return keys, body, fmt


def _cluster_columns(content: list[Line], width: float) -> tuple[list[Line], set, list[float]]:
    """Separa o conteúdo de uma seção larga em colunas (ex.: três cargos lado a lado)."""
    if len(content) < 4:
        return content, set(), []
    xs = sorted({round(l.x0, 1) for l in content})
    starts = [xs[0]]
    for x in xs[1:]:
        if x - starts[-1] > max(40, width * 0.08):
            starts.append(x)
    if len(starts) < 2:
        return content, set(), []

    def column_of(line):
        return max(i for i, s in enumerate(starts) if line.x0 >= s - 10)

    counts = Counter(column_of(l) for l in content)
    if sum(c >= 2 for c in counts.values()) < 2:
        return content, set(), []
    ordered, breaks = [], set()
    for index in range(len(starts)):
        part = sorted((l for l in content if column_of(l) == index), key=lambda l: (l.page, l.y0))
        if part:
            if ordered:
                breaks.add(len(ordered))
            ordered += part
    return ordered, breaks, [round(s, 1) for s in starts]


def _find_name(lines, height):
    top_lines = [l for l in lines if l.page == 0 and l.y0 < height * 0.4]
    biggest = max(top_lines, key=lambda l: l.size)
    name_lines = [l for l in top_lines if abs(l.size - biggest.size) < 0.6 and abs(l.y0 - biggest.y0) < biggest.size * 1.6]
    return biggest, name_lines


def _detect_headings(lines, name_lines, body_size):
    def heading_like(line):
        return line not in name_lines and not line.bullet and 2 < len(line.body) <= 60 and len(line.body.split()) <= 7 \
            and not re.search(r":\s*\S", line.body)

    known = [l for l in lines if heading_like(l) and match_keys(l.body)]
    strong = [l for l in known if l.size >= body_size * 1.15]
    if strong:
        font, size = Counter((l.fmt["font"], round(l.size)) for l in strong).most_common(1)[0][0]
        return [l for l in lines if heading_like(l) and l.fmt["font"] == font and abs(l.size - size) <= 1.6]
    return [l for l in known if l.upper or l.starts_bold]


def _is_sidebar(headings, split) -> bool:
    """Coluna lateral de verdade: tem títulos próprios, fora da linha dos títulos da esquerda."""
    right = [h for h in headings if h.x0 >= split - 2]
    left = [h for h in headings if h.x0 < split - 2]
    if not right:
        return False
    aligned = all(any(h.page == l.page and abs(h.y0 - l.y0) <= 4 for l in left) for h in right)
    return not aligned


def _page_background(drawings, width, height):
    for d in drawings:
        r = d["rect"]
        if d["fill"] and d["fill"] != "#ffffff" and r.width >= width * 0.95 and r.height >= height * 0.95:
            return d
    return None


def _regions(headings, width):
    """Faixa horizontal de cada título: termina onde começa o título vizinho da mesma linha."""
    ordered = sorted(headings, key=lambda l: (l.page, l.y0, l.x0))
    result = {}
    for h in ordered:
        mates = [o.x0 for o in ordered if o.page == h.page and abs(o.y0 - h.y0) <= 4 and o.x0 > h.x0 + 20]
        right = min(mates) - 8 if mates else None
        result[id(h)] = (h.x0 - 6, right if right else width)
    return ordered, result


def extract_layout(pdf_path, classify: Callable[[str, str], list[str]] | None = None) -> dict:
    """Devolve o layout do PDF. Lança ValueError se não der para analisar."""
    doc = pymupdf.open(str(pdf_path))
    try:
        if not doc.page_count or not doc[0].get_text().strip():
            raise ValueError("O PDF não tem texto selecionável (pode ser uma imagem escaneada).")
        first_page = doc[0]
        width, height = first_page.rect.width, first_page.rect.height

        page_drawings, background = [], None
        for index, page in enumerate(doc):
            found = _drawings(page)
            fundo = _page_background(found, page.rect.width, page.rect.height)
            if fundo:
                found = [d for d in found if d is not fundo]
                if index == 0:
                    background = fundo["fill"]
            page_drawings.append(found)

        segments = [_raw_segments(p) for p in doc]

        def build(split_at):
            result: list[Line] = []
            for index, segs in enumerate(segments):
                result += _build_lines(index, segs, split_at)
            return result

        split, divider = _find_split(segments[0], page_drawings[0], width, height)
        lines = build(split)
        biggest, name_lines = _find_name(lines, height)
        sizes = Counter()
        for line in lines:
            sizes[line.size] += len(line.body)
        body_size = sizes.most_common(1)[0][0]

        headings = _detect_headings(lines, name_lines, body_size)
        if split and not _is_sidebar(headings, split):
            split, divider = None, None
            lines = build(None)
            biggest, name_lines = _find_name(lines, height)
            headings = _detect_headings(lines, name_lines, body_size)

        fallback = not headings
        if fallback:
            below = [l for l in lines if l.page == 0 and l.y0 > max(n.y1 for n in name_lines)
                     and l.starts_bold and l.size < biggest.size * 0.6]
            if not below:
                raise ValueError("Não encontrei títulos de seção neste currículo.")
            first_y = min(l.y0 for l in below)
        else:
            first_y = min((l.y0 for l in headings if l.page == 0), default=height)
        header = [l for l in lines if l.page == 0 and l.y1 <= first_y + 2 and l not in headings]

        rules = [_horizontal_rules(d) for d in page_drawings]
        columns = {}
        for column in (["left", "right"] if split else ["main"]):
            own = [l for l in lines if l.column == column and l not in header and l.page == 0] or \
                  [l for l in lines if l.column == column]
            ruled = [
                d["rect"] for d in rules[0]
                if split is None or (d["rect"].x0 >= split) == (column == "right")
            ]
            columns[column] = {
                "x0": round(max(min([l.x0 for l in own] + [r.x0 for r in ruled if r.x0 >= 1]), 0), 1),
                "x1": round(min(max([l.x1 for l in own] + [r.x1 for r in ruled]), width), 1),
            }
        left = min(c["x0"] for c in columns.values())
        right = max(c["x1"] for c in columns.values())

        band = None
        for d in page_drawings[0]:
            r = d["rect"]
            if d["fill"] not in (None, "#ffffff") and r.width >= width * 0.9 and r.y0 <= 5 and 50 < r.y1 < height * 0.45:
                band = {"color": d["fill"], "height": round(r.y1, 1)}

        name_x0 = min(l.x0 for l in name_lines)
        name_x1 = max(l.x1 for l in name_lines)
        name_bottom = max(l.y1 for l in name_lines)
        name_area = (0, split) if split else (left, right)
        name_rule = next(
            (d for d in rules[0] if -4 <= d["rect"].y0 - name_bottom <= 16 and d["rect"].x0 < name_x1), None
        )
        name = {
            **biggest.fmt, "uppercase": biggest.upper, "align": _align(name_x0, name_x1, *name_area),
            "top": round(min(l.y0 for l in name_lines), 1),
            "line": _rule(name_rule) if name_rule else None,
        }

        contact, headline = _parse_header(
            first_page, header, name_lines, split, width, page_drawings[0], left, right, body_size
        )
        header_bottom = max((l.y1 for l in header), default=0)

        sections, below, above, gaps_before, gaps_after, aligns = [], [], [], [], [], Counter()
        grid = False

        if fallback:
            rest = [l for l in lines if l.page == 0 and l not in header]
            body, fmt = _section_format(rest, left, right, body_size, _horizontal_rules(page_drawings[0], 15))
            for key in SECTION_KEYS:
                if key in ("contact", "objective"):  # o contato e o objetivo ficam no cabeçalho
                    continue
                sections.append({
                    "gaps": {}, "title": key, "keys": [key], "column": "main", "page": 0,
                    "y": 0.0, "body": body, "format": fmt, "rule": None,
                })
            title = fmt.get("title") or {**body, "bold": True}
            heading = {
                **{k: title[k] for k in ("font", "size", "color", "bold", "italic")},
                "size": round(title["size"] + 2, 1), "bold": True, "align": "left",
                "line_below": None, "separator": None, "space_before": 14, "space_after": 4,
            }
        elif split is None and any(
            abs(a.y0 - b.y0) <= 4 and a.page == b.page and abs(a.x0 - b.x0) > 40 for a in headings for b in headings if a is not b
        ):
            grid = True
            ordered, regions = _regions(headings, width)
            others = [l for l in lines if l not in header and l not in name_lines]
            row_id, last_y, members = -1, None, {}
            for h in ordered:
                if last_y is None or h.page != last_y[0] or abs(h.y0 - last_y[1]) > 4:
                    row_id += 1
                    last_y = (h.page, h.y0)
                members.setdefault(row_id, []).append(h)
            row_of = {id(h): r for r, hs in members.items() for h in hs}
            for h in ordered:
                x0, x1 = regions[id(h)]

                def overlaps(o):
                    ox0, ox1 = regions[id(o)]
                    return not (ox1 <= x0 or ox0 >= x1)

                end = min(((o.page, o.y0) for o in ordered if (o.page, o.y0) > (h.page, h.y0 + 4) and overlaps(o)),
                          default=(10 ** 6, 0))
                content = [
                    l for l in others
                    if l not in headings and (l.page, l.y0) >= (h.page, h.y1 - 1) and (l.page, l.y0) < end
                    and x0 <= l.x0 < x1
                ]
                content.sort(key=lambda l: (l.page, l.y0, l.x0))
                eff_right = min(x1, width) if x1 < width else right
                cols = []
                if x1 >= width - 1:
                    content, breaks, cols = _cluster_columns(content, width)
                else:
                    breaks = set()
                aligns[_align(h.x0, h.x1, x0 + 6, eff_right)] += 1
                wide = [d for d in rules[h.page] if d["rect"].width >= (eff_right - x0) * 0.5
                        and d["rect"].x0 < eff_right and d["rect"].x1 > x0]
                under = next((d for d in wide if -4 <= d["rect"].y0 - h.y1 <= 8), None)
                over = next((d for d in wide if 4 < h.y0 - d["rect"].y1 <= 45), None)
                if under:
                    below.append(_rule(under))
                elif over:
                    above.append({**_rule(over), "gap": round(h.y0 - over["rect"].y1, 1)})

                keys, body, fmt = _describe(
                    h, content, breaks, x0 + 6, eff_right, body_size, _horizontal_rules(page_drawings[h.page], 15), classify
                )
                prev = [o.y1 for o in others if o.page == h.page and o.y1 <= h.y0 + 1 and o.x1 > x0 and o.x0 < x1]
                top = max(prev) if prev else (header_bottom if h.page == 0 else None)
                gaps = {}
                if over and not under:
                    gaps["before"] = h.y0 - over["rect"].y1
                    if top is not None:
                        gaps["rule_before"] = over["rect"].y0 - top
                elif top is not None:
                    gaps["before"] = h.y0 - top
                if content and content[0].page == h.page:
                    gaps["after"] = content[0].y0 - h.y1
                    gaps_after.append(gaps["after"])
                if top is not None:
                    gaps_before.append(h.y0 - top)
                gaps = {k: round(min(max(v, 0), 60), 1) for k, v in gaps.items()}
                sections.append({
                    "gaps": gaps, "title": h.body, "keys": keys, "column": "main",
                    "page": h.page, "y": round(h.y0, 1), "x": round(h.x0, 1), "body": body, "format": fmt,
                    "row": row_of[id(h)] if len(members[row_of[id(h)]]) > 1 else None,
                    "span": [round(h.x0, 1), round(x1, 1)], "cols": cols,
                    "rule": {**_rule(over), "x0": round(max(over["rect"].x0, 0), 1), "x1": round(min(over["rect"].x1, width), 1),
                             "gap": round(h.y0 - over["rect"].y1, 1)} if over and not under else None,
                })
        else:
            for column in columns:
                flow = [l for l in lines if l.column == column and l not in header and l not in name_lines]
                flow.sort(key=lambda l: (l.page, l.y0, l.x0))
                box = columns[column]
                for position, line in enumerate(flow):
                    if line not in headings:
                        continue
                    content = []
                    for following in flow[position + 1:]:
                        if following in headings:
                            break
                        content.append(following)

                    aligns[_align(line.x0, line.x1, box["x0"], box["x1"])] += 1
                    wide = [d for d in rules[line.page] if d["rect"].width >= (box["x1"] - box["x0"]) * 0.5
                            and d["rect"].x0 < box["x1"] and d["rect"].x1 > box["x0"]]
                    under = next((d for d in wide if -4 <= d["rect"].y0 - line.y1 <= 8), None)
                    over = next((d for d in wide if 4 < line.y0 - d["rect"].y1 <= 45), None)
                    if under:
                        below.append(_rule(under))
                    elif over:
                        above.append({**_rule(over), "gap": round(line.y0 - over["rect"].y1, 1)})
                    if position and flow[position - 1].page == line.page:
                        gaps_before.append(line.y0 - flow[position - 1].y1)
                    if content and content[0].page == line.page:
                        gaps_after.append(content[0].y0 - line.y1)

                    keys, body, fmt = _describe(
                        line, content, set(), box["x0"], box["x1"], body_size,
                        _horizontal_rules(page_drawings[line.page], 15), classify,
                    )
                    # espaçamento próprio desta seção (a mediana global errava em vários modelos)
                    gaps = {}
                    previous = flow[position - 1] if position and flow[position - 1].page == line.page else None
                    top = previous.y1 if previous else None
                    if top is None and line.page == 0:  # primeira seção: mede a partir do cabeçalho
                        if split:
                            top = band["height"] if band else None
                        else:
                            top = max((l.y1 for l in header), default=None)
                    if over and not under:
                        gaps["before"] = line.y0 - over["rect"].y1
                        if top is not None:
                            gaps["rule_before"] = over["rect"].y0 - top
                    elif top is not None:
                        gaps["before"] = line.y0 - top
                    if content and content[0].page == line.page:
                        gaps["after"] = content[0].y0 - line.y1
                    gaps = {k: round(min(max(v, 0), 45), 1) for k, v in gaps.items()}
                    sections.append({
                        "gaps": gaps, "title": line.body, "keys": keys, "column": column,
                        "page": line.page, "y": round(line.y0, 1), "body": body, "format": fmt,
                        "rule": {**_rule(over), "x0": round(max(over["rect"].x0, 0), 1),
                                 "x1": round(min(over["rect"].x1, width), 1),
                                 "gap": round(line.y0 - over["rect"].y1, 1)} if over and not under else None,
                    })
        sections.sort(key=lambda s: (s["page"], s["y"], s.get("x", 0)))

        if not fallback:
            sample = max(headings, key=lambda l: sum(abs(l.size - o.size) < 0.6 for o in headings))
            heading = {
                **sample.fmt, "align": aligns.most_common(1)[0][0],
                "line_below": below[0] if len(below) >= len(headings) / 2 else None,
                "separator": above[0] if len(above) >= max(1, len(headings) / 2) and not below else None,
                "space_before": round(min(max(median(gaps_before), 0), 40), 1) if gaps_before else 10,
                "space_after": round(min(max(median(gaps_after), 0), 30), 1) if gaps_after else 4,
            }

        body_top = first_y
        text_right = right if right > left + 100 else width - 36
        return {
            "page": {
                "width": round(width, 1), "height": round(height, 1),
                "left": round(max(left, 0), 1), "right": round(max(width - text_right, 12), 1),
                "top": round(max(min(l.y0 for l in lines if l.page == 0), 14), 1), "bottom": 28,
            },
            "columns": {"split": round(split, 1), "divider": divider, **columns} if split else None,
            "band": band, "background": background, "grid": grid, "fallback": fallback,
            "body_top": round(body_top, 1),
            "name": name, "headline": headline, "contact": contact,
            "heading": heading, "sections": sections,
        }
    finally:
        doc.close()


def style_from_layout(layout: dict, name: str = "Modelo importado") -> dict:
    """STYLE compatível com o formato antigo, com o layout completo na chave 'layout'."""
    heading, nm = layout["heading"], layout["name"]
    contact = layout["contact"] or {}
    bodies = [s["body"] for s in layout["sections"] if s["body"].get("font")]
    body = max(bodies, key=lambda b: b["size"], default={"font": heading["font"], "size": 10.5})
    return {
        "name": name,
        "description": (
            "Layout de duas colunas" if layout["columns"]
            else "Layout simplificado (modelo sem títulos de seção)" if layout.get("fallback")
            else "Layout em grade (seções lado a lado)" if layout.get("grid")
            else "Layout de coluna única"
        ),
        "font": body["font"],
        "name_size": nm["size"],
        "name_align": nm["align"],
        "name_has_line": bool(nm["line"]),
        "contact_size": contact.get("size", body["size"]),
        "contact_align": "left",
        "section_size": heading["size"],
        "section_align": heading["align"],
        "section_has_line": bool(heading["line_below"]),
        "body_size": body["size"],
        "bullet_char": next((b["bullet"] for b in bodies if b.get("bullet")), "•"),
        "meta_size": body["size"],
        "date_separator": " – ",
        "title_separator": "  |  ",
        "layout": layout,
    }
