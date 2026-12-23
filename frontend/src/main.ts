import { createApp } from 'vue'
import '@fortawesome/fontawesome-free/css/all.min.css'
import './style.css'
import App from './App.vue'
import { router } from './router'
import { installSelectPopup } from './selectPopup'

// Điện thoại/tablet giữ bánh xe chọn gốc của iOS/Android, dễ dùng hơn trên màn cảm ứng
if (!matchMedia('(pointer: coarse)').matches) installSelectPopup()

createApp(App).use(router).mount('#app')
