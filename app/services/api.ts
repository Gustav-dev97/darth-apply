const API_BASE = "http://127.0.0.1:8008";

// --- Types -------------------------------------------------------------------

export interface Experience {
  id: number;
  company: string;
  role: string;
  location: string | null;
  start_date: string;
  end_date: string | null;
  is_current: boolean;
  description: string | null;
}

export interface ExperienceInput {
  company: string;
  role: string;
  location?: string | null;
  start_date: string;
  end_date?: string | null;
  is_current?: boolean;
  description?: string | null;
}

export interface Education {
  id: number;
  institution: string;
  degree: string;
  field_of_study: string | null;
  start_date: string;
  end_date: string | null;
  is_current: boolean;
}

export interface EducationInput {
  institution: string;
  degree: string;
  field_of_study?: string | null;
  start_date: string;
  end_date?: string | null;
  is_current?: boolean;
}

export interface Skill {
  id: number;
  name: string;
  category: string | null;
  proficiency: number | null;
}

export interface SkillInput {
  name: string;
  category?: string | null;
  proficiency?: number | null;
}

export interface Link {
  id: number;
  name: string;
  url: string;
}

export interface LinkInput {
  name: string;
  url: string;
}

export interface Project {
  id: number;
  name: string;
  link: string | null;
  description: string | null;
  start_date: string | null;
  end_date: string | null;
}

export interface ProjectInput {
  name: string;
  link?: string | null;
  description?: string | null;
  start_date?: string | null;
  end_date?: string | null;
}

export interface Course {
  id: number;
  name: string;
  institution: string | null;
  completion_date: string | null;
  description: string | null;
}

export interface CourseInput {
  name: string;
  institution?: string | null;
  completion_date?: string | null;
  description?: string | null;
}

export interface Language {
  id: number;
  name: string;
  level: string | null;
  details: string | null;
}

export interface LanguageInput {
  name: string;
  level?: string | null;
  details?: string | null;
}

export interface Award {
  id: number;
  title: string;
  issuer: string | null;
  date: string | null;
  description: string | null;
}

export interface AwardInput {
  title: string;
  issuer?: string | null;
  date?: string | null;
  description?: string | null;
}

export interface UserProfile {
  id: number;
  full_name: string;
  email: string;
  phone: string | null;
  city: string | null;
  state: string | null;
  headline: string | null;
  summary: string | null;
  created_at: string;
  updated_at: string;
  experiences: Experience[];
  educations: Education[];
  skills: Skill[];
  links: Link[];
  projects: Project[];
  courses: Course[];
  languages: Language[];
  awards: Award[];
}

export interface UserProfileInput {
  full_name: string;
  email: string;
  phone?: string | null;
  city?: string | null;
  state?: string | null;
  headline?: string | null;
  summary?: string | null;
}

export interface AtsCheck {
  name: string;
  passed: boolean;
  detail?: string;
}

export interface AtsResult {
  passed: boolean;
  checks: AtsCheck[];
}

export interface ResumeTemplate {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
}

export interface ResumeGenerateResult {
  model_id: string;
  docx_path: string;
  pdf_path: string | null;
  libreoffice_available: boolean;
  docx_ats: AtsResult;
  pdf_ats: AtsResult | null;
}

// --- Helpers -----------------------------------------------------------------

async function _req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (res.status === 204) return undefined as T;
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`${init?.method ?? "GET"} ${url} failed (${res.status}): ${detail}`);
  }
  return res.json();
}

// --- Profile -----------------------------------------------------------------

