"""
Interpreta pedidos em português ("título em negrito, fonte Georgia, cursos antes de projetos, caber em 1 página")
e os transforma em preferências validadas (layout_prefs). Determinístico: o que não for entendido volta em
`ignored` para a IA local tentar, e tudo passa por sanitize_prefs antes de valer.
"""

import re

from .layout_prefs import ROLE_PROPS, _plain, merge_prefs, sanitize_prefs

FONTS = ["Arial", "Calibri", "Cambria", "Garamond", "Georgia", "Helvetica", "Lucida Sans", "Segoe UI", "Tahoma",
         "Times New Roman", "Trebuchet MS", "Verdana", "Courier New", "Palatino Linotype", "Book Antiqua", "Century Gothic"]
FONT_ALIAS = {"times": "Times New Roman", "trebuchet": "Trebuchet MS", "courier": "Courier New", "lucida": "Lucida Sans",
              "segoe": "Segoe UI", "palatino": "Palatino Linotype", "century": "Century Gothic"}
COLORS = {"azul": "#1f4e99", "azul escuro": "#10305f", "azul claro": "#3b82f6", "vermelho": "#c0392b", "verde": "#1e7e46",
          "preto": "#000000", "cinza": "#595959", "cinza escuro": "#333333", "roxo": "#6b2fa0", "laranja": "#d9731a",
          "marrom": "#6b4226", "branco": "#ffffff", "rosa": "#d6336c", "dourado": "#a67c00", "bordo": "#7b1e3a"}
TARGETS = [  # (papel, expressão)
    ("item_detail", r"empresas?|instituic\w*|datas?|periodos?|detalhes?|locais?|localizacao"),
    ("item_title", r"cargos?|nomes? dos? (?:projetos?|cursos?|cargos?)|titulos? dos? (?:itens|projetos|cargos|cursos)|itens"),
    ("heading", r"titulos?(?: das?| de)? secao|titulos?(?: das?)? secoes|titulos|cabecalhos?|secoes"),
    ("headline", r"subtitulo|cargo pretendido|titulo profissional|headline"),
    ("contact", r"contatos?|telefone|e-?mail"),
    ("name", r"nome"),
    ("body", r"texto|corpo|descric\w*|paragrafos?|conteudo|topicos"),
]
ALIASES = {
    "summary": r"resumo|sobre|perfil|apresentacao", "objective": r"objetivo",
    "experience": r"experienci\w*|profissional", "projects": r"projetos?", "education": r"formacao|educacao|escolaridade|academic\w*",
    "courses": r"cursos?|certifica\w*|complementar", "skills": r"habilidades?|competencias?|conhecimentos?|tecnologias?",
    "languages": r"idiomas?|linguas?", "awards": r"premi\w*|conquistas?", "volunteer": r"voluntari\w*", "contact": r"contato",
}


def _target(clause):
    for role, pattern in TARGETS:
        if re.search(rf"\b(?:{pattern})\b", clause):
            return role
    return None


def _section_ids(text, sections):
    """ids de seção citados em `text`, na ordem em que aparecem."""
    found = []
    for s in sections:
        words = {w for w in re.findall(r"[a-z]{4,}", _plain(s["title"]))}
        keys = s["id"].split("|")
        patterns = [ALIASES[k] for k in keys if k in ALIASES] + ([r"\b(?:" + "|".join(sorted(words)) + r")\b"] if words else [])
        for p in patterns:
            m = re.search(p if p.startswith(r"\b") else rf"\b(?:{p})\b", text)
            if m:
                found.append((m.start(), s["id"]))
                break
    return [i for _, i in sorted(found)]


def _move(order, item, before=None, after=None, first=False, last=False):
    order = [i for i in order if i != item]
    if first:
        order.insert(0, item)
    elif last:
        order.append(item)
    elif before in order:
        order.insert(order.index(before), item)
    elif after in order:
        order.insert(order.index(after) + 1, item)
    else:
        return None
    return order


PAGE2 = r"(?:pagina|folha|pag\.?)\s*(?:2|dois)\b|segunda\s+(?:pagina|folha)|proxima\s+(?:pagina|folha)|(?:pagina|folha)\s+seguinte"


