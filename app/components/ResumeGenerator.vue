<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
    deleteResumeTemplate,
    generateResume,
    getResumeTemplates,
    resumeDownloadUrl,
    type ResumeGenerateResult,
    type ResumeTemplate,
} from "../services/api";

const templates = ref<ResumeTemplate[]>([]);
const selectedModel = ref<string>("");
const generating = ref(false);
const loadingTemplates = ref(false);
const deleting = ref<string | null>(null);
const error = ref<string | null>(null);
const templateError = ref<string | null>(null);
const result = ref<ResumeGenerateResult | null>(null);

async function loadTemplates(retries = 5) {
    loadingTemplates.value = true;
    templateError.value = null;
    for (let attempt = 0; attempt < retries; attempt++) {
        try {
            templates.value = await getResumeTemplates();
            if (templates.value.length > 0 && !selectedModel.value) {
                selectedModel.value = templates.value[0].id;
            }
            // Se o modelo selecionado sumiu, cai no primeiro
            if (!templates.value.some((t) => t.id === selectedModel.value)) {
                selectedModel.value = templates.value[0]?.id ?? "";
            }
            loadingTemplates.value = false;
            return;
        } catch (e: any) {
            if (attempt < retries - 1) {
                await new Promise((r) => setTimeout(r, 3000));
                continue;
            }
            templateError.value =
                "Não foi possível carregar os modelos. O backend pode ainda estar iniciando.";
        }
    }
    loadingTemplates.value = false;
}

onMounted(() => loadTemplates());

async function removeModel(template: ResumeTemplate) {
    if (
        !confirm(
            `Remover o modelo "${template.name}"?\n\nO arquivo .py será apagado e não poderá ser recuperado.`,
        )
    ) {
        return;
    }
    deleting.value = template.id;
    error.value = null;
    try {
        await deleteResumeTemplate(template.id);
        if (selectedModel.value === template.id) {
            selectedModel.value = "";
        }
        result.value = null;
        await loadTemplates();
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        deleting.value = null;
    }
}

async function generate() {
    if (!selectedModel.value) return;
    generating.value = true;
    error.value = null;
    result.value = null;
    try {
        result.value = await generateResume(selectedModel.value);
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        generating.value = false;
    }
}

function download(fmt: "docx" | "pdf") {
    if (!result.value) return;
    window.open(resumeDownloadUrl(result.value.model_id, fmt), "_blank");
}
</script>

<template>
    <div class="resume-gen">
        <h2>Gerar Currículo</h2>
        <p class="hint">
            Escolha um modelo. O currículo é gerado em <strong>DOCX</strong> e
            <strong>PDF</strong> com o mesmo visual.
        </p>

        <p v-if="loadingTemplates" class="info">Carregando modelos…</p>
        <p v-if="templateError" class="msg error">
            {{ templateError }}
            <button class="retry" @click="loadTemplates()">Tentar novamente</button>
        </p>

        <ul v-if="!loadingTemplates && templates.length" class="model-list">
            <li v-for="t in templates" :key="t.id" class="model-row" :class="{ active: selectedModel === t.id }"
                @click="selectedModel = t.id">
                <span class="radio" aria-hidden="true">
                    {{ selectedModel === t.id ? "◉" : "○" }}
                </span>
                <div class="meta">
                    <div class="name">
                        {{ t.name }}
                        <span v-if="t.builtin" class="badge-builtin" title="Nativo do projeto">nativo</span>
                    </div>
                    <div class="desc">{{ t.description }}</div>
                </div>
                <button v-if="!t.builtin" class="btn-delete" :disabled="deleting === t.id || generating"
                    :title="`Remover ${t.name}`" @click.stop="removeModel(t)">
                    {{ deleting === t.id ? "…" : "🗑" }}
                </button>
            </li>
        </ul>

        <button class="btn-generate" :disabled="generating || !selectedModel || loadingTemplates" @click="generate">
            {{ generating ? "Gerando…" : "Gerar Currículo" }}
        </button>

        <p v-if="error" class="msg error">Erro: {{ error }}</p>

        <div v-if="result" class="result">
            <h3>Arquivos gerados</h3>

            <div class="file-card">
                <div>
                    <strong>DOCX</strong>
                    <div class="path">{{ result.docx_path }}</div>
                </div>
                <button @click="download('docx')">Baixar</button>
            </div>

            <div v-if="result.pdf_path" class="file-card">
                <div>
                    <strong>PDF</strong>
                    <div class="path">{{ result.pdf_path }}</div>
                </div>
                <button @click="download('pdf')">Baixar</button>
            </div>
            <div v-else class="warn">
                PDF não gerado. Instale o LibreOffice para habilitar a conversão.
            </div>

            <h3>Verificação ATS</h3>

            <div class="ats-block">
                <h4>
                    DOCX
                    <span :class="['badge', result.docx_ats.passed ? 'ok' : 'fail']">
                        {{ result.docx_ats.passed ? "Aprovado" : "Reprovado" }}
                    </span>
                </h4>
                <ul>
                    <li v-for="c in result.docx_ats.checks" :key="c.name" :class="c.passed ? 'ok' : 'fail'">
                        {{ c.passed ? "✓" : "✗" }} {{ c.name }}
                        <span v-if="c.detail" class="detail">({{ c.detail }})</span>
                    </li>
                </ul>
            </div>

            <div v-if="result.pdf_ats" class="ats-block">
                <h4>
                    PDF
                    <span :class="['badge', result.pdf_ats.passed ? 'ok' : 'fail']">
                        {{ result.pdf_ats.passed ? "Aprovado" : "Reprovado" }}
                    </span>
                </h4>
                <ul>
                    <li v-for="c in result.pdf_ats.checks" :key="c.name" :class="c.passed ? 'ok' : 'fail'">
                        {{ c.passed ? "✓" : "✗" }} {{ c.name }}
                        <span v-if="c.detail" class="detail">({{ c.detail }})</span>
                    </li>
                </ul>
            </div>
        </div>
    </div>
