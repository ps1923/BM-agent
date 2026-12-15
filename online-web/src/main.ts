import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import { restore } from './session'
import './style.css'
await restore()
createApp(App).use(createPinia()).use(router).mount('#app')

