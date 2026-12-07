"""
Preferências do usuário sobre um modelo importado.

O layout medido do PDF nunca é alterado: as escolhas do usuário ficam em `style["layout"]["prefs"]`
e são aplicadas por cima na hora de gerar (a prévia e o currículo final usam exatamente o mesmo caminho).
"Restaurar o original" = apagar as preferências.

Esquema (tudo opcional; só o que difere do padrão é guardado):
  font            fonte de todo o currículo
  roles           {papel: {font, size, bold, italic, underline, uppercase, color, align}}
                  papéis: name, headline, contact, heading, item_title, item_detail, body
  scale           tamanho do texto (0.8–1.25)       spacing     espaço entre blocos (0.5–2)
  line_height     altura da linha (0.85–1.5)         margins     margens da página (0.5–1.6)
  bullet          "•" "-" "▪" "–" ou "none"
  name_line / heading_line   True/False (linha sob o nome / entre as seções)
  order / hidden / titles    ordem, seções ocultas e títulos trocados (por id de seção)
  one_page / no_fill / allow_split   regras de paginação
  marks   {id da seção ou '*': {desc, title (marcador), indent (pt)}}
  page2   lista de 'sec:ID' ou 'item:nome' que devem começar na página 2
"""

import copy
import re
import unicodedata

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONT = re.compile(r"^[\w .\-]{1,60}$", re.UNICODE)

ROLE_LABELS = {
    "name": "Nome", "headline": "Subtítulo / cargo", "contact": "Contato", "heading": "Títulos das seções",
    "item_title": "Cargo, curso ou projeto", "item_detail": "Empresa, instituição e datas", "body": "Texto",
}
ROLE_PROPS = {
    "name": ("font", "size", "bold", "italic", "underline", "uppercase", "color", "align"),
    "headline": ("font", "size", "bold", "italic", "underline", "uppercase", "color", "align"),
    "contact": ("font", "size", "bold", "italic", "underline", "color"),
    "heading": ("font", "size", "bold", "italic", "underline", "uppercase", "color", "align"),
    "item_title": ("font", "size", "bold", "italic", "underline", "uppercase", "color"),
    "item_detail": ("font", "size", "bold", "italic", "underline", "uppercase", "color"),
    "body": ("font", "size", "bold", "italic", "underline", "color", "align"),
}
ALIGNS = {"left", "center", "right", "justify"}
BULLETS = {"•", "-", "▪", "–", "none"}
RANGES = {"scale": (0.8, 1.25), "spacing": (0.5, 2.0), "line_height": (0.85, 1.5), "margins": (0.5, 1.6)}


