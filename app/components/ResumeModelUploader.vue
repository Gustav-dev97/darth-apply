<script setup lang="ts">
import { ref } from "vue";

const API_BASE = "http://127.0.0.1:8008";

const isDragging = ref(false);
const analyzing = ref(false);
const saving = ref(false);
const error = ref<string | null>(null);
const success = ref<string | null>(null);

const inferredStyle = ref<any | null>(null);
const metadata = ref<any | null>(null);
const modelName = ref("");
const modelId = ref("");
const uploadedFileName = ref("");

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
    if (!file.name.toLowerCase().endsWith(".pdf")) {
        error.value = "Apenas arquivos PDF são suportados.";
        return;
    }

    analyzing.value = true;
    error.value = null;
    success.value = null;
    inferredStyle.value = null;
    metadata.value = null;
    uploadedFileName.value = file.name;

    // Nome padrão para o modelo
    const baseName = file.name.replace(/\.pdf$/i, "").replace(/[^a-zA-Z0-9]/g, "_");
    modelId.value = baseName.slice(0, 30) || "meu_modelo";
    modelName.value = file.name.replace(/\.pdf$/i, "").slice(0, 40);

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

        // Se o LLM já sugeriu um nome, usa
        if (data.style?.name) modelName.value = data.style.name;
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        analyzing.value = false;
    }
}

async function saveModel() {
    if (!inferredStyle.value) return;
    if (!modelId.value.trim()) {
        error.value = "Defina um ID para o modelo.";
        return;
    }

    saving.value = true;
    error.value = null;
    success.value = null;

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

        success.value = `Modelo "${modelName.value}" salvo como "${modelId.value}". Recarregue a aba Currículo para vê-lo.`;
        inferredStyle.value = null;
        metadata.value = null;
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        saving.value = false;
    }
}

function cancel() {
    inferredStyle.value = null;
    metadata.value = null;
    error.value = null;
    uploadedFileName.value = "";
}
</script>

<template>
    <div class="uploader">
        <h2>Adicionar Modelo de Currículo (IA)</h2>
        <p class="hint">
            Arraste um currículo em PDF. A IA vai analisar o layout e gerar um
            modelo reutilizável. O modelo é inferido dos metadados visuais
            (fontes, alinhamento, tamanhos) — o conteúdo não é copiado.
        </p>

        <div v-if="!inferredStyle" class="drop-zone" :class="{ dragging: isDragging, analyzing }" @dragover="onDragOver"
            @dragleave="onDragLeave" @drop="onDrop">
            <div v-if="analyzing" class="analyzing">
                <div class="spinner"></div>
                <p>Analisando layout… (pode levar 30–90s)</p>
            </div>
            <div v-else>
                <p class="big">📄</p>
                <p>Arraste um PDF aqui</p>
                <p class="or">ou</p>
                <label class="file-btn">
                    Escolher arquivo
                    <input type="file" accept=".pdf" hidden @change="onFileInput" />
                </label>
            </div>
        </div>

        <p v-if="error" class="msg error">Erro: {{ error }}</p>
        <p v-if="success" class="msg success">{{ success }}</p>

        <div v-if="inferredStyle" class="result">
            <h3>Modelo inferido: {{ uploadedFileName }}</h3>

            <div class="field">
                <label>Nome do modelo</label>
                <input v-model="modelName" maxlength="40" />
            </div>

            <div class="field">
                <label>ID (usado na URL, apenas letras/números/_ )</label>
                <input v-model="modelId" maxlength="30" />
            </div>

            <details class="style-preview">
                <summary>Ver STYLE inferido (JSON)</summary>
                <pre>{{ JSON.stringify(inferredStyle, null, 2) }}</pre>
            </details>

            <details class="style-preview" v-if="metadata">
                <summary>Ver metadados extraídos do PDF</summary>
                <pre>{{ JSON.stringify(metadata, null, 2) }}</pre>
            </details>

            <div class="actions">
                <button class="btn-primary" :disabled="saving" @click="saveModel">
                    {{ saving ? "Salvando…" : "Salvar como novo modelo" }}
                </button>
                <button class="btn-ghost" @click="cancel">Cancelar</button>
            </div>
        </div>
    </div>
</template>

<style scoped>
.uploader {
    max-width: 720px;
}

.hint {
    color: #555;
    font-size: 0.9rem;
}

.drop-zone {
    border: 2px dashed #bbb;
    border-radius: 8px;
    padding: 2rem;
    text-align: center;
    transition: all 0.2s;
    background: #fafafa;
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

.field input {
    padding: 0.45rem;
    border: 1px solid #ccc;
    border-radius: 4px;
    font-family: inherit;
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
}

.actions {
    display: flex;
    gap: 0.5rem;
    margin-top: 1rem;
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

.msg.success {
    color: #1b7a2e;
}
</style>