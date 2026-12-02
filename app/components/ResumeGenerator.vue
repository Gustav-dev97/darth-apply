<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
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
            loadingTemplates.value = false;
            return;
        } catch (e: any) {
            if (attempt < retries - 1) {
                // Espera 3s e tenta de novo (backend pode estar subindo)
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

async function generate() {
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

        <div v-if="!loadingTemplates && templates.length > 0" class="field">
            <label>Modelo</label>
            <select v-model="selectedModel" :disabled="generating">
                <option v-for="t in templates" :key="t.id" :value="t.id">
                    {{ t.name }} — {{ t.description }}
                </option>
            </select>
        </div>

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

.field {
    display: flex;
    flex-direction: column;
    margin: 0.75rem 0;
}

.field label {
    font-size: 0.85rem;
    font-weight: 600;
    margin-bottom: 0.25rem;
}

.field select {
    padding: 0.5rem;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-family: inherit;
    font-size: 0.95rem;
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