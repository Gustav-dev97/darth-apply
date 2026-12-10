<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import {
  applyResumeImport,
  getProfile,
  getResumeImportJob,
  saveFileAsResumeModel,
  startResumeImport,
  type ImportKind,
  type ImportReport,
  type ImportedItem,
  type ImportedResume,
  type UserProfile,
} from "../services/api";

const emit = defineEmits<{ imported: [] }>();

type Row = ImportedItem & { _on: boolean };
type Phase = "idle" | "reading" | "review" | "saving" | "done";

const MAX_MB = 15;

const phase = ref<Phase>("idle");
const isDragging = ref(false);
const error = ref<string | null>(null);
const file = ref<File | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);

// leitura (segundo plano no backend)
const progress = ref(0);
const progressMessage = ref("");
let cancelled = false;

// revisão
const existing = ref<UserProfile | null>(null);
const fields = ref({
  full_name: "",
  email: "",
  phone: "",
  city: "",
  state: "",
  headline: "",
  summary: "",
});
const rows = ref<Record<ImportKind, Row[]>>(emptyRows());
const warnings = ref<string[]>([]);
const mode = ref<"merge" | "replace">("merge");
const asModel = ref(false);
const modelName = ref("");

// resultado
const report = ref<ImportReport | null>(null);
const modelMessage = ref<string | null>(null);

function emptyRows(): Record<ImportKind, Row[]> {
  return { experiences: [], educations: [], skills: [], links: [], projects: [], courses: [], languages: [], awards: [] };
}

const fmtDate = (iso?: string | null) => {
  if (!iso) return "";
  const [y, m] = iso.split("-");
  return m ? `${m}/${y}` : y;
};
const period = (i: ImportedItem) => {
  const a = fmtDate(i.start_date);
  const b = i.is_current ? "atual" : fmtDate(i.end_date);
  return a || b ? `${a || "?"} → ${b || "?"}` : "";
};

interface SectionDef {
  kind: ImportKind;
  label: string;
  title: (i: ImportedItem) => string;
  sub?: (i: ImportedItem) => string;
  desc?: (i: ImportedItem) => string;
  inline?: boolean; // itens curtos (habilidades, idiomas, links) viram "chips"
}

const SECTIONS: SectionDef[] = [
  {
    kind: "experiences",
    label: "Experiências",
    title: (i) => `${i.role} · ${i.company}`,
    sub: (i) => [period(i), i.location].filter(Boolean).join(" · "),
    desc: (i) => i.description ?? "",
  },
  {
    kind: "educations",
    label: "Formação",
    title: (i) => `${i.degree}${i.field_of_study ? " em " + i.field_of_study : ""}`,
    sub: (i) => [i.institution, period(i)].filter(Boolean).join(" · "),
  },
  {
    kind: "projects",
    label: "Projetos",
    title: (i) => i.name,
    sub: (i) => [i.link, period(i)].filter(Boolean).join(" · "),
    desc: (i) => i.description ?? "",
  },
  {
    kind: "courses",
    label: "Cursos",
    title: (i) => i.name,
    sub: (i) => [i.institution, fmtDate(i.completion_date)].filter(Boolean).join(" · "),
  },
  {
    kind: "awards",
    label: "Prêmios",
    title: (i) => i.title,
    sub: (i) => [i.issuer, i.date].filter(Boolean).join(" · "),
    desc: (i) => i.description ?? "",
  },
  {
    kind: "languages",
    label: "Idiomas",
    title: (i) => `${i.name}${i.level ? " — " + i.level : ""}${i.details ? " (" + i.details + ")" : ""}`,
    inline: true,
  },
  {
    kind: "skills",
    label: "Habilidades",
    title: (i) => (i.category ? `${i.name} (${i.category})` : i.name),
    inline: true,
  },
  { kind: "links", label: "Links", title: (i) => `${i.name}: ${i.url}`, inline: true },
];

