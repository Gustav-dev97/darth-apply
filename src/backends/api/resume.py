"""
Resume generation endpoints.
"""

import json
import re
import tempfile
from pathlib import Path

import fitz  # pymupdf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, selectinload

import uuid

from db import UserProfile, get_db
from resume_engine import (
    build_resume,
    convert_docx_to_pdf,
    find_libreoffice,
    get_resumes_dir,
)
from resume_engine.ats_checker import check_resume_docx, check_resume_pdf
from resume_engine.models import list_models

from .schemas import EnhanceSummaryRequest, EnhanceDescriptionRequest
from .llm_manager import get_llm

router = APIRouter(prefix="/api/resume", tags=["resume"])

DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _previews_dir() -> Path:
    from db.paths import get_app_data_dir

    path = get_app_data_dir() / "previews"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _render_preview(profile, style: dict) -> str | None:
    """Gera um PDF de preview do currículo com o STYLE e retorna um UUID (ou None)."""
    try:
        from resume_engine.layout_builder import build_from_layout

        previews = _previews_dir()
        key = str(uuid.uuid4())
        doc = build_from_layout(profile, style, paginate=False)
        docx_path = previews / f"{key}.docx"
        doc.save(str(docx_path))
        pdf_path = convert_docx_to_pdf(docx_path, previews)
        docx_path.unlink(missing_ok=True)
        if not pdf_path or not Path(pdf_path).exists():
            return None
        return key
    except Exception as e:
        print(f"[preview] Falha ao renderizar: {e}", flush=True)
        return None


def _find_preview_pdf(key: str) -> Path | None:
    if not re.match(r"^[a-zA-Z0-9_-]+$", key):
        return None
    for path in (
        _previews_dir() / f"{key}.pdf",
        get_resumes_dir() / f"curriculo-{key}.pdf",
    ):
        if path.exists():
            return path
    return None


# Pasta onde os STYLEs (modelos) são salvos
MODELS_DIR = Path(__file__).parent.parent / "resume_engine" / "models"

# Mapeamento de fontes PDF (nomes técnicos) → nomes universais
FONT_MAP = {
    "lucidasansunicode": "Lucida Sans",
    "lucidasans": "Lucida Sans",
    "calibri": "Calibri",
    "calibribold": "Calibri",
    "timesnewromanpsmt": "Times New Roman",
    "timesnewromanpsboldmt": "Times New Roman",
    "arial": "Arial",
    "arialbold": "Arial",
    "helvetica": "Helvetica",
    "georgia": "Georgia",
    "verdana": "Verdana",
    "cambria": "Cambria",
    "cambriabold": "Cambria",
    "garamond": "Garamond",
    "trebuchetms": "Trebuchet MS",
}

# Fontes de símbolos (bullets, ícones) que devem ser ignoradas
IGNORED_FONTS = {
    "cambriamath",
    "symbolmt",
    "webdings",
    "wingdings-regular",
    "wingdings",
    "wingdings2",
    "wingdings3",
}

def _preferences_path() -> Path:
    return MODELS_DIR / "preferences.json"


def _load_preferences() -> dict:
    path = _preferences_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_preference(model_id: str, note: str) -> None:
    prefs = _load_preferences()
    if note.strip():
        prefs[model_id] = note.strip()
    else:
        prefs.pop(model_id, None)
    _preferences_path().write_text(
        json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8"
    )

def _compact_style(style: dict) -> dict:
    """Reduz o STYLE ao essencial editável, para caber no contexto da IA."""
    layout = style.get("layout") or {}
    compact = {"font": style.get("font"), "body_size": style.get("body_size")}

    def text_props(obj):
        if not obj:
            return {}
        return {
            "size": obj.get("size"),
            "bold": bool(obj.get("bold")),
            "italic": bool(obj.get("italic")),
            "underline": bool(obj.get("underline")),
        }

    if layout.get("name"):
        props = text_props(layout["name"])
        props["align"] = layout["name"].get("align")
        props["has_line"] = bool(layout["name"].get("line"))
        compact["name"] = props
    if layout.get("contact"):
        props = text_props(layout["contact"])
        props["align"] = layout["contact"].get("align", "left")
        compact["contact"] = props
    if layout.get("headline"):
        props = text_props(layout["headline"])
        props["align"] = layout["headline"].get("align", "left")
        compact["headline"] = props
    if layout.get("heading"):
        props = text_props(layout["heading"])
        props["align"] = layout["heading"].get("align")
        props["has_line"] = bool(layout["heading"].get("line_below"))
        props["space_before"] = layout["heading"].get("space_before")
        props["space_after"] = layout["heading"].get("space_after")
        compact["heading"] = props

    compact["sections"] = []
    for s in layout.get("sections") or []:
        body = s.get("body") or {}
        compact["sections"].append({
            "title": s.get("title"),
            "keys": s.get("keys", []),
            "body_size": body.get("size"),
            "body_bold": bool(body.get("bold")),
            "body_italic": bool(body.get("italic")),
            "body_underline": bool(body.get("underline")),
            "body_pitch": body.get("pitch"),
        })
    return compact


