<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
    getProfile,
    createLanguage,
    updateLanguage,
    deleteLanguage,
    type Language,
    type LanguageInput,
} from "../services/api";

const items = ref<Language[]>([]);
const loading = ref(false);
const error = ref<string | null>(null);

// Rascunho para novos idiomas (ainda não persistidos)
interface Draft extends LanguageInput {
    saving: boolean;
    error: string | null;
}
const drafts = ref<Draft[]>([]);

const LEVELS = ["Básico", "Intermediário", "Avançado", "Fluente", "Nativo", "Bilíngue"];

async function load() {
    loading.value = true;
    error.value = null;
    try {
        const profile = await getProfile();
        items.value = profile?.languages ?? [];
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        loading.value = false;
    }
}

function addDraft() {
    drafts.value.push({ name: "", level: "", details: "", saving: false, error: null });
}

function cancelDraft(i: number) {
    drafts.value.splice(i, 1);
}

async function saveDraft(i: number) {
    const d = drafts.value[i];
    if (!d.name.trim()) {
        d.error = "Informe o idioma.";
        return;
    }
    d.saving = true;
    d.error = null;
    try {
        const created = await createLanguage({
            name: d.name.trim(),
            level: d.level?.trim() || null,
            details: d.details?.trim() || null,
        });
        items.value.push(created);
        drafts.value.splice(i, 1);
    } catch (e: any) {
        d.error = e?.message ?? String(e);
    } finally {
        d.saving = false;
    }
}

async function saveField(item: Language) {
    try {
        const saved = await updateLanguage(item.id, {
            name: item.name,
            level: item.level,
            details: item.details,
        });
        Object.assign(item, saved);
    } catch (e: any) {
        error.value = e?.message ?? String(e);
        await load(); // recarrega para não deixar a UI mentindo
    }
}

async function remove(item: Language) {
    if (!confirm(`Excluir o idioma "${item.name}"?`)) return;
    try {
        await deleteLanguage(item.id);
        items.value = items.value.filter((i) => i.id !== item.id);
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    }
}

onMounted(load);
</script>

<template>
    <section class="list-pane">
        <header class="list-header">
            <h3>Idiomas</h3>
            <button class="btn-add" type="button" @click="addDraft">+ Adicionar idioma</button>
        </header>

        <p v-if="loading" class="msg">Carregando idiomas…</p>
        <p v-if="error" class="msg error">{{ error }}</p>

        <p v-if="!loading && !items.length && !drafts.length" class="empty">
            Nenhum idioma cadastrado. Ex.: Inglês — Fluente (C1); Espanhol — Intermediário.
        </p>

        <ul class="entry-list">
            <li v-for="lang in items" :key="lang.id" class="entry">
                <div class="entry-row">
                    <label class="field grow">
                        <span>Idioma</span>
                        <input v-model="lang.name" maxlength="100" @blur="saveField(lang)" />
                    </label>
                    <label class="field">
                        <span>Nível</span>
                        <input v-model="lang.level" list="lang-levels" maxlength="80" @blur="saveField(lang)" />
                        <datalist id="lang-levels">
                            <option v-for="l in LEVELS" :key="l">{{ l }}</option>
                        </datalist>
                    </label>
                    <button class="btn-remove" type="button" title="Excluir" @click="remove(lang)">✕</button>
                </div>
                <label class="field">
                    <span>Observações (opcional)</span>
                    <input v-model="lang.details" maxlength="300" placeholder="Cambridge B2, 2023 · 6 meses em Toronto"
                        @blur="saveField(lang)" />
                </label>
            </li>

            <!-- Rascunhos: ainda não persistidos -->
            <li v-for="(d, i) in drafts" :key="`draft-${i}`" class="entry draft">
                <div class="entry-row">
                    <label class="field grow">
                        <span>Idioma *</span>
                        <input v-model="d.name" maxlength="100" placeholder="Inglês" autofocus />
                    </label>
                    <label class="field">
                        <span>Nível</span>
                        <input v-model="d.level" list="lang-levels" maxlength="80" placeholder="Fluente (C1)" />
                    </label>
                    <button class="btn-remove" type="button" title="Descartar" @click="cancelDraft(i)">✕</button>
                </div>
                <label class="field">
                    <span>Observações (opcional)</span>
                    <input v-model="d.details" maxlength="300" />
                </label>
                <div class="draft-actions">
                    <button class="btn-secondary" type="button" @click="cancelDraft(i)">Cancelar</button>
                    <button class="btn-primary" type="button" :disabled="d.saving" @click="saveDraft(i)">
                        {{ d.saving ? "Salvando…" : "Adicionar" }}
                    </button>
                </div>
                <p v-if="d.error" class="msg error">{{ d.error }}</p>
            </li>
        </ul>
    </section>
</template>

<style scoped>
.list-pane {
    max-width: 720px;
    margin: 0 auto;
    padding: 1.5rem;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.list-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.list-header h3 {
    margin: 0;
    font-size: 1.05rem;
}

.btn-add {
    background: linear-gradient(135deg, #7a1fa2, #b219c9);
    color: #fff;
    border: 0;
    padding: 0.45rem 0.9rem;
    border-radius: 20px;
    font-size: 0.85rem;
    font-weight: 600;
    cursor: pointer;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
    transition: transform 0.1s;
}

.btn-add:hover {
    transform: scale(1.05);
}

.entry-list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
}

.entry {
    border: 1px solid #e5e5e5;
    border-radius: 6px;
    padding: 0.75rem;
    background: #fcfcfc;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
}

.entry.draft {
    border-color: #d9bde6;
    background: #faf3fc;
}

.entry-row {
    display: flex;
    gap: 0.5rem;
    align-items: flex-end;
}

.field {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    font-size: 0.8rem;
    color: #333;
}

.field.grow {
    flex: 1;
}

.field input {
    padding: 0.45rem;
    border: 1px solid #ccc;
    border-radius: 4px;
    font: inherit;
    font-size: 0.9rem;
    color: #222;
    background: #fff;
}

.field input:focus {
    outline: 2px solid #7a1fa2;
    border-color: transparent;
}

.btn-remove {
    background: transparent;
    border: 1px solid #ccc;
    color: #b00020;
    border-radius: 4px;
    width: 32px;
    height: 32px;
    cursor: pointer;
    font-size: 0.85rem;
}

.btn-remove:hover {
    background: #fdecee;
}

.draft-actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
    margin-top: 0.25rem;
}

.btn-primary,
.btn-secondary {
    border-radius: 4px;
    padding: 0.4rem 0.9rem;
    font-size: 0.85rem;
    cursor: pointer;
    font-weight: 600;
}

.btn-primary {
    background: #1f1f1f;
    color: #fff;
    border: 0;
}

.btn-primary:disabled {
    opacity: 0.6;
    cursor: wait;
}

.btn-secondary {
    background: transparent;
    color: #333;
    border: 1px solid #ccc;
}

.msg {
    font-size: 0.85rem;
    margin: 0;
}

.msg.error {
    color: #b00020;
}

.empty {
    color: #888;
    font-size: 0.85rem;
}
</style>