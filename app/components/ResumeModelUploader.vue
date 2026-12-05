<script setup lang="ts">
import { computed, ref } from "vue";
import ResumePreviewModal from "./ResumePreviewModal.vue";
import StyleEditorModal from "./StyleEditorModal.vue";

const emit = defineEmits<{
    saved: [];
    cancel: [];
}>();

const API_BASE = "http://127.0.0.1:8008";

const isDragging = ref(false);
const analyzing = ref(false);
const saving = ref(false);
const error = ref<string | null>(null);

const inferredStyle = ref<any | null>(null);
const metadata = ref<any | null>(null);
const previewId = ref<string | null>(null);
const previewTimestamp = ref(Date.now());
const showPreviewModal = ref(false);
const showEditor = ref(false);
const modelName = ref("");
const modelId = ref("");
const uploadedFileName = ref("");

const thumbUrl = computed(() => {
    if (!previewId.value) return "";
    return `${API_BASE}/api/resume/preview/${previewId.value}/thumbnail?t=${previewTimestamp.value}`;
});

function onDragOver(e: DragEvent) {
    e.preventDefault();
    isDragging.value = true;
}
function onDragLeave(e: DragEvent) {
    e.preventDefault();
    isDragging.value = false;
}

async function onDrop(e: DragEvent) {
    e.preventDefault();
    isDragging.value = false;
    const files = e.dataTransfer?.files;
    if (!files || files.length === 0) return;
    await analyzeFile(files[0]);
}

async function onFileInput(e: Event) {
    const input = e.target as HTMLInputElement;
    if (!input.files || input.files.length === 0) return;
    await analyzeFile(input.files[0]);
}

async function analyzeFile(file: File) {
    if (!file.name.toLowerCase().match(/\.(pdf|docx)$/)) {
        error.value = "Apenas arquivos PDF ou DOCX são suportados.";
        return;
    }

    analyzing.value = true;
    error.value = null;
    inferredStyle.value = null;
    metadata.value = null;
    previewId.value = null;
    uploadedFileName.value = file.name;

    const baseName = file.name
        .replace(/\.(pdf|docx)$/i, "")
        .replace(/[^a-zA-Z0-9]/g, "_");
    modelId.value = baseName.slice(0, 30) || "meu_modelo";
    modelName.value = file.name.replace(/\.(pdf|docx)$/i, "").slice(0, 40);

    try {
        const formData = new FormData();
        formData.append("file", file);

        const res = await fetch(`${API_BASE}/api/resume/analyze-style`, {
            method: "POST",
            body: formData,
        });

        if (!res.ok) {
            const detail = await res.text();
            throw new Error(`Falha na análise (${res.status}): ${detail}`);
        }

        const data = await res.json();
        inferredStyle.value = data.style;
        metadata.value = data.metadata;
        previewId.value = data.preview_id || null;
        previewTimestamp.value = Date.now();

        if (data.style?.name) modelName.value = data.style.name;
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        analyzing.value = false;
    }
}

function onEditorSaved(style: any, _note: string) {
    inferredStyle.value = style;
    showEditor.value = false;
}

