<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from "vue";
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
const FONTS = ["Arial", "Calibri", "Cambria", "Garamond", "Georgia", "Helvetica", "Lucida Sans", "Segoe UI", "Tahoma",
  "Times New Roman", "Trebuchet MS", "Verdana", "Courier New", "Palatino Linotype", "Century Gothic"];

// Tudo que o usuário muda fica em `prefs` (por cima do layout medido do modelo). Restaurar = esvaziar.
const prefs = reactive<any>(JSON.parse(JSON.stringify(props.initialStyle?.layout?.prefs || {})));
const info = ref<any>(null);
const infoError = ref<string | null>(null);
const sections = ref<any[]>([]);
const roleKey = ref("body");
const note = ref(props.initialNote || "");

const applying = ref(false);
const applyError = ref<string | null>(null);
const applied = ref<string[] | null>(null);
const ignored = ref<string[]>([]);

const previewId = ref<string | null>(null);
const pageCount = ref(1);
const stamp = ref(Date.now());
const previewLoading = ref(false);
const previewError = ref<string | null>(null);
const zoom = ref(false);
let sequence = 0;
let timer: any = null;

// ------------------------------------------------------------------ estilo montado a partir das preferências
function cleanPrefs(): any {
  const p = JSON.parse(JSON.stringify(prefs));
  for (const [role, v] of Object.entries<any>(p.roles || {})) if (!Object.keys(v).length) delete p.roles[role];
  if (p.roles && !Object.keys(p.roles).length) delete p.roles;
  for (const k of Object.keys(p)) {
    const v = p[k];
    if (v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length)) delete p[k];
  }
  return p;
}
function buildStyle(): any {
  const style = JSON.parse(JSON.stringify(props.initialStyle));
  const p = cleanPrefs();
  if (Object.keys(p).length) style.layout.prefs = p;
  else delete style.layout.prefs;
  return style;
}

async function loadInfo() {
  infoError.value = null;
  try {
    const res = await fetch(`${API_BASE}/api/resume/style-editor`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: buildStyle() }),
    });
    if (!res.ok) throw new Error(await res.text());
    info.value = await res.json();
    sections.value = info.value.sections.map((s: any) => ({ ...s }));
    if (!info.value.roles[roleKey.value]) roleKey.value = Object.keys(info.value.roles)[0];
  } catch (e: any) {
    infoError.value = e?.message ?? String(e);
  }
}

// ------------------------------------------------------------------ prévia (mesmo caminho do currículo final)
async function refreshPreview() {
  const mine = ++sequence;
  previewLoading.value = true;
  previewError.value = null;
  try {
    const res = await fetch(`${API_BASE}/api/resume/preview-style`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: buildStyle() }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    if (mine !== sequence) return; // chegou uma prévia mais nova
    const pages = await fetch(`${API_BASE}/api/resume/preview/${data.preview_id}/pages`).then((r) => r.json());
    previewId.value = data.preview_id;
    pageCount.value = pages.pages || 1;
    stamp.value = Date.now();
  } catch (e: any) {
    if (mine === sequence) previewError.value = e?.message ?? String(e);
  } finally {
    if (mine === sequence) previewLoading.value = false;
  }
}
function schedulePreview() {
  clearTimeout(timer);
  timer = setTimeout(refreshPreview, 600);
}
watch(prefs, schedulePreview, { deep: true });

// ------------------------------------------------------------------ desfazer / refazer
// Cada mudança em `prefs` (agrupadas em 0,4 s, para arrastar um controle contar como uma só) vira um ponto do histórico.
const history = ref<string[]>([JSON.stringify(cleanPrefs())]);
const hIndex = ref(0);
let histTimer: any = null;
function snapshot() {
  clearTimeout(histTimer);
  histTimer = null;
  const s = JSON.stringify(cleanPrefs());
  if (s === history.value[hIndex.value]) return;
  const list = history.value.slice(0, hIndex.value + 1);
  list.push(s);
  if (list.length > 100) list.shift();
  history.value = list;
  hIndex.value = list.length - 1;
}
watch(prefs, () => {
  clearTimeout(histTimer);
  histTimer = setTimeout(snapshot, 400);
}, { deep: true });
const canUndo = computed(() => hIndex.value > 0 || histTimer !== null || JSON.stringify(cleanPrefs()) !== history.value[hIndex.value]);
const canRedo = computed(() => hIndex.value < history.value.length - 1);
async function goTo(index: number) {
  hIndex.value = index;
  for (const k of Object.keys(prefs)) delete prefs[k];
  Object.assign(prefs, JSON.parse(history.value[index]));
  applied.value = null;
  ignored.value = [];
  await nextTick();
  await loadInfo();
}
function undo() {
  if (histTimer !== null) snapshot(); // grava o que ainda estava pendente para poder voltar a isso com "Refazer"
  if (hIndex.value > 0) goTo(hIndex.value - 1);
}
function redo() {
  if (canRedo.value) goTo(hIndex.value + 1);
}

