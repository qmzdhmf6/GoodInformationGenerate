<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <div class="min-h-screen bg-slate-50">
    <header class="bg-white border-b border-slate-200 sticky top-0 z-10">
      <div class="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
        <div class="flex items-center gap-6">
          <div class="flex items-center gap-3">
            <span class="text-xl">🧠</span>
            <h1 class="text-lg font-bold text-slate-800">智能商品标题生成</h1>
            <span class="text-xs bg-purple-100 text-purple-700 px-2 py-0.5 rounded-full font-medium">多模态版</span>
          </div>
          <!-- 导航 -->
          <nav class="flex items-center gap-1">
            <router-link to="/"
              :class="['px-3 py-1.5 rounded-lg text-sm font-medium transition-colors',
                route.path === '/' ? 'bg-orange-100 text-orange-700' : 'text-slate-500 hover:text-slate-700 hover:bg-slate-100']">
              📝 生成标题
            </router-link>
            <router-link to="/search"
              :class="['px-3 py-1.5 rounded-lg text-sm font-medium transition-colors',
                route.path === '/search' ? 'bg-orange-100 text-orange-700' : 'text-slate-500 hover:text-slate-700 hover:bg-slate-100']">
              🔍 跨模态搜索
            </router-link>
          </nav>
        </div>
        <span class="text-xs text-slate-400">Chinese-CLIP + RAG + LLM</span>
      </div>
    </header>
    <router-view />
  </div>
</template>