def _merge_compact(original: dict, compact: dict) -> dict:
    """Aplica as mudanças do compact de volta ao STYLE completo."""
    style = json.loads(json.dumps(original))

    if compact.get("font"):
        def walk(obj):
            if isinstance(obj, dict):
                if "font" in obj:
                    obj["font"] = compact["font"]
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)
        walk(style)
        style["font"] = compact["font"]

    if compact.get("body_size"):
        style["body_size"] = compact["body_size"]

    layout = style.get("layout")
    if not layout:
        return style

    def apply_text(target, source):
        if not source or not target:
            return
        if source.get("size"):
            target["size"] = source["size"]
        if "bold" in source:
            target["bold"] = bool(source["bold"])
        if "italic" in source:
            target["italic"] = bool(source["italic"])
        if "underline" in source:
            target["underline"] = bool(source["underline"])

    if "name" in compact and layout.get("name"):
        apply_text(layout["name"], compact["name"])
        if compact["name"].get("align"):
            layout["name"]["align"] = compact["name"]["align"]
        if compact["name"].get("has_line") and not layout["name"].get("line"):
            layout["name"]["line"] = {"color": "#000000", "width": 0.5, "length": 100}
        elif not compact["name"].get("has_line"):
            layout["name"]["line"] = None

    if "contact" in compact and layout.get("contact"):
        apply_text(layout["contact"], compact["contact"])

    if "headline" in compact and layout.get("headline"):
        apply_text(layout["headline"], compact["headline"])

    if "heading" in compact and layout.get("heading"):
        apply_text(layout["heading"], compact["heading"])
        h = compact["heading"]
        if h.get("align"):
            layout["heading"]["align"] = h["align"]
        if h.get("space_before") is not None:
            layout["heading"]["space_before"] = h["space_before"]
        if h.get("space_after") is not None:
            layout["heading"]["space_after"] = h["space_after"]
        if h.get("has_line") and not layout["heading"].get("line_below"):
            layout["heading"]["line_below"] = {"color": "#000000", "width": 0.5, "length": 100}
        elif not h.get("has_line"):
            layout["heading"]["line_below"] = None

    new_sections = compact.get("sections")
    if isinstance(new_sections, list) and layout.get("sections"):
        old_titles = [s.get("title") for s in layout["sections"]]
        new_titles = [s.get("title") for s in new_sections]
        if new_titles != old_titles and sorted(new_titles) == sorted(t for t in old_titles if t):
            by_title = {s.get("title"): s for s in layout["sections"]}
            ordered = [by_title[t] for t in new_titles if t in by_title]
            if len(ordered) == len(layout["sections"]):
                layout["sections"] = ordered
        for cs in new_sections:
            for os_ in layout["sections"]:
                if os_.get("title") == cs.get("title"):
                    body = os_.setdefault("body", {})
                    if cs.get("body_size"):
                        body["size"] = cs["body_size"]
                    if "body_bold" in cs:
                        body["bold"] = bool(cs["body_bold"])
                    if "body_italic" in cs:
                        body["italic"] = bool(cs["body_italic"])
                    if "body_underline" in cs:
                        body["underline"] = bool(cs["body_underline"])
                    if cs.get("body_pitch"):
                        body["pitch"] = cs["body_pitch"]
    return style

def _require_profile(db: Session) -> UserProfile:
    profile = (
        db.query(UserProfile)
        .options(
            selectinload(UserProfile.experiences),
            selectinload(UserProfile.educations),
            selectinload(UserProfile.skills),
            selectinload(UserProfile.links),
            selectinload(UserProfile.projects),
            selectinload(UserProfile.courses),
        )
        .first()
    )
    if not profile:
        raise HTTPException(404, "Profile not created yet")
    return profile


def _clean_output(text: str) -> str:
    """Remove vícios de terceira pessoa e limpa formatação."""
    replacements = [
        (r"(?i)\bDemonstra interesse em\b", "Interesse em"),
        (r"(?i)\bDemonstra interesse por\b", "Interesse por"),
        (r"(?i)\bDemonstra conhecimento em\b", "Conhecimento em"),
        (r"(?i)\bDemonstra habilidade em\b", "Habilidade em"),
        (r"(?i)\bDemonstra facilidade em\b", "Facilidade em"),
        (r"(?i)\bPossui interesse em\b", "Interesse em"),
        (r"(?i)\bPossui conhecimento em\b", "Conhecimento em"),
        (r"(?i)\bPossui experiência em\b", "Experiência em"),
        (r"(?i)\bPossui habilidade em\b", "Habilidade em"),
        (r"(?i)\bApresenta interesse em\b", "Interesse em"),
        (r"(?i)\bApresenta conhecimento em\b", "Conhecimento em"),
        (r"(?i)\bTem interesse em\b", "Interesse em"),
        (r"(?i)\bTem conhecimento em\b", "Conhecimento em"),
    ]
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)

    text = re.sub(r"(?m)^•\s*$\n?", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"\n+•", "\n•", text)

    return text.strip()


def _normalize_font_name(font: str) -> str | None:
    """Traduz o nome técnico do PDF para um nome universal. Retorna None se for símbolo."""
    if not font:
        return None
    key = font.lower().replace(" ", "").replace("-", "").replace("_", "")
    if any(ignored in key for ignored in IGNORED_FONTS):
        return None
    if key in FONT_MAP:
        return FONT_MAP[key]
    if any(
        base in key
        for base in ["sans", "serif", "roman", "arial", "calibri", "helvetica"]
    ):
        return font.split("-")[0].split(",")[0]
    return None


# =============================================================================
# AI: Reescrita de texto
# =============================================================================