const pageUrls = computed(() =>
  previewId.value
    ? Array.from({ length: pageCount.value }, (_, i) => `${API_BASE}/api/resume/preview/${previewId.value}/thumbnail?page=${i}&t=${stamp.value}`)
    : [],
);

// ------------------------------------------------------------------ barra de formatação por elemento
const roleList = computed(() => Object.entries<any>(info.value?.roles || {}).map(([key, v]) => ({ key, label: v.label })));
const role = computed(() => info.value?.roles?.[roleKey.value]);
function val(prop: string): any {
  return prefs.roles?.[roleKey.value]?.[prop] ?? role.value?.[prop];
}
function setVal(prop: string, value: any) {
  prefs.roles = prefs.roles || {};
  prefs.roles[roleKey.value] = { ...(prefs.roles[roleKey.value] || {}), [prop]: value };
}
function toggle(prop: "bold" | "italic" | "underline" | "uppercase") {
  setVal(prop, !val(prop));
}
function step(delta: number) {
  setVal("size", Math.min(Math.max(Math.round(((val("size") || 10) + delta) * 2) / 2, 4), 96));
}
function resetRole() {
  if (prefs.roles) delete prefs.roles[roleKey.value];
}
const supports = (prop: string) => role.value?.props?.includes(prop);

// ------------------------------------------------------------------ valores gerais (em %)
function pct(key: string): number {
  return Math.round((prefs[key] ?? 1) * 100);
}
function setPct(key: string, value: string) {
  const v = Number(value) / 100;
  if (Math.abs(v - 1) < 0.01) delete prefs[key];
  else prefs[key] = v;
}
const lineOn = (key: "name_line" | "heading_line") =>
  prefs[key] ?? (key === "name_line" ? info.value?.has_name_line : info.value?.has_heading_line) ?? false;

// ------------------------------------------------------------------ seções
function syncSections() {
  prefs.order = sections.value.map((s) => s.id);
  const hidden = sections.value.filter((s) => !s.visible).map((s) => s.id);
  if (hidden.length) prefs.hidden = hidden; else delete prefs.hidden;
}
const isGrid = computed(() => Boolean(info.value?.capabilities?.grid));
// grade: blocos de seções que dividem a mesma linha (row) se movem juntos
function gridGroup(index: number): [number, number] {
  const row = sections.value[index].row;
  let a = index, b = index;
  if (row !== null && row !== undefined) {
    while (a > 0 && sections.value[a - 1].row === row) a--;
    while (b < sections.value.length - 1 && sections.value[b + 1].row === row) b++;
  }
  return [a, b];
}
function moveSection(index: number, delta: number) {
  const arr = [...sections.value];
  if (isGrid.value) {
    const [a, b] = gridGroup(index);
    const block = arr.splice(a, b - a + 1);
    if (delta < 0) {
      if (a === 0) return;
      const [pa] = gridGroup(a - 1);
      arr.splice(pa, 0, ...block);
    } else {
      if (b >= sections.value.length - 1) return;
      const [, nb] = gridGroup(b + 1);
      arr.splice(nb - block.length + 1, 0, ...block);
    }
    sections.value = arr;
    syncSections();
    return;
  }
  // em duas colunas só troca com a seção vizinha da MESMA coluna
  let j = index + delta;
  const col = sections.value[index].column;
  while (j >= 0 && j < sections.value.length && sections.value[j].column !== col) j += delta;
  if (j < 0 || j >= sections.value.length) return;
  [arr[index], arr[j]] = [arr[j], arr[index]];
  sections.value = arr;
  syncSections();
}
function moveSideways(index: number, delta: number) {
  const [a, b] = gridGroup(index);
  const j = index + delta;
  if (j < a || j > b) return;
  const arr = [...sections.value];
  [arr[index], arr[j]] = [arr[j], arr[index]];
  sections.value = arr;
  syncSections();
}
const hasSideBySide = (index: number) => { const [a, b] = gridGroup(index); return b > a; };
function switchColumn(s: any) {
  const target = s.column === "left" ? "right" : "left";
  prefs.columns = { ...(prefs.columns || {}), [s.id]: target };
  s.column = target;
  syncSections();
}
function toggleSection(s: any) {
  s.visible = !s.visible;
  syncSections();
}
function renameSection(s: any, value: string) {
  prefs.titles = { ...(prefs.titles || {}) };
  if (!value.trim() || value.trim() === s.default) delete prefs.titles[s.id];
  else prefs.titles[s.id] = value.trim();
  if (!Object.keys(prefs.titles).length) delete prefs.titles;
  s.title = value.trim() || s.default;
}
// ---- ajustes livres criados pela IA (prefs.ops)
const aiOps = computed<any[]>(() => (prefs.ops as any[]) || []);
function removeOp(index: number) {
  const list = aiOps.value.filter((_, i) => i !== index);
  if (list.length) prefs.ops = list; else delete prefs.ops;
}
// ---- marcadores por seção (descrição / título / recuo)
const marksScope = ref("");
const MARK_OPTIONS = [["", "Padrão do modelo"], ["none", "Nenhum"], ["•", "• bolinha"], ["-", "- traço"], ["▪", "▪ quadrado"]];
const markSpec = computed<any>(() => (prefs.marks || {})[marksScope.value] || {});
function setMark(field: "desc" | "title" | "indent", value: any) {
  const scope = marksScope.value;
  if (!scope) return;
  const marks = { ...(prefs.marks || {}) };
  const spec = { ...(marks[scope] || {}) };
  if (value === "" || value === null || Number.isNaN(value)) delete spec[field];
  else spec[field] = value;
  if (Object.keys(spec).length) marks[scope] = spec; else delete marks[scope];
  if (Object.keys(marks).length) prefs.marks = marks; else delete prefs.marks;
}
// ---- "começar na página 2" (seções e itens)
const pageTwo = computed<string[]>(() => (prefs.page2 as string[]) || []);
function togglePageTwo(token: string) {
  const list = [...pageTwo.value];
  const at = list.indexOf(token);
  if (at >= 0) list.splice(at, 1);
  else list.push(token);
  if (list.length) prefs.page2 = list;
  else delete prefs.page2;
}
const itemNames = computed<string[]>(() => info.value?.items || []);
const noFillSupported = computed(() => !info.value?.capabilities?.two_columns && !info.value?.capabilities?.grid);
const manualOrder = computed(() => Boolean(prefs.order?.length));

