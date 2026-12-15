import { ref } from 'vue'
import { request } from './api/client'
import type { User } from './types/online'
export const user = ref<User | null>(null)
export async function restore() {
  try { user.value = await request<User>('/me') } catch { user.value = null }
}
export async function login(email:string,password:string) {
  const result = await request<{user:User}>('/auth/login','POST',{email,password})
  user.value = result.user
}
export async function logout() {
  await request('/auth/logout','POST')
  user.value = null
}

