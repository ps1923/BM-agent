<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { request } from '../api/client'
import { online } from '../api/online'
import type { Classroom, Draft, Publication } from '../types/online'
const courses=ref<Array<{id:number;name:string}>>([]), classes=ref<Classroom[]>([]), pubs=ref<Publication[]>([])
const courseId=ref(0), className=ref(''), classId=ref(0), editing=ref<number>(), draft=ref<Draft|null>(null)
const members=ref<Array<{id:number;display_name:string;email:string;selected:number}>>([])
const selected=ref<number[]>([]), error=ref(''), message=ref(''), busy=ref(false)
const inputs=ref<Record<string,string>>({})
const mappingText=ref('{}')
async function refresh(){
  const [c,k,p]=await Promise.all([request<Array<{id:number;name:string}>>('/courses'),online.classes(),online.list()])
  courses.value=c;classes.value=k;pubs.value=p
  if(!courseId.value && c.length) courseId.value=c[0].id
}
async function action(fn:()=>Promise<void>){
  busy.value=true;error.value='';message.value=''
  try {await fn()} catch(e){error.value=(e as Error).message} finally{busy.value=false}
}
onMounted(()=>void action(refresh))
function createClass(){return action(async()=>{
  const r=await online.createClass(Number(courseId.value),className.value)
  className.value='';await refresh();classId.value=r.id;await loadMembers();message.value='班级已创建'
})}
async function loadMembers(){
  if(!classId.value){members.value=[];return}
  members.value=await online.members(Number(classId.value))
  selected.value=members.value.filter(m=>m.selected).map(m=>m.id)
}
function saveMembers(){return action(async()=>{await online.setMembers(Number(classId.value),selected.value);message.value='成员已保存'})}
function setInputs(){
  inputs.value=Object.fromEntries((draft.value?.template.manifest.nodes||[]).map(n=>[n.key,JSON.stringify(n.publicInputs)]))
  mappingText.value=JSON.stringify(draft.value?.nodeMapping || {},null,2)
}
function newDraft(){return action(async()=>{
  const template=await online.template()
  const date=new Date(Date.now()+7*86400000)
  draft.value={classId:Number(classId.value || classes.value[0]?.id || 0),title:'学生成绩分析系统',
    requirements:'按照节点完成成绩统计与报告输出。',deadline:date.toISOString(),experimentId:null,template}
  editing.value=undefined;setInputs()
})}
function edit(id:number){return action(async()=>{
  const d=await online.draft(id)
  // Database deadlines are UTC; ISO inputs sent to the API always include a zone.
  d.deadline=toIso(d.deadline)
  draft.value=d;editing.value=id;setInputs()
})}
function toIso(s:string) {
  if(/[zZ]|[+-]\d\d:\d\d$/.test(s)) return s
  return s.replace(' ','T')+(s.length===10?'T00:00:00':'')+'Z'
}
function localDate(s:string) {
  const d=new Date(s);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
function setDate(e:Event){if(draft.value) draft.value.deadline=new Date((e.target as HTMLInputElement).value).toISOString()}
function save(){return action(async()=>{
  if(!draft.value) return
  if(!draft.value.experimentId) draft.value.experimentId=null
  const mapping=JSON.parse(mappingText.value)
  if(!mapping || Array.isArray(mapping) || typeof mapping!=='object') throw new Error('节点映射须为 JSON 对象')
  draft.value.nodeMapping=mapping
  for(const n of draft.value.template.manifest.nodes) {
    const value=JSON.parse(inputs.value[n.key])
    if(!Array.isArray(value)) throw new Error('公开用例须为 JSON 参数列表')
    n.publicInputs=value
  }
  const result=await online.saveDraft(draft.value,editing.value)
  if(result) editing.value=result.id
  await refresh();message.value='草稿已保存，可在列表发布'
})}
function publish(id:number){return action(async()=>{
  if(!window.confirm('冻结当前模板并发布到班级？')) return
  await online.publish(id);await refresh();draft.value=null;editing.value=undefined;message.value='发布成功'
})}
function close(id:number,archive=false){return action(async()=>{
  if(!window.confirm(archive?'归档实验？':'截止后将无法正式提交，继续？')) return
  await online.close(id,archive);await refresh()
})}
</script>
<template><main class="page">
  <h1>在线实验发布</h1><p role="alert" class="error">{{ error }}</p><p role="status">{{ message }}</p>
  <section class="panel"><h2>教学班</h2>
    <form @submit.prevent="createClass"><label>课程<select v-model="courseId" required>
      <option v-for="c in courses" :key="c.id" :value="c.id">{{ c.name }}</option></select></label>
      <label>班级名称<input v-model="className" required maxlength="150"></label><button :disabled="busy">创建班级</button></form>
    <label>选择班级<select v-model="classId" @change="action(loadMembers)">
      <option :value="0">请选择</option><option v-for="c in classes" :key="c.id" :value="c.id">{{ c.name }} · 课程 {{ c.course_id }}</option>
    </select></label>
    <div v-if="classId"><label v-for="m in members" :key="m.id" class="check">
      <input v-model="selected" type="checkbox" :value="m.id">{{ m.display_name }} {{ m.email }}</label>
      <button :disabled="busy" @click="saveMembers">保存班级成员</button></div>
  </section>
  <section class="panel"><h2>发布记录</h2><button :disabled="busy || !classes.length" @click="newDraft">新建成绩分析草稿</button>
    <p v-for="p in pubs" :key="p.id">{{ p.title }} · {{ p.class_name }} · {{ p.status }}
      <template v-if="p.status==='draft'"><button @click="edit(p.id)">编辑</button><button @click="publish(p.id)">发布</button></template>
      <button v-if="p.status==='published'" @click="close(p.id)">截止</button>
      <button v-if="p.status==='closed'" @click="close(p.id,true)">归档</button></p>
  </section>
  <form v-if="draft" class="panel" @submit.prevent="save"><h2>实验草稿配置</h2>
    <label>班级<select v-model="draft.classId" :disabled="!!editing" required>
      <option v-for="c in classes" :key="c.id" :value="c.id">{{ c.name }}</option></select></label>
    <label>标题<input v-model="draft.title" required maxlength="150"></label>
    <label>关联已有实验 ID（可选，须与模板节点及依赖匹配）<input v-model.number="draft.experimentId" type="number" min="1"></label>
    <label>节点映射 JSON（已有实验节点编号对应模板键，编号一致时可留空对象）
      <textarea v-model="mappingText" placeholder='{"1":"report","1.1":"stats"}'></textarea></label>
    <label>要求<textarea v-model="draft.requirements" required></textarea></label>
    <label>截止时间<input type="datetime-local" :value="localDate(draft.deadline)" @change="setDate" required></label>
    <details v-for="n in draft.template.manifest.nodes" :key="n.key">
      <summary>{{ n.title }} · {{ n.file }} · {{ n.entry }}</summary>
      <label>节点名称<input v-model="n.title" required></label><label>任务<textarea v-model="n.task" required></textarea></label>
      <label>知识点<input v-model="n.concept" required></label>
      <label>公开用例参数 JSON<textarea v-model="inputs[n.key]" required></textarea></label>
      <label>起始文件<textarea v-model="draft.template.files[n.file]" class="source" required></textarea></label>
    </details>
    <button :disabled="busy">保存草稿</button><button type="button" @click="draft=null">取消</button>
  </form>
</main></template>

