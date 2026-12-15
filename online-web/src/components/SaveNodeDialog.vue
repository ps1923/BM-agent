<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
const props=defineProps<{ file:string; version:number; original:string; content:string; scope:string[] }>()
defineEmits<{ confirm:[]; cancel:[] }>()
const host=ref<HTMLElement>()
let editor:monaco.editor.IStandaloneDiffEditor|undefined
let original:monaco.editor.ITextModel|undefined, modified:monaco.editor.ITextModel|undefined
onMounted(()=>{
  original=monaco.editor.createModel(props.original,'python')
  modified=monaco.editor.createModel(props.content,'python')
  editor=monaco.editor.createDiffEditor(host.value!,{readOnly:true,automaticLayout:true,
    renderSideBySide:true,minimap:{enabled:false},scrollBeyondLastLine:false})
  editor.setModel({original,modified})
})
onBeforeUnmount(()=>{editor?.dispose();original?.dispose();modified?.dispose()})
</script>
<template><div class="overlay"><section class="panel" role="dialog" aria-modal="true">
  <h2>保存节点并验收</h2><p>提交 {{ file }}，基于 V{{ version }}。</p>
  <div ref="host" style="width:min(850px,75vw);height:280px"></div>
  <p>验收 {{ scope.join('、') }}</p><button @click="$emit('cancel')">取消</button>
  <button @click="$emit('confirm')">确认提交</button>
</section></div></template>