@router.post("/enhance-summary")
def enhance_summary(payload: EnhanceSummaryRequest):
    llm = get_llm()
    if llm is None:
        raise HTTPException(503, "Modelo de IA local não encontrado.")

    extraction_prompt = (
        "Você é uma máquina de extração de dados. Leia o texto do candidato e extraia as informações "
        "em um objeto JSON.\n"
        "NÃO adicione saudações, NÃO adicione explicações. Retorne APENAS o JSON bruto.\n\n"
        "Use exatamente estas chaves:\n"
        "- formacao_concluida: [cursos já finalizados]\n"
        "- formacao_em_andamento: [cursos ainda em curso]\n"
        "- experiencia: [estágios, empregos, vivência profissional]\n"
        "- conhecimentos: [tecnologias, ferramentas, habilidades técnicas]\n"
        "- perfil: [características comportamentais explícitas]\n"
        "- interesses: [desejos, áreas de interesse]\n"
        "- objetivo: [o que busca no momento]\n\n"
        "Se uma categoria não for mencionada, retorne uma lista vazia [].\n"
        "ATENÇÃO: Mantenha as siglas EXATAMENTE como estão no texto original.\n\n"
        f'Texto do Candidato:\n"{payload.raw_summary}"'
    )

    try:
        extract_output = llm.create_chat_completion(
            messages=[{"role": "user", "content": extraction_prompt}],
            temperature=0.0,
            max_tokens=500,
        )
        raw_json_text = extract_output["choices"][0]["message"]["content"].strip()

        match = re.search(r"\{.*\}", raw_json_text, re.DOTALL)
        if match:
            facts = json.loads(match.group(0))
        else:
            raise ValueError("Nenhum JSON encontrado na resposta da IA.")

    except Exception as e:
        print(f"[AVISO] Falha na extração JSON: {e}. Usando fallback.", flush=True)
        facts = {"raw_text": payload.raw_summary}

    generation_prompt = (
        "Você é um especialista em currículos ATS e otimização para a plataforma Gupy.\n"
        "Sua tarefa é escrever EXATAMENTE 4 bullets para o 'Resumo de Qualificações' usando as informações do JSON fornecido.\n\n"
        "REGRAS INVIOLÁVEIS:\n"
        "1. NÃO INVENTE. Use apenas o que está no JSON.\n"
        "2. TAMANHO E DENSIDADE (CRÍTICO): Você é naturalmente muito curto. VOCÊ DEVE EXPANDIR O TEXTO. "
        "Cada bullet DEVE conter OBRIGATORIAMENTE de 3 a 4 frases longas e detalhadas. NÃO resuma as informações. "
        "Explique o contexto de cada habilidade e como ela é aplicada.\n"
        "3. PORTUGUÊS FLUENTE: Evite jargões corporativos vazios. Use português natural.\n"
        "4. TOM IMPESSOAL: NUNCA use pronomes e NUNCA comece um bullet com verbos na 3ª pessoa. Use APENAS frases nominais: 'Profissional com...', 'Conhecimento em...', 'Interesse em...', 'Facilidade para...'.\n"
        "5. FORMAÇÃO: Use 'formacao_concluida' para 'Profissional com formação em [Curso]'. Use 'formacao_em_andamento' para 'Profissional em formação em [Curso]'. Combine ambas.\n"
        "6. PALAVRAS-CHAVE: Identifique a área de atuação do candidato e extraia os termos técnicos exatos.\n\n"
        "ESTRUTURA OBRIGATÓRIA DOS 4 BULLETS:\n"
        "• Bullet 1 (Formação e Experiência): Combine 'formacao_concluida', 'formacao_em_andamento' e 'experiencia'. Descreva a base acadêmica e a vivência prática.\n"
        "• Bullet 2 (Conhecimentos Técnicos): Use a lista 'conhecimentos'. Detalhe as ferramentas e tecnologias, explicando o domínio técnico.\n"
        "• Bullet 3 (Perfil Comportamental): Use a lista 'perfil'. Descreva como essas características auxiliam no ambiente de trabalho. Se a lista estiver vazia, escreva: 'Perfil voltado para o aprendizado contínuo e o desenvolvimento profissional.'\n"
        "• Bullet 4 (Objetivo e Interesses): Combine 'objetivo' e 'interesses'. Descreva a expectativa de carreira e o que busca na área.\n\n"
        "EXEMPLOS DE REFERÊNCIA (Observe o tamanho longo das frases):\n"
        "Exemplo 1 (TI):\n"
        "• Profissional com formação em ADS e em formação em Ciência da Computação, com vivência acadêmica adquirida por meio do desenvolvimento de projetos web e de back-end, aplicando conceitos teóricos em soluções práticas.\n"
        "• Conhecimento em Java, Python e JavaScript, com habilidade na construção de APIs REST e integração com bancos de dados relacionais, além de experiência no desenvolvimento de interfaces e sistemas completos.\n"
        "• Facilidade para atuar tanto no back-end quanto no front-end, características mencionadas entre suas habilidades profissionais, permitindo uma visão ampla do ciclo de desenvolvimento. Interesse em aprofundar conhecimentos em engenharia de software.\n"
        "• Interesse em obter uma oportunidade na área de tecnologia para aplicar conhecimentos práticos e ampliar a experiência profissional em desenvolvimento web, contribuindo com soluções eficientes.\n\n"
        "Exemplo 2 (Direito):\n"
        "• Profissional em formação em Direito, com vivência acadêmica adquirida por meio de atividades da faculdade envolvendo análise de processos, elaboração de documentos e pesquisas de legislação, desenvolvendo um olhar crítico sobre a área jurídica.\n"
        "• Conhecimento em leitura e escrita, com capacidade de organização que auxilia na execução de tarefas acadêmicas complexas, além de habilidade para interpretar textos legais e estruturar argumentos.\n"
        "• Facilidade para estudar casos jurídicos, características mencionadas entre suas habilidades profissionais, com foco na resolução de problemas e na busca por atualização constante. Interesse por atividades relacionadas à área trabalhista e civil.\n"
        "• Interesse em obter uma oportunidade para aplicar os conhecimentos adquiridos na prática, buscando ampliar a experiência profissional no campo do Direito e contribuir para a área.\n\n"
        f"JSON do Candidato:\n{json.dumps(facts, ensure_ascii=False, indent=2)}\n\n"
        "Agora, gere os 4 bullets seguindo o padrão longo dos exemplos:"
    )

    try:
        gen_output = llm.create_chat_completion(
            messages=[{"role": "user", "content": generation_prompt}],
            temperature=0.4,
            max_tokens=1000,
            repeat_penalty=1.1,
        )

        enhanced = gen_output["choices"][0]["message"]["content"].strip()
        enhanced = (
            enhanced.replace("<end_of_turn>", "")
            .replace("<start_of_turn>", "")
            .replace("```", "")
            .strip()
        )

        enhanced = _clean_output(enhanced)

        return {"enhanced_summary": enhanced}

    except Exception as e:
        raise HTTPException(500, detail=f"Erro na geração: {str(e)}")