const KIND_NOUN: Record<ImportKind, string> = {
  experiences: "experiência(s)",
  educations: "formação(ões)",
  skills: "habilidade(s)",
  links: "link(s)",
  projects: "projeto(s)",
  courses: "curso(s)",
  languages: "idioma(s)",
  awards: "prêmio(s)",
};

const selectedCount = computed(() =>
  SECTIONS.reduce((n, s) => n + rows.value[s.kind].filter((r) => r._on).length, 0),
);

const needsIdentity = computed(() => !existing.value);
const identityMissing = computed(
  () => needsIdentity.value && (!fields.value.full_name.trim() || !fields.value.email.trim()),
);
const canConfirm = computed(
  () => phase.value === "review" && !identityMissing.value && (selectedCount.value > 0 || hasScalars()),
);

function hasScalars() {
  return Object.values(fields.value).some((v) => String(v ?? "").trim());
}

/** Seções que o modo "substituir" apagaria (as que têm itens marcados E já têm dados salvos). */
const replaceImpact = computed(() => {
  if (!existing.value || mode.value !== "replace") return [] as string[];
  return SECTIONS.filter((s) => rows.value[s.kind].some((r) => r._on) && (existing.value as any)[s.kind]?.length).map(
    (s) => `${(existing.value as any)[s.kind].length} ${KIND_NOUN[s.kind]}`,
  );
});

// --- arquivo ------------------------------------------------------------------

function onDragOver(e: DragEvent) {
  e.preventDefault();
  if (phase.value === "idle") isDragging.value = true;
}
function onDragLeave(e: DragEvent) {
  e.preventDefault();
  isDragging.value = false;
}
function onDrop(e: DragEvent) {
  e.preventDefault();
  isDragging.value = false;
  if (phase.value !== "idle") return;
  const f = e.dataTransfer?.files?.[0];
  if (f) void begin(f);
}
function onPick(e: Event) {
  const input = e.target as HTMLInputElement;
  const f = input.files?.[0];
  input.value = ""; // permite escolher o mesmo arquivo de novo
  if (f) void begin(f);
}

async function begin(f: File) {
  error.value = null;
  if (!/\.(pdf|docx)$/i.test(f.name)) {
    error.value = "Apenas arquivos PDF ou DOCX são suportados.";
    return;
  }
  if (f.size > MAX_MB * 1024 * 1024) {
    error.value = `O arquivo tem mais de ${MAX_MB} MB.`;
    return;
  }
  file.value = f;
  modelName.value = f.name.replace(/\.(pdf|docx)$/i, "").slice(0, 40);
  phase.value = "reading";
  progress.value = 0.02;
  progressMessage.value = "Enviando o arquivo…";
  cancelled = false;
  try {
    const jobId = await startResumeImport(f);
    await poll(jobId);
  } catch (e: any) {
    if (!cancelled) fail(e);
  }
}

async function poll(jobId: string) {
  const started = Date.now();
  while (!cancelled) {
    const job = await getResumeImportJob(jobId);
    progress.value = job.progress;
    progressMessage.value = job.message;
    if (job.status === "error") throw new Error(job.error || "A leitura falhou.");
    if (job.status === "done" && job.result) {
      await openReview(job.result);
      return;
    }
    if (Date.now() - started > 15 * 60 * 1000) throw new Error("A leitura demorou demais. Tente de novo.");
    await new Promise((r) => setTimeout(r, 800));
  }
}

async function openReview(result: ImportedResume) {
  try {
    existing.value = await getProfile();
  } catch {
    existing.value = null;
  }
  const p = result.profile;
  fields.value = {
    full_name: p.full_name ?? "",
    email: p.email ?? "",
    phone: p.phone ?? "",
    city: p.city ?? "",
    state: p.state ?? "",
    headline: p.headline ?? "",
    summary: p.summary ?? "",
  };
  const next = emptyRows();
  for (const s of SECTIONS) {
    next[s.kind] = (result[s.kind] ?? []).map((i) => ({ ...i, _on: !i.invalid }));
  }
  rows.value = next;
  warnings.value = result.warnings ?? [];
  mode.value = "merge";
  asModel.value = false;
  phase.value = "review";
}