async function saveModel() {
    if (!inferredStyle.value) return;
    if (!modelId.value.trim()) {
        error.value = "Defina um ID para o modelo.";
        return;
    }

    saving.value = true;
    error.value = null;

    try {
        const body = {
            style: { ...inferredStyle.value, name: modelName.value || modelId.value },
            model_id: modelId.value.trim(),
        };

        const res = await fetch(`${API_BASE}/api/resume/save-style`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });

        if (!res.ok) {
            const detail = await res.text();
            throw new Error(`Falha ao salvar (${res.status}): ${detail}`);
        }

        emit("saved");
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <div class="uploader">
        <div class="uploader-header">
            <h3>Adicionar modelo com IA</h3>
            <button class="btn-close" :disabled="analyzing || saving" title="Cancelar" @click="emit('cancel')">
                ✕
            </button>
        </div>

        <p class="hint">
            Arraste um currículo em PDF ou DOCX. A IA analisa o layout e gera um
            modelo reutilizável. O conteúdo não é copiado — só a estrutura visual.
        </p>

        <div v-if="!inferredStyle" class="drop-zone" :class="{ dragging: isDragging, analyzing }" @dragover="onDragOver"
            @dragleave="onDragLeave" @drop="onDrop">
            <div v-if="analyzing" class="analyzing">
                <div class="spinner"></div>
                <p>Analisando layout… (pode levar 30–90s)</p>
            </div>
            <div v-else>
                <p class="big">📄</p>
                <p>Arraste um PDF ou DOCX aqui</p>
                <p class="or">ou</p>
                <label class="file-btn">
                    Escolher arquivo
                    <input type="file" accept=".pdf,.docx" hidden @change="onFileInput" />
                </label>
            </div>
        </div>

        <p v-if="error" class="msg error">Erro: {{ error }}</p>

        <div v-if="inferredStyle" class="result">
            <div class="result-top">
                <div class="preview-column">
                    <label>Prévia</label>
                    <div v-if="previewId" class="preview-thumb" role="button" tabindex="0"
                        @click="showPreviewModal = true" @keydown.enter="showPreviewModal = true">
                        <img :src="thumbUrl" alt="Prévia do currículo" />
                        <div class="preview-overlay">🔍 Ver ampliado</div>
                    </div>
                    <div v-else class="preview-empty">
                        <p>Prévia indisponível</p>
                        <p class="small">Preencha o perfil para ver o currículo.</p>
                    </div>
                </div>

                <div class="form-column">
                    <h3 class="form-title">Modelo inferido: {{ uploadedFileName }}</h3>

                    <div class="field">
                        <label>Nome do modelo</label>
                        <input v-model="modelName" maxlength="40" />
                    </div>

                    <div class="field">
                        <label>ID (usado na URL, apenas letras/números/_ )</label>
                        <input v-model="modelId" maxlength="30" />
                    </div>
                </div>
            </div>

            <details class="style-preview">
                <summary>Ver STYLE inferido (JSON)</summary>
                <pre>{{ JSON.stringify(inferredStyle, null, 2) }}</pre>
            </details>

            <details class="style-preview" v-if="metadata">
                <summary>Ver metadados extraídos do arquivo</summary>
                <pre>{{ JSON.stringify(metadata, null, 2) }}</pre>
            </details>

            <div class="actions">
                <button class="btn-secondary" :disabled="saving" @click="showEditor = true">
                    Ajustar modelo
                </button>
                <button class="btn-primary" :disabled="saving" @click="saveModel">
                    {{ saving ? "Salvando…" : "Salvar como novo modelo" }}
                </button>
                <button class="btn-ghost" @click="emit('cancel')">Cancelar</button>
            </div>
        </div>

        <ResumePreviewModal v-if="showPreviewModal && previewId" :preview-key="previewId" title="Prévia do modelo"
            @close="showPreviewModal = false" />

        <StyleEditorModal v-if="showEditor && inferredStyle" :initial-style="inferredStyle"
            title="Ajustar modelo antes de salvar" @save="onEditorSaved" @cancel="showEditor = false" />
    </div>
</template>

<style scoped>
.uploader {
    background: #fafafa;
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    padding: 1rem;
    margin-bottom: 1rem;
    max-width: 780px;
}

.uploader-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.5rem;
}

.uploader-header h3 {
    margin: 0;
    font-size: 1.05rem;
}

.btn-close {
    background: transparent;
    border: 0;
    font-size: 1.1rem;
    cursor: pointer;
    color: #666;
    padding: 0.2rem 0.5rem;
    border-radius: 4px;
    transition: all 0.15s;
}

.btn-close:hover:not(:disabled) {
    background: #f0f0f0;
    color: #b00020;
}

.btn-close:disabled {
    opacity: 0.4;
    cursor: not-allowed;
}