@router.post("/enhance-description")
def enhance_description(payload: EnhanceDescriptionRequest):
    llm = get_llm()
    if llm is None:
        raise HTTPException(503, "Modelo de IA local não encontrado.")

    if payload.context_type == "experience":
        system_instructions = (
            "Você é um especialista em currículos ATS. Sua tarefa é transformar o texto informal do candidato "
            "em uma descrição profissional de experiência utilizando o método STAR (Situação, Tarefa, Ação, Resultado).\n"
            "REGRAS:\n"
            "1. NÃO INVENTE dados, empresas ou tecnologias. Se o usuário não deu métricas numéricas (ex: 'aumentei em 20%'), NÃO invente números. Foque no impacto qualitativo.\n"
            "2. Formate a saída como uma lista de 3 a 4 bullets (usando '•').\n"
            "3. Cada bullet deve cobrir uma parte do STAR: Contexto/Cargo, Responsabilidades, Ações práticas e Resultados.\n"
            "4. Use verbos de ação fortes no início de cada bullet (ex: 'Desenvolvi', 'Implementei', 'Otimizei').\n"
            "5. NUNCA use pronomes ('eu', 'ele'). Use linguagem impessoal ('Responsável por...', 'Desenvolvimento de...').\n\n"
            "EXEMPLO DE ENTRADA:\n"
            "Trabalhei como dev junior na empresa X. Eu fazia api em python e banco de dados. Ajudei a equipe a entregar o projeto mais rapido.\n\n"
            "EXEMPLO DE SAÍDA:\n"
            "• Atuação como Desenvolvedor Júnior na empresa X, integrando a equipe de desenvolvimento de software (Situação).\n"
            "• Responsável pela criação e manutenção de APIs utilizando Python e integração com bancos de dados relacionais (Tarefa).\n"
            "• Implementação de melhorias no código e otimização de processos, colaborando ativamente com a equipe para acelerar a entrega das demandas (Ação).\n"
            "• Contribuição para a conclusão eficiente do projeto, garantindo a qualidade técnica e a agilidade nas entregas da equipe (Resultado).\n\n"
        )
    elif payload.context_type == "course":
        system_instructions = (
            "Você é um especialista em currículos ATS. Sua tarefa é transformar o texto informal do candidato "
            "em uma descrição técnica e detalhada do conteúdo do curso.\n"
            "REGRAS:\n"
            "1. NÃO INVENTE. Use apenas o que foi fornecido.\n"
            "2. Formate a saída como uma lista de 2 a 3 bullets (usando '•').\n"
            "3. Extraia as palavras-chave mais importantes (ferramentas, metodologias, conceitos).\n"
            "4. Use linguagem impessoal (ex: 'Estudo de...', 'Desenvolvimento de...').\n\n"
            "EXEMPLO DE ENTRADA:\n"
            "Fiz um curso de python focado em dados, aprendi pandas e numpy e a fazer uns graficos.\n\n"
            "EXEMPLO DE SAÍDA:\n"
            "• Estudo aprofundado de Python voltado para a análise de dados.\n"
            "• Desenvolvimento de habilidades práticas com as bibliotecas Pandas e NumPy para manipulação e tratamento de dados.\n"
            "• Criação de visualizações gráficas para interpretação de métricas e resultados.\n\n"
        )
    else:
        system_instructions = (
            "Você é um especialista em currículos ATS. Sua tarefa é transformar o texto informal do candidato "
            "em uma descrição profissional e técnica de projeto.\n"
            "REGRAS:\n"
            "1. NÃO INVENTE. Use apenas o que foi fornecido.\n"
            "2. Formate a saída como uma lista de 3 a 4 bullets (usando '•').\n"
            "3. Estruture os bullets focando em: O problema/objetivo do projeto, as tecnologias utilizadas, as ações de desenvolvimento e o resultado final.\n"
            "4. Use linguagem impessoal (ex: 'Desenvolvimento de...', 'Implementação de...').\n\n"
            "EXEMPLO DE ENTRADA:\n"
            "Fiz um site de biblioteca com react e google books api. O usuario podia favoritar livros e ler online.\n\n"
            "EXEMPLO DE SAÍDA:\n"
            "• Desenvolvimento de uma aplicação web para gerenciamento de biblioteca virtual, com o objetivo de facilitar a busca e o acesso a livros (Objetivo).\n"
            "• Utilização das tecnologias React para o front-end e integração com a Google Books API para a obtenção de dados dos livros (Tecnologias).\n"
            "• Implementação de funcionalidades como sistema de favoritos e leitura online, garantindo uma experiência de usuário fluida e intuitiva (Ações).\n"
            "• Entrega de uma plataforma funcional que permite aos usuários organizar suas leituras e acessar conteúdos de forma prática (Resultado).\n\n"
        )

    title_context = (
        f" (Cargo/Projeto/Curso: {payload.context_title})"
        if payload.context_title
        else ""
    )

    prompt = (
        f"{system_instructions}"
        f"Agora, melhore a seguinte descrição{title_context}:\n"
        f'Texto original: "{payload.raw_text}"'
    )

    try:
        gen_output = llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=600,
            repeat_penalty=1.1,
        )

        enhanced = gen_output["choices"][0]["message"]["content"].strip()
        enhanced = (
            enhanced.replace("<end_of_turn>", "")
            .replace("<start_of_turn>", "")
            .replace("```", "")
            .strip()
        )

        labels_pattern = r"\s*\((?:Situação|Tarefa|Ação|Ações|Resultado|Objetivo|Tecnologias|Situation|Task|Action|Result|Technologies)\)\.?"
        enhanced = re.sub(labels_pattern, ".", enhanced, flags=re.IGNORECASE)

        enhanced = re.sub(r"([^\n])\s*•\s*", r"\1\n• ", enhanced)

        enhanced = re.sub(r"[ \t]+\n", "\n", enhanced)
        enhanced = re.sub(r"\.{2,}", ".", enhanced)
        enhanced = re.sub(r"\n{3,}", "\n\n", enhanced).strip()

        return {"enhanced_text": enhanced}

    except Exception as e:
        raise HTTPException(500, detail=f"Erro na geração: {str(e)}")


