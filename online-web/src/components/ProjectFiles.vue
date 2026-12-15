<script setup lang="ts">
defineProps<{ files:Record<string,string>; selected:string; editable:string }>()
defineEmits<{ select:[file:string] }>()
</script>
<template><div class="files"><button v-for="(_,path) in files" :key="path" :class="{active:selected===path}"
  @click="$emit('select',String(path))">{{ path }}{{ path!==editable?' 🔒':'' }}</button></div></template>

