<script setup>
import { ref } from 'vue'

const props = defineProps({
  busy: Boolean,
})
const emit = defineEmits(['send'])

const text = ref('')

function submit() {
  const t = text.value.trim()
  if (!t || props.busy) return
  emit('send', t)
  text.value = ''
}
</script>

<template>
  <form class="input-bar" @submit.prevent="submit">
    <input
      v-model="text"
      :disabled="busy"
      placeholder="给 Agent 下一个任务，例如：在 ./demo-todo 创建 TODO 应用骨架…"
      autocomplete="off"
    />
    <button :disabled="busy || !text.trim()">
      {{ busy ? '运行中…' : '发送' }}
    </button>
  </form>
</template>

<style scoped>
.input-bar { display: flex; gap: 10px; padding: 14px 20px; border-top: 1px solid var(--line); }
input {
  flex: 1;
  background: var(--panel);
  border: 1px solid var(--line);
  color: var(--text);
  border-radius: 8px;
  padding: 10px 14px;
  font: inherit;
  outline: none;
}
input:focus { border-color: var(--accent); }
button {
  background: var(--accent);
  color: #fff;
  border: 0;
  border-radius: 8px;
  padding: 10px 22px;
  font: inherit;
  cursor: pointer;
}
button:disabled { opacity: .45; cursor: not-allowed; }
</style>