# =============================================================================
# AI: Análise de layout (drag-and-drop de currículo)
# =============================================================================


def _extract_pdf_style_metadata(pdf_path: Path) -> dict:
    """Extrai fontes, tamanhos e posição do nome de um PDF."""
    doc = fitz.open(str(pdf_path))
    fonts: set[str] = set()
    sizes: set[float] = set()
    colors: set[int] = set()
    biggest_span = None
    max_size = 0.0
    page_width = 0.0

    for page_num, page in enumerate(doc):
        page_width = page.rect.width
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = span.get("text", "").strip()
                    if not text:
                        continue
                    font = span.get("font", "")
                    size = round(span.get("size", 0), 1)
                    color = span.get("color", 0)
                    bbox = span.get("bbox", [0, 0, 0, 0])
                    normalized = _normalize_font_name(font)
                    if normalized:
                        fonts.add(normalized)
                    if size > 0:
                        sizes.add(size)
                    colors.add(color)
                    if page_num == 0 and size > max_size:
                        max_size = size
                        x_center = (bbox[0] + bbox[2]) / 2
                        biggest_span = {
                            "text": text[:80],
                            "size": size,
                            "font": normalized or font,
                            "x_center": round(x_center, 1),
                            "page_center": round(page_width / 2, 1),
                        }
    doc.close()

    return {
        "fonts": sorted(fonts),
        "sizes": sorted(sizes, reverse=True)[:10],
        "colors": [f"#{c:06x}" for c in list(colors)[:5]],
        "name_span": biggest_span,
    }


