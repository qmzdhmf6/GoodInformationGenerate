<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useTitleGeneratorStore } from '../stores/titleGenerator'

const store = useTitleGeneratorStore()
onMounted(() => { store.loadStats() })

// ── 上传 ──
const fileInput = ref<HTMLInputElement | null>(null)
const viewTypes = ref<string[]>(['main'])
const dragOver = ref(false)

function onFileChange(e: Event) {
  const files = (e.target as HTMLInputElement).files
  if (files && files.length > 0) handleFiles(Array.from(files))
}

async function handleFiles(files: File[]) {
  const types = files.map((_, i) => viewTypes.value[i] || 'main')
  viewTypes.value = types
  await store.upload(files, types)
}

function onDrop(e: DragEvent) {
  dragOver.value = false
  const files = e.dataTransfer?.files
  if (files && files.length > 0) handleFiles(Array.from(files))
}

// ── 快捷键 ──
function onKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') store.generate()
}

// ── 复制 ──
const copyStatus = ref('')
async function copy(text: string) {
  await navigator.clipboard.writeText(text)
  copyStatus.value = '已复制'
  setTimeout(() => copyStatus.value = '', 1500)
}

async function copyAll() {
  const r = store.smartResult
  if (!r) return
  const full = `${r.title}\n\n${r.description}\n\n🏷️ ${r.tags.join(' · ')}`
  await navigator.clipboard.writeText(full)
  copyStatus.value = '已复制全部'
  setTimeout(() => copyStatus.value = '', 2000)
}

// ── 保存到知识库 ──
const saveStatus = ref('')
async function handleSaveToKB() {
  saveStatus.value = '保存中...'
  try {
    const data = await store.saveToKB()
    saveStatus.value = `✅ 已保存! 知识库共${data.kb_total}条`
    setTimeout(() => saveStatus.value = '', 3000)
  } catch {
    saveStatus.value = '❌ 保存失败'
  }
}

// ── 编辑状态 ──
const titleEdited = ref(false)
const descEdited = ref(false)
</script>

