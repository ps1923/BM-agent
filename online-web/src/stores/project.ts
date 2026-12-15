import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Project } from '../types/online'
import { online } from '../api/online'
export const useProjectStore = defineStore('onlineProject',() => {
  const project = ref<Project | null>(null)
  async function load(id:number) { project.value = await online.project(id); return project.value }
  function clear() { project.value = null }
  return { project, load, clear }
})

