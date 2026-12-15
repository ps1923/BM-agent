<script setup lang="ts">
import type { Job } from '../types/online'
defineProps<{job:Job|null}>()
const emit=defineEmits<{goToNode:[key:string]}>()
const labels:Record<string,string>={queued:'排队中',running:'验收中',passed:'通过',failed:'未通过',pending:'前置未满足',system_error:'验收服务异常'}
</script>
<template><section v-if="job" class="panel">
  <h3>作业 #{{ job.id }} · {{ labels[job.status]||job.status }}</h3>
  <p v-if="job.kind">{{ job.kind }} · V{{ job.version }}</p>
  <ul v-if="job.nodeResults?.length"><li v-for="n in job.nodeResults" :key="n.nodeKey">
    {{ n.nodeKey }} · {{ labels[n.status]||n.status }}<template v-if="n.blockedBy?.length">，等待 {{ n.blockedBy.join('、') }}</template>
    <template v-else-if="n.executed===false">，本次未执行</template>
    <button v-if="n.status==='failed'||n.status==='blocked'" @click="emit('goToNode',n.nodeKey)">查看 {{ n.nodeKey }} 节点</button></li></ul>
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