.hint {
    color: #555;
    font-size: 0.9rem;
    margin: 0.25rem 0 0.75rem;
}

.drop-zone {
    border: 2px dashed #bbb;
    border-radius: 8px;
    padding: 2rem;
    text-align: center;
    transition: all 0.2s;
    background: #fff;
}

.drop-zone.dragging {
    border-color: #7a1fa2;
    background: #f5ebfa;
}

.drop-zone .big {
    font-size: 2.5rem;
    margin: 0;
}

.drop-zone .or {
    color: #999;
    margin: 0.5rem 0;
}

.file-btn {
    display: inline-block;
    background: #7a1fa2;
    color: #fff;
    padding: 0.5rem 1rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.95rem;
}

.file-btn:hover {
    background: #5f1780;
}

.analyzing {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.75rem;
}

.spinner {
    width: 32px;
    height: 32px;
    border: 3px solid #e0e0e0;
    border-top-color: #7a1fa2;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
}

@keyframes spin {
    to {
        transform: rotate(360deg);
    }
}

.result-top {
    display: grid;
    grid-template-columns: 220px 1fr;
    gap: 1.25rem;
    margin: 0.75rem 0 1rem;
}

@media (max-width: 640px) {
    .result-top {
        grid-template-columns: 1fr;
    }
}

.preview-column label,
.form-column .field label {
    display: block;
    font-size: 0.8rem;
    font-weight: 600;
    color: #555;
    margin-bottom: 0.4rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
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

.preview-empty {
    border: 1px dashed #ccc;
    border-radius: 6px;
    padding: 2rem 1rem;
    text-align: center;
    background: #fff;
    color: #999;
    font-size: 0.85rem;
}

.preview-empty .small {
    font-size: 0.75rem;
    margin-top: 0.25rem;
}

.form-column {
    display: flex;
    flex-direction: column;
}

.form-title {
    margin: 0 0 0.75rem;
    font-size: 0.95rem;
}

.field {
    display: flex;
    flex-direction: column;
    margin-bottom: 0.75rem;
}

.field label {
    font-size: 0.8rem;
    font-weight: 600;
    color: #555;
    margin-bottom: 0.25rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.field input {
    padding: 0.45rem;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-family: inherit;
    font-size: 0.9rem;
}

.style-preview {
    background: #fff;
    border: 1px solid #e0e0e0;
    border-radius: 6px;
    padding: 0.5rem 1rem;
    margin: 0.5rem 0;
}

.style-preview summary {
    cursor: pointer;
    font-weight: 600;
    font-size: 0.9rem;
}

.style-preview pre {
    background: #f5f5f5;
    padding: 0.75rem;
    border-radius: 4px;
    font-size: 0.8rem;
    overflow-x: auto;
    margin: 0.5rem 0 0;
    max-height: 300px;
    overflow-y: auto;
}

.actions {
    display: flex;
    gap: 0.5rem;
    margin-top: 1rem;
    flex-wrap: wrap;
}

.btn-primary {
    background: #7a1fa2;
    color: #fff;
    border: 0;
    padding: 0.6rem 1.2rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 1rem;
}

.btn-primary:hover:not(:disabled) {
    background: #5f1780;
}

.btn-primary:disabled {
    opacity: 0.6;
    cursor: wait;
}

.btn-secondary {
    background: transparent;
    color: #7a1fa2;
    border: 1px solid #7a1fa2;
    padding: 0.6rem 1.1rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.95rem;
    font-weight: 600;
}

.btn-secondary:hover:not(:disabled) {
    background: #7a1fa2;
    color: #fff;
}

.btn-secondary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
}

.btn-ghost {
    background: transparent;
    color: #333;
    border: 1px solid #ccc;
    padding: 0.6rem 1rem;
    border-radius: 4px;
    cursor: pointer;
}

.msg {
    margin-top: 0.75rem;
    font-size: 0.9rem;
}

.msg.error {
    color: #b00020;
}
</style>