def _page2(note, sections, items, current, patch, applied, ignored, title):
    """Frases como "coloque toda a seção Educação e o projeto TESTE na página 2": a frase inteira indica o alvo,
    por isso é tratada antes de separar o pedido em trechos. Devolve o resto do texto."""
    rest = []
    fmt = r"negrito|italico|sublinh|fonte|\bcor\b|tamanho|maiuscul|minuscul|alinh|espac|margem|linha"

    def find(c):
        found = []
        for name in items:
            plain = _plain(name)
            if len(plain) >= 2 and re.search(rf"(?<![a-z0-9]){re.escape(plain)}(?![a-z0-9])", c):
                found.append((name, plain))
        return found

    def targets(c):
        named = find(c)
        for _, plain in named:  # "o projeto TESTE": a palavra "projeto" descreve o item, não a seção inteira
            c = re.sub(rf"\b(?:projetos?|cursos?|cargos?|vagas?|itens?|entradas?|experiencias?)\s+(?:(?:de|do|da)\s+)?(?={re.escape(plain)})", "", c)
        return named, _section_ids(c, sections)

    for sentence in re.split(r"[.;\n]+", note):
        if not re.search(PAGE2, _plain(sentence)):
            rest.append(sentence)
            continue
        parts = sentence.split(",")
        used, others = [], []
        for k, part in enumerate(parts):
            c = _plain(part)
            named, ids = targets(c)
            if re.search(PAGE2, c) or ((named or ids) and not re.search(fmt, c) and k < len(parts) - 1
                                       and any(re.search(PAGE2, _plain(p)) for p in parts[k + 1:])):
                used.append(part)
            else:
                others.append(part)
        rest.extend(others)
        c = _plain(" ".join(used))
        undo = bool(re.search(r"\b(?:tire|tirar|remov\w*|volt\w*|desfaz\w*|cancel\w*|nao (?:precisa|quero))\b", c))
        named, ids = targets(c)
        tokens = ["sec:" + sid for sid in ids] + ["item:" + name for name, _ in named]
        labels = [f"seção “{title[sid]}”" for sid in ids] + [f"“{name}”" for name, _ in named]
        if not tokens:
            ignored.append(sentence.strip())
            continue
        pins = list(patch.get("page2", current.get("page2", [])))
        for t in tokens:
            if undo and t in pins:
                pins.remove(t)
            elif not undo and t not in pins:
                pins.append(t)
        patch["page2"] = pins or None
        applied.append(("Voltar para a página 1: " if undo else "Começar na página 2: ") + ", ".join(labels))
    return ". ".join(rest)


MARKER = r"\b(?:seta|setas|marcador\w*|bullets?|bolinha\w*|traco|hifen|simbolo|icone)\b"
DESC_WORDS = r"\bdescric\w*|\bdetalhes?\b|\bsubitens?\b|\bsegunda linha|\blinha (?:de baixo|abaixo)|\btexto (?:de baixo|abaixo)"
TITLE_WORDS = r"\btitulos? (?:do|da|dos|das) (?:item|itens|entrada|entradas|premi\w*|projet\w*|cargo\w*)|\bprimeira linha|\bnome (?:do|da) (?:projeto|premi\w*|curso)|\bcargos?\b"


