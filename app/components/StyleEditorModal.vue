<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import ResumePreviewModal from "./ResumePreviewModal.vue";

const props = defineProps<{
  initialStyle: any;
  title?: string;
  initialNote?: string;
}>();

const emit = defineEmits<{
  save: [style: any, note: string];
  cancel: [];
}>();

const API_BASE = "http://127.0.0.1:8008";

const draft = reactive(JSON.parse(JSON.stringify(props.initialStyle)));

const font = ref(draft.font || "Arial");
const alignment = ref<"keep" | "center_name" | "all_left">("keep");
const nameLine = ref(Boolean(draft.layout?.name?.line));
const sectionLine = ref(Boolean(draft.layout?.heading?.line_below));
const sections = ref<any[]>(draft.layout?.sections ? [...draft.layout.sections] : []);
const note = ref(props.initialNote || "");

const previewId = ref<string | null>(null);
const previewTimestamp = ref(Date.now());
const previewLoading = ref(false);
const previewError = ref<string | null>(null);
const showPreviewModal = ref(false);

const applyingPreference = ref(false);
const preferenceError = ref<string | null>(null);
const preferenceChanges = ref<string[] | null>(null);

const thumbUrl = computed(() => {
  if (!previewId.value) return "";
  return `${API_BASE}/api/resume/preview/${previewId.value}/thumbnail?t=${previewTimestamp.value}`;
});

function getByPath(obj: any, path: string[]): any {
  return path.reduce((acc, key) => (acc == null ? acc : acc[key]), obj);
}
function setByPath(obj: any, path: string[], value: any): void {
  if (path.length === 1) {
    obj[path[0]] = value;
    return;
  }
  const parent = getByPath(obj, path.slice(0, -1));
  if (parent != null) parent[path[path.length - 1]] = value;
}

interface SizeItem {
  label: string;
  path: string[];
  value: number;
}

const sizeItems = computed<SizeItem[]>(() => {
  const items: SizeItem[] = [];
  const d = draft.layout;
  if (!d) return items;
  if (d.name?.size) items.push({ label: "Nome", path: ["layout", "name", "size"], value: d.name.size });
  if (d.contact?.size) items.push({ label: "Contato", path: ["layout", "contact", "size"], value: d.contact.size });
  if (d.headline?.size) items.push({ label: "Headline (objetivo)", path: ["layout", "headline", "size"], value: d.headline.size });
  if (d.heading?.size) items.push({ label: "Títulos de seção", path: ["layout", "heading", "size"], value: d.heading.size });
  if (d.heading?.space_before != null) {
    items.push({ label: "Espaço antes da seção", path: ["layout", "heading", "space_before"], value: d.heading.space_before });
  }
  if (d.heading?.space_after != null) {
    items.push({ label: "Espaço depois do título", path: ["layout", "heading", "space_after"], value: d.heading.space_after });
  }
  sections.value.forEach((s: any, i: number) => {
    if (s.body?.size) {
      items.push({
        label: `Corpo · ${s.title || `seção ${i + 1}`}`,
        path: ["layout", "sections", String(i), "body", "size"],
        value: s.body.size,
      });
    }
    if (s.body?.pitch) {
      items.push({
        label: `Linha · ${s.title || `seção ${i + 1}`}`,
        path: ["layout", "sections", String(i), "body", "pitch"],
        value: s.body.pitch,
      });
    }
  });
  return items;
});

function adjustSize(item: SizeItem, delta: number) {
  const current = getByPath(draft, item.path);
  const value = Math.round((current + delta) * 10) / 10;
  if (value >= 4 && value <= 60) {
    setByPath(draft, item.path, value);
    refreshPreview();
  }
}

interface TextStyleItem {
  label: string;
  path: string[];
}

