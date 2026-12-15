<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { user, login, logout } from './session'
const router=useRouter()
const email=ref(''), password=ref(''), error=ref(''), busy=ref(false)
async function signIn() {
  busy.value=true; error.value=''
  try {
    await login(email.value,password.value)
    password.value=''
    await router.replace(user.value?.role === 'teacher' ? '/teacher' : '/student')
  } catch(e) { error.value=String((e as Error).message) } finally { busy.value=false }
}
async function signOut() {
  try { await logout(); await router.replace('/') } catch(e) { error.value=(e as Error).message }
}
</script>
<template>
  <header class="top"><strong>在线项目实验</strong><span v-if="user">{{ user.displayName }} · {{ user.role }}</span>
    <button v-if="user" @click="signOut">退出登录</button></header>
  <main v-if="!user" class="login panel">
    <h1>登录实验平台</h1><form @submit.prevent="signIn">
      <label>邮箱<input v-model="email" type="email" required></label>
      <label>密码<input v-model="password" type="password" required></label>
      <button :disabled="busy">登录</button><p role="alert">{{ error }}</p>
    </form>
  </main>
  <template v-else><p v-if="error" role="alert">{{ error }}</p><RouterView /></template>
</template>

