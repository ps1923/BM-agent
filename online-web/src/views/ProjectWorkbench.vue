<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { online } from '../api/online'
import { ApiError } from '../api/client'
import { user } from '../session'
import { useProjectStore } from '../stores/project'
import { useSubmissionStore } from '../stores/submission'
import { draftKey, localDraft, type LocalDraft } from '../services/localDraft'
import type { Job } from '../types/online'
import CodeEditor from '../components/CodeEditor.vue'
import ExperimentTree from '../components/ExperimentTree.vue'
import TestResults from '../components/TestResults.vue'
import ProjectFiles from '../components/ProjectFiles.vue'
import NodeGuide from '../components/NodeGuide.vue'
import SubmissionHistory from '../components/SubmissionHistory.vue'
import SaveNodeDialog from '../components/SaveNodeDialog.vue'
const route=useRoute(), router=useRouter(), store=useProjectStore(), submissions=useSubmissionStore()
const key=ref(''), file=ref(''), content=ref(''), baseContent=ref(''), baseVersion=ref(0)
const error=ref(''), notice=ref(''), saving=ref(false), ready=ref(false), conflict=ref(false)
const requestId=ref<string>(), showConfirm=ref(false), history=ref<Awaited<ReturnType<typeof online.history>>>([])
const customArgs=ref('')
const historical=ref<Record<string,string>|null>(null), historyLabel=ref('')
const historicalJob=ref<Job|null>(null)
const project=computed(()=>store.project)
const node=computed(()=>project.value?.nodes.find(n=>n.key===key.value))
const visible=computed(()=>historical.value || project.value?.files || {})
const display=computed(()=>historical.value ? visible.value[file.value] || '' :
  file.value===node.value?.file ? content.value : visible.value[file.value] || '')
