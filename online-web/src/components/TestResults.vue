<script setup lang="ts">
import type { Job } from '../types/online'
defineProps<{job:Job|null}>()
</script>
<template><section v-if="job" class="panel">
  <h3>作业 #{{ job.id }} · {{ job.status }}</h3>
  <p v-if="job.result?.error">{{ job.result.error }}</p>
  <p v-if="job.result?.missingPrerequisites?.length">缺少已通过节点：{{ job.result.missingPrerequisites.join('、') }}</p>
  <p v-if="job.result?.total !== undefined">通过 {{ job.result.passedCount }} / {{ job.result.total }}
    · {{ job.result.elapsedMs }} ms · 峰值 {{ job.result.peakBytes }} bytes</p>
  <table><thead><tr><th>节点</th><th>输入</th><th>预期</th><th>实际</th><th>结果</th></tr></thead>
    <tbody><tr v-for="(c,i) in job.result?.cases" :key="i"><td>{{ c.nodeKey }}</td>
      <td>{{ c.input === undefined ? '隐藏用例' : JSON.stringify(c.input) }}</td>
      <td>{{ c.expected === undefined ? '—' : JSON.stringify(c.expected) }}</td>
      <td>{{ c.actual === undefined ? (c.error || '—') : JSON.stringify(c.actual) }}</td>
      <td>{{ c.passed ? '通过' : '未通过' }}</td></tr></tbody></table>
</section></template>