const textStyleItems = computed<TextStyleItem[]>(() => {
  const items: TextStyleItem[] = [];
  const d = draft.layout;
  if (!d) return items;
  if (d.name) items.push({ label: "Nome", path: ["layout", "name"] });
  if (d.contact) items.push({ label: "Contato", path: ["layout", "contact"] });
  if (d.headline) items.push({ label: "Headline", path: ["layout", "headline"] });
  if (d.heading) items.push({ label: "Títulos de seção", path: ["layout", "heading"] });
  sections.value.forEach((s: any, i: number) => {
    if (s.body) {
      items.push({
        label: `Corpo · ${s.title || `seção ${i + 1}`}`,
        path: ["layout", "sections", String(i), "body"],
      });
    }
  });
  return items;
});

function toggleStyle(path: string[], prop: "bold" | "italic" | "underline") {
  const obj = getByPath(draft, path);
  if (!obj) return;
  obj[prop] = !obj[prop];
  refreshPreview();
}

function hasStyle(path: string[], prop: "bold" | "italic" | "underline"): boolean {
  const obj = getByPath(draft, path);
  return Boolean(obj && obj[prop]);
}

function moveSection(index: number, delta: number) {
  const newIndex = index + delta;
  if (newIndex < 0 || newIndex >= sections.value.length) return;
  const arr = [...sections.value];
  const [item] = arr.splice(index, 1);
  arr.splice(newIndex, 0, item);
  sections.value = arr;
  draft.layout.sections = arr;
  refreshPreview();
}

function buildFinalStyle(): any {
  const style = JSON.parse(JSON.stringify(draft));

  if (font.value.trim()) {
    const walkFont = (obj: any) => {
      if (!obj || typeof obj !== "object") return;
      if (typeof obj.font === "string" && obj.font) obj.font = font.value.trim();
      for (const v of Object.values(obj)) if (v && typeof v === "object") walkFont(v);
    };
    walkFont(style.layout);
    style.font = font.value.trim();
  }

  if (alignment.value === "all_left") {
    if (style.layout.name) style.layout.name.align = "left";
    if (style.layout.heading) style.layout.heading.align = "left";
  } else if (alignment.value === "center_name") {
    if (style.layout.name) style.layout.name.align = "center";
    if (style.layout.heading) style.layout.heading.align = "left";
  }

  if (style.layout.name) {
    if (nameLine.value && !style.layout.name.line) {
      style.layout.name.line = { color: "#000000", width: 0.5, length: 100 };
    } else if (!nameLine.value) {
      style.layout.name.line = null;
    }
  }
  if (style.layout.heading) {
    if (sectionLine.value && !style.layout.heading.line_below) {
      style.layout.heading.line_below = { color: "#000000", width: 0.5, length: 100 };
    } else if (!sectionLine.value) {
      style.layout.heading.line_below = null;
    }
  }

  style.layout.sections = JSON.parse(JSON.stringify(sections.value));
  return style;
}

async function refreshPreview() {
  previewLoading.value = true;
  previewError.value = null;
  try {
    const res = await fetch(`${API_BASE}/api/resume/preview-style`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: buildFinalStyle() }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    previewId.value = data.preview_id;
    previewTimestamp.value = Date.now();
  } catch (e: any) {
    previewError.value = e?.message ?? String(e);
  } finally {
    previewLoading.value = false;
  }
}

function diffStyles(before: any, after: any): string[] {
  const changes: string[] = [];
  const walk = (a: any, b: any, path: string) => {
    if (a === b) return;
    if (typeof a === "object" && typeof b === "object" && a && b) {
      const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
      for (const k of keys) walk(a[k], b[k], path ? `${path}.${k}` : k);
    } else if (typeof a === "number" && typeof b === "number") {
      if (Math.abs(a - b) > 0.01) changes.push(`${path}: ${a} → ${b}`);
    } else if (a !== b && (typeof a === "string" || typeof b === "string" || typeof a === "boolean" || typeof b === "boolean")) {
      changes.push(`${path}: ${a ?? "—"} → ${b ?? "—"}`);
    }
  };
  walk(before, after, "");
  return changes.slice(0, 15);
}

