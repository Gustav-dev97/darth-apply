"""
Importa um currículo (PDF ou DOCX) e extrai os dados do perfil.

Estratégia (rápida e sem reescrever o texto do usuário):
  1. Texto do arquivo (PDF/DOCX; duas colunas são lidas coluna por coluna) + links reais do documento.
  2. Divide em seções pelos títulos conhecidos (Experiência, Formação, Idiomas...).
  3. Contato, idiomas e habilidades: regras (sem IA).
  4. Experiência, formação, cursos, projetos e prêmios: a IA só diz ONDE cada item começa e quais são
     cargo/empresa/datas; as descrições são copiadas literalmente das linhas do próprio arquivo.
  5. Tudo é normalizado para o formato do banco (datas, UF, limites de tamanho) e devolvido como PRÉVIA.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
import uuid
from datetime import date
from pathlib import Path
from typing import Callable

from .layout_extractor import HUMAN_LANGUAGES

# --------------------------------------------------------------------------- texto

BULLETS = "•●▪■◦○▫·‣⁃⇨➢➤►▶✓✔*-–—"
# marcadores gráficos podem vir colados no texto (⇨Prêmio); traço e asterisco só valem com espaço depois
_BULLET_RE = re.compile(r"^\s*(?:[•●▪■◦○▫·‣⁃⇨➢➤►▶✓✔]\s*|[*\-–—]\s+)")


def _clean(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("\u200b", "").replace("\uf0b7", "•").replace("\uf0a7", "▪")
    s = re.sub("[\ue000-\uf8ff]", " | ", s)  # ícones de fontes (telefone, e-mail, pin...) servem de separador
    s = re.sub(r"(?:\|\s*){2,}", "| ", s)
    s = re.sub(r"^(?:\|\s*)+|(?:\s*\|)+$", "", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _plain(s: str) -> str:
    """Minúsculo, sem acento nem pontuação (para comparar textos)."""
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _pdf_segments(page) -> list[tuple]:
    """
    Trechos de texto como (x0, topo, x1, base, texto, 0, 0), reconstruídos pela linha de base de cada fragmento.
    Isso junta palavras que o PDF guarda soltas (texto justificado), ignora caixas de altura inflada e só separa um
    trecho do outro quando há um vão grande na mesma linha (colunas lado a lado).
    """
    spans, rotated = [], []
    links = [(l["from"], l["uri"]) for l in page.get_links() if l.get("uri") and not l["uri"].lower().startswith("mailto:")]

    def uri_at(bbox):
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        return next((u for r, u in links if r.x0 - 1 <= cx <= r.x1 + 1 and r.y0 - 1 <= cy <= r.y1 + 1), None)

    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        for l in b["lines"]:
            text = "".join(s["text"] for s in l["spans"]).strip()
            if not text:
                continue
            if abs(l["dir"][1]) > 0.1:  # texto girado (ex.: nome na vertical): fica como está
                rotated.append((l["bbox"][0], l["bbox"][1], l["bbox"][2], l["bbox"][3], text, 0, 0))
                continue
            for s in l["spans"]:
                if s["text"].strip():
                    spans.append((s["origin"][1], s["bbox"][0], s["bbox"][2], s["size"], s["text"], uri_at(s["bbox"])))
    spans.sort(key=lambda t: (t[0], t[1]))
    lines: list[list] = []
    for sp in spans:
        if lines and abs(sp[0] - lines[-1][0][0]) <= max(2.0, 0.35 * sp[3]):
            lines[-1].append(sp)
        else:
            lines.append([sp])
    out = []
    for line in lines:
        line.sort(key=lambda t: t[1])
        seg = [line[0]]
        groups = []
        for sp in line[1:]:
            gap = sp[1] - seg[-1][2]
            if gap > max(28.0, 2.5 * sp[3]):
                groups.append(seg)
                seg = [sp]
            else:
                seg.append(sp)
        groups.append(seg)
        for g in groups:
            text = g[0][4]
            for i, cur in enumerate(g):
                if i:
                    prev = g[i - 1]
                    if cur[1] - prev[2] > 0.12 * cur[3] and not text.endswith(" ") and not cur[4].startswith(" "):
                        text += " "
                    text += cur[4]
                # texto com hiperlink escondido ("Demo", "GitHub"): acrescenta o endereço depois do rótulo
                nxt = g[i + 1][5] if i + 1 < len(g) else None
                if cur[5] and cur[5] != nxt and cur[5].rstrip("/").split("//")[-1] not in text.replace(" ", ""):
                    text += f" ({cur[5]})"
            size = max(t[3] for t in g)
            base = g[0][0]
            out.append((g[0][1], base - size, g[-1][2], base + 0.3 * size, text.strip(), 0, 0))
    return out + rotated


def _pdf_text(path: Path) -> tuple[str, list[str]]:
    import pymupdf

    out, urls = [], []
    with pymupdf.open(str(path)) as pdf:
        for page in pdf:
            w = page.rect.width
            for link in page.get_links():
                if link.get("uri"):
                    urls.append(link["uri"])
            blocks = _pdf_segments(page)
            wide = lambda b: (b[2] - b[0]) > 0.6 * w
            # blocos estreitos entre dois blocos largos formam uma "faixa"; dentro dela lê-se coluna por coluna
            blocks.sort(key=lambda b: (round(b[1]), b[0]))
            band: list = []
            prev = [None]

            def emit(b):
                """Escreve o bloco; deixa linha em branco apenas se houver um vão maior que uma linha acima dele."""
                line_h = (b[3] - b[1]) / max(1, b[4].strip("\n").count("\n") + 1)
                if prev[0] is not None and b[1] - prev[0][3] > 0.6 * line_h:
                    out.append("")
                out.append(b[4].strip("\n"))
                prev[0] = b

            def flush():
                if not band:
                    return
                mid = w * 0.5
                left = [b for b in band if b[0] < mid * 0.9 or (b[0] + b[2]) / 2 < mid]
                right = [b for b in band if b not in left]
                cols = [left, right] if left and right and len(right) >= 2 else [band]
                for col in cols:
                    prev[0] = None
                    for b in sorted(col, key=lambda b: (b[1], b[0])):
                        emit(b)
                    out.append("")
                prev[0] = None
                band.clear()

            for b in blocks:
                if wide(b):
                    flush()
                    emit(b)
                else:
                    band.append(b)
            flush()
    return "\n".join(out), urls


def _docx_text(path: Path) -> tuple[str, list[str]]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    out: list[str] = []
    urls: list[str] = []
    for rel in d.part.rels.values():
        if rel.reltype.endswith("/hyperlink") and rel.is_external:
            urls.append(rel._target)

    def paragraph(p: Paragraph):
        text = p.text
        if text.strip():
            style = (p.style.name if p.style is not None else "") or ""
            bullet = (p._p.pPr is not None and p._p.pPr.numPr is not None) or style.lower().startswith("list")
            out.append(("• " if bullet and not _BULLET_RE.match(text) else "") + text)
            out.append("")
        else:
            out.append("")

    def table(t: Table):
        for row in t.rows:
            seen = set()
            for cell in row.cells:
                if id(cell._tc) in seen:
                    continue
                seen.add(id(cell._tc))
                for p in cell.paragraphs:
                    paragraph(p)
                out.append("")

    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            paragraph(Paragraph(child, d))
        elif child.tag.endswith("}tbl"):
            table(Table(child, d))
    return "\n".join(out), urls


def extract_text(path: str | Path, to_pdf: Callable[[Path], Path | None] | None = None) -> tuple[str, list[str]]:
    """Devolve (texto, links do documento). DOCX sem texto lido (caixas de texto) cai para PDF via `to_pdf`."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text, urls = _pdf_text(path)
    elif suffix == ".docx":
        text, urls = _docx_text(path)
        if len(text.strip()) < 150 and to_pdf:
            pdf = to_pdf(path)
            if pdf:
                text, more = _pdf_text(Path(pdf))
                urls += more
    else:
        raise ValueError("Envie um arquivo PDF ou DOCX.")
    lines: list[str] = []
    for l in (_clean(x) for x in text.splitlines()):
        if lines and not l and re.fullmatch("[" + re.escape(BULLETS) + "]", lines[-1]):
            continue
        if lines and l and re.fullmatch("[" + re.escape(BULLETS) + "]", lines[-1]):
            lines[-1] = lines[-1] + " " + l  # o PDF às vezes põe o marcador em uma linha e o texto na seguinte
        else:
            lines.append(l)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, list(dict.fromkeys(urls))


