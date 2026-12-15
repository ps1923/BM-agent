import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Job } from '../types/online'
import { online } from '../api/online'
export const useSubmissionStore = defineStore('onlineSubmission',() => {
  const job = ref<Job | null>(null)
  let generation = 0
  async function poll(id:number) {
    const current = ++generation
    while (generation === current) {
      const next = await online.job(id)
      if (current !== generation) return
      job.value = next
      if (!['queued','running'].includes(next.status)) return next
      await new Promise(resolve => setTimeout(resolve,700))
    }
  }
  function stop() { generation++; job.value = null }
  return { job, poll, stop }
})

