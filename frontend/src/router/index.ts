import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'generate', component: () => import('../views/GenerateView.vue') },
    { path: '/search', name: 'search', component: () => import('../views/SearchView.vue') },
  ],
})

export default router