def _marks(note, sections, patch, applied, title, current):
    """Marcadores da descrição/título de uma seção ("remova a seta da descrição da premiação", ou um exemplo
    "como está / como deve ficar"). Devolve o texto que sobrou para os demais interpretadores."""
    if not re.search(MARKER, _plain(note)) and not re.search(r"^[ \t]{2,}[-–•▪*][ \t]+\S", note, re.M):
        return note
    example = re.search(r"^[ \t]{2,}([-–•▪*])[ \t]+\S", note, re.M)
    rest, handled = [], False
    pieces = []
    for physical in note.split("\n"):
        if re.match(r"^\s*[⇨•▪➢➤→»*\-–]", physical):
            continue  # linha de exemplo do usuário: "⇨ Título" / "    - descrição"
        pieces += re.split(r"[.;]+(?=\s|$)", physical)
    for line in pieces:
        c = _plain(line)
        if re.search(r"\b(?:no momento|atualmente|esta assim|fique assim|fica assim|ficar assim|como esta)\b", c) and not re.search(MARKER, c):
            continue  # linhas de exemplo e frases que só introduzem o exemplo
        wants_desc, wants_title = bool(re.search(DESC_WORDS, c)), bool(re.search(TITLE_WORDS, c))
        if not re.search(MARKER, c) or not (wants_desc or wants_title):
            rest.append(line)
            continue
        ids = _section_ids(c, sections)
        scopes = ids or ["*"]
        neg = bool(re.search(r"\b(?:sem|remov\w*|tir\w*|retir\w*|apag\w*|elimin\w*|nao (?:quero|use|usar))\b", c))
        char = ("-" if re.search(r"traco|hifen", c) else "▪" if re.search(r"quadrad", c)
                else "•" if re.search(r"bolinha|ponto", c) else None)
        if example and wants_desc:
            char = example.group(1) if example.group(1) != "*" else "•"
        spec = {}
        field = "desc" if wants_desc else "title"
        if char and not (neg and not example and not re.search(r"\b(?:troc\w*|mud\w*|use|usar|coloqu\w*|por)\b", c)):
            spec[field] = char
        elif neg:
            spec[field] = "none"
        if example and wants_desc:
            spec["indent"] = max(min(len(re.match(r"[ \t]*", example.group(0)).group()) * 3.5, 40), 10)
        if re.search(r"\b(?:recu\w*|identa\w*|indent\w*|deslocad\w*|para dentro)\b", c):
            spec["indent"] = 14.0
        if not spec:
            rest.append(line)
            continue
        for scope in scopes:
            patch.setdefault("marks", {}).setdefault(scope, {}).update(spec)
        where = ", ".join(f"“{title[i]}”" for i in ids) if ids else "todas as seções"
        what = [] 
        if field in spec:
            what.append(("marcador da descrição" if field == "desc" else "marcador do título") + ": "
                        + ("removido" if spec[field] == "none" else spec[field]))
        if "indent" in spec:
            what.append(f"recuo de {round(spec['indent'])} pt")
        applied.append(f"{where}: " + ", ".join(what))
        handled = True
    return ". ".join(rest)