</template>

<style scoped>
.resume-gen {
    max-width: 720px;
}

.hint {
    color: #555;
    font-size: 0.9rem;
}

.info {
    color: #666;
    font-size: 0.9rem;
    font-style: italic;
}

.model-list {
    list-style: none;
    padding: 0;
    margin: 0.75rem 0;
    border: 1px solid #e0e0e0;
    border-radius: 6px;
    overflow: hidden;
    background: #fff;
}

.model-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 0.9rem;
    cursor: pointer;
    border-bottom: 1px solid #f0f0f0;
    transition: background 0.15s;
}

.model-row:last-child {
    border-bottom: 0;
}

.model-row:hover {
    background: #f7f7f7;
}

.model-row.active {
    background: #f5ebfa;
}

.radio {
    color: #7a1fa2;
    font-size: 1rem;
}

.meta {
    flex: 1;
    min-width: 0;
}

.name {
    font-weight: 600;
    font-size: 0.92rem;
    display: flex;
    align-items: center;
    gap: 0.4rem;
}

.desc {
    font-size: 0.82rem;
    color: #666;
    margin-top: 0.1rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.badge-builtin {
    background: #e0e0e0;
    color: #444;
    font-size: 0.68rem;
    font-weight: 600;
    padding: 0.05rem 0.4rem;
    border-radius: 8px;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.btn-delete {
    background: transparent;
    border: 1px solid transparent;
    padding: 0.25rem 0.5rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.95rem;
    color: #b00020;
    opacity: 0.6;
    transition: all 0.15s;
}

.btn-delete:hover:not(:disabled) {
    background: #fde2e2;
    border-color: #b00020;
    opacity: 1;
}

.btn-delete:disabled {
    opacity: 0.3;
    cursor: not-allowed;
}

.btn-generate {
    background: #7a1fa2;
    color: #fff;
    border: 0;
    padding: 0.6rem 1.2rem;
    border-radius: 4px;
    font-size: 1rem;
    cursor: pointer;
    margin: 0.5rem 0 1rem;
}

.btn-generate:hover:not(:disabled) {
    background: #5f1780;
}

.btn-generate:disabled {
    opacity: 0.6;
    cursor: wait;
}

.result h3 {
    margin-top: 1.5rem;
    margin-bottom: 0.5rem;
    font-size: 1rem;
    border-bottom: 1px solid #e0e0e0;
    padding-bottom: 0.25rem;
}

.file-card {
    background: #fff;
    border: 1px solid #e0e0e0;
    border-radius: 6px;
    padding: 0.6rem 1rem;
    margin-bottom: 0.5rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
}

.file-card button {
    background: #1f1f1f;
    color: #fff;
    border: 0;
    padding: 0.4rem 0.9rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.85rem;
}

.path {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 0.8rem;
    color: #555;
    word-break: break-all;
    margin-top: 0.15rem;
}

.warn {
    background: #fff7e6;
    border: 1px solid #f0c674;
    border-radius: 6px;
    padding: 0.6rem 1rem;
    font-size: 0.9rem;
    margin-bottom: 0.5rem;
}

.ats-block {
    margin-bottom: 1rem;
}

.ats-block h4 {
    margin: 0.5rem 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.badge {
    font-size: 0.75rem;
    padding: 0.15rem 0.5rem;
    border-radius: 10px;
    font-weight: 600;
}

.badge.ok {
    background: #e0f5e5;
    color: #1b7a2e;
}

.badge.fail {
    background: #fde2e2;
    color: #b00020;
}

.ats-block ul {
    list-style: none;
    padding: 0;
    margin: 0;
}

.ats-block li {
    font-size: 0.9rem;
    padding: 0.15rem 0;
}

.ats-block li.ok {
    color: #1b7a2e;
}

.ats-block li.fail {
    color: #b00020;
}

.detail {
    color: #666;
    font-size: 0.85em;
}

.msg.error {
    color: #b00020;
    font-size: 0.9rem;
}

.retry {
    margin-left: 0.5rem;
    background: #1f1f1f;
    color: #fff;
    border: 0;
    padding: 0.25rem 0.6rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.85rem;
}
</style>