# --------------------------------------------------------------------------- seções

HEADINGS = {
    "summary": "resumo|resumo profissional|resumo de qualificacoes|sobre mim|sobre|perfil|perfil profissional|summary|professional summary|about me|profile",
    "objective": "objetivo|objetivo profissional|objective|career objective",
    "mixed": "experiencia e projetos|projetos e experiencia|experiencia profissional e projetos|experiencia e principais projetos|experiencia e projetos academicos",
    "experience": "experiencia|experiencias|experiencia profissional|experiencias profissionais|historico profissional|atuacao profissional|trajetoria profissional|experience|work experience|professional experience|employment history",
    "education": "formacao|formacao academica|educacao|escolaridade|formacao e cursos|education|academic background|academic education",
    "courses": "cursos|cursos e certificacoes|certificacoes|certificados|cursos complementares|formacao complementar|cursos e treinamentos|courses|certifications|certificates",
    "skills": "habilidades|habilidades tecnicas|competencias|competencias tecnicas|conhecimentos|conhecimentos tecnicos|tecnologias|ferramentas|linguagens|skills|technical skills|hard skills|soft skills|stack|tecnologias e ferramentas",
    "languages": "idiomas|linguas|languages",
    "projects": "projetos|projetos pessoais|projetos academicos|portfolio|projects|personal projects",
    "awards": "premios|premios e conquistas|conquistas|honrarias|premiacoes|reconhecimentos|awards|honors|achievements|premios e reconhecimentos",
    "contact": "contato|contatos|contact|dados pessoais|informacoes pessoais|informacoes de contato|links|redes sociais",
    "other": "voluntariado|trabalho voluntario|volunteer|publicacoes|interesses|hobbies|referencias|atividades extracurriculares|extracurriculares",
}
_HEAD_LOOKUP = {name: key for key, names in HEADINGS.items() for name in names.split("|")}


_STEMS = [  # títulos fora do padrão, só aceitos quando a linha está TODA em maiúsculas (ex.: EXPERIÊNCIA E PRINCIPAIS PROJETOS)
    ("experience", "experiencia|atuacao profissional|historico profissional"),
    ("education", "formacao academica|educacao|escolaridade"),
    ("courses", "curso|certifica|treinamento"),
    ("projects", "projeto|portfolio"),
    ("skills", "habilidade|competencia|conhecimento|tecnologia|skills"),
    ("languages", "idioma|languages"),
    ("awards", "premio|premiac|conquista|reconhecimento|award"),
    ("summary", "resumo|sobre mim|perfil"),
    ("objective", "objetivo"),
]


def _heading_key(line: str) -> str | None:
    raw = re.sub(r"[\s" + re.escape(BULLETS + ":|") + r"]+$", "", re.sub(r"^[\s" + re.escape(BULLETS) + r"]+", "", line))
    if not raw or len(raw) > 60 or len(raw.split()) > 7 or re.search(r"\d|@|http", raw):
        return None
    first = next((c for c in raw if c.isalpha()), "")
    if not first.isupper():
        return None  # "projetos" em minúscula é uma palavra de frase, não um título
    plain = _plain(raw)
    if len(raw) <= 45 and len(raw.split()) <= 5 and plain in _HEAD_LOOKUP:
        return _HEAD_LOOKUP[plain]
    letters = re.sub(r"[^A-Za-zÀ-ú]", "", raw)
    if letters.isupper() and len(letters) >= 5:
        found = [(plain.find(stem), key) for key, stems in _STEMS for stem in stems.split("|") if stem in plain]
        if {"experience", "projects"} <= {k for _, k in found}:
            return "mixed"  # "EXPERIÊNCIA E PRINCIPAIS PROJETOS": empregos e projetos na mesma seção
        if found:
            return min(found)[1]
    return None