function cancelReading() {
  cancelled = true;
  reset();
}

function fail(e: any) {
  error.value = e?.message ?? String(e);
  phase.value = "idle";
}

function reset() {
  phase.value = "idle";
  file.value = null;
  error.value = null;
  report.value = null;
  modelMessage.value = null;
  rows.value = emptyRows();
  warnings.value = [];
}

// --- revisão ------------------------------------------------------------------

function setAll(kind: ImportKind, on: boolean) {
  rows.value[kind].forEach((r) => {
    if (!r.invalid) r._on = on;
  });
}
const allOn = (kind: ImportKind) => rows.value[kind].filter((r) => !r.invalid).every((r) => r._on);
const someOn = (kind: ImportKind) => rows.value[kind].some((r) => r._on);

async function confirm_() {
  if (!canConfirm.value || !file.value) return;
  if (mode.value === "replace" && replaceImpact.value.length) {
    const ok = window.confirm(
      `Substituir vai apagar o que você já tem cadastrado (${replaceImpact.value.join(", ")}) e usar o conteúdo do arquivo no lugar.\n\nContinuar?`,
    );
    if (!ok) return;
  }
  phase.value = "saving";
  error.value = null;
  try {
    const f = fields.value;
    const data: Partial<ImportedResume> = {
      profile: {
        full_name: f.full_name.trim() || null,
        email: f.email.trim() || null,
        phone: f.phone.trim() || null,
        city: f.city.trim() || null,
        state: f.state.trim().toUpperCase() || null,
        headline: f.headline.trim() || null,
        summary: f.summary.trim() || null,
      },
    };
    for (const s of SECTIONS) {
      (data as any)[s.kind] = rows.value[s.kind].filter((r) => r._on).map(({ _on, ...item }) => item);
    }
    const res = await applyResumeImport(mode.value, data);
    report.value = res.report;
    emit("imported");

    modelMessage.value = null;
    if (asModel.value) {
      try {
        const id = await saveFileAsResumeModel(file.value, modelName.value.trim());
        modelMessage.value = `Modelo de currículo "${id}" criado a partir do arquivo.`;
      } catch (e: any) {
        modelMessage.value = `Os dados foram importados, mas o modelo não pôde ser criado: ${e?.message ?? e}`;
      }
    }
    phase.value = "done";
  } catch (e: any) {
    // o backend é "tudo ou nada": nada foi gravado, dá para corrigir e tentar de novo
    error.value = friendlyError(e);
    phase.value = "review";
  }
}

function friendlyError(e: any): string {
  const msg: string = e?.message ?? String(e);
  const m = msg.match(/"detail":"([^"]+)"/);
  return m ? m[1] : msg;
}

const addedSummary = computed(() => {
  if (!report.value) return [] as string[];
  return SECTIONS.map((s) => {
    const added = report.value!.added[s.kind] ?? 0;
    const skipped = report.value!.skipped[s.kind] ?? 0;
    if (!added && !skipped) return "";
    return `${added} ${KIND_NOUN[s.kind]} adicionado(s)${skipped ? `, ${skipped} já existia(m)` : ""}`;
  }).filter(Boolean);
});

onBeforeUnmount(() => {
  cancelled = true;
});
</script>

