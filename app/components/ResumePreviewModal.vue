<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";

const props = defineProps<{
  previewKey: string;
  title?: string;
}>();

const emit = defineEmits<{
  close: [];
}>();

const API_BASE = "http://127.0.0.1:8008";
const pdfUrl = `${API_BASE}/api/resume/preview/${props.previewKey}/pdf?t=${Date.now()}`;

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") emit("close");
}

onMounted(() => {
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", onKeydown);
});

onUnmounted(() => {
  document.body.style.overflow = "";
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="modal-backdrop" @click.self="emit('close')">
    <div class="modal">
      <header class="modal-header">
        <h3>{{ title || "Prévia do currículo" }}</h3>
        <div class="header-actions">
          <a :href="pdfUrl" target="_blank" class="btn-link">Abrir em nova aba</a>
          <button class="btn-close" title="Fechar (Esc)" @click="emit('close')">✕</button>
        </div>
      </header>
      <div class="modal-body">
        <iframe :src="pdfUrl" class="pdf-frame"></iframe>
      </div>
    </div>
  </div>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.65);
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem;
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
  max-width: 920px;
  height: 92vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.35);
}
.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.75rem 1.25rem;
  border-bottom: 1px solid #e0e0e0;
  background: #fafafa;
}
.modal-header h3 {
  margin: 0;
  font-size: 1.05rem;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}
.btn-link {
  font-size: 0.85rem;
  color: #7a1fa2;
  text-decoration: none;
  padding: 0.3rem 0.6rem;
  border-radius: 4px;
}
.btn-link:hover {
  background: #f5ebfa;
}
.btn-close {
  background: transparent;
  border: 0;
  cursor: pointer;
  font-size: 1.2rem;
  color: #666;
  padding: 0.2rem 0.6rem;
  border-radius: 4px;
}
.btn-close:hover {
  background: #f0f0f0;
  color: #b00020;
}
.modal-body {
  flex: 1;
  overflow: hidden;
}
.pdf-frame {
  width: 100%;
  height: 100%;
  border: 0;
}
</style>