async function applyPreference() {
  if (!note.value.trim()) return;
  applyingPreference.value = true;
  preferenceError.value = null;
  preferenceChanges.value = null;

  const before = buildFinalStyle();

  try {
    const res = await fetch(`${API_BASE}/api/resume/apply-preference`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: before, note: note.value.trim() }),
    });
    if (!res.ok) {
      const detail = await res.text();
      throw new Error(detail);
    }
    const data = await res.json();
    const newStyle = data.style;

    Object.assign(draft, newStyle);
    if (newStyle.font) font.value = newStyle.font;
    nameLine.value = Boolean(newStyle.layout?.name?.line);
    sectionLine.value = Boolean(newStyle.layout?.heading?.line_below);
    if (Array.isArray(newStyle.layout?.sections)) {
      sections.value = [...newStyle.layout.sections];
    }

    preferenceChanges.value = diffStyles(before, newStyle);

    if (data.preview_id) {
      previewId.value = data.preview_id;
      previewTimestamp.value = Date.now();
    } else {
      await refreshPreview();
    }
  } catch (e: any) {
    preferenceError.value = e?.message ?? String(e);
  } finally {
    applyingPreference.value = false;
  }
}

function save() {
  emit("save", buildFinalStyle(), note.value);
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && !applyingPreference.value && !showPreviewModal.value) emit("cancel");
}

onMounted(() => {
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", onKeydown);
  refreshPreview();
});