<template>
  <div class="importer">
    <!-- 1. enviar -->
    <div
      v-if="phase === 'idle'"
      class="drop-zone"
      :class="{ dragging: isDragging }"
      role="button"
      tabindex="0"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop="onDrop"
      @click="fileInput?.click()"
      @keydown.enter.prevent="fileInput?.click()"
      @keydown.space.prevent="fileInput?.click()"
    >
      <input ref="fileInput" type="file" accept=".pdf,.docx" hidden @change="onPick" />
      <div class="dz-icon">📄</div>
      <strong>Importar currículo</strong>
      <span>Arraste um PDF ou DOCX aqui, ou clique para escolher.</span>
      <small>Preenche automaticamente o perfil e as outras abas. Você confere antes de salvar.</small>
    </div>

    <!-- 2. lendo -->
    <div v-else-if="phase === 'reading'" class="panel">
      <div class="panel-head">
        <strong>Lendo “{{ file?.name }}”…</strong>
        <button type="button" class="ghost" @click="cancelReading">Cancelar</button>
      </div>
      <div class="bar" role="progressbar" :aria-valuenow="Math.round(progress * 100)" aria-valuemin="0" aria-valuemax="100">
        <div class="bar-fill" :style="{ width: Math.max(4, progress * 100) + '%' }"></div>
      </div>
      <p class="muted">{{ progressMessage }} Isso pode levar alguns minutos, porque a IA roda no seu computador.</p>
    </div>

    <!-- 3. revisar -->
    <div v-else-if="phase === 'review' || phase === 'saving'" class="panel">
      <div class="panel-head">
        <strong>Confira o que foi encontrado em “{{ file?.name }}”</strong>
        <button type="button" class="ghost" :disabled="phase === 'saving'" @click="reset">Descartar</button>
      </div>

      <ul v-if="warnings.length" class="warnings">
        <li v-for="w in warnings" :key="w">⚠ {{ w }}</li>
      </ul>

      <fieldset class="block" :disabled="phase === 'saving'">
        <legend>Dados pessoais</legend>
        <p v-if="existing" class="muted small">
          {{ mode === "replace"
            ? "Você já tem um perfil: no modo substituir, todos os campos abaixo sobrescrevem os atuais."
            : "Você já tem um perfil: só os campos que estão vazios nele serão preenchidos." }}
        </p>
        <div class="grid">
          <label class="f">
            <span>Nome completo<b v-if="needsIdentity"> *</b></span>
            <input v-model="fields.full_name" maxlength="200" :class="{ missing: needsIdentity && !fields.full_name.trim() }" />
          </label>
          <label class="f">
            <span>E-mail<b v-if="needsIdentity"> *</b></span>
            <input v-model="fields.email" type="email" maxlength="200" :class="{ missing: needsIdentity && !fields.email.trim() }" />
          </label>
          <label class="f"><span>Telefone</span><input v-model="fields.phone" maxlength="50" /></label>
          <label class="f"><span>Cidade</span><input v-model="fields.city" maxlength="120" /></label>
          <label class="f narrow"><span>UF</span><input v-model="fields.state" maxlength="2" /></label>
          <label class="f wide"><span>Headline</span><input v-model="fields.headline" maxlength="300" /></label>
          <label class="f full"><span>Resumo</span><textarea v-model="fields.summary" rows="3"></textarea></label>
        </div>
      </fieldset>

      <template v-for="s in SECTIONS" :key="s.kind">
        <details v-if="rows[s.kind].length" class="block" open>
          <summary>
            <label class="check-all" @click.stop>
              <input
                type="checkbox"
                :checked="allOn(s.kind)"
                :indeterminate.prop="someOn(s.kind) && !allOn(s.kind)"
                :disabled="phase === 'saving'"
                @change="setAll(s.kind, ($event.target as HTMLInputElement).checked)"
              />
            </label>
            <span class="sum-title">{{ s.label }}</span>
            <span class="count">{{ rows[s.kind].filter((r) => r._on).length }}/{{ rows[s.kind].length }}</span>
          </summary>

          <div v-if="s.inline" class="chips">
            <label v-for="(r, i) in rows[s.kind]" :key="i" class="chip" :class="{ off: !r._on }">
              <input v-model="r._on" type="checkbox" :disabled="phase === 'saving'" />
              {{ s.title(r) }}
            </label>
          </div>

          <ul v-else class="items">
            <li v-for="(r, i) in rows[s.kind]" :key="i" class="item" :class="{ off: !r._on, bad: r.invalid }">
              <input v-model="r._on" type="checkbox" :disabled="!!r.invalid || phase === 'saving'" />
              <div class="item-body">
                <strong>{{ s.title(r) }}</strong>
                <div v-if="s.sub?.(r)" class="muted small">{{ s.sub(r) }}</div>
                <div v-if="r.invalid" class="invalid">Não dá para salvar: {{ r.invalid }}. Adicione manualmente depois.</div>
                <pre v-if="s.desc?.(r)" class="desc">{{ s.desc(r) }}</pre>
              </div>
            </li>
          </ul>
        </details>
      </template>

      <fieldset class="block" :disabled="phase === 'saving'">
        <legend>Como salvar</legend>
        <template v-if="existing">
          <label class="radio">
            <input v-model="mode" type="radio" value="merge" />
            <span><b>Mesclar</b> — acrescenta o que ainda não existe e não mexe no que você já cadastrou (recomendado)</span>
          </label>
          <label class="radio">
            <input v-model="mode" type="radio" value="replace" />
            <span><b>Substituir</b> — troca as seções importadas pelo conteúdo do arquivo</span>
          </label>
          <p v-if="replaceImpact.length" class="warn small">
            Será apagado: {{ replaceImpact.join(", ") }}.
          </p>
        </template>

        <label class="radio">
          <input v-model="asModel" type="checkbox" />
          <span><b>Usar este arquivo também como modelo de currículo</b> (copia só o visual, não o conteúdo)</span>
        </label>
        <label v-if="asModel" class="f model-name">
          <span>Nome do modelo</span>
          <input v-model="modelName" maxlength="40" />
        </label>
      </fieldset>

      <p v-if="error" class="error">Erro: {{ error }}</p>
      <p v-if="identityMissing" class="warn small">Preencha nome e e-mail para criar o perfil.</p>

      <div class="actions">
        <button type="button" class="primary" :disabled="!canConfirm || phase === 'saving'" @click="confirm_">
          {{ phase === "saving" ? (asModel ? "Salvando (o modelo pode demorar)…" : "Salvando…") : `Importar ${selectedCount} item(ns)` }}
        </button>
        <button type="button" class="ghost" :disabled="phase === 'saving'" @click="reset">Cancelar</button>
      </div>
    </div>

    <!-- 4. pronto -->
    <div v-else class="panel done">
      <div class="panel-head">
        <strong>✔ Currículo importado</strong>
      </div>
      <ul class="summary">
        <li v-for="l in addedSummary" :key="l">{{ l }}</li>
        <li v-if="!addedSummary.length">Dados pessoais atualizados.</li>
      </ul>
      <ul v-if="report?.invalid.length" class="warnings">
        <li v-for="w in report.invalid" :key="w">⚠ Não importado: {{ w }}</li>
      </ul>
      <p v-if="modelMessage" class="muted">{{ modelMessage }}</p>
      <p class="muted small">Revise nas abas (Experiências, Formação, Habilidades…) e ajuste o que precisar.</p>
      <div class="actions">
        <button type="button" class="ghost" @click="reset">Importar outro arquivo</button>
      </div>
    </div>

    <p v-if="error && phase === 'idle'" class="error">Erro: {{ error }}</p>
  </div>
