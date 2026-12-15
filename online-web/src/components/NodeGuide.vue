<script setup lang="ts">
import type { LabNode } from '../types/online'
defineProps<{ node:LabNode }>()
</script>
<template><aside class="panel"><h2>当前任务</h2><p>{{ node.task }}</p><h3>入口</h3><code>{{ node.entry }}</code>
  <h3>知识点</h3><p>{{ node.concept }}</p><h3>验收范围</h3><p>{{ node.scope.join(' → ') }}</p>
  <h3>公开输入</h3><p v-for="(args,i) in node.publicInputs" :key="i">{{ JSON.stringify(args) }}</p>
</aside></template>