def _plain(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip()


def _text(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


# ---------------------------------------------------------------- validação

def _role(raw) -> dict:
    out = {}
    if not isinstance(raw, dict):
        return out
    font = _text(raw.get("font"), 60)
    if font and FONT.match(font):
        out["font"] = font
    try:
        if raw.get("size") is not None:
            out["size"] = round(min(max(float(raw["size"]), 4.0), 96.0), 1)
    except (TypeError, ValueError):
        pass
    for key in ("bold", "italic", "underline", "uppercase"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if isinstance(raw.get("color"), str) and HEX.match(raw["color"].strip()):
        out["color"] = raw["color"].strip().lower()
    if raw.get("align") in ALIGNS:
        out["align"] = raw["align"]
    return out


def sanitize_prefs(raw) -> dict:
    """Aceita só valores válidos; o que for padrão não é guardado."""
    raw = raw if isinstance(raw, dict) else {}
    prefs: dict = {}
    font = _text(raw.get("font"), 60)
    if font and FONT.match(font):
        prefs["font"] = font
    roles = {}
    for name, value in (raw.get("roles") or {}).items() if isinstance(raw.get("roles"), dict) else []:
        if name in ROLE_PROPS:
            clean = {k: v for k, v in _role(value).items() if k in ROLE_PROPS[name]}
            if clean:
                roles[name] = clean
    if roles:
        prefs["roles"] = roles
    for key, (low, high) in RANGES.items():
        try:
            value = round(min(max(float(raw.get(key, 1.0)), low), high), 2)
            if abs(value - 1.0) >= 0.01:
                prefs[key] = value
        except (TypeError, ValueError):
            pass
    if raw.get("bullet") in BULLETS:
        prefs["bullet"] = raw["bullet"]
    for key in ("name_line", "heading_line", "one_page", "no_fill", "allow_split"):
        if isinstance(raw.get(key), bool):
            prefs[key] = raw[key]
    for key in ("order", "hidden", "page2"):
        items = raw.get(key)
        if isinstance(items, list):
            clean = []
            for item in items[:40]:
                item = _text(item, 80)
                if item and item not in clean:
                    clean.append(item)
            if clean:
                prefs[key] = clean
    titles = raw.get("titles")
    if isinstance(titles, dict):
        clean = {_text(k, 80): _text(v, 60) for k, v in list(titles.items())[:40]}
        clean = {k: v for k, v in clean.items() if k and v}
        if clean:
            prefs["titles"] = clean
    if raw.get("ops"):
        from resume_engine.layout_ops import sanitize_ops

        ops = sanitize_ops(raw["ops"])
        if ops:
            prefs["ops"] = ops
    marks = raw.get("marks")
    if isinstance(marks, dict):
        clean = {}
        for scope, spec in list(marks.items())[:40]:
            scope = _text(scope, 80)
            if not scope or not isinstance(spec, dict):
                continue
            item = {}
            for field in ("desc", "title"):
                if spec.get(field) in BULLETS:
                    item[field] = spec[field]
            if isinstance(spec.get("indent"), (int, float)) and not isinstance(spec["indent"], bool):
                item["indent"] = round(min(max(float(spec["indent"]), 0.0), 80.0), 1)
            if item:
                clean[scope] = item
        if clean:
            prefs["marks"] = clean
    columns = raw.get("columns")
    if isinstance(columns, dict):
        clean = {_text(k, 80): v for k, v in list(columns.items())[:40] if v in ("left", "right")}
        clean = {k: v for k, v in clean.items() if k}
        if clean:
            prefs["columns"] = clean
    return prefs


def merge_prefs(base: dict, patch: dict) -> dict:
    """Aplica um trecho de preferências sobre outro (papéis se fundem; o resto é substituído)."""
    out = copy.deepcopy(base or {})
    for key, value in (patch or {}).items():
        if key == "roles" and isinstance(value, dict):
            roles = out.setdefault("roles", {})
            for name, props in value.items():
                roles.setdefault(name, {}).update(props)
        elif key in ("titles", "columns") and isinstance(value, dict):
            out.setdefault(key, {}).update(value)
        elif key == "ops" and isinstance(value, list):
            have = out.setdefault("ops", [])
            have += [op for op in value if op not in have]
        elif key == "marks" and isinstance(value, dict):
            marks = out.setdefault("marks", {})
            for scope, spec in value.items():
                marks.setdefault(scope, {}).update(spec or {})
        elif value is None:
            out.pop(key, None)
        else:
            out[key] = value
    return sanitize_prefs(out)


# ---------------------------------------------------------------- aplicação ao layout

def role_nodes(layout: dict) -> dict:
    """Papel -> lista de (nó de formatação, dicionário onde fica o 'pitch')."""
    nodes = {r: [] for r in ROLE_LABELS}
    for key in ("name", "headline", "contact", "heading"):
        if isinstance(layout.get(key), dict):
            nodes[key].append((layout[key], layout[key]))
    for section in layout["sections"]:
        body, fmt = section.get("body") or {}, section.get("format") or {}
        if body.get("font"):
            nodes["body"].append((body, body))
        head = fmt.get("head")
        if head:
            for number, line in enumerate(head["lines"]):
                nodes["item_title" if number == 0 else "item_detail"].append((line["fmt"], line))
        elif isinstance(fmt.get("title"), dict):
            nodes["item_title"].append((fmt["title"], fmt["title"]))
    return nodes


def apply_prefs(style: dict) -> dict:
    """STYLE efetivo: o original com as preferências por cima (cópia; o original não muda)."""
    layout = (style or {}).get("layout")
    prefs = (layout or {}).get("prefs")
    if not prefs:
        return style
    out = copy.deepcopy(style)
    layout = out["layout"]
    nodes = role_nodes(layout)
    all_nodes = [n for items in nodes.values() for n in items]

    if prefs.get("font"):
        for node, _ in all_nodes:
            node["font"] = prefs["font"]
        # o título do item (format.title) tem fonte própria
        for section in layout["sections"]:
            title = (section.get("format") or {}).get("title")
            if isinstance(title, dict):
                title["font"] = prefs["font"]
        out["font"] = prefs["font"]

    for role, props in (prefs.get("roles") or {}).items():
        for node, _ in nodes.get(role, []):
            for key, value in props.items():
                if key == "align":
                    if role == "body":
                        node["justify"] = value == "justify"
                    else:
                        node["align"] = "left" if value == "justify" else value
                else:
                    node[key] = value
        if role == "item_title":  # sem cabeçalho de várias linhas, o título do item vem de format.title
            for section in layout["sections"]:
                title = (section.get("format") or {}).get("title")
                if isinstance(title, dict) and not (section["format"].get("head")):
                    title.update({k: v for k, v in props.items() if k not in ("align",)})
        if role == "heading" and props.get("color"):
            heading = layout["heading"]
            for key in ("separator", "line_below"):
                if isinstance(heading.get(key), dict):
                    heading[key]["color"] = props["color"]
            for section in layout["sections"]:
                if isinstance(section.get("rule"), dict):
                    section["rule"]["color"] = props["color"]

    scale, line_height, spacing = prefs.get("scale", 1.0), prefs.get("line_height", 1.0), prefs.get("spacing", 1.0)
    for node, holder in all_nodes:
        if scale != 1.0 and isinstance(node.get("size"), (int, float)):
            node["size"] = round(node["size"] * scale, 1)
        factor = scale * line_height
        if factor != 1.0 and isinstance(holder.get("pitch"), (int, float)):
            holder["pitch"] = round(holder["pitch"] * factor, 1)
    if scale != 1.0:
        for section in layout["sections"]:
            title = (section.get("format") or {}).get("title")
            if isinstance(title, dict) and all(title is not n for n, _ in all_nodes) and "size" in title:
                title["size"] = round(title["size"] * scale, 1)
        out["body_size"] = round(out["body_size"] * scale, 1)
    if scale != 1.0 and isinstance(layout.get("contact"), dict):
        pass  # já tratado em all_nodes

    if spacing != 1.0:
        heading = layout["heading"]
        for key in ("space_before", "space_after"):
            if isinstance(heading.get(key), (int, float)):
                heading[key] = round(heading[key] * spacing, 1)
        if isinstance(heading.get("separator"), dict) and isinstance(heading["separator"].get("gap"), (int, float)):
            heading["separator"]["gap"] = round(heading["separator"]["gap"] * spacing, 1)
        for section in layout["sections"]:
            section["gaps"] = {k: round(v * spacing, 1) if isinstance(v, (int, float)) else v
                               for k, v in (section.get("gaps") or {}).items()}
            fmt = section.get("format") or {}
            if isinstance(fmt.get("entry_gap"), (int, float)):
                fmt["entry_gap"] = round(max(fmt["entry_gap"], 4.0 if spacing > 1 else 0.0) * spacing, 1)
            if isinstance(fmt.get("head"), dict) and isinstance(fmt["head"].get("gap"), (int, float)):
                fmt["head"]["gap"] = round(max(fmt["head"]["gap"], 4.0 if spacing > 1 else 0.0) * spacing, 1)

    if prefs.get("margins") and not layout.get("columns"):
        for side in ("left", "right", "top", "bottom"):
            layout["page"][side] = max(round(layout["page"][side] * prefs["margins"], 1), 0)

    if prefs.get("bullet"):
        char = "" if prefs["bullet"] == "none" else prefs["bullet"]
        for section in layout["sections"]:
            if (section.get("body") or {}).get("bullet"):
                section["body"]["bullet"] = char

    for scope, spec in (prefs.get("marks") or {}).items():  # marcadores/recuo só da descrição ou só do título, por seção
        for section in layout["sections"]:
            if scope not in ("*", "|".join(section.get("keys") or [])):
                continue
            body, fmt = section.setdefault("body", {}), section.setdefault("format", {})
            if "desc" in spec:
                body.setdefault("title_bullet", body.get("bullet", ""))  # o título do item mantém o marcador de antes
                body["bullet"] = "" if spec["desc"] == "none" else spec["desc"]
            if "indent" in spec:
                body["indent"] = spec["indent"]
            if "title" in spec:
                title = fmt.get("title") or {**body, "bold": True, "uppercase": False, "suffix": ""}
                fmt["title"] = {**title, "bullet": "" if spec["title"] == "none" else spec["title"]}

    width = layout["page"]["width"] - layout["page"]["left"] - layout["page"]["right"]
    if prefs.get("name_line") is not None and isinstance(layout.get("name"), dict):
        name = layout["name"]
        name["line"] = {"color": name.get("color", "#000000"), "width": 0.75,
                        "length": round(width if not layout.get("columns") else 260, 1)} if prefs["name_line"] else None
    if prefs.get("heading_line") is not None:
        heading = layout["heading"]
        if prefs["heading_line"]:
            if not heading.get("line_below") and not heading.get("separator"):
                heading["line_below"] = {"color": heading.get("color", "#000000"), "width": 0.75, "length": round(width, 1)}
        else:
            heading["line_below"] = heading["separator"] = None
            for section in layout["sections"]:
                section.pop("rule", None)
        out["section_has_line"] = bool(prefs["heading_line"])
    return out


def originals(style: dict) -> dict:
    """Valores medidos do modelo, por papel (para mostrar na barra de formatação)."""
    layout = style["layout"]
    result = {}
    for role, items in role_nodes(layout).items():
        if not items:
            continue
        node = items[0][0]
        result[role] = {
            "label": ROLE_LABELS[role], "props": list(ROLE_PROPS[role]),
            "font": node.get("font", ""), "size": node.get("size", 0), "bold": bool(node.get("bold")),
            "italic": bool(node.get("italic")), "underline": bool(node.get("underline")),
            "uppercase": bool(node.get("uppercase")), "color": node.get("color", "#000000"),
            "align": ("justify" if node.get("justify") else "left") if role == "body" else node.get("align", "left"),
        }
    return result


def _item_names(profile) -> list[str]:
    """Nomes das entradas (cargos, projetos, cursos...) que o usuário pode citar ("o projeto X na página 2")."""
    names = []
    for attr, fields in (("experiences", ("role", "company")), ("projects", ("name",)), ("courses", ("name",)),
                         ("educations", ("degree", "course", "institution"))):
        for item in getattr(profile, attr, None) or []:
            for field in fields:
                value = getattr(item, field, None)
                if isinstance(value, str) and value.strip():
                    if value.strip() not in names:
                        names.append(value.strip())
                    break
    return names


def editor_payload(profile, style: dict) -> dict:
    """Tudo que a tela de edição precisa: papéis, seções do perfil na ordem atual e o que pode ser mudado."""
    from .layout_builder import _plan_sections, _user_arrange

    layout = style["layout"]
    prefs = layout.get("prefs") or {}
    natural = _plan_sections(profile, layout, user=False)
    arranged = _user_arrange(natural, layout, hide=False)
    hidden = set(prefs.get("hidden", []))
    default_title = {s["_sid"]: s["title"] for s in natural}
    return {
        "name": style.get("name", ""),
        "prefs": prefs,
        "roles": originals(style),
        "has_heading_line": bool(layout["heading"].get("line_below") or layout["heading"].get("separator")),
        "has_name_line": bool(layout["name"].get("line")),
        "capabilities": {
            "order": True, "move_columns": bool(layout.get("columns")), "margins": not layout.get("columns"),
            "two_columns": bool(layout.get("columns")), "grid": bool(layout.get("grid")),
        },
        "items": _item_names(profile),
        "sections": [
            {"id": s["_sid"], "title": s["title"], "default": default_title[s["_sid"]], "keys": s["keys"],
             "column": s.get("column") if layout.get("columns") else None, "row": s.get("row") if layout.get("grid") else None,
             "visible": s["_sid"] not in hidden}
            for s in arranged
        ],
    }