// ------------------------------------------------------------------ paginação
const fillGaps = computed({ get: () => !prefs.no_fill, set: (v: boolean) => (v ? delete prefs.no_fill : (prefs.no_fill = true)) });
const keepSections = computed({ get: () => !prefs.allow_split, set: (v: boolean) => (v ? delete prefs.allow_split : (prefs.allow_split = true)) });
const onePage = computed({ get: () => Boolean(prefs.one_page), set: (v: boolean) => (v ? (prefs.one_page = true) : delete prefs.one_page) });

// ------------------------------------------------------------------ pedido em linguagem natural
async function applyNote() {
  if (!note.value.trim()) return;
  applying.value = true;
  applyError.value = null;
  applied.value = null;
  try {
    const res = await fetch(`${API_BASE}/api/resume/apply-preference`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: buildStyle(), note: note.value.trim() }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    for (const k of Object.keys(prefs)) delete prefs[k];
    Object.assign(prefs, data.prefs || {});
    applied.value = data.applied || [];
    ignored.value = data.ignored || [];
    await loadInfo();
  } catch (e: any) {
    applyError.value = e?.message ?? String(e);
  } finally {
    applying.value = false;
  }
}

function restoreOriginal() {
  snapshot(); // pode ser desfeito com "Desfazer"
  for (const k of Object.keys(prefs)) delete prefs[k];
  applied.value = null;
  ignored.value = [];
  loadInfo();
}
function save() {
  emit("save", buildStyle(), note.value);
}
function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && !applying.value && !zoom.value) { emit("cancel"); return; }
  const target = e.target as HTMLElement;
  if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return; // nesses campos vale o desfazer do navegador
  if ((e.ctrlKey || e.metaKey) && !applying.value) {
    const k = e.key.toLowerCase();
    if (k === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); redo(); }
  }
}
onMounted(async () => {
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", onKeydown);
  await loadInfo();
  refreshPreview();
});
onUnmounted(() => {
  document.body.style.overflow = "";
  window.removeEventListener("keydown", onKeydown);
  clearTimeout(timer);
});
</script>