def interpret_note(note, roles, sections, prefs, items=None):
    """-> (patch, applied, ignored). `roles` = papéis do modelo (originais), `sections` na ordem atual."""
    patch: dict = {}
    applied, ignored = [], []
    current = merge_prefs(prefs, {})
    order = list(current.get("order") or [s["id"] for s in sections])
    title = {s["id"]: s["title"] for s in sections}

    def role_patch(role, **values):
        if role in roles and role in ROLE_PROPS:
            values = {k: v for k, v in values.items() if k in ROLE_PROPS[role]}
            if values:
                patch.setdefault("roles", {}).setdefault(role, {}).update(values)
                return True
        return False

    def eff(role, key):
        base = roles.get(role, {}).get(key)
        return ((current.get("roles") or {}).get(role) or {}).get(key, base)

    note = _marks(note or "", sections, patch, applied, title, current)
    note = _page2(note, sections, items or [], current, patch, applied, ignored, title)

    for raw in re.split(r"[.;\n]+|,\s*|\s+e\s+(?=(?:o|a|os|as|um|uma|sem|com|fonte|tudo|titulos?|nome|texto|cursos?|projetos?|experienc|formacao|habilidades)\b)", note):
        c = _plain(raw)
        if len(c) < 3:
            continue
        done = False
        tgt = _target(c)
        neg = bool(re.search(r"\b(?:sem|remov\w*|tir\w*|retir\w*|desativ\w*|nao (?:quero|use|usar)|tira|cancel\w*)\b", c))
        label = roles.get(tgt, {}).get("label", "").lower() if tgt else "o texto"

        # --- paginação
        if re.search(r"(?:uma|1) (?:pagina|folha)|caber em (?:uma|1)|so (?:uma|1) (?:pagina|folha)", c) and not re.search(r"preench|aproveit", c):
            patch["one_page"] = not neg; applied.append("Tentar caber em 1 página" if not neg else "Não forçar 1 página"); done = True
        if re.search(r"preench\w*|aproveit\w*|espaco (?:vazio|em branco|sobrando)|buraco|(?:se )?(?:ha|tem|houver) espaco|completar a (?:primeira )?(?:pagina|folha)", c):
            patch["no_fill"] = neg and "preench" in c or False
            applied.append("Preencher espaço vazio da página 1 com seções que cabem" if not patch["no_fill"] else "Não preencher espaço vazio")
            done = True
        if re.search(r"(?:nao |sem )?(?:divid\w*|quebr\w*|partir|separ\w*)(?: .*)?(?:secoes|topicos|paginas|folhas|itens)", c) or re.search(r"nao (?:divid|quebr)", c):
            allow = bool(re.search(r"\b(?:pode|podem|permit\w*|aceit\w*)\b", c)) and not re.search(r"nao (?:pode|divid|quebr)", c)
            patch["allow_split"] = allow
            applied.append("Seções podem ser divididas entre páginas" if allow else "Não dividir seções entre páginas"); done = True
        if done:
            continue

        # --- seções: ordem, ocultar, mostrar, renomear
        ids = _section_ids(c, sections)
        rename = re.search(r"(?:renome\w*|chame|chamar|trocar? o (?:nome|titulo)|muda\w* o (?:nome|titulo))\b.*?\b(?:para|por|de)\b\s+[\"'“]?([^\"'”]+)", raw, re.I)
        if ids and rename:
            new = rename.group(1).strip().strip(".")
            sid = ids[0]
            patch.setdefault("titles", {})[sid] = new[:60]
            applied.append(f"Seção “{title[sid]}” renomeada para “{new[:60]}”"); continue
        if ids and re.search(r"\b(?:remov\w*|escond\w*|ocult\w*|exclu\w*|tir\w*|retir\w*|apag\w*)\b", c) and not re.search(r"negrito|italico|sublinh|linha|fonte|cor\b", c):
            hidden = list(patch.get("hidden", current.get("hidden", [])))
            for sid in ids:
                if sid not in hidden:
                    hidden.append(sid); applied.append(f"Seção “{title[sid]}” oculta")
            patch["hidden"] = hidden; continue
        if ids and re.search(r"\b(?:mostr\w*|exib\w*|reativ\w*|volt\w*|inclu\w*)\b", c):
            hidden = [h for h in patch.get("hidden", current.get("hidden", [])) if h not in ids]
            patch["hidden"] = hidden or None
            applied += [f"Seção “{title[i]}” visível" for i in ids]; continue
        if ids and re.search(r"\b(?:antes|acima|depois|abaixo|apos|primeir\w*|topo|inicio|ultim\w*|fim|final|troc\w*|invert\w*)\b", c):
            res = None
            if re.search(r"\b(?:primeir\w*|topo|inicio)\b", c) and len(ids) == 1:
                res = _move(order, ids[0], first=True); msg = f"“{title[ids[0]]}” movida para o início"
            elif re.search(r"\b(?:ultim\w*|fim|final)\b", c) and len(ids) == 1:
                res = _move(order, ids[0], last=True); msg = f"“{title[ids[0]]}” movida para o fim"
            elif len(ids) >= 2 and re.search(r"\b(?:troc\w*|invert\w*)\b", c):
                a, b = ids[:2]; order2 = list(order)
                i, j = order2.index(a), order2.index(b); order2[i], order2[j] = b, a
                res = order2; msg = f"“{title[a]}” e “{title[b]}” trocadas de lugar"
            elif len(ids) >= 2 and re.search(r"\b(?:antes|acima)\b", c):
                res = _move(order, ids[0], before=ids[1]); msg = f"“{title[ids[0]]}” colocada antes de “{title[ids[1]]}”"
            elif len(ids) >= 2 and re.search(r"\b(?:depois|abaixo|apos)\b", c):
                res = _move(order, ids[0], after=ids[1]); msg = f"“{title[ids[0]]}” colocada depois de “{title[ids[1]]}”"
            if res:
                order = res; patch["order"] = res; applied.append(msg); continue

        # --- fonte
        fm = re.search(r"\b(?:fonte|letra|tipografia)\b(?: (?:do|da|de|dos|das|no|na))?(?: \w+)?", c)
        named = next((f for f in FONTS if _plain(f) in c), None) or next((v for k, v in FONT_ALIAS.items() if re.search(rf"\b{k}\b", c)), None)
        if named and (fm or re.search(r"\b(?:em|usar|use|troc\w*|mud\w*)\b", c)):
            if tgt and role_patch(tgt, font=named):
                applied.append(f"Fonte de {label}: {named}")
            else:
                patch["font"] = named; applied.append(f"Fonte de todo o currículo: {named}")
            continue

        # --- cor
        if re.search(r"\b(?:cor|colorid\w*|colorir|pint\w*)\b|#[0-9a-f]{6}", c):
            hexm = re.search(r"#[0-9a-f]{6}", c)
            name = next((n for n in sorted(COLORS, key=len, reverse=True) if re.search(rf"\b{n}\b", c)), None)
            value = hexm.group(0) if hexm else COLORS.get(name or "")
            if value:
                role = tgt or "heading"
                if role_patch(role, color=value):
                    applied.append(f"Cor de {roles[role]['label'].lower()}: {name or value}"); continue

        # --- negrito / itálico / sublinhado / maiúsculas
        matched = False
        for word, key in ((r"negrito|bold", "bold"), (r"italico|itálico|italic", "italic"), (r"sublinh\w*", "underline")):
            if re.search(rf"\b(?:{word})\b", c):
                role = tgt or ("body" if re.search(r"\b(?:tudo|todo|geral)\b", c) else None)
                roles_to = [role] if role else ["name", "headline", "contact", "heading", "item_title", "item_detail", "body"]
                ok = [r for r in roles_to if role_patch(r, **{key: not neg})]
                if ok:
                    names = {"bold": "negrito", "italic": "itálico", "underline": "sublinhado"}[key]
                    applied.append(("Removido " if neg else "Aplicado ") + names + " em " + (label if role else "todo o currículo"))
                    matched = True
        if re.search(r"maiuscul\w*|caixa alta", c) or re.search(r"minuscul\w*|caixa baixa|capitalizad\w*", c):
            up = bool(re.search(r"maiuscul\w*|caixa alta", c)) and not neg
            role = tgt or "heading"
            if role_patch(role, uppercase=up):
                applied.append(f"{roles[role]['label']} em {'maiúsculas' if up else 'minúsculas'}"); matched = True
        if matched:
            continue

        # --- alinhamento
        am = re.search(r"\b(centraliz\w*|centro|esquerda|direita|justific\w*)\b", c)
        if am:
            value = {"c": "center", "e": "left", "d": "right", "j": "justify"}[am.group(1)[0]]
            role = tgt or ("body" if value == "justify" else "name")
            if role_patch(role, align=value):
                applied.append(f"Alinhamento de {roles[role]['label'].lower()}: {value}"); continue

        # --- linhas decorativas
        if re.search(r"\blinhas?\b", c):
            if tgt == "name" or re.search(r"\b(?:sob|abaixo|embaixo|debaixo) d[oa] nome", c):
                patch["name_line"] = not neg; applied.append("Linha sob o nome " + ("removida" if neg else "adicionada")); continue
            patch["heading_line"] = not neg; applied.append("Linhas das seções " + ("removidas" if neg else "adicionadas")); continue

        # --- tamanho / espaçamento / margens / marcadores
        sm = re.search(r"(?:tamanho|fonte|letra)?\s*(?:de|em|para)?\s*(\d{1,2}(?:[.,]\d)?)\s*(?:pt|pontos)?\b", c)
        if tgt and sm and re.search(r"\b(?:tamanho|pt|pontos)\b", c):
            size = float(sm.group(1).replace(",", "."))
            if role_patch(tgt, size=size):
                applied.append(f"Tamanho de {label}: {size:g} pt"); continue
        bigger = re.search(r"\b(?:maior\w*|aument\w*|ampli\w*|grande)\b", c)
        smaller = re.search(r"\b(?:menor\w*|diminu\w*|reduz\w*|pequen\w*)\b", c)
        if re.search(r"\b(?:espaco|espacamento|respiro|ar)\b", c) and not re.search(r"vazio|branco|sobrando", c):
            more = bool(re.search(r"\b(?:mais|maior\w*|aument\w*)\b", c))
            less = bool(re.search(r"\b(?:menos|menor\w*|reduz\w*|diminu\w*|compact\w*)\b", c))
            if more or less:
                value = round(min(max(current.get("spacing", 1.0) + (0.2 if more else -0.2), 0.5), 2.0), 2)
                patch["spacing"] = value; current["spacing"] = value; applied.append(f"Espaço entre blocos: {round(value*100)}%"); continue
        if re.search(r"\b(?:entrelinha|altura da linha|espacamento (?:entre|das) linhas)\b", c) and (bigger or smaller):
            value = round(min(max(current.get("line_height", 1.0) + (0.1 if bigger else -0.1), 0.85), 1.5), 2)
            patch["line_height"] = value; current["line_height"] = value; applied.append(f"Altura da linha: {round(value*100)}%"); continue
        if re.search(r"\bmargens?\b", c) and (bigger or smaller or re.search(r"\b(?:larg\w*|estreit\w*)\b", c)):
            wide = bool(bigger or re.search(r"larg", c))
            value = round(min(max(current.get("margins", 1.0) + (0.2 if wide else -0.2), 0.5), 1.6), 2)
            patch["margins"] = value; current["margins"] = value; applied.append(f"Margens: {round(value*100)}%"); continue
        if (bigger or smaller) and re.search(r"\b(?:texto|letra|fonte|tamanho|tudo|geral|curriculo|nome|titulos?|cargos?|contato|empresas?|datas?|corpo)\b", c):
            if tgt and tgt != "body" or (tgt == "body" and re.search(r"\b(?:corpo|descric\w*)\b", c)):
                base = eff(tgt, "size") or 0
                if base and role_patch(tgt, size=round(base * (1.15 if bigger else 0.87), 1)):
                    applied.append(f"Tamanho de {label} {'aumentado' if bigger else 'reduzido'}"); continue
            value = round(min(max(current.get("scale", 1.0) + (0.1 if bigger else -0.1), 0.8), 1.25), 2)
            patch["scale"] = value; current["scale"] = value; applied.append(f"Tamanho do texto: {round(value*100)}%"); continue
        if re.search(r"\b(?:profissional|elegante|limpo|bonito|moderno|visual|aparencia|estilo)\b", c) and not re.search(
                r"enxut|compact|conciso|apertad|menos|reduz|diminu|fonte|cor\b|negrito|italic|sublinh|tamanho|margem|espac", c):
            applied.append("Aparência geral: mantida (peça mudanças específicas: fonte, cores, espaçamento…)"); continue
        if re.search(r"\bcompact\w*\b|\benxut\w*|\bconcis\w*|mais apertado", c):
            patch["spacing"] = max(current.get("spacing", 1.0) - 0.2, 0.5); applied.append("Layout mais compacto"); continue
        if re.search(r"\b(?:marcador\w*|bullets?|topicos|listas?)\b", c):
            ch = "none" if neg or re.search(r"sem marc|nenhum", c) else "-" if re.search(r"traco|hifen|\-", c) else "▪" if re.search(r"quadrad", c) else "•" if re.search(r"bolinha|ponto|•", c) else None
            if ch:
                patch["bullet"] = ch; applied.append("Marcadores: " + {"none": "nenhum", "-": "traço", "▪": "quadrado", "•": "bolinha"}[ch]); continue

        ignored.append(raw.strip())

    return sanitize_prefs(merge_prefs(prefs, patch)) if patch else dict(prefs or {}), applied, ignored