def _build_style_prompt(metadata: dict) -> str:
    """Monta o prompt que será enviado ao agente."""
    name_span = metadata.get("name_span") or {}
    x_center = name_span.get("x_center", 0)
    page_center = name_span.get("page_center", 1)
    is_centered = abs(x_center - page_center) < 30 if page_center else False

    fonts = metadata.get("fonts", [])
    sizes = metadata.get("sizes", [])
    biggest_size = sizes[0] if sizes else 22.0
    name_size = name_span.get("size", biggest_size)
    name_font = name_span.get("font", fonts[0] if fonts else "Calibri")
    align_str = "center" if is_centered else "left"

    return (
        "Você é um analista de design de currículos. Receberá metadados extraídos "
        "de um PDF e deve INFERIR um STYLE que reproduza aquele layout.\n\n"
        "=== METADADOS EXTRAÍDOS DO PDF ===\n"
        f"Fontes detectadas (use uma delas): {fonts}\n"
        f"Tamanhos de fonte em ordem decrescente: {sizes}\n"
        f"Cores detectadas: {metadata.get('colors', [])}\n"
        f"Fonte do nome: {name_font}\n"
        f"Tamanho do nome (maior span): {name_size}pt\n"
        f"Posição X do nome: {x_center} (centro da página é {page_center})\n"
        f"Alinhamento aparente do nome: {align_str}\n\n"
        "=== REGRAS CRÍTICAS ===\n"
        "1. Use APENAS valores que correspondam aos metadados acima.\n"
        "2. NÃO copie valores padrão. Se o nome do PDF tem tamanho "
        f"{name_size}pt, o name_size DEVE ser {name_size}.\n"
        "3. Se a fonte detectada foi 'Lucida Sans', use 'Lucida Sans'. "
        "Se foi 'Calibri', use 'Calibri'. NÃO invente.\n"
        f"4. O name_align DEVE ser '{align_str}'.\n"
        "5. Os outros campos (contact_size, section_size, body_size) devem ser "
        "aproximadamente 40-50% menores que o name_size, seguindo a hierarquia "
        "visual típica: nome > seção > corpo > meta.\n"
        "6. Devolva APENAS o JSON, sem comentários.\n\n"
        "=== ESTRUTURA ESPERADA ===\n"
        "{\n"
        '  "name": "Nome amigável (ex: Meu Currículo Pessoal)",\n'
        '  "description": "Descrição curta do layout",\n'
        f'  "font": "{name_font}",\n'
        f'  "name_size": {name_size},\n'
        f'  "name_align": "{align_str}",\n'
        '  "name_has_line": false,\n'
        '  "contact_size": <inferido, ex: 10.5>,\n'
        f'  "contact_align": "{align_str}",\n'
        '  "section_size": <inferido, ex: 12>,\n'
        f'  "section_align": "{align_str}",\n'
        '  "section_has_line": true,\n'
        '  "body_size": <inferido, ex: 10.5>,\n'
        '  "bullet_char": "•",\n'
        '  "meta_size": <inferido, ex: 10>,\n'
        '  "date_separator": " – ",\n'
        '  "title_separator": "  |  "\n'
        "}\n\n"
        "Comece o JSON com { e termine com }."
    )


def _parse_style_json(text: str) -> dict | None:
    """Extrai o JSON da resposta do LLM."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _pdf_to_image_base64(pdf_path: Path, page_num: int = 0) -> str:
    """Converte uma página do PDF em PNG e retorna base64."""
    import base64

    doc = fitz.open(str(pdf_path))
    page = doc[page_num]
    pix = page.get_pixmap(dpi=150)
    png_bytes = pix.tobytes("png")
    doc.close()
    return base64.b64encode(png_bytes).decode("utf-8")


def _save_upload_as_pdf(file: UploadFile, folder: Path) -> Path:
    """Salva o upload (PDF ou DOCX) e devolve o caminho de um PDF."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".docx"):
        raise HTTPException(400, "Envie um arquivo PDF ou DOCX.")

    source = folder / f"modelo{suffix}"
    source.write_bytes(file.file.read())
    if suffix == ".pdf":
        return source

    pdf_path = convert_docx_to_pdf(source, folder)
    if not pdf_path:
        raise HTTPException(
            503, "Não foi possível converter o DOCX. Verifique o LibreOffice."
        )
    return Path(pdf_path)


def _classify_section(title: str, sample: str) -> list[str]:
    """Gemma 3 via CrewAI: só é chamado quando o título da seção é desconhecido."""
    from crewai import Agent, Crew, Task
    from ai.agents import VISION_LLM
    from resume_engine.layout_extractor import SECTION_HELP, SECTION_KEYS

    try:
        agent = Agent(
            role="Classificador de seções de currículo",
            goal="Dizer que tipo de informação uma seção de currículo contém.",
            backstory="Você conhece a estrutura de currículos.",
            llm=VISION_LLM,
            use_system_prompt=False,
            verbose=False,
            allow_delegation=False,
        )
        task = Task(
            description=(
                f"Título da seção: {title}\nTrecho do conteúdo:\n{sample[:600]}\n\n"
                "Categorias possíveis:\n"
                + "\n".join(f"- {k}: {SECTION_HELP[k]}" for k in SECTION_KEYS)
                + "\n\n"
                "Decida pelo CONTEÚDO, não só pelo título. Se o conteúdo não combinar com nenhuma categoria "
                "(por exemplo hobbies ou referências), responda 'nenhuma'. Não invente: uma lista de tecnologias "
                "não é 'languages', e texto corrido não é 'contact'.\n"
                "Responda apenas com os nomes escolhidos, separados por vírgula, ou 'nenhuma'."
            ),
            expected_output="Nomes de categorias separados por vírgula.",
            agent=agent,
        )
        answer = str(
            Crew(agents=[agent], tasks=[task], verbose=False).kickoff()
        ).lower()
    except Exception as e:
        print(
            f"[AVISO] Não foi possível classificar a seção '{title}': {e}", flush=True
        )
        return []
    return [key for key in SECTION_KEYS if re.search(rf"\b{key}\b", answer)]