export async function getProfile(): Promise<UserProfile | null> {
  const res = await fetch(`${API_BASE}/api/profile`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function saveProfile(input: UserProfileInput): Promise<UserProfile> {
  return _req<UserProfile>(`${API_BASE}/api/profile`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

// --- Experience --------------------------------------------------------------

export async function createExperience(input: ExperienceInput): Promise<Experience> {
  return _req<Experience>(`${API_BASE}/api/profile/experiences`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateExperience(id: number, input: ExperienceInput): Promise<Experience> {
  return _req<Experience>(`${API_BASE}/api/profile/experiences/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteExperience(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/experiences/${id}`, { method: "DELETE" });
}

// --- Education ---------------------------------------------------------------

export async function createEducation(input: EducationInput): Promise<Education> {
  return _req<Education>(`${API_BASE}/api/profile/educations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateEducation(id: number, input: EducationInput): Promise<Education> {
  return _req<Education>(`${API_BASE}/api/profile/educations/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteEducation(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/educations/${id}`, { method: "DELETE" });
}

// --- Skill -------------------------------------------------------------------

export async function createSkill(input: SkillInput): Promise<Skill> {
  return _req<Skill>(`${API_BASE}/api/profile/skills`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateSkill(id: number, input: SkillInput): Promise<Skill> {
  return _req<Skill>(`${API_BASE}/api/profile/skills/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteSkill(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/skills/${id}`, { method: "DELETE" });
}

// --- Link --------------------------------------------------------------------

export async function createLink(input: LinkInput): Promise<Link> {
  return _req<Link>(`${API_BASE}/api/profile/links`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteLink(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/links/${id}`, { method: "DELETE" });
}

// --- Project -----------------------------------------------------------------

export async function createProject(input: ProjectInput): Promise<Project> {
  return _req<Project>(`${API_BASE}/api/profile/projects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteProject(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/projects/${id}`, { method: "DELETE" });
}

// --- Course ------------------------------------------------------------------

export async function createCourse(input: CourseInput): Promise<Course> {
  return _req<Course>(`${API_BASE}/api/profile/courses`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteCourse(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/courses/${id}`, { method: "DELETE" });
}

// --- Language ----------------------------------------------------------------

export async function createLanguage(input: LanguageInput): Promise<Language> {
  return _req<Language>(`${API_BASE}/api/profile/languages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateLanguage(id: number, input: LanguageInput): Promise<Language> {
  return _req<Language>(`${API_BASE}/api/profile/languages/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteLanguage(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/languages/${id}`, { method: "DELETE" });
}

// --- Award -------------------------------------------------------------------

export async function createAward(input: AwardInput): Promise<Award> {
  return _req<Award>(`${API_BASE}/api/profile/awards`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateAward(id: number, input: AwardInput): Promise<Award> {
  return _req<Award>(`${API_BASE}/api/profile/awards/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteAward(id: number): Promise<void> {
  await _req<void>(`${API_BASE}/api/profile/awards/${id}`, { method: "DELETE" });
}

// --- Resume / AI -------------------------------------------------------------

export async function enhanceSummary(raw_summary: string): Promise<string> {
  const res = await _req<{ enhanced_summary: string }>(`${API_BASE}/api/resume/enhance-summary`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_summary }),
  });
  return res.enhanced_summary;
}

export async function getResumeTemplates(): Promise<ResumeTemplate[]> {
  return _req<ResumeTemplate[]>(`${API_BASE}/api/resume/templates`);
}

export async function generateResume(model_id: string): Promise<ResumeGenerateResult> {
  return _req<ResumeGenerateResult>(
    `${API_BASE}/api/resume/generate?model_id=${encodeURIComponent(model_id)}`,
    { method: "POST" }
  );
}

export async function deleteResumeTemplate(model_id: string): Promise<void> {
  await _req<void>(`${API_BASE}/api/resume/templates/${encodeURIComponent(model_id)}`, {
    method: "DELETE",
  });
}

export function resumeDownloadUrl(model_id: string, fmt: "docx" | "pdf"): string {
  return `${API_BASE}/api/resume/download/${model_id}/${fmt}`;
}

export async function enhanceDescription(
  raw_text: string,
  context_type: "experience" | "project" | "course",
  context_title?: string
): Promise<string> {
  const res = await _req<{ enhanced_text: string }>(`${API_BASE}/api/resume/enhance-description`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text, context_type, context_title }),
  });
  return res.enhanced_text;
}

export async function getTemplateDetail(model_id: string): Promise<{
  style: any;
  builtin: boolean;
  preference_note: string;
}> {
  return _req(`${API_BASE}/api/resume/templates/${encodeURIComponent(model_id)}`);
}

export async function updateTemplate(
  model_id: string,
  style: any,
  preference_note?: string,
): Promise<void> {
  await _req<void>(`${API_BASE}/api/resume/templates/${encodeURIComponent(model_id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ style, preference_note }),
  });
}
// --- Importar currículo (PDF/DOCX) -------------------------------------------

export type ImportKind =
  | "experiences"
  | "educations"
  | "skills"
  | "links"
  | "projects"
  | "courses"
  | "languages"
  | "awards";

export interface ImportedItem {
  /** Preenchido pelo backend quando o item não pode ser salvo (ex.: "sem data de início"). */
  invalid?: string;
  [field: string]: any;
}

export interface ImportedResume {
  profile: {
    full_name: string | null;
    email: string | null;
    phone: string | null;
    city: string | null;
    state: string | null;
    headline: string | null;
    summary: string | null;
  };
  experiences: ImportedItem[];
  educations: ImportedItem[];
  skills: ImportedItem[];
  links: ImportedItem[];
  projects: ImportedItem[];
  courses: ImportedItem[];
  languages: ImportedItem[];
  awards: ImportedItem[];
  warnings: string[];
}

export interface ImportJob {
  status: "running" | "done" | "error";
  progress: number; // 0..1
  message: string;
  result: ImportedResume | null;
  error: string | null;
}

export interface ImportReport {
  added: Partial<Record<ImportKind, number>>;
  skipped: Partial<Record<ImportKind, number>>;
  invalid: string[];
}

/** Envia o arquivo e devolve o id da tarefa (a leitura com IA roda em segundo plano). */
export async function startResumeImport(file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file);
  const res = await _req<{ job_id: string }>(`${API_BASE}/api/profile/import-resume`, {
    method: "POST",
    body,
  });
  return res.job_id;
}

export async function getResumeImportJob(jobId: string): Promise<ImportJob> {
  return _req<ImportJob>(`${API_BASE}/api/profile/import-resume/${encodeURIComponent(jobId)}`);
}

export async function applyResumeImport(
  mode: "merge" | "replace",
  data: Partial<ImportedResume>,
): Promise<{ report: ImportReport; profile: UserProfile }> {
  return _req(`${API_BASE}/api/profile/import-resume/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, data }),
  });
}

/**
 * Usa o mesmo arquivo como modelo de layout (opcional): analisa o visual e salva.
 * Reaproveita /analyze-style e /save-style do editor de modelos.
 */
export async function saveFileAsResumeModel(file: File, modelName: string): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  const analyzed = await _req<{ style: any }>(`${API_BASE}/api/resume/analyze-style`, {
    method: "POST",
    body: form,
  });
  const base =
    modelName.replace(/[^a-zA-Z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 30) || "meu_modelo";
  for (let n = 1; n <= 20; n++) {
    const model_id = n === 1 ? base : `${base}_${n}`;
    const res = await fetch(`${API_BASE}/api/resume/save-style`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style: { ...analyzed.style, name: modelName || model_id }, model_id }),
    });
    if (res.ok) return model_id;
    if (res.status !== 409) throw new Error(`Falha ao salvar o modelo (${res.status}): ${await res.text()}`);
  }
  throw new Error("Não consegui escolher um nome livre para o modelo.");
}
