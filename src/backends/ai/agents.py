"""
Agentes de IA do Darth Apply.
Mente colmeia orquestrada pelo CrewAI:
- Layout Analyst: Gemma 3 Vision (visão) via llama-cpp server na porta 8003.
- Style Compiler: Gemma 2 (texto) via llama-cpp server na porta 8001.
"""

from crewai import Agent, LLM

# LLM de TEXTO (Gemma 2) — servidor na porta 8001
TEXT_LLM = LLM(
    model="openai/gemma-2-9b",
    base_url="http://127.0.0.1:8001/v1",
    api_key="not-needed",
    temperature=0.1,
)

# LLM de VISÃO (Gemma 3 Vision) — servidor na porta 8003
VISION_LLM = LLM(
    model="openai/gemma-3-4b",
    base_url="http://127.0.0.1:8003/v1",
    api_key="not-needed",
    temperature=0.1,
)


def make_layout_analyst() -> Agent:
    """Agente que VÊ o PDF e descreve o layout visual."""
    return Agent(
        role="Analista de Layout Visual de Currículos",
        goal=(
            "Analisar a imagem de um currículo e extrair, com precisão visual, "
            "o layout: posição do nome, alinhamento, fontes, tamanhos relativos, "
            "presença de linhas horizontais, tipo de bullets, cores."
        ),
        backstory=(
            "Você é um designer especialista em currículos. Você consegue "
            "olhar para uma imagem de currículo e descrever exatamente como "
            "o layout está estruturado, sem inventar elementos que não estão lá."
        ),
        llm=VISION_LLM,
        verbose=False,
        allow_delegation=False,
    )


def make_style_compiler() -> Agent:
    """Agente (Gemma 3) que transforma a análise visual em STYLE."""
    return Agent(
        role="Compilador de STYLE de Currículo",
        goal=(
            "Receber uma análise visual em texto/JSON e convertê-la em um "
            "dicionário Python STYLE válido, compatível com o builder.py."
        ),
        backstory=(
            "Você é um engenheiro de software especializado em design de currículos. "
            "Você conhece exatamente as chaves do STYLE: name, description, font, "
            "name_size, name_align, name_has_line, contact_size, contact_align, "
            "section_size, section_align, section_has_line, body_size, bullet_char, "
            "meta_size, date_separator, title_separator."
        ),
        llm=VISION_LLM,           # Gemma 3, porta 8003
        use_system_prompt=False,  # instruções vão na mensagem do usuário
        verbose=False,
        allow_delegation=False,
    )