<template>
  <div class="modal-backdrop" @click.self="!applying && emit('cancel')">
    <div class="modal">
      <header class="modal-header">
        <h3>{{ title || "Editar modelo" }}</h3>
        <button class="btn-close" :disabled="applying" @click="emit('cancel')">✕</button>
      </header>

      <div class="modal-body">
        <div class="form-column">
          <p v-if="infoError" class="error">{{ infoError }}</p>

          <!-- Pedido em linguagem natural -->
          <section class="form-group ai-group">
            <h4>✨ Peça em português</h4>
            <textarea v-model="note" rows="3"
              placeholder="Ex.: títulos em negrito e maiúsculas, fonte Georgia, cursos antes de projetos, se houver espaço na folha 1 preencha com o que couber sem dividir seções, caber em uma página"></textarea>
            <div class="ai-actions">
              <button class="btn-ai" :disabled="applying || !note.trim() || !info" @click="applyNote">
                <span v-if="applying" class="spinner-small-inline"></span>
                {{ applying ? "Aplicando…" : "Aplicar" }}
              </button>
            </div>
            <p v-if="applyError" class="error">{{ applyError }}</p>
            <div v-if="applied && applied.length" class="changes-box">
              <p class="changes-title">Apliquei {{ applied.length }} mudança(s):</p>
              <ul><li v-for="(c, i) in applied" :key="i">{{ c }}</li></ul>
            </div>
            <div v-if="ignored.length" class="warn-box">
              <p class="changes-title">Não consegui aplicar (não entendi, ou este modelo/perfil não tem esse elemento):</p>
              <ul><li v-for="(c, i) in ignored" :key="i">{{ c }}</li></ul>
            </div>
            <p v-if="applied && !applied.length && !ignored.length" class="helper">Nenhuma mudança detectada.</p>
          </section>

          <!-- Barra de formatação (mini editor) -->
          <section v-if="role" class="form-group">
            <h4>Formatar elemento</h4>
            <div class="chips">
              <button v-for="r in roleList" :key="r.key" :class="['chip', { active: r.key === roleKey }]"
                @click="roleKey = r.key">{{ r.label }}</button>
            </div>
            <div class="toolbar">
              <input v-if="supports('font')" class="tb-font" :value="val('font')" list="editor-fonts"
                title="Fonte" @change="(e: any) => setVal('font', e.target.value.trim())" />
              <span v-if="supports('size')" class="tb-size">
                <button class="tb-btn" title="Diminuir" @click="step(-1)">−</button>
                <input type="number" step="0.5" min="4" max="96" :value="val('size')" title="Tamanho (pt)"
                  @change="(e: any) => setVal('size', parseFloat(e.target.value) || val('size'))" />
                <button class="tb-btn" title="Aumentar" @click="step(1)">+</button>
              </span>
              <button v-if="supports('bold')" :class="['tb-btn', 'b', { active: val('bold') }]" title="Negrito" @click="toggle('bold')">B</button>
              <button v-if="supports('italic')" :class="['tb-btn', 'i', { active: val('italic') }]" title="Itálico" @click="toggle('italic')">I</button>
              <button v-if="supports('underline')" :class="['tb-btn', 'u', { active: val('underline') }]" title="Sublinhado" @click="toggle('underline')">U</button>
              <button v-if="supports('uppercase')" :class="['tb-btn', { active: val('uppercase') }]" title="MAIÚSCULAS" @click="toggle('uppercase')">AA</button>
              <input v-if="supports('color')" type="color" class="tb-color" :value="val('color')" title="Cor"
                @input="(e: any) => setVal('color', e.target.value)" />
              <template v-if="supports('align')">
                <button :class="['tb-btn', { active: val('align') === 'left' }]" title="Esquerda" @click="setVal('align', 'left')">⯇</button>
                <button v-if="roleKey !== 'body'" :class="['tb-btn', { active: val('align') === 'center' }]" title="Centro" @click="setVal('align', 'center')">≡</button>
                <button v-if="roleKey !== 'body'" :class="['tb-btn', { active: val('align') === 'right' }]" title="Direita" @click="setVal('align', 'right')">⯈</button>
                <button v-if="roleKey === 'body'" :class="['tb-btn', { active: val('align') === 'justify' }]" title="Justificar" @click="setVal('align', 'justify')">☰</button>
              </template>
              <button class="tb-btn reset" title="Voltar ao original deste elemento" @click="resetRole">↺</button>
            </div>
            <datalist id="editor-fonts"><option v-for="f in FONTS" :key="f">{{ f }}</option></datalist>
            <p class="helper">O conteúdo (textos, datas, cargos) vem do seu perfil; aqui você muda como cada tipo de elemento aparece.</p>
          </section>

          <!-- Geral -->
          <section class="form-group">
            <h4>Geral</h4>
            <label class="field-row">Fonte de todo o currículo
              <input :value="prefs.font || ''" list="editor-fonts" placeholder="(a do modelo)"
                @change="(e: any) => (e.target.value.trim() ? (prefs.font = e.target.value.trim()) : delete prefs.font)" />
            </label>
            <label class="slider-row">Tamanho do texto <b>{{ pct("scale") }}%</b>
              <input type="range" min="80" max="125" step="5" :value="pct('scale')" @input="(e: any) => setPct('scale', e.target.value)" /></label>
            <label class="slider-row">Espaço entre blocos <b>{{ pct("spacing") }}%</b>
              <input type="range" min="50" max="200" step="10" :value="pct('spacing')" @input="(e: any) => setPct('spacing', e.target.value)" /></label>
            <label class="slider-row">Altura da linha <b>{{ pct("line_height") }}%</b>
              <input type="range" min="85" max="150" step="5" :value="pct('line_height')" @input="(e: any) => setPct('line_height', e.target.value)" /></label>
            <label v-if="info?.capabilities?.margins" class="slider-row">Margens <b>{{ pct("margins") }}%</b>
              <input type="range" min="50" max="160" step="10" :value="pct('margins')" @input="(e: any) => setPct('margins', e.target.value)" /></label>
            <label class="field-row">Marcadores
              <select :value="prefs.bullet || ''" @change="(e: any) => (e.target.value ? (prefs.bullet = e.target.value) : delete prefs.bullet)">
                <option value="">(do modelo)</option><option value="•">• bolinha</option><option value="-">- traço</option>
                <option value="▪">▪ quadrado</option><option value="–">– travessão</option><option value="none">nenhum</option>
              </select>
            </label>
            <label class="checkbox-option"><input type="checkbox" :checked="lineOn('name_line')" @change="(e: any) => (prefs.name_line = e.target.checked)" /> Linha abaixo do nome</label>
            <label class="checkbox-option"><input type="checkbox" :checked="lineOn('heading_line')" @change="(e: any) => (prefs.heading_line = e.target.checked)" /> Linha nos títulos das seções</label>
          </section>

          <!-- Ajustes livres da IA -->
          <section v-if="aiOps.length" class="form-group">
            <h4>Ajustes personalizados (IA)</h4>
            <ul class="section-list">
              <li v-for="(op, i) in aiOps" :key="i" class="section-row">
                <span class="section-title" style="padding:.25rem">{{ op.label }}</span>
                <button class="tb-btn" title="Remover este ajuste" @click="removeOp(i)">✕</button>
              </li>
            </ul>
            <p class="helper">Cada pedido que não vira um botão do editor é guardado aqui. Remova para desfazer só aquele ajuste.</p>
          </section>

          <!-- Marcadores por seção -->
          <section v-if="sections.length" class="form-group">
            <h4>Marcadores e recuo (por seção)</h4>
            <select v-model="marksScope" class="mark-select">
              <option value="">Escolha uma seção…</option>
              <option v-for="s in sections" :key="s.id" :value="s.id">{{ s.title }}</option>
            </select>
            <template v-if="marksScope">
              <label class="field-row">Marcador da descrição
                <select :value="markSpec.desc || ''" @change="(e: any) => setMark('desc', e.target.value)">
                  <option v-for="o in MARK_OPTIONS" :key="o[0]" :value="o[0]">{{ o[1] }}</option>
                </select>
              </label>
              <label class="field-row">Marcador do título de cada item
                <select :value="markSpec.title || ''" @change="(e: any) => setMark('title', e.target.value)">
                  <option v-for="o in MARK_OPTIONS" :key="o[0]" :value="o[0]">{{ o[1] }}</option>
                </select>
              </label>
              <label class="field-row">Recuo da descrição (pt)
                <input type="number" min="0" max="80" step="2" :value="markSpec.indent ?? ''" placeholder="padrão"
                  @change="(e: any) => setMark('indent', e.target.value === '' ? '' : Number(e.target.value))" />
              </label>
            </template>
            <p class="helper">Também dá para pedir pela IA: “remova a seta da descrição da premiação”.</p>
          </section>

          <!-- Seções -->
          <section v-if="sections.length" class="form-group">
            <h4>Seções</h4>
            <p v-if="isGrid" class="helper">↑↓ movem o bloco inteiro (seções que ficam lado a lado andam juntas); ←→ trocam a posição dentro da linha.</p>
            <p v-else-if="info?.capabilities?.move_columns" class="helper">↑↓ reordenam dentro da coluna; ⇄ move a seção para a outra coluna.</p>
            <ul class="section-list">
              <li v-for="(s, i) in sections" :key="s.id" :class="['section-row', { off: !s.visible }]">
                <button class="tb-btn" :title="s.visible ? 'Ocultar' : 'Mostrar'" @click="toggleSection(s)">{{ s.visible ? "👁" : "⊘" }}</button>
                <input class="section-title" :value="s.title" :placeholder="s.default" @change="(e: any) => renameSection(s, e.target.value)" />
                <button :class="['tb-btn', { active: pageTwo.includes('sec:' + s.id) }]" :disabled="!s.visible"
                  :title="pageTwo.includes('sec:' + s.id) ? 'Esta seção começa na página 2 (clique para desfazer)' : 'Começar esta seção na página 2'"
                  @click="togglePageTwo('sec:' + s.id)">p.2</button>
                <span v-if="s.column" class="col-tag">{{ s.column === 'left' ? 'esq.' : 'dir.' }}</span>
                <div v-if="isGrid && hasSideBySide(i)" class="move-buttons">
                  <button :disabled="i === gridGroup(i)[0]" title="Mover para a esquerda" @click="moveSideways(i, -1)">←</button>
                  <button :disabled="i === gridGroup(i)[1]" title="Mover para a direita" @click="moveSideways(i, +1)">→</button>
                </div>
                <button v-if="info?.capabilities?.move_columns" class="tb-btn" title="Mover para a outra coluna" @click="switchColumn(s)">⇄</button>
                <div v-if="info?.capabilities?.order" class="move-buttons">
                  <button :disabled="isGrid ? gridGroup(i)[0] === 0 : i === 0" title="Subir" @click="moveSection(i, -1)">↑</button>
                  <button :disabled="isGrid ? gridGroup(i)[1] === sections.length - 1 : i === sections.length - 1" title="Descer" @click="moveSection(i, +1)">↓</button>
                </div>
              </li>
            </ul>
          </section>

          <!-- Páginas -->
          <section class="form-group">
            <h4>Páginas</h4>
            <label class="checkbox-option"><input type="checkbox" v-model="keepSections" /> Não dividir uma seção entre duas páginas</label>
            <label class="checkbox-option"><input type="checkbox" v-model="fillGaps" :disabled="manualOrder || !noFillSupported" />
              Preencher o espaço vazio da folha 1 com seções que cabem (formação, cursos, idiomas…)</label>
            <label class="checkbox-option"><input type="checkbox" v-model="onePage" /> Tentar caber em 1 página (reduz espaços e fonte até 8 pt)</label>
            <p v-if="!noFillSupported" class="helper">Preencher espaço não se aplica a modelos com colunas: as seções ficam em suas colunas. Use “p.2” nas seções ou nos itens abaixo para escolher o que vai para a página 2.</p>
            <div v-if="itemNames.length" class="page-two-items">
              <span class="helper">Itens que devem começar na página 2:</span>
              <button v-for="name in itemNames" :key="name" :class="['chip', { active: pageTwo.includes('item:' + name) }]"
                @click="togglePageTwo('item:' + name)">{{ name }}</button>
            </div>
            <p v-if="manualOrder" class="helper">Você definiu a ordem das seções: o app a respeita e não reorganiza sozinho.</p>
          </section>
        </div>

        <aside class="preview-column">
          <h4>Prévia <span v-if="pageCount > 1" class="pages">· {{ pageCount }} páginas</span></h4>
          <div class="preview-wrapper">
            <div v-if="previewLoading && !pageUrls.length" class="preview-loading"><div class="spinner"></div><p>Gerando prévia…</p></div>
            <p v-else-if="previewError" class="preview-error">{{ previewError }}</p>
            <div v-else class="pages-stack" :class="{ busy: previewLoading }">
              <div v-for="(u, i) in pageUrls" :key="u" class="preview-thumb" role="button" tabindex="0" @click="zoom = true">
                <img :src="u" :alt="`Página ${i + 1}`" />
                <div class="preview-overlay">🔍 Ampliar</div>
              </div>
              <div v-if="previewLoading" class="busy-tag"><span class="spinner-small"></span> Atualizando…</div>
            </div>
          </div>
        </aside>
      </div>

      <footer class="modal-footer">
        <button class="btn-restore" :disabled="applying || !canUndo" title="Desfazer a última alteração (Ctrl+Z)" @click="undo">↶ Desfazer</button>
        <button class="btn-restore" :disabled="applying || !canRedo" title="Refazer (Ctrl+Y)" @click="redo">↷ Refazer</button>
        <button class="btn-restore" :disabled="applying" @click="restoreOriginal">↺ Restaurar original</button>
        <span class="spacer"></span>
        <button class="btn-cancel" :disabled="applying" @click="emit('cancel')">Cancelar</button>
        <button class="btn-save" :disabled="applying || previewLoading" @click="save">Salvar</button>
      </footer>
    </div>

    <ResumePreviewModal v-if="zoom && previewId" :preview-key="previewId" title="Prévia do modelo" @close="zoom = false" />
  </div>