@router.post("/analyze-style")
def analyze_style(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Mede o layout do currículo enviado (PDF ou DOCX) e devolve um STYLE."""
    from resume_engine.layout_extractor import extract_layout, style_from_layout

    with tempfile.TemporaryDirectory() as tmp_dir:
        pdf_path = _save_upload_as_pdf(file, Path(tmp_dir))
        try:
            layout = extract_layout(pdf_path, classify=_classify_section)
        except ValueError as e:
            raise HTTPException(422, str(e))

    style = style_from_layout(layout, name=Path(file.filename).stem[:60])
    summary = "\n".join(
        f"{s['title']} → {', '.join(s['keys']) or 'não reconhecida'}"
        for s in layout["sections"]
    )

    preview_id = None
    try:
        profile = _require_profile(db)
        preview_id = _render_preview(profile, style)
    except HTTPException:
        pass  # perfil ainda não existe — pula o preview
    except Exception as e:
        print(f"[preview] Erro: {e}", flush=True)

    return {
        "style": style,
        "visual_analysis": f"{style['description']}\n{summary}",
        "preview_id": preview_id,
    }


# =============================================================================
# AI: Persistência de modelos inferidos
# =============================================================================


def _dict_to_python_source(d: dict) -> str:
    """
    Converte um dict para código Python válido (True/False/None em maiúsculo),
    preservando strings UTF-8 intactas. Diferente de json.dumps (que gera
    'false'/'true'/'null') e de pprint.pformat (que quebra em casos de
    caracteres especiais), o repr() garante Python válido em qualquer caso.
    """
    lines = ["{"]
    for key, value in d.items():
        lines.append(f"    {key!r}: {value!r},")
    lines.append("}")
    return "\n".join(lines)


@router.post("/save-style")
def save_style(payload: dict):
    """
    Salva um STYLE como um novo arquivo .py em models/.
    O modelo aparece automaticamente no dropdown do frontend.
    """
    style = payload.get("style")
    model_id = (payload.get("model_id") or "").strip()

    if not style or not model_id:
        raise HTTPException(400, "Campos 'style' e 'model_id' são obrigatórios.")

    if not re.match(r"^[a-zA-Z0-9_]+$", model_id):
        raise HTTPException(
            400, "model_id deve conter apenas letras, números e underscore."
        )

    dest = MODELS_DIR / f"{model_id}.py"
    if dest.exists():
        raise HTTPException(409, f"Já existe um modelo com id '{model_id}'.")

    # Gera código Python válido usando repr() — NUNCA gera false/true/null
    content = (
        '"""\n'
        f"Modelo de currículo gerado por IA: {style.get('name', model_id)}\n"
        '"""\n\n'
        "STYLE = " + _dict_to_python_source(style) + "\n"
    )
    dest.write_text(content, encoding="utf-8")

    return {"ok": True, "model_id": model_id, "path": str(dest)}


# =============================================================================
# Geração de currículo
# =============================================================================


@router.get("/templates")
def get_templates():
    return list_models()

@router.get("/templates/{model_id}")
def get_template_detail(model_id: str):
    if not re.match(r"^[a-zA-Z0-9_]+$", model_id):
        raise HTTPException(400, "model_id inválido.")
    dest = MODELS_DIR / f"{model_id}.py"
    if not dest.exists():
        raise HTTPException(404, f"Modelo '{model_id}' não encontrado.")
    from resume_engine.models import get_style
    return {
        "style": get_style(model_id),
        "builtin": model_id in BUILTIN_MODELS,
        "preference_note": _load_preferences().get(model_id, ""),
    }


@router.put("/templates/{model_id}")
def update_template(model_id: str, payload: dict):
    if not re.match(r"^[a-zA-Z0-9_]+$", model_id):
        raise HTTPException(400, "model_id inválido.")
    if model_id in BUILTIN_MODELS:
        raise HTTPException(400, "Modelos nativos não podem ser editados.")
    dest = MODELS_DIR / f"{model_id}.py"
    if not dest.exists():
        raise HTTPException(404, f"Modelo '{model_id}' não encontrado.")
    style = payload.get("style")
    if not isinstance(style, dict):
        raise HTTPException(400, "Campo 'style' obrigatório.")
    content = (
        '"""\n'
        f"Modelo editado pelo usuário: {style.get('name', model_id)}\n"
        '"""\n\n'
        "STYLE = " + _dict_to_python_source(style) + "\n"
    )
    dest.write_text(content, encoding="utf-8")
    note = payload.get("preference_note")
    if note is not None:
        _save_preference(model_id, str(note))
    return {"ok": True, "model_id": model_id}


@router.post("/preview-style")
def preview_style_endpoint(payload: dict, db: Session = Depends(get_db)):
    style = payload.get("style")
    if not isinstance(style, dict):
        raise HTTPException(400, "Campo 'style' obrigatório.")
    profile = _require_profile(db)
    preview_id = _render_preview(profile, style)
    if not preview_id:
        raise HTTPException(500, "Falha ao gerar preview.")
    return {"preview_id": preview_id}

