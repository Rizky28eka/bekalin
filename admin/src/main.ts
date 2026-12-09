import { applyTheme } from './theme'
import { createApp } from 'vue'
import App from './App.vue'
import { makeRouter } from './router'
import './style.css'

applyTheme()
createApp(App).use(makeRouter()).mount('#app')
