<script setup lang="ts">
import { ref } from 'vue'
import { useSearchStore, type SearchMode } from '../stores/searchStore'

const store = useSearchStore()

// ── 上传 ──
const fileInput = ref<HTMLInputElement | null>(null)
const dragOver = ref(false)

async function onFileChange(e: Event) {
  const files = (e.target as HTMLInputElement).files
  if (files && files.length > 0) {
    await store.uploadForSearch(Array.from(files))
  }
}

async function onDrop(e: DragEvent) {
  dragOver.value = false
  const files = e.dataTransfer?.files
  if (files && files.length > 0) {
    await store.uploadForSearch(Array.from(files))
  }
}

// ── 模式切换 ──
const modes: { key: SearchMode; label: string; icon: string; hint: string }[] = [
  { key: 'cross-modal', label: '图文联合', icon: '🔀', hint: '图片 + 文字联合检索' },
  { key: 'image', label: '以图搜图', icon: '🖼️', hint: '上传图片搜索相似商品' },
  { key: 'text', label: '以文搜图', icon: '🔤', hint: '输入文字描述搜索商品' },
]

// ── 快捷键 ──
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter') store.search()
}
</script>

<template>
  <div class="max-w-6xl mx-auto px-4 py-6" @keydown="onKeydown">
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">

      <!-- ═══ 左栏：搜索条件 ═══ -->
      <div class="space-y-4">

        <!-- 搜索模式 -->
        <div class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-3">🔍 搜索模式</h2>
          <div class="flex flex-col gap-2">
            <button v-for="m in modes" :key="m.key"
              @click="store.searchMode = m.key; store.reset()"
              :class="['flex items-center gap-2 px-3 py-2 rounded-lg text-sm text-left transition-colors',
                store.searchMode === m.key
                  ? 'bg-orange-100 text-orange-700 font-medium border border-orange-300'
                  : 'bg-slate-50 text-slate-600 border border-transparent hover:bg-slate-100']">
              <span>{{ m.icon }}</span>
              <span>{{ m.label }}</span>
            </button>
          </div>
        </div>

        <!-- 图片上传（图片 / 联合模式） -->
        <div v-if="store.searchMode !== 'text'" class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-3">🖼️ 搜索图片</h2>

          <!-- 已上传 -->
          <div v-if="store.uploadedImages.length" class="space-y-2">
            <div v-for="img in store.uploadedImages" :key="img.id"
              :class="['relative w-full h-40 rounded-lg overflow-hidden border-2 cursor-pointer',
                store.selectedImageId === img.id ? 'border-orange-400 ring-2 ring-orange-200' : 'border-slate-200']"
              @click="store.selectedImageId = img.id">
              <img v-if="img.thumbnail_url" :src="img.thumbnail_url" class="w-full h-full object-cover" />
              <span class="absolute top-2 right-2 bg-black/50 text-white text-[10px] px-1.5 py-0.5 rounded">{{ img.width }}×{{ img.height }}</span>
            </div>
            <div class="flex gap-2">
              <label class="flex-1 py-2 rounded-lg border border-dashed border-slate-300 flex items-center justify-center cursor-pointer hover:border-slate-400 text-xs text-slate-400">
                + 换图片
                <input type="file" multiple accept="image/*" class="hidden" @change="onFileChange" />
              </label>
              <button @click="store.clearImage()" class="py-2 px-3 text-xs text-red-500 border border-red-200 rounded-lg hover:bg-red-50">清除</button>
            </div>
          </div>

          <!-- 空上传区 -->
          <div v-else
            :class="['border-2 border-dashed rounded-xl p-8 text-center transition-colors cursor-pointer',
                     dragOver ? 'border-orange-400 bg-orange-50' : 'border-slate-300 hover:border-slate-400']"
            @click="fileInput?.click()"
            @dragover.prevent="dragOver = true"
            @dragleave="dragOver = false"
            @drop.prevent="onDrop">
            <span class="text-4xl">📸</span>
            <p class="text-slate-500 mt-2 text-sm font-medium">上传图片以搜索</p>
            <p class="text-slate-400 text-xs mt-1">JPG / PNG / WebP</p>
            <input ref="fileInput" type="file" multiple accept="image/*" class="hidden" @change="onFileChange" />
          </div>
          <p v-if="store.isUploading" class="text-xs text-slate-400 mt-2">上传中...</p>
        </div>

        <!-- 文字输入（文字 / 联合模式） -->
        <div v-if="store.searchMode !== 'image'" class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-3">📝 搜索文本</h2>
          <textarea v-model="store.queryText" rows="3"
            placeholder="输入商品描述，如：蓝牙耳机 白色 降噪..."
            class="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent resize-none" />
        </div>

        <!-- 融合权重（联合模式） -->
        <div v-if="store.searchMode === 'cross-modal'" class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-2">⚖️ 图文权重</h2>
          <div class="flex items-center gap-3">
            <span class="text-xs text-slate-500 w-8">图片</span>
            <input type="range" v-model.number="store.fusionWeight" min="0" max="1" step="0.1"
              class="flex-1 accent-orange-500" />
            <span class="text-xs text-slate-500 w-8 text-right">文字</span>
          </div>
          <div class="flex justify-between text-xs text-slate-400 mt-1">
            <span>{{ (store.fusionWeight * 100).toFixed(0) }}%</span>
            <span>{{ ((1 - store.fusionWeight) * 100).toFixed(0) }}%</span>
          </div>
        </div>

        <!-- 高级选项 -->
        <div class="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <div>
            <label class="text-xs text-slate-500">返回数量 (top_k)</label>
            <div class="flex items-center gap-2">
              <input type="range" v-model.number="store.topK" min="1" max="20"
                class="flex-1 accent-orange-500" />
              <span class="text-sm font-mono text-slate-600 w-5">{{ store.topK }}</span>
            </div>
          </div>
          <div>
            <label class="text-xs text-slate-500">类目筛选 <span class="text-slate-400">（可选）</span></label>
            <input v-model="store.categoryFilter" placeholder="如: 手机壳"
              class="w-full mt-1 px-3 py-2 border border-slate-300 rounded-lg text-sm outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent" />
          </div>
        </div>

        <!-- 搜索按钮 -->
        <button @click="store.search()" :disabled="store.isSearching || !store.hasQuery"
          class="w-full py-3 rounded-xl text-white font-bold text-lg transition-all disabled:bg-slate-300 disabled:cursor-not-allowed shadow-lg hover:shadow-xl active:scale-[0.98] bg-gradient-to-r from-orange-500 to-red-500 hover:from-orange-600 hover:to-red-600">
          <span v-if="store.isSearching" class="inline-flex items-center gap-2">
            <svg class="animate-spin h-5 w-5" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" fill="none"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
            搜索中...
          </span>
          <span v-else>🔍 搜索相似商品</span>
        </button>

        <div v-if="store.error" class="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700">{{ store.error }}</div>
      </div>

      <!-- ═══ 右栏：搜索结果 ═══ -->
      <div class="lg:col-span-2 space-y-4">

        <!-- 空状态 -->
        <div v-if="!store.isSearching && store.results.length === 0" class="bg-white rounded-xl border border-slate-200 p-16 text-center">
          <span class="text-5xl">🔎</span>
          <p class="text-slate-400 mt-4 text-lg">选择搜索模式并输入条件</p>
          <p class="text-slate-300 text-sm mt-2">{{ modes.find(m => m.key === store.searchMode)?.hint }}</p>
          <p class="text-slate-300 text-xs mt-4">知识库共 {{ store.totalInCollection || '...' }} 条商品</p>
        </div>

        <!-- 加载中 -->
        <div v-if="store.isSearching" class="bg-white rounded-xl border border-slate-200 p-12 text-center">
          <svg class="animate-spin h-10 w-10 mx-auto text-orange-500" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" fill="none"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
          <p class="text-slate-500 mt-4">正在 ChromaDB + CLIP 中搜索...</p>
        </div>

        <!-- 结果列表 -->
        <template v-if="store.results.length">
          <div class="flex items-center justify-between">
            <p class="text-sm text-slate-500">
              <span class="font-medium">{{ store.results.length }}</span> 条结果
              <span class="text-xs text-slate-400">({{ store.queryType }} · 库内共 {{ store.totalInCollection }} 条)</span>
            </p>
          </div>

          <div v-for="item in store.results" :key="item.id"
            class="bg-white rounded-xl border border-slate-200 p-5 hover:border-orange-300 hover:shadow-sm transition-all">

            <!-- 标题行 -->
            <div class="flex items-start justify-between gap-4 mb-3">
              <div class="flex-1 min-w-0">
                <h3 class="text-base font-semibold text-slate-800 leading-relaxed">{{ item.title }}</h3>
                <div class="flex items-center gap-2 mt-1.5 flex-wrap">
                  <span class="bg-slate-100 text-slate-600 px-2 py-0.5 rounded text-xs">{{ item.category }}</span>
                  <span v-if="item.brand" class="bg-blue-50 text-blue-600 px-2 py-0.5 rounded text-xs">{{ item.brand }}</span>
                  <span :class="['px-2 py-0.5 rounded text-xs font-medium',
                    item.source === 'user_feedback'
                      ? 'bg-orange-100 text-orange-700'
                      : 'bg-slate-100 text-slate-500']">
                    {{ item.source === 'user_feedback' ? '⭐ 用户反馈' : '种子数据' }}
                  </span>
                </div>
              </div>

              <!-- 相似度徽章 -->
              <div class="shrink-0 text-center">
                <div class="relative w-16 h-16">
                  <svg class="w-16 h-16 -rotate-90" viewBox="0 0 36 36">
                    <circle cx="18" cy="18" r="15.5" fill="none" stroke="#e2e8f0" stroke-width="3"/>
                    <circle cx="18" cy="18" r="15.5" fill="none"
                      :stroke="item.similarity_score >= 0.8 ? '#16a34a' : item.similarity_score >= 0.5 ? '#ca8a04' : '#9ca3af'"
                      stroke-width="3"
                      :stroke-dasharray="`${item.similarity_score * 97} 100`" stroke-linecap="round"/>
                  </svg>
                  <span :class="['absolute inset-0 flex items-center justify-center text-sm font-bold',
                    item.similarity_score >= 0.8 ? 'text-green-600' : item.similarity_score >= 0.5 ? 'text-yellow-600' : 'text-slate-400']">
                    {{ (item.similarity_score * 100).toFixed(0) }}
                  </span>
                </div>
                <p class="text-[10px] text-slate-400 mt-0.5">相似度</p>
              </div>
            </div>

            <!-- 相似度进度条 -->
            <div class="w-full bg-slate-100 rounded-full h-1.5 mb-3">
              <div class="h-1.5 rounded-full transition-all"
                :class="item.similarity_score >= 0.8 ? 'bg-green-500' : item.similarity_score >= 0.5 ? 'bg-yellow-500' : 'bg-slate-300'"
                :style="{ width: `${item.similarity_score * 100}%` }" />
            </div>

            <!-- 底部信息 -->
            <div class="flex items-center justify-between text-xs text-slate-400">
              <span>ID: {{ item.sql_id }}</span>
              <span>余弦距离: {{ (1 - item.similarity_score).toFixed(4) }}</span>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