</template>

<style scoped>
.importer { margin-bottom: 1.5rem; color: #222; }

.drop-zone {
  display: flex; flex-direction: column; align-items: center; gap: 0.25rem; text-align: center;
  padding: 1.4rem 1rem; border: 2px dashed #b9a3c9; border-radius: 8px; background: #fbf8fd; cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}
.drop-zone:hover, .drop-zone:focus-visible { border-color: #7a1fa2; background: #f4ebfa; outline: none; }
.drop-zone.dragging { border-color: #7a1fa2; background: #eadaf5; }
.dz-icon { font-size: 1.8rem; }
.drop-zone small { color: #666; }

.panel { background: #fff; border: 1px solid #e0e0e0; border-radius: 8px; padding: 1rem; }
.panel.done { border-color: #1b7a2e; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; margin-bottom: 0.75rem; }

.bar { height: 10px; background: #ece4f2; border-radius: 6px; overflow: hidden; }
.bar-fill { height: 100%; background: linear-gradient(90deg, #7a1fa2, #b219c9); transition: width 0.4s; }

.muted { color: #666; }
.small { font-size: 0.8rem; }
.error { color: #b00020; font-size: 0.9rem; }
.warn { color: #9a5b00; }
.warnings { list-style: none; margin: 0 0 0.75rem; padding: 0.5rem 0.75rem; background: #fff7e0; border: 1px solid #f0d68a; border-radius: 6px; font-size: 0.85rem; color: #6b4a00; }
.warnings li + li { margin-top: 0.25rem; }

.block { border: 1px solid #e6e6e6; border-radius: 6px; margin: 0 0 0.75rem; padding: 0.6rem 0.8rem; background: #fff; min-width: 0; }
fieldset.block legend { font-weight: 600; font-size: 0.9rem; padding: 0 0.3rem; }
details.block > summary { display: flex; align-items: center; gap: 0.5rem; cursor: pointer; font-weight: 600; list-style: none; }
details.block > summary::-webkit-details-marker { display: none; }
details.block > summary::before { content: "▸"; color: #7a1fa2; }
details.block[open] > summary::before { content: "▾"; }
.sum-title { flex: 1; }
.count { font-weight: 400; color: #666; font-size: 0.8rem; }
.check-all { display: inline-flex; }

.grid { display: flex; flex-wrap: wrap; gap: 0.6rem; }
.f { display: flex; flex-direction: column; flex: 1 1 200px; min-width: 0; }
.f.narrow { flex: 0 0 70px; }
.f.wide { flex: 2 1 300px; }
.f.full { flex: 1 1 100%; }
.f span { font-size: 0.78rem; font-weight: 600; margin-bottom: 0.15rem; }
.f input, .f textarea {
  padding: 0.4rem; border: 1px solid #ccc; border-radius: 4px; font: inherit; font-size: 0.9rem; color: #222; background: #fff;
}
.f input.missing { border-color: #b00020; background: #fff5f6; }
.f input:disabled, .f textarea:disabled { background: #f0f0f0; color: #888; }
.f.model-name { margin: 0.4rem 0 0 1.6rem; max-width: 320px; }

.items { list-style: none; margin: 0.6rem 0 0; padding: 0; }
.item { display: flex; align-items: flex-start; gap: 0.6rem; padding: 0.5rem 0; border-top: 1px solid #f0f0f0; }
.item > input { margin-top: 0.3rem; }
.item.off .item-body { opacity: 0.45; }
.item.bad { background: #fff5f6; }
.item-body { flex: 1; min-width: 0; }
.invalid { color: #b00020; font-size: 0.8rem; margin-top: 0.15rem; }
.desc { margin: 0.35rem 0 0; font: inherit; font-size: 0.82rem; white-space: pre-wrap; color: #444; max-height: 7.5em; overflow: auto; }

.chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.6rem; }
.chip { display: inline-flex; align-items: center; gap: 0.3rem; background: #f3eaf8; border: 1px solid #d9c3e6; border-radius: 14px; padding: 0.15rem 0.6rem; font-size: 0.82rem; cursor: pointer; }
.chip.off { opacity: 0.45; background: #f3f3f3; border-color: #ddd; }

.radio { display: flex; gap: 0.5rem; align-items: flex-start; margin: 0.35rem 0; font-size: 0.88rem; }
.radio input { margin-top: 0.2rem; }

.summary { margin: 0 0 0.5rem 1.1rem; padding: 0; }

.actions { display: flex; gap: 0.5rem; margin-top: 0.75rem; }
button { font: inherit; }
button.primary { background: #7a1fa2; color: #fff; border: 0; padding: 0.55rem 1.1rem; border-radius: 4px; cursor: pointer; }
button.primary:disabled { opacity: 0.5; cursor: not-allowed; }
button.ghost { background: transparent; color: #333; border: 1px solid #ccc; padding: 0.4rem 0.8rem; border-radius: 4px; cursor: pointer; font-size: 0.85rem; }
button.ghost:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