onUnmounted(() => {
  document.body.style.overflow = "";
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="modal-backdrop" @click.self="!applyingPreference && emit('cancel')">
    <div class="modal">
      <header class="modal-header">
        <h3>{{ title || "Editar modelo" }}</h3>
        <button class="btn-close" :disabled="applyingPreference" @click="emit('cancel')">✕</button>
      </header>

      <div class="modal-body">
        <div class="form-column">
          <section class="form-group ai-group">
            <h4>✨ Preferência com IA</h4>
            <textarea
              v-model="note"
              rows="3"
              placeholder="Ex.: Fonte Georgia, sem linha sob o nome, título em negrito, mais espaçamento"
            ></textarea>
            <div class="ai-actions">
              <button class="btn-ai" :disabled="applyingPreference || !note.trim()" @click="applyPreference">
                <span v-if="applyingPreference" class="spinner-small-inline"></span>
                {{ applyingPreference ? "Aplicando…" : "Aplicar com IA" }}
              </button>
            </div>
            <p v-if="preferenceError" class="error">{{ preferenceError }}</p>
            <div v-if="preferenceChanges && preferenceChanges.length" class="changes-box">
              <p class="changes-title">A IA aplicou {{ preferenceChanges.length }} mudança(s):</p>
              <ul>
                <li v-for="(c, i) in preferenceChanges" :key="i">{{ c }}</li>
              </ul>
            </div>
            <p v-else-if="preferenceChanges && preferenceChanges.length === 0" class="success">
              Nenhuma mudança detectada. Tente uma instrução mais específica.
            </p>
          </section>

          <section class="form-group">
            <h4>Fonte</h4>
            <input
              v-model="font"
              list="style-editor-fonts"
              placeholder="Arial"
              @change="refreshPreview"
            />
            <datalist id="style-editor-fonts">
              <option>Arial</option>
              <option>Calibri</option>
              <option>Helvetica</option>
              <option>Lucida Sans</option>
              <option>Georgia</option>
              <option>Times New Roman</option>
              <option>Verdana</option>
              <option>Cambria</option>
              <option>Garamond</option>
            </datalist>
            <p class="helper">Substitui a fonte em todo o currículo.</p>
          </section>

          <section class="form-group">
            <h4>Estilos de texto</h4>
            <div v-for="item in textStyleItems" :key="item.path.join('.')" class="style-row">
              <span class="style-label">{{ item.label }}</span>
              <div class="style-toggles">
                <button
                  :class="['toggle-btn', { active: hasStyle(item.path, 'bold') }]"
                  title="Negrito"
                  @click="toggleStyle(item.path, 'bold')"
                >B</button>
                <button
                  :class="['toggle-btn italic', { active: hasStyle(item.path, 'italic') }]"
                  title="Itálico"
                  @click="toggleStyle(item.path, 'italic')"
                >I</button>
                <button
                  :class="['toggle-btn underline', { active: hasStyle(item.path, 'underline') }]"
                  title="Sublinhado"
                  @click="toggleStyle(item.path, 'underline')"
                >U</button>
              </div>
            </div>
          </section>

          <section class="form-group">
            <h4>Alinhamento</h4>
            <label class="radio-option">
              <input type="radio" value="keep" v-model="alignment" @change="refreshPreview" />
              Manter do original
            </label>
            <label class="radio-option">
              <input type="radio" value="center_name" v-model="alignment" @change="refreshPreview" />
              Nome centralizado, resto à esquerda
            </label>
            <label class="radio-option">
              <input type="radio" value="all_left" v-model="alignment" @change="refreshPreview" />
              Tudo à esquerda
            </label>
          </section>

          <section class="form-group">
            <h4>Linhas decorativas</h4>
            <label class="checkbox-option">
              <input type="checkbox" v-model="nameLine" @change="refreshPreview" />
              Linha abaixo do nome
            </label>
            <label class="checkbox-option">
              <input type="checkbox" v-model="sectionLine" @change="refreshPreview" />
              Linha abaixo dos títulos de seção
            </label>
          </section>

          <section v-if="sizeItems.length" class="form-group">
            <h4>Tamanhos individuais (pt)</h4>
            <div v-for="item in sizeItems" :key="item.path.join('.')" class="size-row">
              <span class="size-label">{{ item.label }}</span>
              <div class="size-control">
                <button class="size-btn" @click="adjustSize(item, -1)">−</button>
                <input
                  class="size-input"
                  type="number"
                  :value="getByPath(draft, item.path)"
                  step="0.5"
                  min="4"
                  max="60"
                  @change="(e: any) => { setByPath(draft, item.path, parseFloat(e.target.value) || 0); refreshPreview(); }"
                />
                <button class="size-btn" @click="adjustSize(item, +1)">+</button>
              </div>
            </div>
          </section>

          <section v-if="sections.length" class="form-group">
            <h4>Ordem das seções</h4>
            <ul class="section-list">
              <li v-for="(s, i) in sections" :key="i" class="section-row">
                <span class="drag-handle">≡</span>
                <span class="section-title">{{ s.title }}</span>
                <div class="move-buttons">
                  <button :disabled="i === 0" title="Subir" @click="moveSection(i, -1)">↑</button>
                  <button :disabled="i === sections.length - 1" title="Descer" @click="moveSection(i, +1)">↓</button>
                </div>
              </li>
            </ul>
          </section>
        </div>

        <aside class="preview-column">
          <h4>Prévia</h4>
          <div class="preview-wrapper">
            <div v-if="previewLoading" class="preview-loading">
              <div class="spinner"></div>
              <p>Gerando prévia…</p>
            </div>
            <div
              v-else-if="previewId"
              class="preview-thumb"
              role="button"
              tabindex="0"
              @click="showPreviewModal = true"
              @keydown.enter="showPreviewModal = true"
            >
              <img :src="thumbUrl" alt="Prévia do modelo" />
              <div class="preview-overlay">🔍 Ver todas as páginas</div>
            </div>
            <p v-else-if="previewError" class="preview-error">{{ previewError }}</p>
            <p v-else class="preview-empty">Prévia indisponível</p>
          </div>
        </aside>
      </div>

      <footer class="modal-footer">
        <button class="btn-cancel" :disabled="applyingPreference" @click="emit('cancel')">Cancelar</button>
        <button class="btn-save" :disabled="applyingPreference" @click="save">Salvar</button>
      </footer>
    </div>

    <ResumePreviewModal
      v-if="showPreviewModal && previewId"
      :preview-key="previewId"
      title="Prévia do modelo"
      @close="showPreviewModal = false"
    />
  </div>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem;
  animation: fadeIn 0.15s ease;
}
@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
.modal {
  background: #fff;
  border-radius: 10px;
  width: 100%;
  max-width: 1180px;
  max-height: 94vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.35);
}
.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.85rem 1.25rem;
  border-bottom: 1px solid #e0e0e0;
  background: #fafafa;
}
.modal-header h3 {
  margin: 0;
  font-size: 1.05rem;
}
.btn-close {
  background: transparent;
  border: 0;
  cursor: pointer;
  font-size: 1.15rem;
  color: #666;
  padding: 0.2rem 0.6rem;
  border-radius: 4px;
}
.btn-close:hover:not(:disabled) {
  background: #f0f0f0;
  color: #b00020;
}
.btn-close:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  display: grid;
  grid-template-columns: 1fr 460px;
  gap: 1.25rem;
  padding: 1.25rem;
}
@media (max-width: 1000px) {
  .modal-body {
    grid-template-columns: 1fr;
  }
}

