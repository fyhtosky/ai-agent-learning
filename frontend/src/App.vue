<script setup>
import ChatLog from './components/ChatLog.vue'
import ChatInput from './components/ChatInput.vue'
import { useAgentChat } from './composables/useAgentChat'

// 组合式函数：状态与 SSE 逻辑都在这里，组件只负责渲染
const { logs, busy, send } = useAgentChat()
</script>

<template>
  <header>
    <b>MiniAgent</b>
    Vue 3 工程版 · SSE 流式 · Week 1 手写 Agent
  </header>

  <ChatLog :logs="logs" />
  <ChatInput :busy="busy" @send="send" />
</template>

<style scoped>
header {
  padding: 14px 20px;
  border-bottom: 1px solid var(--line);
  color: var(--dim);
  font-size: 13px;
}
header b { color: var(--text); font-size: 15px; margin-right: 8px; }
</style>
