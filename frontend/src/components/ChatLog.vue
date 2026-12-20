<script setup>
import { ref, watch, nextTick } from 'vue'
import ToolCard from './ToolCard.vue'

const props = defineProps({
  logs: { type: Array, required: true },    // useAgentChat 的事件渲染队列
})
const logEl = ref(null)

// 自动滚动：logs 任何变化（新增/token 追加/结果回填）都滚到底部
watch(
  () => props.logs,                          // 引用不变，用 deep 捕获内部变更
  () => nextTick(() => {
    if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight
  }),
  { deep: true },
)
</script>

<template>
  <div ref="logEl" class="log">
    <template v-for="(item, i) in logs" :key="i">
      <div v-if="item.type === 'user'" class="msg user">{{ item.text }}</div>

      <div v-else-if="item.type === 'assistant'" class="msg bot">
        {{ item.text }}<span v-if="item.streaming" class="cursor">▌</span>
      </div>

      <ToolCard v-else-if="item.type === 'tool'" :tool="item" />

      <div v-else-if="item.type === 'status'" class="status">· {{ item.message }}</div>
      <div v-else-if="item.type === 'error'" class="error">❌ {{ item.message }}</div>
    </template>
  </div>
</template>

<style scoped>
.log {
  flex: 1;
  min-height: 0;   /* flex 子项默认不可收缩到内容以下，没有它 overflow 不生效 */
  overflow-y: auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.msg {
  max-width: 78%;
  padding: 10px 14px;
  border-radius: 10px;
  white-space: pre-wrap;
  word-break: break-word;
}
.user { align-self: flex-end; background: var(--accent); color: #fff; border-bottom-right-radius: 3px; }
.bot { align-self: flex-start; background: var(--panel); border: 1px solid var(--line); border-bottom-left-radius: 3px; }
.cursor { animation: blink 1s steps(1) infinite; color: var(--accent); }
@keyframes blink { 50% { opacity: 0; } }
.status { align-self: center; color: var(--dim); font-size: 12px; }
.error { align-self: center; color: var(--err); font-size: 13px; }
</style>
