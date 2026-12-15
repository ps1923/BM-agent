<script setup lang="ts">
defineProps<{ history:Array<{id:number;version:number;node_key:string;status:string}> }>()
defineEmits<{ view:[id:number] }>()
</script>
<template><section class="panel"><h2>提交历史</h2><p v-for="s in history" :key="s.id">
  V{{ s.version }} · {{ s.node_key }} · {{ s.status }} <button @click="$emit('view',s.id)">查看快照</button>
</p></section></template>

