<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution'
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'
const props=defineProps<{ value:string; readonly:boolean; file:string }>()
const emit=defineEmits<{ change:[value:string] }>()
const el=ref<HTMLElement>()
let editor:monaco.editor.IStandaloneCodeEditor | undefined
let model:monaco.editor.ITextModel | undefined
let updating=false
;(self as any).MonacoEnvironment={getWorker:()=>new EditorWorker()}
onMounted(()=>{
  model=monaco.editor.createModel(props.value,props.file.endsWith('.py')?'python':'markdown')
  editor=monaco.editor.create(el.value!,{model,readOnly:props.readonly,automaticLayout:true,
    minimap:{enabled:false},fontSize:15,scrollBeyondLastLine:false})
  model.onDidChangeContent(()=>{if(!updating) emit('change',model!.getValue())})
})
watch(()=>[props.value,props.file] as const,([value,file])=>{
  if(model && model.getValue()!==value) {updating=true;model.setValue(value);updating=false}
  if(model) monaco.editor.setModelLanguage(model,file.endsWith('.py')?'python':'markdown')
})
watch(()=>props.readonly,v=>editor?.updateOptions({readOnly:v}))
onBeforeUnmount(()=>{editor?.dispose();model?.dispose()})
</script>
<template><div ref="el" class="editor"></div></template>