const readOnly=computed(()=>!ready.value || saving.value || !!historical.value || file.value!==node.value?.file)
const dirty=computed(()=>content.value!==baseContent.value)
let timer:ReturnType<typeof setTimeout>|undefined
let activeDraftKey='', loadGeneration=0
function clearTimer(){if(timer) clearTimeout(timer);timer=undefined}
async function flush() {
  clearTimer()
  if(!activeDraftKey || !ready.value) return
  const draft:LocalDraft={key:activeDraftKey,content:content.value,baseContent:baseContent.value,
    baseVersion:baseVersion.value,requestId:requestId.value}
  try {
    if(draft.content===draft.baseContent && !draft.requestId) await localDraft.remove(draft.key)
    else await localDraft.put(draft)
    notice.value='本地草稿已保存'
  } catch { error.value='浏览器草稿保存失败，请勿关闭页面' }
}
function change(value:string) {
  content.value=value; requestId.value=undefined; notice.value='正在暂存…'
  clearTimer(); timer=setTimeout(()=>void flush(),500)
}
async function load(id:number,k:string) {
  const generation=++loadGeneration
  ready.value=false; error.value=''; conflict.value=false; historical.value=null; customArgs.value=''; submissions.stop()
  activeDraftKey=''
  try {
    const p=await store.load(id)
    if(generation!==loadGeneration || !p) return
    const n=p.nodes.find(x=>x.key===k)
    if(!n || !user.value) throw new Error('节点不存在')
    key.value=k; file.value=n.file; baseContent.value=p.files[n.file]; baseVersion.value=p.version
    content.value=baseContent.value; requestId.value=undefined
    activeDraftKey=draftKey(user.value.id,p.publicationId,k,n.file)
    const draft=await localDraft.get(activeDraftKey)
    if(generation!==loadGeneration) return
    if(draft) {
      content.value=draft.content
      if(draft.baseContent!==baseContent.value) {
        conflict.value=true; baseContent.value=draft.baseContent; baseVersion.value=draft.baseVersion
        requestId.value=draft.requestId
      } else { baseVersion.value=p.version; requestId.value=draft.requestId }
    }
    ready.value=true; notice.value=draft?'已恢复本地草稿':'服务器版本 V'+p.version
    history.value=await online.history(id)
  } catch(e){error.value=(e as Error).message}
}
watch(()=>[String(route.params.projectId),String(route.params.key)],([id,k])=>{
  if(route.name==='unused') return
  if(id && k) void load(Number(id),k)
},{immediate:true})
onBeforeRouteUpdate(async()=>{await flush()})
onBeforeRouteLeave(async()=>{await flush()})
onBeforeUnmount(()=>{clearTimer();submissions.stop();store.clear()})
async function select(k:string) {
  if(saving.value || k===key.value) return
  await flush(); await router.push('/work/'+project.value!.projectId+'/'+k)
}
function resolveConflict(keep:boolean) {
  if(!project.value || !node.value) return
  const latest=project.value.files[node.value.file]
  if(!keep) content.value=latest
  baseContent.value=latest; baseVersion.value=project.value.version; requestId.value=undefined
  conflict.value=false; void flush()
}
async function run() {
  if(!project.value || !node.value) return
  error.value=''; saving.value=true
  try {
    const args=customArgs.value.trim() ? JSON.parse(customArgs.value) : undefined
    if(args!==undefined && !Array.isArray(args)) throw new Error('自测参数须为 JSON 数组')
    const r=await online.run(project.value.projectId,key.value,node.value.file,content.value,args)
    await submissions.poll(r.jobId)
  } catch(e){error.value=(e as Error).message} finally{saving.value=false}
}
async function submit() {
  if(!project.value || !node.value || conflict.value) return
  showConfirm.value=false; saving.value=true; error.value=''
  const id=project.value.projectId, k=key.value, dk=activeDraftKey
  requestId.value ||= crypto.randomUUID()
  await flush()
  try {
    const r=await online.submit(id,k,{baseVersion:baseVersion.value,clientRequestId:requestId.value,
      filePath:node.value.file,content:content.value})
    await localDraft.remove(dk)
    requestId.value=undefined
    await load(id,k)
    if(r.jobId) {
      await submissions.poll(r.jobId)
      await store.load(id)
      history.value=await online.history(id)
    }
  } catch(e){
    error.value=(e as Error).message
    if(e instanceof ApiError && e.status===409) {
      const latest=await online.project(id)
      store.project=latest
      conflict.value=true
    }
  } finally{saving.value=false}
}
async function viewSnapshot(id:number) {
  try {const s=await online.snapshot(id);historical.value=s.files;historicalJob.value=s.job;historyLabel.value='历史 V'+s.version}
  catch(e){error.value=(e as Error).message}
}
function reset() {
  if(!project.value || !node.value || !window.confirm('重置当前文件为服务器正式版本？')) return
  content.value=project.value.files[node.value.file];baseContent.value=content.value
  baseVersion.value=project.value.version;requestId.value=undefined; conflict.value=false;void flush()
}
</script>
<template>
  <main v-if="project && node" class="page wide">
    <div class="toolbar"><button @click="router.push('/tree/'+project.projectId)">返回画布</button>
      <strong>{{ project.title }} · {{ node.title }}</strong><span>正式版本 V{{ project.version }}</span></div>
    <p role="alert" class="error">{{ error }}</p>
    <section v-if="conflict" class="panel"><strong>服务器文件已变化，请核对后选择。</strong>
      <button @click="resolveConflict(false)">使用服务器版本</button>
      <button @click="resolveConflict(true)">保留当前编辑并以新版本为基础</button></section>
    <div class="workbench">
      <ExperimentTree :nodes="project.nodes" :selected="key" @select="select" />
      <section class="editor-panel">
        <ProjectFiles :files="visible" :selected="file" :editable="node.file" @select="file=$event" />
        <CodeEditor :value="display" :file="file" :readonly="readOnly" @change="change" />
        <div class="toolbar"><small>{{ historical ? historyLabel : notice }}</small>
          <button v-if="historical" @click="historical=null">返回编辑</button>
          <template v-else><button :disabled="saving || file!==node.file" @click="reset">重置当前文件</button>
            <button :disabled="saving || conflict" @click="run">运行样例</button>
            <button :disabled="saving || conflict || !ready" @click="showConfirm=true">保存节点</button></template>
        </div>
      </section>
      <div><NodeGuide :node="node" />
        <details><summary>实验要求</summary>{{ project.requirements }}</details>
        <details><summary>自定义运行输入</summary><label>参数 JSON 数组
          <input v-model="customArgs" placeholder="[60]"></label><small>留空运行公开样例</small></details>
      </div>
    </div>
    <TestResults :job="historical ? historicalJob : submissions.job" />
    <SubmissionHistory :history="history" @view="viewSnapshot" />
    <SaveNodeDialog v-if="showConfirm" :file="node.file" :version="baseVersion" :original="baseContent"
      :content="content" :scope="node.scope" @cancel="showConfirm=false" @confirm="submit" />
  </main>
  <main v-else class="page"><p role="alert">{{ error || '正在加载实验…' }}</p></main>
</template>