<template>
  <div class="max-w-6xl mx-auto px-4 py-6" @keydown="onKeydown">
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">

      <!-- ═══ 左栏：输入区 ═══ -->
      <div class="space-y-4">

        <!-- ① 图片上传 -->
        <div class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-3">📷 上传商品图片</h2>

          <!-- 已上传预览 -->
          <div v-if="store.uploadedImages.length" class="flex gap-3 mb-3 flex-wrap">
            <div v-for="img in store.uploadedImages" :key="img.id"
              class="relative w-24 h-24 rounded-lg overflow-hidden border-2 border-orange-400 group">
              <img v-if="img.thumbnail_url" :src="img.thumbnail_url" class="w-full h-full object-cover" />
              <span class="absolute bottom-0 left-0 right-0 bg-black/50 text-white text-[10px] text-center py-0.5">
                {{ img.view_type === 'main' ? '主图' : img.view_type === 'detail' ? '细节' : '包装' }}
              </span>
              <button @click="store.removeImage(img.id)"
                class="absolute -top-0.5 -right-0.5 w-5 h-5 bg-red-500 text-white rounded-full flex items-center justify-center text-xs leading-none opacity-0 group-hover:opacity-100 transition-opacity hover:bg-red-600"
                title="移除图片">×</button>
            </div>
            <label class="w-24 h-24 rounded-lg border-2 border-dashed border-slate-300 flex items-center justify-center cursor-pointer hover:border-slate-400 transition-colors">
              <span class="text-slate-400 text-2xl">+</span>
              <input type="file" multiple accept="image/*" class="hidden" @change="onFileChange" />
            </label>
          </div>

          <!-- 空上传区 -->
          <div v-else
            :class="['border-2 border-dashed rounded-xl p-10 text-center transition-colors cursor-pointer',
                     dragOver ? 'border-orange-400 bg-orange-50' : 'border-slate-300 hover:border-slate-400']"
            @click="fileInput?.click()"
            @dragover.prevent="dragOver = true"
            @dragleave="dragOver = false"
            @drop.prevent="onDrop">
            <span class="text-5xl">📸</span>
            <p class="text-slate-500 mt-3 font-medium">拖拽图片到这里，或点击上传</p>
            <p class="text-slate-400 text-xs mt-1">支持 JPG / PNG / WebP，最多5张</p>
            <input ref="fileInput" type="file" multiple accept="image/*" class="hidden" @change="onFileChange" />
          </div>
          <p v-if="store.isUploading" class="text-xs text-slate-400 mt-2">上传中...</p>
        </div>

        <!-- ② 补充说明 -->
        <div class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-2">📝 补充说明 <span class="text-slate-400 font-normal text-xs">（可选）</span></h2>
          <textarea v-model="store.userNotes" rows="2"
            placeholder="如：购入价299，用了半年，换新了所以出..."
            class="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent resize-none" />
        </div>

        <!-- ③ 商品销售信息 -->
        <div class="bg-white rounded-xl border border-slate-200 p-5">
          <h2 class="text-sm font-semibold text-slate-700 mb-3">🏷️ 商品信息 <span class="text-slate-400 font-normal text-xs">（如实填写，AI不会猜测这些信息）</span></h2>
          <div class="grid grid-cols-3 gap-3">
            <!-- 成色 -->
            <div>
              <label class="text-xs text-slate-500">成色</label>
              <select v-model="store.condition" class="w-full mt-1 px-3 py-2 border border-slate-300 rounded-lg text-sm outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent">
                <option value="">不指定</option>
                <option value="全新未拆封">🆕 全新未拆封</option>
                <option value="全新仅拆封">📦 全新仅拆封</option>
                <option value="几乎全新">✨ 几乎全新</option>
                <option value="轻微使用痕迹">👍 轻微使用痕迹</option>
                <option value="正常使用痕迹">👌 正常使用痕迹</option>
                <option value="有明显使用痕迹">🔧 有明显使用痕迹</option>
                <option value="有瑕疵">⚠️ 有瑕疵</option>
              </select>
            </div>
            <!-- 售价 -->
            <div>
              <label class="text-xs text-slate-500">售价</label>
              <input v-model="store.price" placeholder="如: 99 或 面议"
                class="w-full mt-1 px-3 py-2 border border-slate-300 rounded-lg text-sm outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent" />
            </div>
            <!-- 包邮 -->
            <div>
              <label class="text-xs text-slate-500">运费</label>
              <label class="w-full mt-1 px-3 py-2 border rounded-lg text-sm flex items-center gap-2 cursor-pointer transition-colors"
                :class="store.freeShipping ? 'border-green-400 bg-green-50 text-green-700' : 'border-slate-300 text-slate-500'">
                <input type="checkbox" v-model="store.freeShipping" class="accent-green-500" />
                <span>{{ store.freeShipping ? '📦 包邮' : '不包邮' }}</span>
              </label>
            </div>
          </div>
        </div>

        <!-- ④ 生成按钮 -->
        <button @click="store.generate()"
          :disabled="store.isGenerating || !store.uploadedImages.length"
          class="w-full py-3.5 rounded-xl text-white font-bold text-lg transition-all disabled:bg-slate-300 disabled:cursor-not-allowed shadow-lg hover:shadow-xl active:scale-[0.98] bg-gradient-to-r from-orange-500 to-red-500 hover:from-orange-600 hover:to-red-600">
          <span v-if="store.isGenerating" class="inline-flex items-center gap-2">
            <svg class="animate-spin h-5 w-5" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" fill="none"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
            AI 分析图片并生成...
          </span>
          <span v-else>✨ 自动生成标题和描述</span>
        </button>
        <p class="text-xs text-slate-400 text-center -mt-2">Ctrl + Enter 快捷键发送</p>

        <!-- 知识库状态 -->
        <p v-if="store.kbStats" class="text-xs text-slate-400 text-center">
          知识库: {{ store.kbStats.total_sql }} 条 |
          <button @click="store.seedKB()" class="underline hover:text-primary-500">重新播种</button>
        </p>
        <p v-else class="text-xs text-slate-400 text-center">
          <button @click="store.seedKB()" class="underline hover:text-primary-500">初始化知识库种子数据</button>
        </p>

        <!-- 错误 -->
        <div v-if="store.error" class="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700">{{ store.error }}</div>
      </div>

      <!-- ═══ 右栏：结果区 ═══ -->
      <div class="space-y-4">

        <!-- 空状态 -->
        <div v-if="!store.smartResult && !store.isGenerating" class="bg-white rounded-xl border border-slate-200 p-12 text-center">
          <span class="text-5xl">🧠</span>
          <p class="text-slate-400 mt-4">上传商品图片后点击生成</p>
          <p class="text-slate-300 text-xs mt-2">上传图片 → Vision LLM 直接生成 → 质量评分</p>
        </div>

        <!-- 生成中（流式输出） -->
        <div v-if="store.isGenerating" class="bg-white rounded-xl border border-slate-200 p-6">
          <div v-if="store.streamText" class="mb-4">
            <p class="text-xs text-slate-400 mb-1">🤖 AI 正在生成...</p>
            <pre class="text-sm text-slate-700 whitespace-pre-wrap font-mono bg-slate-50 p-4 rounded-lg max-h-80 overflow-y-auto leading-relaxed">{{ store.streamText }}</pre>
          </div>
          <div v-else class="text-center py-8">
            <svg class="animate-spin h-10 w-10 mx-auto text-orange-500" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" fill="none"/><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/></svg>
            <p class="text-slate-500 mt-4">处理中...</p>
          </div>
          <p class="text-xs text-slate-400 text-center mt-3">编码 → 检索 → 分析 → 生成 → 评分</p>
        </div>

        <!-- ═══ 结果 ═══ -->
        <template v-if="store.smartResult">
          <!-- 缓存命中提示 -->
          <div v-if="store.smartResult.cached" class="bg-green-50 border border-green-300 rounded-xl p-4 flex items-center gap-3">
            <span class="text-2xl">🎯</span>
            <div>
              <p class="text-green-800 font-semibold text-sm">缓存命中 — 跳过 LLM 调用</p>
              <p class="text-green-600 text-xs">知识库中已有视觉高度相似的商品，直接复用其标题/标签。可点击"重新生成"获取 AI 新标题。</p>
            </div>
          </div>

          <!-- 商品标签 -->
          <div class="bg-white rounded-xl border border-slate-200 p-4">
            <div class="flex items-center gap-2 flex-wrap mb-2">
              <span v-if="store.condition" class="bg-blue-100 text-blue-700 px-2.5 py-1 rounded-full text-xs font-medium">{{ store.condition }}</span>
              <span v-if="store.price" class="bg-red-50 text-red-600 px-2.5 py-1 rounded-full text-xs font-medium">💰 {{ store.price }}</span>
              <span v-if="store.freeShipping" class="bg-green-100 text-green-700 px-2.5 py-1 rounded-full text-xs">📦 包邮</span>
            </div>
            <div class="flex items-center gap-2 flex-wrap">
              <span v-if="store.smartResult.category" class="bg-orange-100 text-orange-700 px-2.5 py-1 rounded-full text-xs font-medium">{{ store.smartResult.category }}</span>
              <span v-for="tag in store.smartResult.tags" :key="tag" class="bg-slate-100 text-slate-600 px-2 py-1 rounded-full text-xs">{{ tag }}</span>
            </div>
            <div v-if="Object.keys(store.smartResult.specs_visible).length" class="mt-2 flex gap-1.5 flex-wrap">
              <span v-for="(v, k) in store.smartResult.specs_visible" :key="k"
                class="bg-green-50 text-green-700 px-2 py-0.5 rounded text-[10px] border border-green-200">{{ k }}: {{ v }}</span>
            </div>
          </div>

          <!-- 质量评分 -->
          <div v-if="store.smartResult.scores.overall !== undefined" class="bg-white rounded-xl border border-slate-200 p-5">
            <h2 class="text-xs text-slate-500 mb-3">🎯 质量评分</h2>
            <div class="grid grid-cols-4 gap-2">
              <!-- 综合 -->
              <div class="text-center">
                <div :class="['text-2xl font-bold',
                  store.smartResult.scores.overall >= 85 ? 'text-green-600' :
                  store.smartResult.scores.overall >= 70 ? 'text-lime-600' :
                  store.smartResult.scores.overall >= 50 ? 'text-yellow-600' : 'text-red-600']">{{ store.smartResult.scores.overall }}</div>
                <div class="text-[10px] text-slate-400 mt-1">综合评分</div>
                <div class="text-xs text-slate-500">{{ store.smartResult.scores.overall_label }}</div>
              </div>
              <!-- 标题匹配 -->
              <div class="text-center border-x border-slate-100">
                <div class="text-lg font-bold text-slate-700">{{ store.smartResult.scores.clip_match }}</div>
                <div class="text-[10px] text-slate-400 mt-1">标题匹配</div>
                <div class="text-xs text-slate-400">{{ store.smartResult.scores.clip_label }}</div>
              </div>
              <!-- 描述匹配 -->
              <div class="text-center border-r border-slate-100">
                <div class="text-lg font-bold text-slate-700">{{ store.smartResult.scores.desc_match }}</div>
                <div class="text-[10px] text-slate-400 mt-1">描述匹配</div>
                <div class="text-xs text-slate-400">{{ store.smartResult.scores.desc_label }}</div>
              </div>
              <!-- 声称健康 -->
              <div class="text-center">
                <div :class="['text-lg font-bold',
                  store.smartResult.scores.claim_health >= 70 ? 'text-green-600' :
                  store.smartResult.scores.claim_health >= 40 ? 'text-yellow-600' : 'text-red-600']">{{ store.smartResult.scores.claim_health }}</div>
                <div class="text-[10px] text-slate-400 mt-1">声称健康度</div>
                <div class="text-xs text-slate-400">✅{{ store.smartResult.scores.matched_count }} ⚠️{{ store.smartResult.scores.uncertain_count }} ❌{{ store.smartResult.scores.mismatched_count }}</div>
              </div>
            </div>
            <p class="text-xs text-slate-400 mt-3 pt-2 border-t">
              综合 = 标题匹配×30% + 描述匹配×30% + 声称健康×40% · ⏱️ {{ (store.smartResult.processing_time_ms / 1000).toFixed(1) }}秒
            </p>
          </div>

          <!-- 标题（可编辑） -->
          <div class="bg-white rounded-xl border border-slate-200 p-5">
            <div class="flex items-center justify-between mb-2">
              <h2 class="text-xs text-slate-500">📌 商品标题 <span v-if="titleEdited" class="text-orange-400">（已修改）</span></h2>
              <button @click="copy(store.smartResult.title)" class="text-xs text-orange-500 hover:underline">📋 复制</button>
            </div>
            <textarea :value="store.smartResult.title" @input="(e) => { titleEdited = true; store.smartResult!.title = (e.target as HTMLTextAreaElement).value }"
              class="w-full px-3 py-2 border border-slate-200 rounded-lg text-base font-semibold text-slate-800 outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent resize-none" rows="2" />
          </div>

          <!-- 声称验证 -->
          <div v-if="store.smartResult.claim_verification.length" class="bg-white rounded-xl border border-slate-200 p-5">
            <h2 class="text-xs text-slate-500 mb-3">🔬 逐声称验证 (AI 自我核查)</h2>
            <div class="space-y-2 max-h-64 overflow-y-auto">
              <div v-for="(item, i) in store.smartResult.claim_verification" :key="i"
                :class="['flex items-start gap-2 text-xs py-1.5 px-2 rounded',
                  item.verdict === 'matched' ? 'bg-green-50' :
                  item.verdict === 'mismatched' ? 'bg-red-50' : 'bg-amber-50']">
                <span class="shrink-0 mt-0.5">{{ item.verdict === 'matched' ? '✅' : item.verdict === 'mismatched' ? '❌' : '⚠️' }}</span>
                <div class="flex-1 min-w-0">
                  <span :class="['font-medium',
                    item.verdict === 'matched' ? 'text-green-700' :
                    item.verdict === 'mismatched' ? 'text-red-700' : 'text-amber-700']">"{{ item.claim }}"</span>
                  <span class="text-slate-500 ml-1">→ {{ item.evidence }}</span>
                </div>
                <span :class="['shrink-0 text-[10px] font-mono',
                  item.verdict === 'matched' ? 'text-green-500' :
                  item.verdict === 'mismatched' ? 'text-red-500' : 'text-amber-500']">{{ (item.confidence * 100).toFixed(0) }}%</span>
              </div>
            </div>
          </div>

          <!-- 描述（可编辑） -->
          <div class="bg-white rounded-xl border border-slate-200 p-5">
            <div class="flex items-center justify-between mb-2">
              <h2 class="text-xs text-slate-500">📄 商品描述 <span v-if="descEdited" class="text-orange-400">（已修改）</span></h2>
              <button @click="copy(store.smartResult.description)" class="text-xs text-orange-500 hover:underline">📋 复制</button>
            </div>
            <textarea :value="store.smartResult.description" @input="(e) => { descEdited = true; store.smartResult!.description = (e.target as HTMLTextAreaElement).value }"
              class="w-full px-3 py-2 border border-slate-200 rounded-lg text-sm text-slate-700 leading-relaxed outline-none focus:ring-2 focus:ring-orange-400 focus:border-transparent resize-none" rows="8" />
          </div>

          <!-- 操作按钮 -->
          <div class="flex gap-2 flex-wrap">
            <button @click="store.generate()" :disabled="store.isGenerating"
              class="flex-1 py-2.5 rounded-xl border border-orange-300 text-orange-600 font-medium text-sm hover:bg-orange-50 transition-colors disabled:opacity-50 min-w-[100px]">🔄 重新生成</button>
            <button @click="handleSaveToKB()"
              class="flex-1 py-2.5 rounded-xl border border-green-300 text-green-600 font-medium text-sm hover:bg-green-50 transition-colors min-w-[100px]">💾 存入知识库</button>
            <button @click="copyAll()"
              class="flex-1 py-2.5 rounded-xl bg-orange-500 text-white font-medium text-sm hover:bg-orange-600 transition-colors min-w-[100px]">📦 一键复制</button>
          </div>
          <p v-if="copyStatus" class="text-center text-green-600 text-sm">{{ copyStatus }}</p>
          <p v-if="saveStatus" class="text-center text-green-600 text-sm">{{ saveStatus }}</p>

          <!-- RAG 参考 + 分析详情 -->
          <details class="bg-white rounded-xl border border-slate-200 p-5">
            <summary class="text-xs text-slate-500 cursor-pointer">🔍 AI 分析详情</summary>
            <div class="mt-3 space-y-3">
              <div v-if="store.smartResult.image_summary">
                <p class="text-xs text-slate-500 mb-1">👁️ Vision LLM 看到的</p>
                <p class="text-xs text-slate-600 bg-slate-50 p-2 rounded">{{ store.smartResult.image_summary }}</p>
              </div>
              <div v-if="store.smartResult.rag_similar.length">
                <p class="text-xs text-slate-500 mb-1">🔍 CLIP 跨模态检索 (图→相似商品)</p>
                <div v-for="(p, i) in store.smartResult.rag_similar" :key="i" class="text-xs text-slate-500 flex gap-2 py-0.5 items-center">
                  <span class="text-green-600 font-mono w-9 shrink-0">{{ (p.similarity * 100).toFixed(0) }}%</span>
                  <span v-if="p.source === 'user_feedback'" class="text-orange-500 shrink-0">⭐</span>
                  <span v-else class="text-slate-300 shrink-0">○</span>
                  <span class="truncate">{{ p.category }} · {{ p.title?.slice(0, 50) }}</span>
                </div>
              </div>
              <div class="text-xs text-slate-400 pt-2 border-t">
                流程: CLIP本地编码(0.5s) → Vision LLM直接生成(~10s) → CLIP跨模态评分(0.2s)
              </div>
            </div>
          </details>
        </template>
      </div>
    </div>
  </div>
</template>
