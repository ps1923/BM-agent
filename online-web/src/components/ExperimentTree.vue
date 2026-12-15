<script setup lang="ts">
import { computed } from 'vue'
import type { LabNode } from '../types/online'
const props=defineProps<{nodes:LabNode[];selected:string}>()
const emit=defineEmits<{select:[key:string]}>()
const ordered=computed(()=>{
  const out:Array<{node:LabNode;depth:number}>=[]
  const visit=(parent:string|null,depth:number)=>{
    for(const n of props.nodes.filter(n=>n.parentKey===parent)) {
      out.push({node:n,depth});visit(n.key,depth+1)
    }
  }
  visit(null,0);return out
})
const labels:Record<string,string>={not_started:'未开始',queued:'排队中',running:'验收中',passed:'通过',
  failed:'失败',pending:'前置未满足',recheck_required:'待复验',system_error:'系统异常'}
</script>
<template><nav class="tree"><h3>实验节点</h3>
  <button v-for="{node,depth} in ordered" :key="node.key" :class="['state-'+node.status,{active:selected===node.key}]"
    :style="{paddingLeft:(10+depth*15)+'px'}" @click="emit('select',node.key)">
    {{ node.title }} <small>{{ labels[node.status] || node.status }}<template v-if="node.blockedBy?.length"> · 等待 {{ node.blockedBy.join('、') }}</template></small>
  </button>
</nav></template>

