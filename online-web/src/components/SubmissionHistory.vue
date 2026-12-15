<script setup lang="ts">
defineProps<{ history:Array<{id:number;version:number;node_key:string;status:string;attempts?:Array<{id:number;kind:string;status:string;source_job_id:number|null}>}> }>()
defineEmits<{ view:[id:number] }>()
const labels:Record<string,string>={queued:'排队中',running:'验收中',passed:'通过',failed:'未通过',pending:'前置未满足',system_error:'服务异常'}
</script>
<template><section class="panel"><h2>提交历史</h2><div v-for="s in history" :key="s.id">
  <p>V{{ s.version }} · {{ s.node_key }} · {{ labels[s.status]||s.status }} <button @click="$emit('view',s.id)">查看快照</button></p>
  <small v-for="a in s.attempts||[]" :key="a.id">尝试 #{{ a.id }} · {{ a.kind }} · {{ labels[a.status]||a.status }}<template v-if="a.source_job_id"> · 来源 #{{ a.source_job_id }}</template><br></small>
</div></section></template>

