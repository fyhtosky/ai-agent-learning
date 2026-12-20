<script setup>
defineProps({
  tool: { type: Object, required: true },   // { name, arguments, result }
})
</script>

<template>
  <div class="tool">
    <div class="call">🔧 {{ tool.name }}({{ tool.arguments }})</div>
    <div v-if="tool.result" class="res">↳ {{ tool.result }}</div>
  </div>
</template>

<style scoped>
.tool {
  align-self: flex-start;
  max-width: 78%;
  border: 1px dashed var(--tool);
  color: var(--tool);
  border-radius: 8px;
  padding: 8px 12px;
  font: 12px/1.5 ui-monospace, Menlo, monospace;
  word-break: break-all;
}
.res { color: var(--dim); margin-top: 4px; white-space: pre-wrap; }
</style>
