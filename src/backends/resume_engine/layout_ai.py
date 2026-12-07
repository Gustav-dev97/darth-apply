"""A IA local (Gemma) como último recurso: converte o pedido em prefs e em ajustes livres (ops) e valida tudo."""

import json
import re


def llm_patch(llm, text: str, roles: dict, sections: list, outline: list | None = None) -> dict:
    """Gemma 2 só traduz o pedido para dados ("prefs" globais e "ops" livres); quem aplica e valida é o motor."""
    sec = [s["id"] for s in sections]
    prompt = (
        "Você ajusta um currículo. Converta o pedido do usuário em JSON com duas listas possíveis:\n"
        '1) "ops": ajustes livres em linhas específicas do currículo (use SEMPRE que o pedido fala de uma seção, '
        "de um tipo de linha ou de um trecho de texto). Cada op:\n"
        '   {"label": "resumo curto em português", "section": "<id da seção>" ou "*", '
        '"role": "heading" (título da seção) | "title" (linha em negrito de cada item) | "desc" (linhas de descrição/marcador) | "text" | "any", '
        '"contains": "trecho do texto da linha (opcional)", "nth": número da linha (opcional; -1 = última),\n'
        '    "set": {"bold","italic","underline","strike","uppercase","hide"(oculta a linha),"keep_with_next","page_break_before": bool; '
        '"size": pt, "color": "#rrggbb", "highlight": "#rrggbb", "fill": "#rrggbb"(fundo da linha), "font": nome, '
        '"align": left|center|right|justify, "indent": pt, "hanging": pt, "space_before": pt, "space_after": pt, "line_height": 0.8-2.5, '
        '"prefix": "texto no início", "suffix": "texto no fim", "replace": {"find":"..","with":".."}, '
        '"bullet": "•"|"-"|"▪"|"⇨"|"none", "border_top"|"border_bottom": {"color":"#rrggbb","width":pt} ou null}}\n'
        '   ou, para inserir uma linha: {"label","section","role","contains","insert": {"where":"after"|"before","text":"..." ou "rule":true}}\n'
        '2) "prefs": ajustes globais (somente se o pedido for geral): "font", "scale"(0.8-1.25), "spacing"(0.5-2), "line_height", "margins", '
        '"order"(todos os ids na ordem), "hidden"(ids), "titles"({id: título}), "one_page", "page2".\n'
        f"Ids de seção: {sec}. Papéis para \"roles\": {', '.join(roles)}.\n\n"
        "Linhas atuais do currículo (seção | tipo | texto):\n" + "\n".join(outline or []) + "\n\n"
        "Exemplos:\n"
        'Pedido: tire a seta das descrições dos prêmios e use traço recuado\n'
        'JSON: {"ops":[{"label":"Descrição dos prêmios com traço","section":"awards","role":"desc","set":{"bullet":"-","indent":14}}]}\n'
        'Pedido: coloque o nome da empresa em azul\n'
        'JSON: {"ops":[{"label":"Empresa em azul","section":"experience|projects","role":"title","set":{"color":"#1f4e9c"}}]}\n'
        'Pedido: coloque uma linha fina abaixo do título Formação\n'
        'JSON: {"ops":[{"label":"Linha sob Formação","section":"education","role":"heading","set":{"border_bottom":{"color":"#000000","width":0.75}}}]}\n'
        'Pedido: esconda a linha com o GitHub\n'
        'JSON: {"ops":[{"label":"Ocultar GitHub","section":"header","contains":"github","set":{"hide":true}}]}\n'
        "Inclua SOMENTE o que o pedido exige. Se nada se aplica, responda {}. Responda APENAS com o JSON.\n\n"
        f"Pedido: {text}\nJSON:"
    )
    out = llm.create_chat_completion(messages=[{"role": "user", "content": prompt}], temperature=0.0, max_tokens=700)
    return parse_json_loose(out["choices"][0]["message"]["content"])


def only_requested(patch: dict, current: dict, sections: list) -> dict:
    """A IA local às vezes devolve o esquema inteiro com valores padrão. Fica só o que muda alguma coisa."""
    default_order = [s["id"] for s in sections]
    out = {}
    for key, value in patch.items():
        if value in (None, False, "", [], {}) or value == current.get(key):
            continue
        if key == "order" and value == (current.get("order") or default_order):
            continue
        if key in ("scale", "spacing", "line_height", "margins") and value == 1:
            continue
        if key == "roles" and isinstance(value, dict):
            value = {role: {p: v for p, v in props.items() if v is not None and ((current.get("roles") or {}).get(role) or {}).get(p) != v}
                     for role, props in value.items() if isinstance(props, dict)}
            value = {role: props for role, props in value.items() if props}
            if not value:
                continue
        out[key] = value
    return out if len(out) <= 3 else {}  # mais que isso para um único pedido é quase sempre alucinação


def parse_json_loose(raw: str) -> dict:
    """Extrai um objeto JSON mesmo quando o modelo deixa vírgula sobrando, comentários ou corta a resposta."""
    raw = raw.replace("```json", "").replace("```", "")
    start = raw.find("{")
    if start < 0:
        return {}
    text = re.sub(r"//[^\n]*", "", raw[start:])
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


def ai_fallback(llm, profile, style, prefs, ignored, info, applied):
    """Devolve (prefs, ignored). `applied` recebe as mensagens. Só vale o que o motor consegue validar."""
    from resume_engine.layout_builder import build_from_layout, ops_overview
    from resume_engine.layout_ops import sanitize_ops
    from resume_engine.layout_prefs import merge_prefs, sanitize_prefs

    probe = json.loads(json.dumps(style))
    if prefs:
        probe["layout"]["prefs"] = prefs
    raw = llm_patch(llm, "; ".join(ignored), info["roles"], info["sections"], ops_overview(profile, probe))
    ops = sanitize_ops(raw.pop("ops", None))
    inner = raw.pop("prefs", None)
    patch = sanitize_prefs(only_requested(inner if isinstance(inner, dict) else raw, prefs, info["sections"]))
    candidate = merge_prefs(prefs, {**patch, **({"ops": ops} if ops else {})})
    missed = []
    if ops:
        trial = json.loads(json.dumps(style))
        trial["layout"]["prefs"] = candidate
        hits = build_from_layout(profile, trial, paginate=False)._ops_hits
        old_ops = list(prefs.get("ops") or [])
        keep = [op for op, count in zip(candidate.get("ops", []), hits) if count]
        missed = [op for op, count in zip(candidate.get("ops", []), hits) if not count and op not in old_ops]
        new_ops = [op for op in keep if op not in old_ops]
        candidate["ops"] = old_ops + new_ops
        if not candidate["ops"]:
            candidate.pop("ops")
        applied += [f"IA: {op['label']}" for op in new_ops]
    if patch and candidate != prefs:
        applied.append("IA: " + ", ".join(sorted(patch.keys())) + " (veja a prévia)")
    changed = candidate != prefs
    left = [f"Não achei onde aplicar: {op['label']}" for op in missed]
    if changed and not left:
        return candidate, []
    return (candidate if changed else prefs), (left or ignored)
