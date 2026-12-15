<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { online } from '../api/online'
import type { Project, LabNode } from '../types/online'
const route=useRoute(), router=useRouter(), project=ref<Project|null>(null), error=ref(''), zoom=ref(1)
let refreshTimer:ReturnType<typeof setInterval>|undefined
watch(()=>route.params.projectId,async id=>{
  if(refreshTimer) clearInterval(refreshTimer)
  const projectId=Number(id)
  try { project.value=await online.project(projectId) } catch(e){error.value=(e as Error).message}
  refreshTimer=setInterval(async()=>{
    try { const next=await online.project(projectId); if(String(route.params.projectId)===String(projectId)) project.value=next }
    catch(e){error.value=(e as Error).message}
  },2000)
},{immediate:true})
onBeforeUnmount(()=>{if(refreshTimer)clearInterval(refreshTimer)})
const layout=computed(()=>{
  const positions:Array<{node:LabNode;x:number;y:number}>=[]
  let leaf=0
  function visit(n:LabNode,depth:number):number {
    const children=project.value!.nodes.filter(c=>c.parentKey===n.key)
    const xs=children.map(c=>visit(c,depth+1))
    const x=xs.length?(xs[0]+xs[xs.length-1])/2:110+leaf++*230
    positions.push({node:n,x,y:50+depth*125});return x
  }
  const root=project.value?.nodes.find(n=>n.parentKey===null)
  if(root) visit(root,0)
  const edges=positions.flatMap(p=>{
    const parent=positions.find(x=>x.node.key===p.node.parentKey)
    return parent?[{x1:parent.x,y1:parent.y+28,x2:p.x,y2:p.y-28}]:[]
  })
  return {positions,edges,width:Math.max(440,leaf*230),height:Math.max(250,...positions.map(p=>p.y+65))}
})
function enter(key:string){void router.push('/work/'+route.params.projectId+'/'+key)}
const labels:Record<string,string>={not_started:'未开始',queued:'排队中',running:'验收中',passed:'已通过',failed:'未通过',
  pending:'前置未满足',recheck_required:'待复验',system_error:'服务异常'}
</script>
<template><main class="page wide"><div class="toolbar"><button @click="router.push('/student')">实验列表</button>
  <h1>{{ project?.title || '实验树' }}</h1><button @click="zoom=Math.max(.5,zoom-.1)">缩小</button>
  <span>{{ Math.round(zoom*100) }}%</span><button @click="zoom=Math.min(1.5,zoom+.1)">放大</button>
  <button @click="zoom=1">重置</button></div><p role="alert">{{ error }}</p>
  <p>点击任意节点进入工作台。连线表示画布归属，验收依赖见节点指引。</p>
  <p v-if="project?.completed" role="status">实验已完成</p>
  <div class="canvas-scroll" v-if="project">
    <div :style="{width:layout.width*zoom+'px',height:layout.height*zoom+'px'}">
      <div class="canvas-tree" :style="{width:layout.width+'px',height:layout.height+'px',transform:'scale('+zoom+')'}">
        <svg :width="layout.width" :height="layout.height" aria-hidden="true">
          <line v-for="(e,i) in layout.edges" :key="i" v-bind="e" stroke="#879dbb" stroke-width="2" />
        </svg>
        <button v-for="p in layout.positions" :key="p.node.key" :class="['canvas-node','state-'+p.node.status]"
          :style="{left:p.x+'px',top:p.y+'px'}" @click="enter(p.node.key)">
          {{ p.node.title }} <small>{{ labels[p.node.status]||p.node.status }}<template v-if="p.node.blockedBy?.length"> · 等待 {{ p.node.blockedBy.join('、') }}</template></small></button>
      </div>
    </div>
  </div>
</main></template>