.form-column {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  min-width: 0;
}
.form-group {
  border: 1px solid #eee;
  border-radius: 6px;
  padding: 0.75rem 0.9rem;
  background: #fcfcfc;
}
.form-group h4 {
  margin: 0 0 0.55rem;
  font-size: 0.82rem;
  font-weight: 700;
  color: #333;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.form-group input[type="text"],
.form-group input:not([type]),
.form-group textarea {
  width: 100%;
  padding: 0.45rem;
  border: 1px solid #ccc;
  border-radius: 4px;
  font-family: inherit;
  font-size: 0.9rem;
  box-sizing: border-box;
}
.helper {
  font-size: 0.75rem;
  color: #888;
  margin: 0.35rem 0 0;
  line-height: 1.35;
}
.radio-option,
.checkbox-option {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.88rem;
  padding: 0.2rem 0;
  cursor: pointer;
}

.ai-group {
  background: linear-gradient(135deg, #faf3fc, #fff);
  border-color: #d9bde6;
}
.ai-actions {
  margin-top: 0.5rem;
  display: flex;
  justify-content: flex-end;
}
.btn-ai {
  background: linear-gradient(135deg, #7a1fa2, #b219c9);
  color: #fff;
  border: 0;
  padding: 0.55rem 1rem;
  border-radius: 6px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}
.btn-ai:hover:not(:disabled) {
  background: linear-gradient(135deg, #5f1780, #9018a8);
}
.btn-ai:disabled {
  opacity: 0.6;
  cursor: wait;
}
.spinner-small-inline {
  width: 12px;
  height: 12px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
.error {
  color: #b00020;
  font-size: 0.82rem;
  margin: 0.5rem 0 0;
}
.success {
  color: #1b7a2e;
  font-size: 0.82rem;
  margin: 0.5rem 0 0;
}
.changes-box {
  margin-top: 0.6rem;
  background: #f0f8f1;
  border: 1px solid #b8e0c4;
  border-radius: 4px;
  padding: 0.5rem 0.75rem;
}
.changes-title {
  margin: 0 0 0.35rem;
  font-size: 0.82rem;
  font-weight: 600;
  color: #1b7a2e;
}
.changes-box ul {
  margin: 0;
  padding-left: 1rem;
  font-size: 0.78rem;
  color: #333;
  font-family: ui-monospace, Consolas, monospace;
  max-height: 140px;
  overflow-y: auto;
}
.changes-box li {
  padding: 0.1rem 0;
  word-break: break-word;
}

.style-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.35rem 0;
  border-bottom: 1px dashed #eee;
}
.style-row:last-child {
  border-bottom: 0;
}
.style-label {
  font-size: 0.82rem;
  color: #333;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.style-toggles {
  display: flex;
  gap: 0.25rem;
  flex-shrink: 0;
}
.toggle-btn {
  width: 28px;
  height: 28px;
  border: 1px solid #ddd;
  background: #fff;
  border-radius: 4px;
  cursor: pointer;
  font-weight: 700;
  font-size: 0.85rem;
  color: #666;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}
.toggle-btn.italic {
  font-style: italic;
}
.toggle-btn.underline {
  text-decoration: underline;
}
.toggle-btn:hover {
  border-color: #b894cc;
  background: #f7effa;
}
.toggle-btn.active {
  background: #7a1fa2;
  border-color: #7a1fa2;
  color: #fff;
}

.size-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.35rem 0;
  border-bottom: 1px dashed #eee;
}
.size-row:last-child {
  border-bottom: 0;
}
.size-label {
  font-size: 0.82rem;
  color: #333;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.size-control {
  display: flex;
  align-items: center;
  gap: 0.2rem;
  flex-shrink: 0;
}
.size-btn {
  background: #f0f0f0;
  border: 1px solid #ddd;
  width: 24px;
  height: 24px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 1rem;
  line-height: 1;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}
.size-btn:hover {
  background: #e5d5ed;
  border-color: #b894cc;
}
.size-input {
  width: 60px;
  padding: 0.25rem 0.35rem;
  border: 1px solid #ccc;
  border-radius: 4px;
  font-size: 0.85rem;
  text-align: center;
  font-family: inherit;
}

.section-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.section-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.4rem 0.5rem;
  border: 1px solid #e5e5e5;
  border-radius: 4px;
  background: #fff;
  margin-bottom: 0.3rem;
}
.drag-handle {
  color: #bbb;
  font-size: 0.9rem;
}
.section-title {
  flex: 1;
  font-size: 0.85rem;
  color: #333;
}
.move-buttons {
  display: flex;
  gap: 0.2rem;
}
.move-buttons button {
  background: #f0f0f0;
  border: 1px solid #ddd;
  border-radius: 3px;
  width: 22px;
  height: 22px;
  font-size: 0.75rem;
  cursor: pointer;
  padding: 0;
  line-height: 1;
}
.move-buttons button:hover:not(:disabled) {
  background: #e5d5ed;
  border-color: #b894cc;
}
.move-buttons button:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.preview-column {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.preview-column h4 {
  margin: 0 0 0.5rem;
  font-size: 0.82rem;
  font-weight: 700;
  color: #333;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.preview-wrapper {
  border: 1px solid #e0e0e0;
  border-radius: 6px;
  background: #fafafa;
  padding: 0.5rem;
  min-height: 400px;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  position: sticky;
  top: 0;
  max-height: calc(94vh - 140px);
  overflow-y: auto;
}

.preview-thumb {
  position: relative;
  cursor: zoom-in;
  border-radius: 6px;
  overflow: hidden;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
  width: 100%;
  max-width: 440px;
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

.preview-loading,
.preview-empty {
  text-align: center;
  color: #888;
  font-size: 0.85rem;
  padding: 1rem;
}
.preview-error {
  color: #b00020;
  font-size: 0.8rem;
  text-align: center;
  padding: 1rem;
}
.spinner {
  width: 28px;
  height: 28px;
  border: 3px solid #e0e0e0;
  border-top-color: #7a1fa2;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  margin: 0 auto 0.5rem;
}
@keyframes spin {
  to { transform: rotate(360deg); }
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  padding: 0.85rem 1.25rem;
  border-top: 1px solid #e0e0e0;
  background: #fafafa;
}
.btn-save {
  background: #7a1fa2;
  color: #fff;
  border: 0;
  padding: 0.55rem 1.2rem;
  border-radius: 4px;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
}
.btn-save:hover:not(:disabled) {
  background: #5f1780;
}
.btn-save:disabled {
  opacity: 0.6;
  cursor: wait;
}
.btn-cancel {
  background: transparent;
  color: #333;
  border: 1px solid #ccc;
  padding: 0.55rem 1rem;
  border-radius: 4px;
  font-size: 0.95rem;
  cursor: pointer;
}
.btn-cancel:hover:not(:disabled) {
  background: #f0f0f0;
}
.btn-cancel:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>