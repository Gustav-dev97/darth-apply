<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
    getProfile,
    createAward,
    updateAward,
    deleteAward,
    type Award,
    type AwardInput,
} from "../services/api";

const items = ref<Award[]>([]);
const loading = ref(false);
const error = ref<string | null>(null);

interface Draft extends AwardInput {
    saving: boolean;
    error: string | null;
}
const drafts = ref<Draft[]>([]);

async function load() {
    loading.value = true;
    error.value = null;
    try {
        const profile = await getProfile();
        items.value = profile?.awards ?? [];
    } catch (e: any) {
        error.value = e?.message ?? String(e);
    } finally {
        loading.value = false;
    }
}

function addDraft() {
    drafts.value.push({ title: "", issuer: "", date: "", description: "", saving: false, error: null });
}

function cancelDraft(i: number) {
    drafts.value.splice(i, 1);
}

async function saveDraft(i: number) {
    const d = drafts.value[i];
    if (!d.title.trim()) {
        d.error = "Informe o prêmio ou reconhecimento.";
        return;
    }
    d.saving = true;
    d.error = null;
    try {
        const created = await createAward({
            title: d.title.trim(),
            issuer: d.issuer?.trim() || null,
            date: d.date?.trim() || null,
            description: d.description?.trim() || null,
        });
        items.value.push(created);
        drafts.value.splice(i, 1);
    } catch (e: any) {
        d.error = e?.message ?? String(e);
    } finally {
        d.saving = false;
    }
}

async function saveField(item: Award) {
    try {
        const saved = await updateAward(item.id, {
            title: item.title,
            issuer: item.issuer,
            date: item.date,
            description: item.description,
        });
        Object.assign(item, saved);
    } catch (e: any) {
        error.value = e?.message ?? String(e);
        await load();
    }
}

async function remove(item: Award) {
    if (!confirm(`Excluir "${item.title}"?`)) return;
    try {
        await deleteAward(item.id);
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
            <h3>Reconhecimentos e prêmios</h3>
            <button class="btn-add" type="button" @click="addDraft">+ Adicionar prêmio</button>
        </header>

        <p v-if="loading" class="msg">Carregando prêmios…</p>
        <p v-if="error" class="msg error">{{ error }}</p>

        <p v-if="!loading && !items.length && !drafts.length" class="empty">
            Nenhum prêmio cadastrado. Ex.: “1º lugar — Hackathon X (Google, 2023)”.
        </p>

        <ul class="entry-list">
            <li v-for="a in items" :key="a.id" class="entry">
                <div class="entry-row">
                    <label class="field grow">
                        <span>Prêmio / reconhecimento</span>
                        <input v-model="a.title" maxlength="200" @blur="saveField(a)" />
                    </label>
                    <label class="field">
                        <span>Data</span>
                        <input v-model="a.date" maxlength="60" placeholder="2023" @blur="saveField(a)" />
                    </label>
                    <button class="btn-remove" type="button" title="Excluir" @click="remove(a)">✕</button>
                </div>
                <label class="field">
                    <span>Quem concedeu</span>
                    <input v-model="a.issuer" maxlength="200" placeholder="Google · SENAI · IEEE"
                        @blur="saveField(a)" />
                </label>
                <label class="field">
                    <span>Descrição (opcional)</span>
                    <textarea v-model="a.description" rows="2" @blur="saveField(a)"></textarea>
                </label>
            </li>

            <li v-for="(d, i) in drafts" :key="`draft-${i}`" class="entry draft">
                <div class="entry-row">
                    <label class="field grow">
                        <span>Prêmio / reconhecimento *</span>
                        <input v-model="d.title" maxlength="200" placeholder="1º lugar — Hackathon X" autofocus />
                    </label>
                    <label class="field">
                        <span>Data</span>
                        <input v-model="d.date" maxlength="60" placeholder="2023" />
                    </label>
                    <button class="btn-remove" type="button" title="Descartar" @click="cancelDraft(i)">✕</button>
                </div>
                <label class="field">
                    <span>Quem concedeu</span>
                    <input v-model="d.issuer" maxlength="200" />
                </label>
                <label class="field">
                    <span>Descrição (opcional)</span>
                    <textarea v-model="d.description" rows="2"></textarea>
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
/* Mesmo CSS do LanguagesList.vue, + textarea: */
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

.field input,
.field textarea {
    padding: 0.45rem;
    border: 1px solid #ccc;
    border-radius: 4px;
    font: inherit;
    font-size: 0.9rem;
    color: #222;
    background: #fff;
}

.field textarea {
    resize: vertical;
}

.field input:focus,
.field textarea:focus {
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