@router.post("/apply-preference")
def apply_preference(payload: dict, db: Session = Depends(get_db)):
    """Usa o Gemma 2 para aplicar uma preferência em linguagem natural ao STYLE."""
    style = payload.get("style")
    note = (payload.get("note") or "").strip()
    if not isinstance(style, dict) or not note:
        raise HTTPException(400, "Campos 'style' e 'note' são obrigatórios.")

    llm = get_llm()
    if llm is None:
        raise HTTPException(503, "Modelo de IA local não encontrado.")

    compact = _compact_style(style)

    prompt = (
        "Você receberá um currículo em JSON COMPACTO e uma instrução. "
        "Modifique APENAS os campos abaixo, mantendo a estrutura:\n"
        "- font: nome de fonte\n"
        "- body_size: número (pt)\n"
        "- name: {size, align, has_line, bold, italic, underline}\n"
        "- contact: {size, align, bold, italic, underline}\n"
        "- headline: {size, align, bold, italic, underline}\n"
        "- heading: {size, align, has_line, space_before, space_after, bold, italic, underline}\n"
        "- sections: lista de {title, keys, body_size, body_bold, body_italic, body_underline, body_pitch} (pode reordenar)\n\n"
        "REGRAS:\n"
        "1. Retorne APENAS o JSON compacto modificado.\n"
        "2. Não adicione nem remova chaves.\n"
        "3. 'fonte X' → font: 'X'.\n"
        "4. 'sem linha sob o nome' → name.has_line: false.\n"
        "5. 'sem linha nas seções' → heading.has_line: false.\n"
        "6. 'mais espaçamento' → heading.space_before e space_after × 1.3.\n"
        "7. 'letras maiores/pequenas' → body_size, name.size, heading.size ±20%.\n"
        "8. Reordenar seções → reordene o array 'sections'.\n"
        "9. 'tudo à esquerda' → name.align='left', heading.align='left'.\n"
        "10. 'centralizar nome' → name.align='center'.\n"
        "11. 'nome em negrito' → name.bold: true.\n"
        "12. 'contato em itálico' → contact.italic: true.\n"
        "13. 'sublinhar títulos' → heading.underline: true.\n"
        "14. 'corpo sem negrito' → todos body_bold: false.\n"
        "15. 'remover itálico do corpo' → todos body_italic: false.\n\n"
        f"STYLE compacto atual:\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        f"Instrução: {note}\n\n"
        "Responda apenas com o JSON compacto modificado:"
    )
    
    try:
        output = llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=1500,
            repeat_penalty=1.1,
        )
        text = output["choices"][0]["message"]["content"].strip()
        text = text.replace("```json", "").replace("```", "").strip()

        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("A IA não retornou um JSON válido.")
        new_compact = json.loads(match.group(0))

        new_style = _merge_compact(style, new_compact)

        profile = _require_profile(db)
        preview_id = _render_preview(profile, new_style)

        return {"style": new_style, "preview_id": preview_id}
    except json.JSONDecodeError as e:
        raise HTTPException(500, f"IA retornou JSON inválido: {e}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Erro: {e}")

@router.post("/generate")
def generate_resume(model_id: str = "classico", db: Session = Depends(get_db)):
    profile = _require_profile(db)
    resumes_dir = get_resumes_dir()

    docx_path = resumes_dir / f"curriculo-{model_id}.docx"
    doc = build_resume(profile, model_id=model_id)
    doc.save(str(docx_path))

    pdf_path = convert_docx_to_pdf(docx_path, resumes_dir)

    docx_ats = check_resume_docx(docx_path, profile)
    pdf_ats = check_resume_pdf(pdf_path, profile) if pdf_path else None

    return {
        "model_id": model_id,
        "docx_path": str(docx_path),
        "pdf_path": str(pdf_path) if pdf_path else None,
        "libreoffice_available": find_libreoffice() is not None,
        "docx_ats": docx_ats,
        "pdf_ats": pdf_ats,
    }


BUILTIN_MODELS = {"classico", "moderno"}


@router.delete("/templates/{model_id}")
def delete_template(model_id: str):
    """Remove um modelo importado. Modelos nativos (classico, moderno) são protegidos."""
    if model_id in BUILTIN_MODELS:
        raise HTTPException(
            400,
            f"O modelo '{model_id}' é nativo e não pode ser removido.",
        )
    if not re.match(r"^[a-zA-Z0-9_]+$", model_id):
        raise HTTPException(400, "model_id inválido.")
    dest = MODELS_DIR / f"{model_id}.py"
    if not dest.exists():
        raise HTTPException(404, f"Modelo '{model_id}' não encontrado.")
    dest.unlink()
    return {"ok": True, "model_id": model_id}


@router.get("/download/{model_id}/{fmt}")
def download_resume(model_id: str, fmt: str):
    if fmt not in ("docx", "pdf"):
        raise HTTPException(400, "format must be 'docx' or 'pdf'")

    path = get_resumes_dir() / f"curriculo-{model_id}.{fmt}"
    if not path.exists():
        raise HTTPException(404, "Resume has not been generated yet")

    media = DOCX_MEDIA if fmt == "docx" else "application/pdf"
    return FileResponse(path, filename=f"curriculo-{model_id}.{fmt}", media_type=media)


@router.get("/preview/{key}/thumbnail")
def preview_thumbnail(key: str):
    pdf = _find_preview_pdf(key)
    if not pdf:
        raise HTTPException(404, "Preview não encontrado.")
    thumb = _previews_dir() / f"{key}.png"
    if thumb.exists() and thumb.stat().st_mtime >= pdf.stat().st_mtime:
        return FileResponse(thumb, media_type="image/png")
    try:
        import fitz

        with fitz.open(str(pdf)) as doc:
            if not doc.page_count:
                raise HTTPException(404, "Preview vazio.")
            page = doc[0]
            pix = page.get_pixmap(dpi=120)
            pix.save(str(thumb))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Erro ao gerar thumbnail: {e}")
    return FileResponse(thumb, media_type="image/png")


@router.get("/preview/{key}/pdf")
def preview_pdf(key: str):
    pdf = _find_preview_pdf(key)
    if not pdf:
        raise HTTPException(404, "Preview não encontrado.")
    return FileResponse(pdf, media_type="application/pdf")
