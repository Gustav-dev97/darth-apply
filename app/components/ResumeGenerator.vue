<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
    deleteResumeTemplate,
    generateResume,
    getResumeTemplates,
    getTemplateDetail,
    resumeDownloadUrl,
    updateTemplate,
    type ResumeGenerateResult,
    type ResumeTemplate,
} from "../services/api";
import ResumeModelUploader from "./ResumeModelUploader.vue";
import ResumePreviewModal from "./ResumePreviewModal.vue";
import StyleEditorModal from "./StyleEditorModal.vue";

const API_BASE = "http://127.0.0.1:8008";

const templates = ref<ResumeTemplate[]>([]);
const selectedModel = ref<string>("");
const generating = ref(false);
const loadingTemplates = ref(false);
const deleting = ref<string | null>(null);
const showUploader = ref(false);
const error = ref<string | null>(null);
const templateError = ref<string | null>(null);
const result = ref<ResumeGenerateResult | null>(null);
const previewTimestamp = ref(Date.now());
const showPreviewModal = ref(false);
const showEditor = ref(false);
const editorStyle = ref<any | null>(null);

const selectedName = computed(
    () => templates.value.find((t) => t.id === selectedModel.value)?.name ?? "",
);

const selectedIsEditable = computed(
    () => templates.value.find((t) => t.id === selectedModel.value)?.builtin === false,
);

const thumbUrl = computed(() => {
    if (!result.value) return "";
    return `${API_BASE}/api/resume/preview/${result.value.model_id}/thumbnail?t=${previewTimestamp.value}`;
});