def split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Devolve (linhas do cabeçalho antes da 1ª seção, {chave: linhas}). Seções repetidas são concatenadas."""
    header: list[str] = []
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        key = _heading_key(line) if line.strip() else None
        if key:
            current = sections.setdefault(key, [])
            continue
        (current if current is not None else header).append(line)
    _route_inline_labels(header, sections)
    return header, sections


_INLINE = [
    ("languages", re.compile(r"^[\s" + re.escape(BULLETS + "⇨") + r"]*(?:idiomas?|linguas|languages)\s*:\s*(.+)$", re.I)),
    ("skills", re.compile(r"^[\s" + re.escape(BULLETS + "⇨") + r"]*(?:tecnologias|habilidades|competencias|competências|conhecimentos|skills|ferramentas)\s*:\s*(.+)$", re.I)),
    ("objective", re.compile(r"^[\s" + re.escape(BULLETS + "⇨") + r"]*(?:objetivo(?: profissional)?|objective)\s*:\s*(.+)$", re.I)),
    ("courses", re.compile(r"^[\s" + re.escape(BULLETS + "⇨") + r"]*cursos?\s*:\s*(.+)$", re.I)),
]


def _route_inline_labels(header: list[str], sections: dict[str, list[str]]) -> None:
    """Linhas como 'Idiomas: Inglês - Fluente' dentro de outra seção (ex.: Formação complementar) vão para a seção certa."""
    def route(lines: list[str], zone: str = "") -> list[str]:
        keep, cont = [], None
        for l in lines:
            for key, rx in _INLINE:
                m = rx.match(l)
                if m and not (key == "skills" and len(m.group(1)) > 200):
                    target = "objective_line" if (key == "objective" and zone == "header") else key
                    sections.setdefault(target, []).append(m.group(1))
                    cont = target if m.group(1).rstrip().endswith((",", ";")) else None
                    break
            else:
                if cont and l.strip() and not _BULLET_RE.match(l):
                    sections[cont].append(l)  # "Tecnologias: A, B,\nC, D" -> a 2ª linha continua a lista
                    cont = cont if l.rstrip().endswith((",", ";")) else None
                else:
                    cont = None
                    keep.append(l)
        return keep

    header[:] = route(header, "header")
    for key in list(sections):
        if key in ("languages", "skills", "objective"):
            continue
        sections[key] = route(sections[key])


# --------------------------------------------------------------------------- datas

MONTHS = {
    "jan": 1, "janeiro": 1, "january": 1, "fev": 2, "fevereiro": 2, "feb": 2, "february": 2, "mar": 3, "marco": 3, "march": 3,
    "abr": 4, "abril": 4, "apr": 4, "april": 4, "mai": 5, "maio": 5, "may": 5, "jun": 6, "junho": 6, "june": 6,
    "jul": 7, "julho": 7, "july": 7, "ago": 8, "agosto": 8, "aug": 8, "august": 8, "set": 9, "setembro": 9, "sep": 9, "sept": 9,
    "september": 9, "out": 10, "outubro": 10, "oct": 10, "october": 10, "nov": 11, "novembro": 11, "november": 11,
    "dez": 12, "dezembro": 12, "dec": 12, "december": 12,
}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
_DATE = rf"(?:(?:{_MON})\.?\s*(?:de\s*|/|-|,)?\s*\d{{4}}|\d{{1,2}}\s*[/.-]\s*\d{{4}}|\d{{4}}\s*[/.-]\s*\d{{1,2}}|\d{{4}})"
_PRESENT = r"atual(?:mente)?|presente|present|current|hoje|now|em andamento|cursando|ongoing"
_RANGE_RE = re.compile(rf"(?P<a>{_DATE})\s*(?:[-–—]|a|até|ate|to|até\s+o)\s*(?P<b>{_DATE}|{_PRESENT})", re.I)
_PRESENT_RE = re.compile(rf"^\s*(?:{_PRESENT})\s*$", re.I)


def parse_date(s) -> date | None:
    if not s:
        return None
    s = _plain(str(s)).replace(" de ", " ")
    m = re.search(rf"\b({_MON})\b\s*(\d{{4}})", s)
    if m:
        return date(int(m.group(2)), MONTHS[m.group(1)], 1)
    m = re.search(r"\b(\d{1,2})\s*(\d{4})\b", s)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1)
    m = re.search(r"\b(\d{4})\s*(\d{1,2})\b", s)
    if m and 1 <= int(m.group(2)) <= 12 and 1950 <= int(m.group(1)) <= 2100:
        return date(int(m.group(1)), int(m.group(2)), 1)
    m = re.search(r"\b((?:19|20)\d{2})\b", s)
    if m:
        return date(int(m.group(1)), 1, 1)
    return None


def _is_present(s) -> bool:
    return bool(s) and bool(_PRESENT_RE.match(str(s)))


def find_range(text: str) -> tuple[str | None, str | None]:
    m = _RANGE_RE.search(text or "")
    return (m.group("a"), m.group("b")) if m else (None, None)


# --------------------------------------------------------------------------- contato

STATES = {
    "AC": "acre", "AL": "alagoas", "AP": "amapa", "AM": "amazonas", "BA": "bahia", "CE": "ceara", "DF": "distrito federal",
    "ES": "espirito santo", "GO": "goias", "MA": "maranhao", "MT": "mato grosso", "MS": "mato grosso do sul",
    "MG": "minas gerais", "PA": "para", "PB": "paraiba", "PR": "parana", "PE": "pernambuco", "PI": "piaui",
    "RJ": "rio de janeiro", "RN": "rio grande do norte", "RS": "rio grande do sul", "RO": "rondonia", "RR": "roraima",
    "SC": "santa catarina", "SP": "sao paulo", "SE": "sergipe", "TO": "tocantins",
}
_STATE_BY_NAME = {v: k for k, v in STATES.items()}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?(?:9\s*)?\d{4}[\s.-]?\d{4}(?!\d)")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()]+|(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|dribbble\.com)/[^\s<>()]+", re.I)
_LINK_NAMES = (
    ("linkedin", "LinkedIn"), ("github", "GitHub"), ("gitlab", "GitLab"), ("behance", "Behance"),
    ("dribbble", "Dribbble"), ("instagram", "Instagram"), ("twitter", "Twitter"), ("x.com", "X"),
    ("medium", "Medium"), ("youtube", "YouTube"), ("lattes", "Lattes"), ("kaggle", "Kaggle"),
)


def _norm_url(u: str) -> str:
    u = u.strip().rstrip(".,;:)")
    return u if re.match(r"https?://", u, re.I) else "https://" + u


def _link_name(url: str) -> str:
    host = re.sub(r"^https?://(www\.)?", "", url.lower())
    if host.startswith("wa.me"):
        return "WhatsApp"
    for key, name in _LINK_NAMES:
        if key in host.split("/")[0]:
            return name
    return "Portfólio" if "/" not in host.strip("/") else host.split("/")[0]


def _find_state(line: str) -> tuple[str | None, str | None]:
    """Acha cidade e UF em uma linha curta: 'Cidade - UF', 'Bairro | Cidade | UF', 'Cidade, Estado', 'Cidade/UF'."""
    if len(line) > 80 or _EMAIL.search(line) or re.search(r"\d{4,}", line):
        return None, None
    parts = [p.strip(" .") for p in re.split(r"\s*[|•·,/]\s*|\s+[-–—]\s+|\s{2,}", line) if p.strip(" .")]
    for i in range(1, len(parts)):
        uf = parts[i] if parts[i] in STATES else _STATE_BY_NAME.get(_plain(parts[i]))
        city = parts[i - 1]
        if uf and re.fullmatch(r"[A-ZÀ-Ú][\w'À-ú. ]{1,40}", city) and not re.search(r"\d", city):
            return city, uf
    return None, None


_JOB_WORDS = set("analista desenvolvedor desenvolvedora engenheiro engenheira estagiario estagiaria gerente designer programador programadora tecnologia informacao dados cientista arquiteto coordenador consultor consultora especialista tecnico tecnica objetivo profissional".split())


def parse_header(header: list[str], whole_text: str, urls: list[str]) -> dict:
    """Nome, título, e-mail, telefone, cidade/UF e links, por regras."""
    lines = [l for l in header if l.strip()]
    result: dict = {"full_name": None, "email": None, "phone": None, "city": None, "state": None, "headline": None}

    email = _EMAIL.search(whole_text)
    result["email"] = email.group(0).lower() if email else None
    scan = "\n".join(lines) + "\n" + "\n".join(whole_text.splitlines()[:60])
    for m in _PHONE.finditer(scan):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 13 and not re.fullmatch(r"(19|20)\d{2}\d*", digits[:4] + ""):
            result["phone"] = m.group(0).strip()
            break

    def is_contact(l: str) -> bool:
        return bool(_EMAIL.search(l) or _URL.search(l) or _PHONE.search(l) or re.search(r"\d{4,}", l))

    for l in lines:
        if not result["full_name"]:
            words = l.split()
            if 2 <= len(words) <= 6 and not (set(_plain(l).split()) & _JOB_WORDS) and not is_contact(l) and re.fullmatch(r"[A-Za-zÀ-ú'.\- ]+", l) and not _heading_key(l):
                result["full_name"] = l.title() if l.isupper() else l
                continue
        if result["full_name"] and not result["headline"] and l != result["full_name"] and not is_contact(l) and len(l) <= 120 \
                and not re.match(r"(?i)objetivo|objective", l):
            city, uf = _find_state(l)
            if not (uf and len(l) <= 40):
                result["headline"] = l.strip(" |•-–")
    all_lines = [l for l in whole_text.splitlines() if l.strip()]
    near = set()
    for i, l in enumerate(all_lines):
        if _EMAIL.search(l) or _PHONE.search(l):
            near.update(range(max(0, i - 4), min(len(all_lines), i + 5)))
    for l in lines + [all_lines[i] for i in sorted(near)]:
        city, uf = _find_state(l)
        if uf and len(l) <= 80 and not _EMAIL.search(l):
            result["city"], result["state"] = city, uf
            break

    links, seen = [], set()
    social = tuple(k for k, _ in _LINK_NAMES) + ("wa.me",)
    standalone = [l.strip() for l in whole_text.splitlines() if re.fullmatch(r"(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?", l.strip()) and "@" not in l]
    head_text = "\n".join(lines)
    def is_profile(u: str) -> bool:
        host_path = re.sub(r"^https?://(www\.)?", "", u.lower()).strip("/")
        if host_path.startswith(("github.com", "gitlab.com")):
            return len([p for p in host_path.split("/")[1:] if p]) == 1  # github.com/usuario (não um repositório)
        return True

    candidates = [u for u in urls if any(k in u.lower() for k in social) and is_profile(u)]
    candidates += [m.group(0) for m in _URL.finditer(head_text) if is_profile(m.group(0))] + standalone
    candidates += [m.group(0) for m in _URL.finditer(whole_text) if any(k in m.group(0).lower() for k in social) and is_profile(m.group(0))]
    for u in candidates:
        if u.lower().startswith("mailto:") or "@" in u:
            continue
        u = _norm_url(u)
        key = re.sub(r"^https?://(www\.)?", "", u.lower()).rstrip("/")
        if key in seen or any(key.startswith(s) or s.startswith(key) for s in seen):
            continue
        seen.add(key)
        links.append({"name": _link_name(u), "url": u})
    result["links"] = links
    return result


# --------------------------------------------------------------------------- idiomas e habilidades (regras)

_LANG_RE = re.compile(r"\b(" + "|".join(sorted(HUMAN_LANGUAGES, key=len, reverse=True)) + r")\b", re.I)


def _strip_bullet(l: str) -> str:
    return _BULLET_RE.sub("", l).strip()


def parse_languages(lines: list[str]) -> list[dict]:
    items = []
    for raw in lines:
        line = _strip_bullet(raw)
        if not line:
            continue
        plain = _plain(line)
        spans = [(m.start(), m.group(0)) for m in _LANG_RE.finditer(unicodedata.normalize("NFD", line).encode("ascii", "ignore").decode())]
        if not spans:
            continue
        # o texto sem acento tem o mesmo tamanho do original nas letras comuns; usa as posições para recortar
        cuts = [s for s, _ in spans] + [len(line)]
        for i in range(len(spans)):
            seg = line[cuts[i]:cuts[i + 1]].strip(" ,;|•-–—")
            seg = re.sub(r"\s*[,;|]\s*$", "", seg)
            m = re.match(r"[A-Za-zÀ-ú]+", seg)
            if not m:
                continue
            name = m.group(0).capitalize()
            rest = re.sub(r"\s+", " ", seg[m.end():].strip(" :-–—,;|"))
            rest = re.sub(r"\s+(?:e|and|y)$", "", rest, flags=re.I).strip(" :-–—,;|.")
            level, details = rest or None, None
            par = re.search(r"\(([^)]+)\)", rest or "")
            if par and rest:
                base = re.sub(r"\([^)]*\)", "", rest).strip(" -–—:")
                if base and not re.fullmatch(r"[abc][12]", par.group(1).strip(), re.I):
                    level, details = base, par.group(1)  # "(Cambridge B2, 2023)" é detalhe; "(C1)" faz parte do nível
            items.append({"name": name, "level": (level or None) and level[:80], "details": details and details[:300]})
    uniq = {}
    for it in items:
        uniq.setdefault(it["name"].lower(), it)
    return list(uniq.values())


_GENERIC_LABELS = set("tecnologias habilidades competencias conhecimentos skills ferramentas tecnicas".split())


def parse_skills(lines: list[str]) -> list[dict]:
    items, seen = [], set()
    bulleted = sum(1 for l in lines if _BULLET_RE.match(l))
    for raw in lines:
        line = _strip_bullet(raw)
        if not line:
            continue
        if bulleted >= 3 and not _BULLET_RE.match(raw) and ":" not in line and len(line.split()) <= 3:
            continue  # título de coluna ("Frontend", "Backend"): não dá para saber a quais itens pertence
        category = None
        m = re.match(r"^([^:]{2,30}):\s*(.+)$", line)
        if m and len(m.group(1).split()) <= 4:
            category, line = m.group(1).strip(), m.group(2)
            if _plain(category) in _GENERIC_LABELS:
                category = None
        parts = []
        for part in re.split(r"[,;|•·]|\s[-–—]\s|\s{3,}", line):
            m2 = re.fullmatch(r"\s*(\S+) e (\S+?)\.?\s*", part)
            parts += [m2.group(1), m2.group(2)] if m2 else [part]
        for part in parts:
            name = part.strip(" .")
            if not name or len(name) > 60 or len(name.split()) > 6 or name.lower() in seen:
                continue
            seen.add(name.lower())
            items.append({"name": name[:100], "category": category and category[:80], "proficiency": None})
    return items


# --------------------------------------------------------------------------- itens por IA (só os limites e campos curtos)

SPECS = {
    "experience": dict(
        title="Experiência profissional (cada emprego ou cargo)",
        fields='"role": cargo, "company": empresa, "location": cidade ou null, "start": data de início como escrita, "end": data de fim como escrita ("atual" se é o emprego atual) ou null',
        example=(
            "[1] Desenvolvedor Back-end | Acme Ltda\n[2] Campinas - SP • jan/2023 – atual\n[3] • Criei APIs em Python\n"
            "[4] Estagiário - Beta S.A.\n[5] 06/2021 a 12/2022\n[6] • Suporte aos clientes",
            '{"items":[{"line":1,"role":"Desenvolvedor Back-end","company":"Acme Ltda","location":"Campinas - SP","start":"jan/2023","end":"atual"},'
            '{"line":4,"role":"Estagiário","company":"Beta S.A.","location":null,"start":"06/2021","end":"12/2022"}]}',
        ),
    ),
    "education": dict(
        title="Formação acadêmica (cada curso de graduação, técnico, pós, escola)",
        fields='"institution": instituição, "degree": curso/grau (ex.: "Tecnologia em Análise e Desenvolvimento de Sistemas"), "field_of_study": área ou null, "start": data de início ou null, "end": data de conclusão/previsão ("atual" se cursando) ou null',
        example=(
            "[1] Faculdade XYZ\n[2] Bacharelado em Ciência da Computação\n[3] 2022 - cursando\n[4] ETEC Centro\n[5] Técnico em Informática • 2018 - 2020",
            '{"items":[{"line":1,"institution":"Faculdade XYZ","degree":"Bacharelado em Ciência da Computação","field_of_study":null,"start":"2022","end":"atual"},'
            '{"line":4,"institution":"ETEC Centro","degree":"Técnico em Informática","field_of_study":null,"start":"2018","end":"2020"}]}',
        ),
    ),
    "courses": dict(
        title="Cursos e certificados",
        fields='"name": nome do curso/certificado, "institution": instituição ou null, "date": data de conclusão como escrita ou null',
        example=(
            "[1] Architecting with Google Compute Engine - Coursera (05/2021)\n[2] Python Avançado\n[3] Alura • 2022",
            '{"items":[{"line":1,"name":"Architecting with Google Compute Engine","institution":"Coursera","date":"05/2021"},'
            '{"line":2,"name":"Python Avançado","institution":"Alura","date":"2022"}]}',
        ),
    ),
    "mixed": dict(
        title="Experiência e projetos misturados (empregos/estágios e também projetos pessoais, acadêmicos ou de portfólio)",
        fields='"kind": "job" se for emprego, estágio ou trabalho em uma empresa, ou "project" se for um projeto (pessoal, acadêmico, portfólio, API, site), '
        '"name": nome do projeto (kind project), "role": cargo (kind job), "company": empresa (kind job) ou null, "location": cidade ou null, '
        '"start": data de início ou a única data como escrita, "end": data de fim como escrita ("atual" se em andamento) ou null, '
        '"link": endereço http que aparece entre parênteses na linha do item, ou null',
        example=(
            "[1] • Ago/2026 – Portfólio 3D | Demo (https://exemplo.dev/)\n[2] - Site imersivo com Three.js\n"
            "[3] • Jun/2022 – API de Funcionários | GitHub (https://github.com/x/api)\n[4] - API REST em Django\n"
            "[5] Desenvolvedor Júnior | Acme Ltda | jan/2023 – atual\n[6] - Criei APIs em Python",
            '{"items":[{"line":1,"kind":"project","name":"Portfólio 3D","start":"Ago/2026","end":null,"link":"https://exemplo.dev/"},'
            '{"line":3,"kind":"project","name":"API de Funcionários","start":"Jun/2022","end":null,"link":"https://github.com/x/api"},'
            '{"line":5,"kind":"job","role":"Desenvolvedor Júnior","company":"Acme Ltda","location":null,"start":"jan/2023","end":"atual"}]}',
        ),
    ),
    "projects": dict(
        title="Projetos",
        fields='"name": nome do projeto, "link": URL ou null, "start": data como escrita ou null, "end": data como escrita ou null',
        example=(
            "[1] • Ago/2026 – Portfólio 3D | Demo (https://exemplo.dev/)\n[2] - Site imersivo com Three.js\n[3] Bot de Estudos (2023)\n[4] • Automação em Python",
            '{"items":[{"line":1,"name":"Portfólio 3D","link":"https://exemplo.dev/","start":"Ago/2026","end":null},'
            '{"line":3,"name":"Bot de Estudos","link":null,"start":"2023","end":null}]}',
        ),
    ),
    "awards": dict(
        title="Prêmios e conquistas",
        fields='"title": nome do prêmio, "issuer": quem concedeu ou null, "date": ano/data como escrita ou null',
        example=(
            "[1] SOTD - Site Of The Day – Awwwards.com, 2027\n[2] • Prêmio concedido como melhor site do dia\n[3] 1º lugar - Hackathon SENAI (Março 2023)",
            '{"items":[{"line":1,"title":"SOTD - Site Of The Day","issuer":"Awwwards.com","date":"2027"},'
            '{"line":3,"title":"1º lugar - Hackathon","issuer":"SENAI","date":"Março 2023"}]}',
        ),
    ),
}

def parse_json_loose(raw: str) -> dict:
    """Extrai um objeto JSON mesmo com vírgula sobrando, comentários ou resposta cortada. URLs (https://...) são preservadas."""
    raw = (raw or "").replace("```json", "").replace("```", "")
    start = raw.find("{")
    if start < 0:
        return {}
    text = re.sub(r"(?m)(?:^|(?<=\s))//[^\n]*", "", raw[start:])  # só comentário de verdade: início de linha ou depois de espaço
    text = re.sub(r",\s*([}\]])", r"\1", text)
    for end in range(len(text), 0, -1):  # tenta do maior trecho para o menor, fechando chaves abertas
        chunk = text[:end]
        for tail in ("", "}", "]}", "}}", "]}}"):
            try:
                value = json.loads(chunk + tail)
                if isinstance(value, dict):
                    return value
            except ValueError:
                continue
        if end < len(text) - 400:
            break
    return {}


_LLM_LOCK = threading.Lock()  # o llama.cpp não é thread-safe: uma chamada por vez


def _ask(llm, prompt: str, max_tokens: int = 900) -> dict:
    with _LLM_LOCK:
        out = llm.create_chat_completion(messages=[{"role": "user", "content": prompt}], temperature=0.0, max_tokens=max_tokens)
    return parse_json_loose(out["choices"][0]["message"]["content"])


def _chunks(lines: list[str], limit: int = 3200) -> list[tuple[int, list[str]]]:
    """Divide em blocos de ~3200 caracteres, cortando de preferência antes de uma linha com período de datas."""
    out, start, size = [], 0, 0
    for i, l in enumerate(lines):
        size += len(l) + 8
        if size > limit and i > start:
            cut = i
            for j in range(i, max(start, i - 12), -1):
                if _RANGE_RE.search(lines[j]) or not lines[j].strip():
                    cut = j if not lines[j].strip() else max(start + 1, j - 1)
                    break
            out.append((start, lines[start:cut]))
            start, size = cut, sum(len(x) + 8 for x in lines[cut:i + 1])
    out.append((start, lines[start:]))
    return [(s, c) for s, c in out if any(x.strip() for x in c)]


def _entries_for(llm, key: str, lines: list[str], section_name: str) -> list[dict]:
    spec = SPECS[key]
    ex_in, ex_out = spec["example"]
    items: list[dict] = []
    for offset, chunk in _chunks(lines):
        numbered = "\n".join(f"[{offset + i + 1}] {l}" for i, l in enumerate(chunk) if l.strip())
        prompt = (
            f'Abaixo está a seção "{section_name}" de um currículo ({spec["title"]}), com as linhas numeradas.\n'
            "Liste cada item em JSON. Para cada item informe:\n"
            '"line": número da linha onde o item COMEÇA (a linha do cargo/nome/título), ' + spec["fields"] + ".\n"
            "Copie os textos exatamente como estão; não invente nada; use null quando não souber.\n"
            'Responda APENAS com JSON no formato {"items":[...]}.\n\n'
            f"Exemplo:\n{ex_in}\nResposta: {ex_out}\n\nSeção:\n{numbered}\nResposta:"
        )
        data = _ask(llm, prompt)
        for it in data.get("items") or []:
            if isinstance(it, dict):
                items.append(it)
    return items


def _tokens(s: str) -> set[str]:
    return set(_plain(s).split())


def _spans(raw: list[dict], lines: list[str]) -> list[tuple[dict, list[str]]]:
    """Cada item vai da sua linha de início até a anterior ao próximo item."""
    keyed = []
    for it in raw:
        try:
            n = int(it.get("line"))
        except (TypeError, ValueError):
            continue
        if 1 <= n <= len(lines):
            keyed.append((n - 1, it))
    keyed.sort(key=lambda x: x[0])
    out, last = [], -1
    for idx, (start, it) in enumerate(keyed):
        if start == last:
            continue
        last = start
        end = keyed[idx + 1][0] if idx + 1 < len(keyed) else len(lines)
        end = max(end, start + 1)
        out.append((it, lines[start:end]))
    return out


def _description(span: list[str], it: dict) -> str | None:
    """Linhas do item que não são cargo/empresa/datas: viram a descrição (texto original, sem reescrever)."""
    known = " ".join(str(v) for k, v in it.items() if k != "line" and v)
    known_tokens = _tokens(known)
    kept = []
    for i, l in enumerate(span):
        if not l.strip():
            continue
        if i == 0:
            continue
        body = _strip_bullet(l)
        toks = _tokens(_RANGE_RE.sub(" ", body))
        if not toks or (len(toks & known_tokens) / len(toks)) >= 0.8:
            continue
        kept.append(l)
    return _join_wrapped(kept) or None


def _join_wrapped(lines: list[str]) -> str:
    out: list[str] = []
    has_bullets = any(_BULLET_RE.match(l) for l in lines)
    for l in lines:
        text = _strip_bullet(l)
        is_new = bool(_BULLET_RE.match(l))
        if out and not is_new and out[-1].endswith("-") and out[-1][-2:-1].isalpha() and text[:1].islower():
            out[-1] += text  # palavra com hífen quebrada no fim da linha (pós-\nprocessamento)
            continue
        if out and not is_new:
            # com marcadores, toda linha sem marcador continua o item anterior; sem marcadores, só se parece meio de frase
            cont = True if has_bullets else (text[:1].islower() and not re.search(r"[.!?:;]$", out[-1]))
            if cont:
                out[-1] += " " + text
                continue
        out.append(text)
    return "\n".join(x for x in out if x)


def _dates(it: dict, span: list[str]) -> tuple[date | None, date | None, bool]:
    start_s, end_s = it.get("start"), it.get("end")
    if not start_s and not end_s:
        start_s, end_s = find_range(" ".join(span[:3]))
    current = _is_present(end_s)
    start = parse_date(start_s)
    end = None if current else parse_date(end_s)
    if _is_present(start_s):
        start, current = None, True
    return start, end, current


def _txt(v, n: int | None = None) -> str | None:
    if v is None:
        return None
    v = re.sub(r"\s+", " ", _strip_bullet(str(v))).strip(" ,;|-–—")
    if not v or v.lower() in ("null", "none", "n/a"):
        return None
    return v[:n] if n else v


def build_items(key: str, raw: list[dict], lines: list[str], warnings: list[str], pairs=None) -> list[dict]:
    source = _plain(" ".join(lines))
    out = []

    def check(value, label):
        if value and _plain(value) and _plain(value) not in source:
            warnings.append(f"Confira '{value}' ({label}): não achei esse texto no arquivo.")

    for it, span in (pairs if pairs is not None else _spans(raw, lines)):
        start, end, current = _dates(it, span)
        desc = _description(span, it)
        if key == "experience":
            role, company = _txt(it.get("role"), 200), _txt(it.get("company"), 200)
            if not (role or company):
                continue
            check(role, "cargo"); check(company, "empresa")
            out.append({"role": role or company, "company": company or role, "location": _txt(it.get("location"), 200),
                        "start_date": start, "end_date": end, "is_current": current, "description": desc})
        elif key == "education":
            inst, degree = _txt(it.get("institution"), 200), _txt(it.get("degree"), 200)
            if not (inst or degree):
                continue
            check(inst, "instituição"); check(degree, "curso")
            out.append({"institution": inst or degree, "degree": degree or inst, "field_of_study": _txt(it.get("field_of_study"), 200),
                        "start_date": start, "end_date": end, "is_current": current})
        elif key == "courses":
            name = _txt(it.get("name"), 200)
            if not name:
                continue
            check(name, "curso")
            done = parse_date(it.get("date")) or end or start
            out.append({"name": name, "institution": _txt(it.get("institution"), 200), "completion_date": done, "description": desc})
        elif key == "projects":
            name = _txt(it.get("name"), 200)
            if not name:
                continue
            check(name, "projeto")
            link = _txt(it.get("link"), 500)
            if link and not _URL.search(link):
                link = None
            if not link:  # o endereço do hiperlink ("Demo (https://...)") vem na própria linha do projeto
                found = _URL.search(" ".join(span[:2]))
                link = found.group(0) if found else None
            out.append({"name": name, "link": link and _norm_url(link), "description": desc, "start_date": start, "end_date": end})
        elif key == "awards":
            title = _txt(it.get("title"), 200)
            if not title:
                continue
            check(title, "prêmio")
            out.append({"title": title, "issuer": _txt(it.get("issuer"), 200), "date": _txt(it.get("date"), 60), "description": desc})
    return out


# --------------------------------------------------------------------------- orquestração

def _paragraphs(lines: list[str]) -> str:
    paras, cur = [], []
    for l in lines + [""]:
        if l.strip():
            cur.append(_strip_bullet(l))
        elif cur:
            paras.append(" ".join(cur))
            cur = []
    return "\n".join(paras)


def _finalize_dates(items: list[dict], kind: str, warnings: list[str]) -> None:
    """experience/education exigem start_date; sem ela usa a data de fim (e avisa); sem nenhuma, marca como inválida."""
    for it in items:
        if kind in ("experience", "education") and not it.get("start_date"):
            if it.get("end_date"):
                it["start_date"] = it["end_date"]
                warnings.append(f"'{it.get('role') or it.get('degree')}': só havia uma data; usei como início. Confira.")
            else:
                it["invalid"] = "sem data de início"
        if it.get("is_current"):
            it["end_date"] = None


def _refine_header(llm, head: dict, lines: list[str], text: str) -> None:
    """Nome e título em layouts criativos (sobrenome antes do nome, texto vertical): a IA confere, e o texto do arquivo valida."""
    top = [l for l in (lines or text.splitlines()) if l.strip()][:14]
    if not top:
        return
    prompt = (
        "Estas são as primeiras linhas de um currículo (a ordem pode estar embaralhada, por exemplo o sobrenome antes do nome).\n"
        "Responda APENAS com JSON: {\"full_name\": nome completo da pessoa na ordem correta, \"headline\": cargo ou título profissional, ou null}.\n"
        f"Dica: o e-mail dela é {head.get('email') or 'desconhecido'}.\n\nLinhas:\n" + "\n".join(top) + "\nJSON:"
    )
    try:
        data = _ask(llm, prompt, max_tokens=120)
    except Exception:
        return
    name, headline = _txt(data.get("full_name"), 200), _txt(data.get("headline"), 300)
    source = _plain(text).replace(" ", "")  # sem espaços: o PDF pode quebrar "GUSTAV / O" em linhas separadas
    if name and _plain(name).replace(" ", "") in source and 2 <= len(name.split()) <= 7:
        head["full_name"] = name.title() if name.isupper() else name
    if headline and _plain(headline).replace(" ", "") in source:
        head["headline"] = headline.title() if headline.isupper() else headline


def _project_name(it: dict, span: list[str]) -> str | None:
    """A IA às vezes põe o nome do projeto em "role" ou "company": fica o candidato que de fato está na linha do título."""
    cands = [c for c in (_txt(it.get("name")), _txt(it.get("company")), _txt(it.get("role"))) if c]
    title = _plain(span[0]) if span else ""
    inside = [c for c in cands if _plain(c) and _plain(c) in title]
    pool = inside or cands
    return max(pool, key=len) if pool else None


def _is_job(it: dict, span: list[str]) -> bool:
    """
    Emprego ou projeto? A palavra da IA ("kind") é só um palpite; o texto do arquivo tem a palavra final:
      - hiperlink na linha do título ("Demo", "GitHub", "Site") => projeto;
      - cargo igual à empresa (a IA repetiu o título do projeto) => projeto;
      - emprego só se houver cargo E empresa (ou a IA disser claramente "job" com um dos dois).
    """
    kind = str(it.get("kind", "")).lower()
    role, company = _txt(it.get("role")), _txt(it.get("company"))
    if kind.startswith(("proj", "prj")) or _URL.search(" ".join(span[:2])):
        return False
    if role and company and _plain(role) == _plain(company):
        return False
    if kind.startswith(("job", "emp", "exp", "est")):
        return bool(role and company)
    return bool(role and company)


def parse_resume(text: str, urls: list[str], llm, progress: Callable[[float, str], None] | None = None) -> dict:
    """Texto do currículo -> {"profile", "experiences", ..., "warnings"} (datas como objetos date)."""
    tick = progress or (lambda p, m: None)
    warnings: list[str] = []
    header, sections = split_sections(text)
    tick(0.05, "Lendo contato e dados pessoais…")

    head = parse_header(header + sections.get("contact", []), text, urls)
    summary = _paragraphs(sections.get("summary", []))
    objective = _paragraphs(sections.get("objective", []))
    obj_line = _paragraphs(sections.get("objective_line", []))
    if obj_line:
        if not head.get("headline") and len(obj_line) <= 300:
            head["headline"] = obj_line
        else:
            objective = (objective + "\n" + obj_line).strip()
    if objective:
        summary = (summary + "\nObjetivo: " + objective).strip()
    if llm is not None:
        _refine_header(llm, head, header + sections.get("contact", []), text)

    data: dict = {
        "profile": {k: head[k] for k in ("full_name", "email", "phone", "city", "state", "headline")},
        "links": head["links"],
        "languages": parse_languages(sections.get("languages", [])),
        "skills": parse_skills(sections.get("skills", [])),
    }
    data["profile"]["summary"] = summary or None

    ai_keys = [k for k in ("mixed", "experience", "education", "projects", "courses", "awards") if sections.get(k)]
    if not (ai_keys or sections.get("summary") or sections.get("skills") or sections.get("languages")):
        warnings.append("Não encontrei títulos de seção (Experiência, Formação…). Só dados de contato foram lidos.")
    if ai_keys and llm is None:
        warnings.append("O modelo de IA não foi encontrado: experiências, formação, cursos, projetos e prêmios não foram lidos.")
        ai_keys = []
    names = {"mixed": "Experiência e Projetos", "experience": "Experiência", "education": "Formação", "projects": "Projetos", "courses": "Cursos", "awards": "Prêmios"}
    target = {"experience": "experiences", "education": "educations", "projects": "projects", "courses": "courses", "awards": "awards"}
    for n, key in enumerate(ai_keys):
        tick(0.15 + 0.8 * n / max(len(ai_keys), 1), f"Lendo {names[key]}…")
        lines = sections[key]
        try:
            raw = _entries_for(llm, key, lines, names[key])
        except Exception as e:  # modelo falhou: segue com o resto
            warnings.append(f"Não consegui ler a seção {names[key]}: {e}")
            raw = []
        if key == "mixed":
            pairs = _spans(raw, lines)
            jobs = [(it, sp) for it, sp in pairs if _is_job(it, sp)]
            projs = []
            for it, sp in pairs:
                if not _is_job(it, sp):
                    it = {**it, "name": _project_name(it, sp)}
                    projs.append((it, sp))
            for k2, group in (("experience", jobs), ("projects", projs)):
                got = build_items(k2, [], lines, warnings, pairs=group)
                _finalize_dates(got, k2, warnings)
                data[target[k2]] = data.get(target[k2], []) + got
            if not pairs and any(l.strip() for l in lines):
                warnings.append(f"A seção {names[key]} existe, mas não identifiquei itens nela.")
            continue
        items = build_items(key, raw, lines, warnings)
        if not items and any(l.strip() for l in lines):
            warnings.append(f"A seção {names[key]} existe, mas não identifiquei itens nela.")
        _finalize_dates(items, key, warnings)
        data[target[key]] = data.get(target[key], []) + items
    for k in target.values():
        data.setdefault(k, [])

    if not data["profile"]["email"]:
        warnings.append("Não encontrei e-mail no currículo; preencha antes de salvar (é obrigatório).")
    if not data["profile"]["full_name"]:
        warnings.append("Não consegui identificar o nome; preencha antes de salvar.")
    data["warnings"] = list(dict.fromkeys(warnings))
    return data


def to_json(data: dict) -> dict:
    """Troca objetos date por 'YYYY-MM-DD' para trafegar em JSON."""
    def conv(v):
        if isinstance(v, date):
            return v.isoformat()
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        if isinstance(v, list):
            return [conv(x) for x in v]
        return v
    return conv(data)


# --------------------------------------------------------------------------- tarefa em segundo plano

_JOBS: dict[str, dict] = {}


def start_job(path: Path, get_llm: Callable, to_pdf: Callable | None = None) -> str:
    """Extrai o texto agora (rápido) e roda a IA em outra thread; o frontend consulta `get_job`."""
    try:
        text, urls = extract_text(path, to_pdf)
    except ValueError:
        raise
    except Exception:
        raise ValueError("Não consegui abrir este arquivo. Ele pode estar corrompido ou protegido por senha.")
    if len(text) < 40:
        raise ValueError("Não consegui ler texto neste arquivo (se for um PDF escaneado, ele precisa ser texto selecionável).")
    job_id = uuid.uuid4().hex[:12]
    _JOBS[job_id] = {"status": "running", "progress": 0.02, "message": "Preparando…", "result": None, "error": None}

    def run():
        job = _JOBS[job_id]
        try:
            def tick(p, m):
                job["progress"], job["message"] = p, m
            llm = get_llm()
            job["result"] = to_json(parse_resume(text, urls, llm, tick))
            job.update(status="done", progress=1.0, message="Pronto")
        except Exception as e:
            job.update(status="error", error=str(e), message="Falhou")

    threading.Thread(target=run, daemon=True).start()
    while len(_JOBS) > 20:  # não acumula resultados antigos
        _JOBS.pop(next(iter(_JOBS)))
    return job_id


def get_job(job_id: str) -> dict | None:
    return _JOBS.get(job_id)
