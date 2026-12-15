<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { online } from '../api/online'
import type { Publication } from '../types/online'
const items=ref<Publication[]>([]), error=ref(''), busy=ref(false), router=useRouter()
onMounted(async()=>{try {items.value=await online.list()} catch(e){error.value=(e as Error).message}})
async function open(p:Publication) {
  busy.value=true; error.value=''
  try { const project=await online.open(p.id); await router.push('/tree/'+project.projectId) }
  catch(e){error.value=(e as Error).message} finally{busy.value=false}
}
</script>
<template><main class="page"><h1>我的在线实验</h1><p role="alert">{{ error }}</p>
  <section v-for="p in items" :key="p.id" class="panel"><h2>{{ p.title }}</h2>
    <p>{{ p.class_name }} · {{ p.status }} · 截止 {{ p.deadline }}</p>
    <button :disabled="busy" @click="open(p)">进入实验树</button></section>
  <p v-if="!items.length">暂无已发布实验。</p>
</main></template>