async function loadTemplates(retries = 5) {
    loadingTemplates.value = true;
    templateError.value = null;
    for (let attempt = 0; attempt < retries; attempt++) {
        try {
            templates.value = await getResumeTemplates();
            if (templates.value.length > 0 && !selectedModel.value) {
                selectedModel.value = templates.value[0].id;
            }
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

function onModelSaved() {
    showUploader.value = false;
    loadTemplates();
}

async function removeModel(template: ResumeTemplate) {
    if (deleting.value) return;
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

async function openEditor() {
    if (!selectedModel.value) return;
    try {
        const detail = await getTemplateDetail(selectedModel.value);
        if (detail.builtin) {
            alert("Modelos nativos não podem ser editados.");
            return;
        }
        editorStyle.value = detail.style;
        showEditor.value = true;
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    }
}

async function onEditorSaved(style: any, note: string) {
    if (!selectedModel.value) return;
    try {
        await updateTemplate(selectedModel.value, style, note);
        showEditor.value = false;
        await loadTemplates();
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    }
}

async function generate() {
    if (!selectedModel.value) return;
    generating.value = true;
    error.value = null;
    result.value = null;
    try {
        result.value = await generateResume(selectedModel.value);
        previewTimestamp.value = Date.now();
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
    <div class="resume-page">
        <header class="page-header">
            <div class="header-text">
                <h2>Currículo</h2>
                <p class="subtitle">
                    Escolha um modelo e gere seu currículo em DOCX e PDF
                </p>
            </div>
            <button v-if="!showUploader" class="btn-new-model" :disabled="loadingTemplates"
                @click="showUploader = true">
                <span class="plus">+</span> Novo modelo com IA
            </button>
        </header>

        <ResumeModelUploader v-if="showUploader" @saved="onModelSaved" @cancel="showUploader = false" />

        <section class="models-section">
            <div class="section-header">
                <h3 class="section-title">Modelos disponíveis</h3>
                <span v-if="!loadingTemplates" class="count">
                    {{ templates.length }}
                    {{ templates.length === 1 ? "modelo" : "modelos" }}
                </span>
            </div>

            <p v-if="loadingTemplates" class="info">Carregando modelos…</p>
            <p v-if="templateError" class="msg error">
                {{ templateError }}
                <button class="retry" @click="loadTemplates()">Tentar novamente</button>
            </p>

            <div v-if="!loadingTemplates && templates.length" class="model-grid">
                <div v-for="t in templates" :key="t.id" class="model-card"
                    :class="{ active: selectedModel === t.id, deleting: deleting === t.id }" role="button" tabindex="0"
                    @click="selectedModel = t.id" @keydown.enter="selectedModel = t.id">
                    <div class="card-top">
                        <span class="card-icon">{{ t.builtin ? "📋" : "✨" }}</span>
                        <div class="card-top-right">
                            <span v-if="t.builtin" class="badge-builtin">nativo</span>
                            <button v-else class="btn-delete" :disabled="deleting === t.id || generating"
                                :title="`Remover ${t.name}`" @click.stop="removeModel(t)">
                                <span v-if="deleting === t.id" class="spinner-small"></span>
                                <svg v-else xmlns="http://www.w3.org/2000/svg" width="16" height="16"
                                    viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                                    stroke-linecap="round" stroke-linejoin="round">
                                    <polyline points="3 6 5 6 21 6"></polyline>
                                    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"></path>
                                    <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                                    <line x1="10" y1="11" x2="10" y2="17"></line>
                                    <line x1="14" y1="11" x2="14" y2="17"></line>
                                </svg>
                            </button>
                        </div>
                    </div>
                    <div class="card-name">{{ t.name }}</div>
                    <div class="card-desc">{{ t.description }}</div>
                    <div v-if="selectedModel === t.id" class="card-check">✓ Selecionado</div>
                </div>
            </div>
        </section>

        <div v-if="selectedModel && !showUploader" class="action-bar">
            <div class="selected-summary">
                <span class="label">Modelo selecionado</span>
                <strong>{{ selectedName }}</strong>
            </div>
            <div class="action-bar-actions">
                <button v-if="selectedIsEditable" class="btn-edit-model" :disabled="generating" @click="openEditor">
                    ✏️ Editar modelo
                </button>
                <button class="btn-generate" :disabled="generating" @click="generate">
                    {{ generating ? "Gerando…" : "Gerar Currículo" }}
                </button>
            </div>
        </div>

        <p v-if="error" class="msg error">Erro: {{ error }}</p>

        <div v-if="result" class="result-card">
            <header class="result-header">
                <h3>Currículo gerado</h3>
                <button class="btn-close" title="Fechar" @click="result = null">✕</button>
            </header>

            <div class="result-body">
                <div class="preview-column">
                    <div class="preview-thumb" role="button" tabindex="0" @click="showPreviewModal = true"
                        @keydown.enter="showPreviewModal = true">
                        <img :src="thumbUrl" alt="Prévia do currículo" />
                        <div class="preview-overlay">🔍 Ver ampliado</div>
                    </div>
                </div>

                <div class="details-column">
                    <div class="downloads">
                        <div class="download-card">
                            <div class="file-icon docx">DOCX</div>
                            <div class="file-info">
                                <div class="file-title">Documento Word</div>
                                <div class="file-sub">Editável · ATS-friendly</div>
                            </div>
                            <button @click="download('docx')">Baixar</button>
                        </div>

                        <div v-if="result.pdf_path" class="download-card">
                            <div class="file-icon pdf">PDF</div>
                            <div class="file-info">
                                <div class="file-title">Documento PDF</div>
                                <div class="file-sub">Pronto para enviar</div>
                            </div>
                            <button @click="download('pdf')">Baixar</button>
                        </div>
                        <div v-else class="warn-download">
                            PDF não gerado. Instale o LibreOffice para habilitar a conversão.
                        </div>
                    </div>

                    <div class="ats-summary">
                        <span :class="['ats-pill', result.docx_ats.passed ? 'ok' : 'fail']">
                            DOCX · {{ result.docx_ats.passed ? "Aprovado no ATS" : "Reprovado no ATS" }}
                        </span>
                        <span v-if="result.pdf_ats" :class="['ats-pill', result.pdf_ats.passed ? 'ok' : 'fail']">
                            PDF · {{ result.pdf_ats.passed ? "Aprovado no ATS" : "Reprovado no ATS" }}
                        </span>
                    </div>

                    <details class="ats-details">
                        <summary>Ver detalhes da verificação ATS</summary>
                        <div class="ats-block">
                            <h4>DOCX</h4>
                            <ul>
                                <li v-for="c in result.docx_ats.checks" :key="c.name" :class="c.passed ? 'ok' : 'fail'">
                                    {{ c.passed ? "✓" : "✗" }} {{ c.name }}
                                    <span v-if="c.detail" class="detail">({{ c.detail }})</span>
                                </li>
                            </ul>
                        </div>
                        <div v-if="result.pdf_ats" class="ats-block">
                            <h4>PDF</h4>
                            <ul>
                                <li v-for="c in result.pdf_ats.checks" :key="c.name" :class="c.passed ? 'ok' : 'fail'">
                                    {{ c.passed ? "✓" : "✗" }} {{ c.name }}
                                    <span v-if="c.detail" class="detail">({{ c.detail }})</span>
                                </li>
                            </ul>
                        </div>
                    </details>
                </div>
            </div>
        </div>

        <ResumePreviewModal v-if="showPreviewModal && result" :preview-key="result.model_id"
            :title="`Prévia · ${selectedName}`" @close="showPreviewModal = false" />

        <StyleEditorModal v-if="showEditor && editorStyle" :initial-style="editorStyle" title="Editar modelo"
            @save="onEditorSaved" @cancel="showEditor = false" />
    </div>
</template>

<style scoped>
.resume-page {
    max-width: 780px;
}

.page-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 1rem;
    margin-bottom: 1.5rem;
}

.header-text h2 {
    margin: 0 0 0.25rem;
    font-size: 1.5rem;
}

.subtitle {
    margin: 0;
    color: #666;
    font-size: 0.9rem;
}

.btn-new-model {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    background: #7a1fa2;
    color: #fff;
    border: 0;
    padding: 0.55rem 1rem;
    border-radius: 6px;
    font-size: 0.9rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: background 0.15s;
}

.btn-new-model:hover:not(:disabled) {
    background: #5f1780;
}

.btn-new-model:disabled {
    opacity: 0.6;
    cursor: not-allowed;
}

.btn-new-model .plus {
    font-size: 1.15rem;
    font-weight: 700;
    line-height: 1;
}

.models-section {
    margin-bottom: 1.25rem;
}

.section-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 0.75rem;
}

.section-title {
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
    color: #333;
}

.count {
    font-size: 0.82rem;
    color: #888;
}

.model-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 0.75rem;
}

.model-card {
    background: #fff;
    border: 2px solid #e0e0e0;
    border-radius: 8px;
    padding: 0.85rem;
    cursor: pointer;
    transition: all 0.15s;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    outline: none;
}

.model-card:hover {
    border-color: #b894cc;
    transform: translateY(-1px);
}

.model-card:focus-visible {
    box-shadow: 0 0 0 3px rgba(122, 31, 162, 0.25);
}

.model-card.active {
    border-color: #7a1fa2;
    background: #faf3fc;
    box-shadow: 0 0 0 3px rgba(122, 31, 162, 0.1);
}

.model-card.deleting {
    opacity: 0.5;
    pointer-events: none;
}

.card-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.card-top-right {
    display: flex;
    align-items: center;
    gap: 0.3rem;
}

.card-icon {
    font-size: 1.4rem;
    line-height: 1;
}

.badge-builtin {
    background: #e0e0e0;
    color: #555;
    font-size: 0.65rem;
    font-weight: 700;
    padding: 0.1rem 0.45rem;
    border-radius: 10px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

.card-name {
    font-weight: 600;
    font-size: 0.95rem;
    color: #111;
}

.card-desc {
    font-size: 0.8rem;
    color: #666;
    line-height: 1.35;
}

.card-check {
    margin-top: 0.2rem;
    font-size: 0.78rem;
    font-weight: 600;
    color: #7a1fa2;
}

.btn-delete {
    background: transparent;
    border: 1px solid transparent;
    padding: 0.25rem;
    border-radius: 4px;
    cursor: pointer;
    color: #999;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    transition: all 0.15s;
}

.btn-delete:hover:not(:disabled) {
    background: #fde2e2;
    border-color: #f0b8b8;
    color: #b00020;
}

.btn-delete:disabled {
    cursor: not-allowed;
    opacity: 0.5;
}

.spinner-small {
    width: 12px;
    height: 12px;
    border: 2px solid #ddd;
    border-top-color: #b00020;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
}

.action-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    background: #fff;
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    padding: 0.75rem 1rem;
    margin: 1rem 0;
}

.selected-summary {
    display: flex;
    flex-direction: column;
    font-size: 0.85rem;
    min-width: 0;
}

.selected-summary .label {
    color: #888;
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

.selected-summary strong {
    font-size: 0.95rem;
    color: #111;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.action-bar-actions {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    flex-shrink: 0;
}

.btn-edit-model {
    background: transparent;
    color: #7a1fa2;
    border: 1px solid #7a1fa2;
    padding: 0.55rem 1rem;
    border-radius: 6px;
    font-size: 0.9rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: all 0.15s;
}

.btn-edit-model:hover:not(:disabled) {
    background: #7a1fa2;
    color: #fff;
}

.btn-edit-model:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}

.btn-generate {
    background: #7a1fa2;
    color: #fff;
    border: 0;
    padding: 0.65rem 1.4rem;
    border-radius: 6px;
    font-size: 1rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: background 0.15s;
}

.btn-generate:hover:not(:disabled) {
    background: #5f1780;
}

.btn-generate:disabled {
    opacity: 0.6;
    cursor: wait;
}

.result-card {
    background: #fff;
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    padding: 1rem 1.25rem;
    margin-top: 1.5rem;
}

.result-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 1rem;
}

.result-header h3 {
    margin: 0;
    font-size: 1.05rem;
}

.btn-close {
    background: transparent;
    border: 0;
    cursor: pointer;
    font-size: 1.05rem;
    color: #888;
    padding: 0.2rem 0.5rem;
    border-radius: 4px;
}

.btn-close:hover {
    background: #f0f0f0;
    color: #333;
}

.result-body {
    display: grid;
    grid-template-columns: 220px 1fr;
    gap: 1.25rem;
}

@media (max-width: 640px) {
    .result-body {
        grid-template-columns: 1fr;
    }
}

.preview-thumb {
    position: relative;
    border: 1px solid #e0e0e0;
    border-radius: 6px;
    overflow: hidden;
    background: #fff;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
    cursor: zoom-in;
    transition: transform 0.15s, box-shadow 0.15s;
}

.preview-thumb:hover {
    transform: translateY(-2px);
    box-shadow: 0 6px 16px rgba(0, 0, 0, 0.15);
}

.preview-thumb img {
    display: block;
    width: 100%;
    height: auto;
}

.preview-overlay {
    position: absolute;
    inset: 0;
    background: rgba(122, 31, 162, 0.85);
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 600;
    font-size: 0.9rem;
    opacity: 0;
    transition: opacity 0.15s;
}

.preview-thumb:hover .preview-overlay {
    opacity: 1;
}

.details-column {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.downloads {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
}

.download-card {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    background: #fafafa;
    border: 1px solid #eee;
    border-radius: 6px;
    padding: 0.65rem 0.85rem;
}

.file-icon {
    font-size: 0.7rem;
    font-weight: 800;
    color: #fff;
    padding: 0.35rem 0.5rem;
    border-radius: 4px;
    letter-spacing: 0.04em;
    flex-shrink: 0;
}

.file-icon.docx {
    background: #2b579a;
}

.file-icon.pdf {
    background: #b30b00;
}

.file-info {
    flex: 1;
    min-width: 0;
}

.file-title {
    font-weight: 600;
    font-size: 0.88rem;
}

.file-sub {
    font-size: 0.75rem;
    color: #777;
    margin-top: 0.1rem;
}

.download-card button {
    background: #1f1f1f;
    color: #fff;
    border: 0;
    padding: 0.4rem 0.9rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.82rem;
    white-space: nowrap;
}

.download-card button:hover {
    background: #333;
}

.warn-download {
    background: #fff7e6;
    border: 1px solid #f0c674;
    border-radius: 6px;
    padding: 0.65rem 0.85rem;
    font-size: 0.85rem;
    color: #7a5c00;
}

.ats-summary {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
}

.ats-pill {
    font-size: 0.78rem;
    font-weight: 600;
    padding: 0.28rem 0.65rem;
    border-radius: 12px;
}

.ats-pill.ok {
    background: #e0f5e5;
    color: #1b7a2e;
}

.ats-pill.fail {
    background: #fde2e2;
    color: #b00020;
}

.ats-details {
    border-top: 1px solid #eee;
    padding-top: 0.75rem;
}

.ats-details summary {
    cursor: pointer;
    font-size: 0.85rem;
    color: #666;
}

.ats-details summary:hover {
    color: #333;
}

.ats-block {
    margin-top: 0.75rem;
}

.ats-block h4 {
    margin: 0.25rem 0 0.5rem;
    font-size: 0.9rem;
}

.ats-block ul {
    list-style: none;
    padding: 0;
    margin: 0;
}

.ats-block li {
    font-size: 0.85rem;
    padding: 0.15rem 0;
}

.ats-block li.ok {
    color: #1b7a2e;
}

.ats-block li.fail {
    color: #b00020;
}

.detail {
    color: #888;
    font-size: 0.8em;
}

.info {
    color: #666;
    font-size: 0.9rem;
    font-style: italic;
}

.msg.error {
    color: #b00020;
    font-size: 0.9rem;
    margin-top: 1rem;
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

@keyframes spin {
    to {
        transform: rotate(360deg);
    }
}
</style>