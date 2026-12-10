<div align="center">
  <h1>Darth Apply</h1>
  <p><em>Junte-se ao Lado Sombrio da busca por emprego.</em></p>
  <p>Um agente de candidaturas a vagas de código aberto e com prioridade local.<br/>Porque, se o recrutamento é automatizado, o candidato também pode automatizar.</p>
</div>

<div align="center">

![Python](https://img.shields.io/badge/-Python-000?&logo=Python)
![TypeScript](https://img.shields.io/badge/-TypeScript-000?&logo=TypeScript)
![Rust](https://img.shields.io/badge/-Rust-000?&logo=Rust)
![FastAPI](https://img.shields.io/badge/-FastAPI-000?&logo=fastapi)
![Vue.js](https://img.shields.io/badge/-Vue.js-000?&logo=vuedotjs)
![Vite](https://img.shields.io/badge/-Vite-000?&logo=vite&logoColor=purple)
![Tauri](https://img.shields.io/badge/-Tauri-000?&logo=Tauri)
![SQLite](https://img.shields.io/badge/-SQLite-000?&logo=sqlite)

</div>

> [!WARNING]
> **Status: em desenvolvimento ativo.** As fases 0–4 estão concluídas. A estrutura desktop do Tauri, o frontend em Vue 3, o backend em FastAPI, o **mecanismo de IA multiagente** (Gemma 2 9B para texto + Gemma 3 4B Vision para análise de layout, orquestrados pelo **CrewAI**), o gerador de currículos compatíveis com ATS (DOCX + PDF) a **importação de modelos por drag-and-drop** o **editor de modelos de currículo** (formatação, ordem das seções, páginas, marcadores e pedidos em linguagem natural) e a **importação de currículo (PDF/DOCX) que preenche o perfil automaticamente** estão totalmente operacionais. Os próximos marcos são o instalador personalizado e a camada de automação com Playwright.

## Índice

- [Sobre](#sobre)
- [Tecnologias](#tecnologias)
- [Desenvolvimento](#desenvolvimento)
- [Executando o aplicativo (Desenvolvimento)](#executando-o-aplicativo-desenvolvimento)
- [Importar currículo para o perfil](#importar-curriculo-para-o-perfil)
- [Modelos de currículo e editor](#modelos-de-curriculo-e-editor)
- [Modelos de IA Locais](#modelos-de-ia-locais)
- [Compilação da Versão de Lançamento](#compilacao-da-versao-de-lancamento)
- [Estrutura do Projeto](#estrutura-do-projeto)
- [Roteiro](#roteiro)
- [Aviso Legal](#aviso-legal)
- [Licença](#licenca)
- [Créditos](#creditos)

## Sobre

**Darth Apply** é um agente desktop com prioridade local que ajuda candidatos a automatizar as partes tediosas da busca por emprego: pesquisar vagas em várias plataformas (Gupy, Indeed, Catho, Sólides, LinkedIn), avaliar a compatibilidade com um perfil, adaptar currículos para o ATS de cada vaga e preencher previamente formulários de candidatura — tudo em um único aplicativo privado e de código aberto que é executado inteiramente na sua máquina.

O nome é uma brincadeira: se os recrutadores automatizam a seleção de candidatos, os candidatos também devem poder automatizar o próprio lado. Combater fogo com fogo.

Princípios fundamentais:

- **Prioridade local.** Seu perfil, currículos, histórico de candidaturas e sessões do navegador nunca saem da sua máquina. Nenhum servidor central.
- **Sem APIs externas de IA.** Todos os LLMs são executados inteiramente na sua máquina. Sem limites de uso, custos ou indisponibilidade de serviços.
- **Mente colmeia.** Múltiplos agentes especializados (texto e visão) orquestrados pelo CrewAI, cada um com a sua tarefa.
- **Fidelidade ao candidato.** A IA reformula o conteúdo fornecido pelo usuário — nunca inventa experiências, empresas, certificações ou tecnologias.
- **Assistido, não imprudente.** O envio de candidaturas exige aprovação explícita do usuário. Sem envio indiscriminado de candidaturas.
- **A IA é uma ferramenta, não uma autoridade.** O usuário revisa tudo o que o LLM gera antes de utilizar o conteúdo.

## Tecnologias

| Camada | Tecnologia | Finalidade |
|---|---|---|
| Estrutura desktop | **Tauri 2** | Janela nativa, bandeja do sistema, inicialização automática e instalador |
| Frontend | **Vue 3 + TypeScript + Vite** | Interface do usuário |
| Backend | **Python 3.13 + FastAPI** | Lógica principal, orquestração e processamento de documentos |
| Orquestração de IA | **CrewAI** | Mente colmeia — agentes especializados com LLMs distintos |
| IA (texto) | **llama-cpp-python + Gemma 2 9B** | Inferência 100% offline para redação (GGUF, sem API) |
| IA (visão) | **llama-cpp-python + Gemma 3 4B Vision** | Análise visual do layout de currículos enviados |
| Banco de dados | **SQLite + SQLAlchemy** | Persistência local |
| Documentos | **python-docx + LibreOffice headless** | Geração de DOCX e PDF compatíveis com ATS |
| Análise de PDF | **PyMuPDF** | Extração determinística de geometria (colunas, fontes, ícones) e texto, inclusive hiperlinks |
| Leitura de DOCX | **python-docx** | Texto, tabelas e hiperlinks de currículos DOCX importados |
| Prévia | **LibreOffice headless + PyMuPDF** | Prévia multipágina do currículo idêntica ao arquivo gerado |
| Automação | **Playwright** *(planejado)* | Automação do navegador e preenchimento de formulários |

## Desenvolvimento

### Pré-requisitos

- **Node.js 20+** e **pnpm**
- **Rust** (via rustup) com a toolchain MSVC no Windows
- **Python 3.13** (fixado via `.python-version`, gerenciado pelo `uv`)
- **`uv`** para gerenciamento de pacotes Python
- **LibreOffice** (opcional, mas necessário para exportação em PDF)

### Configuração inicial

Execute os seguintes comandos na raiz do projeto:

```bash
# 1. Instalar as dependências do Node e Python
pnpm install-reqs

# 2. Gerar os ícones do aplicativo (apenas uma vez)
pnpm build:icons

# 3. Criar o ambiente virtual do Python
uv venv
uv pip install .
```

> [!NOTE]
> O `uv pip install .` baixa automaticamente a wheel customizada do `llama-cpp-python` (fork JamePeng) apontada no `pyproject.toml`. Isso pode levar alguns minutos na primeira execução (a wheel tem ~300 MB).

## Executando o aplicativo (Desenvolvimento)

O Darth Apply utiliza um **único comando unificado** para iniciar toda a estrutura (backend + frontend + janela Tauri) com suporte completo a atualização automática durante o desenvolvimento.

```bash
pnpm dev
```

O que esse comando faz internamente:

- Inicia o backend FastAPI em `http://127.0.0.1:8008` usando nodemon. Qualquer alteração em um arquivo `.py` dentro de `src/backends` reiniciará automaticamente o backend.
- Inicia o **servidor de texto (Gemma 2)** em `http://127.0.0.1:8001` como subprocesso.
- Inicia o **servidor de visão (Gemma 3)** em `http://127.0.0.1:8003` como subprocesso.
- Inicia o servidor de desenvolvimento Vite em `http://localhost:3000` com Hot Module Replacement (HMR).
- Aguarda até que as portas estejam disponíveis, e então abre a janela desktop do Tauri.

> [!TIP]
> Você não precisa mais abrir dois terminais nem iniciar servidores manualmente. Basta executar `pnpm dev` e começar a programar. Se precisar interromper tudo, pressione `Ctrl+C` uma vez.

## Importar currículo para o perfil

Na aba **Perfil**, o usuário arrasta um **PDF ou DOCX** (ou clica para escolher) e o Darth Apply preenche o perfil e as outras abas: dados pessoais, resumo, experiências, formação, projetos, cursos, prêmios, idiomas, habilidades e links. Opcionalmente, o mesmo arquivo também é salvo como **modelo de currículo** (só o visual, nunca o conteúdo).

### Fluxo

1. **Envio:** o arquivo é lido e a extração roda em segundo plano; a tela mostra o progresso (*"Lendo Experiência…"*) e permite cancelar.
2. **Conferência:** nada é gravado ainda. O usuário revisa os dados pessoais (editáveis), desmarca itens ou seções inteiras e vê os avisos (ex.: *"não achei esse texto no arquivo"*). Itens sem data de início, que o banco exige, aparecem como não importáveis.
3. **Salvar:** **Mesclar** (padrão) acrescenta o que ainda não existe, sem duplicar nem sobrescrever o que já foi cadastrado; **Substituir** troca as seções importadas e pede confirmação. A gravação é *tudo ou nada*.

### Como a extração funciona

A IA faz o mínimo possível, e o texto do usuário nunca é reescrito:

- **Sem IA (regras):** nome, e-mail, telefone, cidade/UF, links, resumo, idiomas e habilidades. Colunas lado a lado são lidas coluna por coluna, e o texto de PDF é reconstruído pela linha de base, o que junta palavras soltas de texto justificado. Ícones de fontes viram separadores.
- **Com o Gemma 2:** em experiência, formação, cursos, projetos e prêmios, a IA só indica **onde cada item começa** e os campos curtos (cargo, empresa, datas, link). As **descrições são copiadas literalmente** das linhas do arquivo, o que é mais rápido e evita invenção. Nomes que a IA cita e não existem no arquivo geram aviso.
- **Hiperlinks escondidos** ("Demo", "GitHub") têm o endereço incluído no texto, então cada projeto recebe o seu próprio link.
- **Seções mistas** ("Experiência e principais projetos"): cada item é classificado pelo texto, não só pelo palpite da IA. Hiperlink no título, cargo igual à empresa ou falta de cargo/empresa indicam **projeto**.
- Seções com título fora do padrão são reconhecidas quando escritas em maiúsculas (ex.: *FORMAÇÃO COMPLEMENTAR*), e linhas como `Idiomas:` ou `Tecnologias:` dentro de outra seção são movidas para o lugar certo.

### Limitações conhecidas

- PDF escaneado (imagem) não é lido; é preciso ter texto selecionável.
- Se o modelo de texto (Gemma 2) não estiver instalado, só contato, resumo, idiomas, habilidades e links são importados.
- Experiência e formação precisam de data de início para serem salvas; se só houver uma data, ela é usada como início e o item recebe um aviso.
- Um emprego cujo título tenha hiperlink pode ser tratado como projeto.
- A extração pelo Gemma 2 9B pode errar em currículos de layout muito criativo; por isso há sempre a etapa de conferência antes de gravar.

### Rotas (`/api/profile`)

| Método | Rota | Função |
|---|---|---|
| POST | `/import-resume` | Envia o arquivo (`file`, .pdf/.docx) e devolve `{job_id}` |
| GET | `/import-resume/{job_id}` | Progresso e resultado (`status`: `running`, `done`, `error`) |
| POST | `/import-resume/apply` | Grava o que o usuário confirmou (`mode`: `merge` ou `replace`) |

O modelo de currículo opcional reaproveita `/api/resume/analyze-style` e `/api/resume/save-style`.

## Modelos de currículo e editor

O Darth Apply gera o currículo **copiando o layout** de um modelo importado (PDF/DOCX): colunas, fontes, cores, linhas, ícones, paginação. Depois de importar, o usuário pode **editar o modelo dentro do aplicativo** — no upload e também na hora de gerar o currículo — e as preferências ficam **salvas por modelo**. A prévia e o arquivo gerado usam o mesmo caminho de renderização, então o que aparece na prévia é o que sai no DOCX/PDF.

### O que o editor faz

- **Formatação por tipo de texto** (nome, cargo/título, contato, títulos de seção, título de cada item, detalhes, corpo): fonte, tamanho, negrito, itálico, sublinhado, maiúsculas, cor e alinhamento. Escala geral, espaçamento, entrelinha e margens.
- **Seções:** reordenar, ocultar, renomear. Em modelos de **duas colunas**, mover uma seção para a outra coluna; em modelos em **grade**, mover blocos para cima/baixo e trocar a posição lateral.
- **Marcadores e recuo por seção:** marcador da descrição e do título de cada item (•, -, ▪ ou nenhum) e recuo da descrição.
- **Páginas:** começar uma seção ou um item na página 2; não dividir uma seção entre duas páginas; tentar caber em 1 página (reduz espaços e fonte até 8 pt); preencher o espaço vazio da folha 1 com seções que cabem (apenas modelos de coluna única).
- **Desfazer / Refazer** (Ctrl+Z / Ctrl+Y) e **Restaurar original**.
- **Pedidos em português:** uma caixa de texto aceita instruções como *"coloque a seção Educação e o projeto TESTE na página 2"*, *"remova a seta da descrição da premiação"* ou *"títulos em negrito e maiúsculas, nome com fonte 28"*.

### Como os pedidos em texto são interpretados

1. **Interpretador determinístico** (`layout_nl.py`): entende o vocabulário comum em português (fontes, cores, negrito, seções, páginas, marcadores) de forma instantânea e previsível.
2. **Gemma 2 como último recurso** (`layout_ai.py`): o que as regras não entendem é enviado ao modelo de texto, que devolve **ajustes livres** — dados descrevendo *onde* (seção, tipo de linha, trecho do texto) e *o que* mudar (formatação, marcador, recuo, texto, borda, fundo, ocultar, inserir linha).
3. **Validação:** a IA nunca executa código. Toda saída é validada contra um esquema fechado (`layout_prefs.py`, `layout_ops.py`), e um ajuste só é aceito se encontrar de fato uma linha para aplicar; caso contrário o app avisa *"Não achei onde aplicar"*. Valores que a IA devolve sem terem sido pedidos são descartados.

> [!NOTE]
> A IA local é um modelo de 9B: pode errar em pedidos muito abertos. Confira a prévia e use **Desfazer**. Os ajustes criados pela IA aparecem em *Ajustes personalizados (IA)* e podem ser removidos individualmente.

### Limitações conhecidas

- Preencher o espaço da folha 1 automaticamente só existe para modelos de coluna única.
- Em modelos em grade, ao trocar duas seções lado a lado cada uma assume a largura da posição nova.
- Mudanças estruturais (criar uma seção nova, reorganizar colunas do zero) estão fora do alcance dos ajustes livres.
- A paginação é medida no LibreOffice; no Word, quebras de página podem diferir ligeiramente.

## Modelos de IA Locais

O Darth Apply usa **três arquivos de modelo** rodando localmente. Nenhum deles é commitado no repositório (somam ~11 GB).

### O que baixar

| Arquivo | Tamanho | Função |
|---|---|---|
| `gemma-2-9b-it-Q6_K.gguf` | ~7 GB | **Texto** — reescreve resumo, experiências, projetos e cursos; interpreta pedidos do editor; lê currículos importados |
| `gemma-3-4b-it-Q4_K_M.gguf` | ~3 GB | **Visão** — analisa o layout de currículos enviados |
| `mmproj-model-f16.gguf` | ~850 MB | Projetor de visão (obrigatório para o Gemma 3) |

### Onde baixar

- **Gemma 2 9B (Q6_K):** [bartowski/gemma-2-9b-it-GGUF](https://huggingface.co/bartowski/gemma-2-9b-it-GGUF) — arquivo `gemma-2-9b-it-Q6_K.gguf`.
- **Gemma 3 4B (Q4_K_M):** [bartowski/google_gemma-3-4b-it-GGUF](https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF) — arquivo `gemma-3-4b-it-Q4_K_M.gguf`.
- **mmproj oficial (obrigatório):** baixe **diretamente do repositório `ggml-org/gemma-3-4b-it-GGUF`** com o comando abaixo. O arquivo tem ~851 MB e o hash SHA256 deve ser `8c0fb064b019a6972856aaae2c7e4792858af3ca4561be2dbf649123ba6c40cb`.

```powershell
$dir = "$env:APPDATA\DarthApply\models"
uvx --from huggingface_hub hf download ggml-org/gemma-3-4b-it-GGUF mmproj-model-f16.gguf --local-dir $dir
(Get-FileHash "$dir\mmproj-model-f16.gguf" -Algorithm SHA256).Hash -eq "8c0fb064b019a6972856aaae2c7e4792858af3ca4561be2dbf649123ba6c40cb"
```

> [!IMPORTANT]
> O `mmproj-model-f16.gguf` precisa ser **o do repositório `ggml-org/gemma-3-4b-it-GGUF`**. Arquivos de outros forks (como `mmproj-gemma-3-4b-it-f16.gguf` do `bartowski`) têm tamanho e hash diferentes e causam erro na análise visual. Se o comando acima retornar `False`, apague o arquivo e baixe novamente.

### Onde colocar

Crie a pasta e salve os três arquivos:

```text
%APPDATA%\DarthApply\models\
├── gemma-2-9b-it-Q6_K.gguf
├── gemma-3-4b-it-Q4_K_M.gguf
└── mmproj-model-f16.gguf
```

### Requisito especial: `llama-cpp-python` com suporte a visão

O `llama-cpp-python` do PyPI **não inclui** o `Gemma3ChatHandler` necessário para a análise visual. O projeto já resolve isso via `pyproject.toml`, que aponta para uma wheel pré-compilada do fork **JamePeng**:

```toml
[tool.uv.sources]
llama-cpp-python = { url = "https://github.com/JamePeng/llama-cpp-python/releases/download/..." }
```

O `uv sync` (ou `uv pip install .`) baixa a wheel automaticamente. **Verifique após a instalação:**

```powershell
uv run python -c "from llama_cpp.llama_chat_format import Gemma3ChatHandler; print('OK')"
```

Se aparecer `OK`, tudo certo. Se der `ImportError`, sua configuração (versão do Python ou do CUDA) é diferente da wheel padrão. Siga as instruções em [JamePeng/llama-cpp-python releases](https://github.com/JamePeng/llama-cpp-python/releases) para baixar a wheel compatível:

- **Python 3.10/3.11/3.12/3.13** — escolha a `cpXXX` correspondente
- **CUDA 12.4 / 12.8 / 13.1** — escolha a `cuXXX` correspondente
- **CPU only** — busque builds `cpu` ou compile do source

> [!NOTE]
> Após a instalação, confirme que o `llama-cpp-python` é a versão `0.3.46` (com suporte a visão) e que o `pyproject.toml` aponta para a wheel correta:
>
> ```powershell
> Select-String -Path pyproject.toml -Pattern "llama-cpp-python"
> uv run python -c "import llama_cpp; print(llama_cpp.__version__, llama_cpp.llama_supports_gpu_offload())"
> ```
>
> O esperado é `0.3.46` (ou `0.3.46+cu131`) e `True` se houver GPU compatível. Se o `uv run` continuar trocando o pacote a cada execução, o `pyproject.toml` pode estar apontando para uma fonte diferente da wheel instalada; ajuste a URL no `[tool.uv.sources]` para a wheel exata do seu ambiente.

### Como o app usa esses modelos

O backend inicia **dois servidores** `llama-cpp` em segundo plano (portas **8001** e **8003**):

| Porta | Modelo | Uso |
|---|---|---|
| 8001 | Gemma 2 9B | Todas as operações de texto (resumo, experiências, projetos, cursos), interpretação de pedidos de edição do layout e leitura de currículos importados |
| 8003 | Gemma 3 Vision | Análise de layout de currículos na aba "Importar Modelo" |

O **CrewAI** orquestra os agentes: o de visão (Gemma 3) descreve o layout, e o de texto (Gemma 2) compila o STYLE final. O mesmo modelo de texto (Gemma 2) também converte pedidos de edição de layout em ajustes validados (veja [Modelos de currículo e editor](#modelos-de-curriculo-e-editor)). Se o Gemma 3 estiver ausente, a análise visual é desabilitada, mas o resto do app funciona normalmente.

### O que fazer se um modelo estiver faltando

O app **não falha** se um modelo estiver ausente — ele loga um aviso e continua. Verifique no terminal:

```text
[sidecar] Modelo de texto não encontrado.  ← Gemma 2 ausente (sem IA de texto)
[sidecar] Modelo de visão ou mmproj não encontrado. IA de visão desabilitada.
```

Basta colocar o arquivo na pasta e reiniciar o app.

## Compilação da Versão de Lançamento

O Darth Apply utiliza um instalador personalizado do Inno Setup 6 em vez do empacotador NSIS padrão do Tauri. O motivo é técnico: o instalador NSIS do Tauri possui um limite de 2 GB por arquivo, o que não comporta os modelos de IA locais (que somam ~11 GB). O Inno Setup 6 oferece suporte a instaladores de tamanho arbitrário por meio de saída em múltiplos volumes.

Fluxo de lançamento:

```bash
# 1. Compilar o aplicativo Tauri sem gerar o instalador
pnpm tauri build --no-bundle

# 2. Copiar a saída da compilação + os arquivos .gguf para uma pasta de build
# 3. Compilar o script do Inno Setup (.iss) para gerar o instalador final
```

O instalador final será dividido em arquivos de múltiplos volumes (DarthApply-Setup.exe + DarthApply-Setup-1.bin, etc.), distribuídos em conjunto. O instalador inclui tanto o aplicativo quanto os modelos de IA, o que significa zero downloads durante a execução e nenhuma dependência de CDN.

## Estrutura do Projeto

```text
darth-apply/
├── app/                          # Frontend Vue 3
│   ├── components/
│   │   ├── ProfileForm.vue           # Dados pessoais + importar currículo
│   │   ├── ResumeImporter.vue        # Drag-and-drop de PDF/DOCX que preenche o perfil (progresso, conferência, mesclar/substituir)
│   │   ├── ExperienceList.vue
│   │   ├── EducationList.vue
│   │   ├── CourseList.vue
│   │   ├── ProjectList.vue
│   │   ├── SkillList.vue
│   │   ├── LinkList.vue
│   │   ├── LanguagesList.vue         # Idiomas do perfil
│   │   ├── AwardsList.vue            # Prêmios e conquistas do perfil
│   │   ├── ResumeGenerator.vue
│   │   ├── ResumeModelUploader.vue   # Drag-and-drop de currículo (análise visual)
│   │   ├── ResumePreviewModal.vue    # Prévia multipágina do currículo
│   │   ├── StyleEditorModal.vue      # Editor de modelo (formatação, seções, páginas, desfazer/refazer, IA)
│   │   └── ProfileView.vue
│   └── services/api.ts
│
├── src-tauri/                    # Camada Rust / Tauri
│   ├── src/main.rs
│   └── tauri.conf.json
│
├── src/backends/                 # Backend Python
│   ├── main.py                   # FastAPI + Uvicorn + lifecycle dos modelos
│   ├── ai/                       # Mente colmeia (CrewAI)
│   │   ├── agents.py             # Agentes: Layout Analyst (visão) + Style Compiler (texto)
│   │   ├── proxy.py              # Proxy OpenAI-compatível (Gemma 2)
│   │   └── vision_server.py      # Servidor dedicado do Gemma 3 Vision
│   ├── api/
│   │   ├── profile.py            # CRUD do perfil + importar currículo (/import-resume, /import-resume/apply)
│   │   ├── resume.py             # IA + geração + análise de layout + prévia + editor (/style-editor, /preview-style, /apply-preference)
│   │   ├── schemas.py            # Schemas Pydantic
│   │   └── llm_manager.py        # Carregador do modelo GGUF de texto
│   ├── db/                       # Modelos e sessão SQLAlchemy
│   └── resume_engine/
│       ├── builder.py            # Orquestrador: builder clássico OU layout importado
│       ├── layout_extractor.py   # Mede o layout de um PDF (PyMuPDF)
│       ├── layout_builder.py     # Renderiza DOCX a partir do layout medido; paginação (1 e 2 colunas, grade)
│       ├── layout_prefs.py       # Preferências do usuário sobre o layout (esquema, validação, aplicação, payload do editor)
│       ├── layout_nl.py          # Interpretador determinístico de pedidos em português
│       ├── layout_ops.py         # Ajustes livres por linha (esquema fechado, seleção e aplicação no DOCX)
│       ├── layout_ai.py          # Gemma 2 → ajustes livres, com validação e nova tentativa
│       ├── resume_import.py      # Lê PDF/DOCX e extrai o perfil (regras + Gemma 2), em segundo plano
│       ├── pdf_exporter.py       # DOCX → PDF via LibreOffice
│       ├── ats_checker.py        # Verificação ATS
│       └── models/               # STYLEs disponíveis (incluindo os importados por IA); as preferências do editor
│                                 # ficam dentro do STYLE de cada modelo (chave layout.prefs)
│
└── package.json
```

## Roteiro

| Fase | Escopo | Status |
|---|---|---|
| 0 | Configuração inicial (Tauri + Vue + FastAPI, Python 3.13, sidecar em modo de desenvolvimento) | ✅ Concluído |
| 1 | SQLite + CRUD do perfil + primeiras telas | ✅ Concluído |
| 2 | Importação de currículos, análise e exportação de DOCX/PDF compatíveis com ATS | ✅ Concluído |
| 3 | Mecanismo de IA local (Gemma 2) para reformulação de resumo, experiência, projetos e cursos | ✅ Concluído |
| 4 | Mente colmeia (CrewAI): Gemma 3 Vision + análise de layout + importação de modelos por drag-and-drop | ✅ Concluído |
| 4.1 | Editor de modelos: formatação, ordem/colunas, páginas, marcadores, desfazer/refazer, pedidos em português e ajustes livres por IA | ✅ Concluído |
| 4.2 | Importar currículo (PDF/DOCX): preenche perfil e abas, conferência antes de gravar, mesclar/substituir, modelo opcional | ✅ Concluído |
| 5 | Instalador Inno Setup com modelos de IA incluídos | 🚧 Próximo |
| 6 | Título profissional gerado por IA | 🚧 Próximo |
| 7 | Descoberta de vagas + mecanismo de correspondência | ⏳ Planejado |
| 8 | Adaptador Gupy (pesquisa + fluxo de candidatura) | ⏳ Planejado |
| 9 | Adaptadores Indeed, Catho, Sólides | ⏳ Planejado |
| 10 | Adaptador LinkedIn + direcionamento para candidaturas externas | ⏳ Planejado |
| 11 | Integração Playwright + fluxo de aprovação | ⏳ Planejado |
| 12 | Simulador de entrevistas (agente conversacional) | ⏳ Planejado |

## Aviso Legal

O Darth Apply utiliza inteligência artificial para auxiliar na elaboração e personalização de currículos. O conteúdo gerado pode conter imprecisões, omissões ou interpretações inadequadas. O usuário é o único responsável por revisar, validar e aprovar todas as informações antes de utilizá-las ou enviá-las a qualquer empregador ou plataforma. O projeto é fornecido "como está", sem qualquer tipo de garantia.

O Darth Apply não contorna CAPTCHAs, mecanismos anti-bot ou limites de requisições das plataformas. Quando uma plataforma exige interação humana (autenticação de dois fatores, desafios de segurança ou confirmação final), o agente devolve o controle ao usuário.

## Licença

O Darth Apply possui licenciamento duplo:

- Novo código desenvolvido para o Darth Apply: **MIT** — consulte [`LICENSE`](./LICENSE).
- Código herdado do template `vue-tauri-fastapi-sidecar`: **Apache 2.0** — consulte [`LICENSE-APACHE`](./LICENSE-APACHE).

Essa divisão respeita o licenciamento Apache 2.0 do template original, mantendo o código próprio do Darth Apply sob a licença MIT, mais permissiva.

## Créditos

O Darth Apply foi desenvolvido com base no vue-tauri-fastapi-sidecar de @AlanSynn (Apache 2.0), que, por sua vez, foi fortemente inspirado no dieharders/example-tauri-v2-python-server-sidecar. Agradecimentos a ambos por disponibilizarem seu trabalho.

A análise visual de currículos usa o **CrewAI** para orquestração de agentes e o fork [JamePeng/llama-cpp-python](https://github.com/JamePeng/llama-cpp-python) para suporte a modelos multimodais (Gemma 3 Vision).