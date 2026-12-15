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
const retryableJob=ref<Job|null>(null)
const uncertainSubmission=ref<{projectId:number;key:string;requestId:string;baseVersion:number;filePath:string;content:string;draftKey:string}|null>(null)
const project=computed(()=>store.project)
const node=computed(()=>project.value?.nodes.find(n=>n.key===key.value))
const visible=computed(()=>historical.value || project.value?.files || {})
const display=computed(()=>historical.value ? visible.value[file.value] || '' :
  file.value===node.value?.file ? content.value : visible.value[file.value] || '')
const readOnly=computed(()=>!ready.value || saving.value || !!uncertainSubmission.value || !!historical.value || file.value!==node.value?.file)
const dirty=computed(()=>content.value!==baseContent.value)
let timer:ReturnType<typeof setTimeout>|undefined
let activeDraftKey='', loadGeneration=0
const formalBusy=ref(false)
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
    ready.value=false; error.value=''; conflict.value=false; historical.value=null; customArgs.value=''; submissions.stop(); retryableJob.value=null; uncertainSubmission.value=null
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
      if(draft.requestId) uncertainSubmission.value={projectId:id,key:k,requestId:draft.requestId,
        baseVersion:draft.baseVersion,filePath:n.file,content:draft.content,draftKey:activeDraftKey}
    }
    ready.value=true; notice.value=draft?'已恢复本地草稿':'服务器版本 V'+p.version
    history.value=await online.history(id)
    if(p.activeJobId) void watchFormalJob(p.activeJobId,id,generation)
    else if(p.retryJobId) retryableJob.value=await online.job(p.retryJobId)
  } catch(e){error.value=(e as Error).message}
}
watch(()=>[String(route.params.projectId),String(route.params.key)],([id,k])=>{
  if(route.name==='unused') return
  if(id && k) void load(Number(id),k)
},{immediate:true})
onBeforeRouteUpdate(async()=>{await flush();return !uncertainSubmission.value})
onBeforeRouteLeave(async()=>{await flush();return !uncertainSubmission.value})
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
async function watchFormalJob(jobId:number, projectId:number, generation=loadGeneration) {
  formalBusy.value=true
  try {
    await submissions.poll(jobId)
    if(generation!==loadGeneration || project.value?.projectId!==projectId) return
    await store.load(projectId)
    retryableJob.value=store.project?.retryJobId?await online.job(store.project.retryJobId):null
    history.value=await online.history(projectId)
    const final=submissions.job
    if(final?.status==='system_error') notice.value='验收服务异常，代码已保留；可手动重试此版本'
    else if(final?.status==='passed') notice.value='节点验收已通过'
    else if(final?.status==='failed') notice.value='节点验收未通过，请查看失败节点并修复'
    await flush()
  } catch(e) {
    if(generation===loadGeneration) error.value='暂时无法读取验收进度；刷新后会继续查询服务端任务'
  } finally { if(generation===loadGeneration) formalBusy.value=false }
}
async function submit() {
  if(!project.value || !node.value || conflict.value) return
  showConfirm.value=false; saving.value=true; error.value=''
  const id=project.value.projectId, k=key.value, dk=activeDraftKey, sent=content.value
  const sentBaseVersion=baseVersion.value
  requestId.value ||= crypto.randomUUID()
  const request=requestId.value
  await flush()
  let accepted=false
  try {
    const r=await online.submit(id,k,{baseVersion:sentBaseVersion,clientRequestId:request,
      filePath:node.value.file,content:sent})
    accepted=true
    await finishSubmission(r,{projectId:id,key:k,requestId:request,baseVersion:sentBaseVersion,filePath:node.value.file,content:sent,draftKey:dk})
  } catch(e){
    error.value=(e as Error).message
    if(accepted) error.value='保存已收到回执，但刷新进度失败；请刷新页面查询作业。'
    else if(e instanceof ApiError && e.status===409 && e.code==='ONLINE_VERSION_CHANGED') {
      const latest=await online.project(id)
      store.project=latest
      conflict.value=true
    } else if(!(e instanceof ApiError)) {
      uncertainSubmission.value={projectId:id,key:k,requestId:request,baseVersion:sentBaseVersion,
        filePath:node.value.file,content:sent,draftKey:dk}
      error.value='没有收到保存回执。请确认原请求结果；代码和请求编号已保留。'
    }
  } finally{saving.value=false}
}
async function finishSubmission(r:Awaited<ReturnType<typeof online.submit>>,pending:NonNullable<typeof uncertainSubmission.value>) {
  uncertainSubmission.value=null; requestId.value=undefined
  baseContent.value=pending.content; baseVersion.value=r.version ?? pending.baseVersion+1
  if(content.value===pending.content) await localDraft.remove(pending.draftKey)
  else await flush()
  const generation=loadGeneration
  await store.load(pending.projectId)
  if(r.jobId) { saving.value=false; void watchFormalJob(r.jobId,pending.projectId,generation) }
}
async function confirmSubmission() {
  const pending=uncertainSubmission.value
  if(!pending) return
  saving.value=true; error.value=''
  let accepted=false
  try {
    const r=await online.submit(pending.projectId,pending.key,{baseVersion:pending.baseVersion,
      clientRequestId:pending.requestId,filePath:pending.filePath,content:pending.content})
    accepted=true
    await finishSubmission(r,pending)
  } catch(e) { error.value=accepted?'保存已确认，但页面刷新失败；请刷新页面查询。':'仍未能确认保存结果；原请求编号和代码已保留，请稍后重试查询。' }
  finally { saving.value=false }
}
async function startRecheck() {
  if(!project.value || formalBusy.value || !project.value.recheck?.canStart) return
  error.value=''; saving.value=true
  const id=project.value.projectId, version=project.value.version, generation=loadGeneration
  try {
    const r=await online.recheck(id,{baseVersion:version,clientRequestId:crypto.randomUUID()})
    await store.load(id)
    if(r.jobId) { saving.value=false; void watchFormalJob(r.jobId,id,generation) }
  } catch(e) { error.value=(e as Error).message }
  finally { saving.value=false }
}
async function retryJob(job:Job) {
  if(!project.value || !job.canRetry || formalBusy.value) return
  error.value=''; saving.value=true
  const id=project.value.projectId, generation=loadGeneration
  try {
    const r=await online.retry(job.id,{baseVersion:project.value.version,clientRequestId:crypto.randomUUID()})
    await store.load(id)
    if(r.jobId) { saving.value=false; void watchFormalJob(r.jobId,id,generation) }
  } catch(e) { error.value=(e as Error).message }
  finally { saving.value=false }
}
async function viewSnapshot(id:number) {
  try {const s=await online.snapshot(id);historical.value=s.files;historicalJob.value=s.job;historyLabel.value='历史 V'+s.version}
  catch(e){error.value=(e as Error).message}
}
function goToResultNode(nodeKey:string) { if(!historical.value) void select(nodeKey) }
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
    <section v-if="uncertainSubmission" class="panel" role="status">
      <strong>正在确认 V{{ uncertainSubmission.baseVersion }} 的原保存请求。</strong>
      <button :disabled="saving" @click="confirmSubmission">确认原请求结果</button>
    </section>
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
            <button :disabled="saving || conflict || !!uncertainSubmission" @click="run">运行样例</button>
            <button :disabled="saving || conflict || !ready || project.submitLocked || !!uncertainSubmission" @click="showConfirm=true">保存节点</button></template>
        </div>
      </section>
      <div><NodeGuide :node="node" />
        <details><summary>实验要求</summary>{{ project.requirements }}</details>
        <details><summary>自定义运行输入</summary><label>参数 JSON 数组
          <input v-model="customArgs" placeholder="[60]"></label><small>留空运行公开样例</small></details>
      </div>
    </div>
    <section v-if="project.recheck?.affectedKeys?.length || project.submitLocked" class="panel" aria-live="polite">
      <strong v-if="project.submitLocked">正在复验 V{{ project.version }}，可以继续编辑，结束后可提交。</strong>
      <template v-else><strong>{{ project.recheck?.affectedKeys.length }} 个节点待复验</strong>
        <span> {{ project.recheck?.affectedKeys.join('、') }}</span>
        <button :disabled="saving || formalBusy || !!uncertainSubmission" @click="startRecheck">继续复验</button>
        <span>也可稍后处理；当前草稿会保留。</span></template>
    </section>
    <TestResults :job="historical ? historicalJob : submissions.job" @go-to-node="goToResultNode" />
    <button v-if="retryableJob?.canRetry && !project.submitLocked" :disabled="saving || formalBusy" @click="retryJob(retryableJob)">重试 V{{ retryableJob.version }}</button>
    <SubmissionHistory :history="history" @view="viewSnapshot" />
    <SaveNodeDialog v-if="showConfirm" :file="node.file" :version="baseVersion" :original="baseContent"
      :content="content" :scope="node.scope" @cancel="showConfirm=false" @confirm="submit" />
  </main>
  <main v-else class="page"><p role="alert">{{ error || '正在加载实验…' }}</p></main>
</template>