</template>

<style scoped>
.modal-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.6); z-index: 1000; display: flex; align-items: center; justify-content: center; padding: 1.5rem; }
.modal { color: #222; color-scheme: light; background: #fff; border-radius: 10px; width: 100%; max-width: 1180px; max-height: 94vh; display: flex; flex-direction: column; box-shadow: 0 20px 60px rgba(0,0,0,.35); }
.modal-header { display: flex; justify-content: space-between; align-items: center; padding: .85rem 1.25rem; border-bottom: 1px solid #e0e0e0; background: #fafafa; }
.modal-header h3 { margin: 0; font-size: 1.05rem; }
.btn-close { background: transparent; border: 0; cursor: pointer; font-size: 1.15rem; color: #666; padding: .2rem .6rem; border-radius: 4px; }
.btn-close:hover:not(:disabled) { background: #f0f0f0; color: #b00020; }
.modal-body { flex: 1; overflow-y: auto; display: grid; grid-template-columns: 1fr 460px; gap: 1.25rem; padding: 1.25rem; }
@media (max-width: 1000px) { .modal-body { grid-template-columns: 1fr; } }
.form-column { display: flex; flex-direction: column; gap: .75rem; min-width: 0; }
.form-group { border: 1px solid #eee; border-radius: 6px; padding: .75rem .9rem; background: #fcfcfc; }
.form-group h4, .preview-column h4 { margin: 0 0 .55rem; font-size: .82rem; font-weight: 700; color: #333; text-transform: uppercase; letter-spacing: .03em; }
.pages { color: #888; font-weight: 500; text-transform: none; }
.form-group textarea, .field-row input, .field-row select { color: #222; background: #fff; width: 100%; padding: .45rem; border: 1px solid #ccc; border-radius: 4px; font: inherit; font-size: .9rem; box-sizing: border-box; }
.page-two-items { display: flex; flex-wrap: wrap; gap: .3rem; align-items: center; margin-top: .5rem; }
.chip { color: #333; border: 1px solid #ccc; background: #fff; border-radius: 999px; padding: .15rem .6rem; font-size: .78rem; cursor: pointer; }
.chip.active { background: #3b82f6; color: #fff; border-color: #3b82f6; }
.helper { font-size: .75rem; color: #888; margin: .35rem 0 0; line-height: 1.35; }
.checkbox-option { display: flex; align-items: flex-start; gap: .4rem; font-size: .88rem; padding: .2rem 0; cursor: pointer; }
.field-row { display: flex; flex-direction: column; gap: .25rem; font-size: .82rem; color: #333; margin-bottom: .5rem; }
.slider-row { display: grid; grid-template-columns: 1fr auto; gap: .1rem .5rem; font-size: .82rem; color: #333; margin-bottom: .4rem; }
.slider-row input { grid-column: 1 / -1; }
.ai-group { background: linear-gradient(135deg, #faf3fc, #fff); border-color: #d9bde6; }
.ai-actions { margin-top: .5rem; display: flex; justify-content: flex-end; }
.btn-ai { background: linear-gradient(135deg, #7a1fa2, #b219c9); color: #fff; border: 0; padding: .55rem 1rem; border-radius: 6px; font-weight: 600; cursor: pointer; display: inline-flex; align-items: center; gap: .4rem; }
.btn-ai:disabled { opacity: .6; cursor: not-allowed; }
.spinner-small-inline, .spinner-small { width: 12px; height: 12px; border: 2px solid rgba(255,255,255,.3); border-top-color: #fff; border-radius: 50%; animation: spin .8s linear infinite; display: inline-block; }
.spinner-small { border-color: #ddd; border-top-color: #7a1fa2; }
.error { color: #b00020; font-size: .82rem; margin: .5rem 0 0; }
.changes-box, .warn-box { margin-top: .6rem; border-radius: 4px; padding: .5rem .75rem; }
.changes-box { background: #f0f8f1; border: 1px solid #b8e0c4; }
.warn-box { background: #fff7e6; border: 1px solid #f0c674; }
.changes-title { margin: 0 0 .35rem; font-size: .82rem; font-weight: 600; }
.changes-box ul, .warn-box ul { margin: 0; padding-left: 1rem; font-size: .8rem; color: #333; }
.chips { display: flex; flex-wrap: wrap; gap: .3rem; margin-bottom: .6rem; }
.chip { border: 1px solid #ddd; background: #fff; border-radius: 14px; padding: .2rem .6rem; font-size: .78rem; cursor: pointer; }
.chip.active { background: #7a1fa2; border-color: #7a1fa2; color: #fff; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem; padding: .4rem; border: 1px solid #e5e5e5; border-radius: 6px; background: #fff; }
.tb-font { width: 130px; padding: .3rem; border: 1px solid #ccc; border-radius: 4px; font-size: .82rem; }
.tb-size { display: inline-flex; align-items: center; gap: .15rem; }
.tb-size input { width: 52px; padding: .3rem; border: 1px solid #ccc; border-radius: 4px; text-align: center; font-size: .82rem; }
.tb-btn { min-width: 28px; height: 28px; border: 1px solid #ddd; background: #fff; border-radius: 4px; cursor: pointer; font-size: .85rem; color: #555; padding: 0 .3rem; }
.tb-btn.b { font-weight: 800; } .tb-btn.i { font-style: italic; } .tb-btn.u { text-decoration: underline; }
.tb-btn.active { background: #3b82f6; color: #fff; border-color: #3b82f6; }
.tb-btn:hover { border-color: #b894cc; background: #f7effa; }
.tb-btn.active { background: #7a1fa2; border-color: #7a1fa2; color: #fff; }
.tb-color { width: 30px; height: 28px; padding: 0; border: 1px solid #ddd; border-radius: 4px; background: #fff; cursor: pointer; }
.section-list { list-style: none; padding: 0; margin: 0; }
.section-row { color: #222; display: flex; align-items: center; gap: .4rem; padding: .3rem .4rem; border: 1px solid #e5e5e5; border-radius: 4px; background: #fff; margin-bottom: .3rem; }
.section-row.off { opacity: .5; }
.section-title { color: #222; flex: 1; min-width: 0; border: 1px solid transparent; padding: .25rem; font-size: .85rem; background: transparent; }
.section-title:focus { border-color: #ccc; background: #fff; }
.col-tag { font-size: .7rem; color: #888; background: #f0f0f0; border-radius: 8px; padding: 0 .4rem; }
.move-buttons { display: flex; gap: .2rem; }
.move-buttons button { color: #333; background: #f0f0f0; border: 1px solid #ddd; border-radius: 3px; width: 22px; height: 22px; font-size: .75rem; cursor: pointer; padding: 0; }
.move-buttons button:disabled { opacity: .3; cursor: not-allowed; }
.preview-column { display: flex; flex-direction: column; min-width: 0; }
.preview-wrapper { border: 1px solid #e0e0e0; border-radius: 6px; background: #fafafa; padding: .5rem; min-height: 400px; position: sticky; top: 0; max-height: calc(94vh - 140px); overflow-y: auto; }
.pages-stack { display: flex; flex-direction: column; gap: .6rem; align-items: center; transition: opacity .15s; }
.pages-stack.busy { opacity: .55; }
.busy-tag { position: sticky; bottom: 4px; background: #fff; border: 1px solid #ddd; border-radius: 12px; padding: .15rem .6rem; font-size: .75rem; color: #555; display: inline-flex; gap: .4rem; align-items: center; }
.preview-thumb { position: relative; cursor: zoom-in; box-shadow: 0 2px 8px rgba(0,0,0,.12); width: 100%; max-width: 440px; }
.preview-thumb img { display: block; width: 100%; height: auto; }
.preview-overlay { position: absolute; inset: 0; background: rgba(122,31,162,.8); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 600; opacity: 0; transition: opacity .15s; }
.preview-thumb:hover .preview-overlay { opacity: 1; }
.preview-loading { text-align: center; color: #888; padding: 1rem; }
.preview-error { color: #b00020; font-size: .8rem; padding: 1rem; }
.spinner { width: 28px; height: 28px; border: 3px solid #e0e0e0; border-top-color: #7a1fa2; border-radius: 50%; animation: spin .8s linear infinite; margin: 0 auto .5rem; }
@keyframes spin { to { transform: rotate(360deg); } }
.modal-footer { display: flex; align-items: center; gap: .5rem; padding: .85rem 1.25rem; border-top: 1px solid #e0e0e0; background: #fafafa; }
.spacer { flex: 1; }
.btn-save { background: #7a1fa2; color: #fff; border: 0; padding: .55rem 1.2rem; border-radius: 4px; font-size: .95rem; font-weight: 600; cursor: pointer; }
.btn-save:disabled { opacity: .6; cursor: wait; }
.btn-restore:disabled { opacity: .4; cursor: not-allowed; }
.btn-cancel, .btn-restore { background: transparent; color: #333; border: 1px solid #ccc; padding: .55rem 1rem; border-radius: 4px; font-size: .95rem; cursor: pointer; }
</style>

<style scoped>
/* o app pode estar em tema escuro: tudo dentro do editor usa cores próprias, nunca as herdadas */
.modal button, .modal input, .modal select, .modal textarea { color: #222; }
.modal input::placeholder, .modal textarea::placeholder { color: #888; }
.modal .tb-btn { color: #333; background: #f5f5f5; border: 1px solid #ccc; }
.modal .tb-btn.active, .modal .chip.active { color: #fff; background: #3b82f6; border-color: #3b82f6; }
.modal .move-buttons button { color: #333; background: #f0f0f0; }
.modal .btn-ai, .modal .btn-ai *, .modal .btn-save { color: #fff; }
.modal .btn-close { color: #666; }
.modal .btn-cancel, .modal .btn-restore { color: #333; }
.modal .col-tag { color: #666; }
</style>
