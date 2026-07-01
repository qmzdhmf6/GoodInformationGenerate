import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import {
  uploadImages,
  smartGenerateStream,
  saveToKnowledgeBase,
  deleteImage,
  seedKnowledgeBase,
  getKBStats,
  getSearchStats,
  type UploadedImage,
  type SmartGenerateResponse,
} from '../api/client'

export const useTitleGeneratorStore = defineStore('titleGenerator', () => {
  // ── 图片上传 ──
  const uploadedImages = ref<UploadedImage[]>([])
  const productGroupId = ref<string | null>(null)
  const isUploading = ref(false)

  // ── 商品信息输入 ──
  const userNotes = ref('')
  const condition = ref('')
  const price = ref('')
  const freeShipping = ref(false)

  // ── 生成状态 ──
  const isGenerating = ref(false)
  const error = ref<string | null>(null)
  const stage = ref<string>('idle')
  const smartResult = ref<SmartGenerateResponse | null>(null)
  const streamText = ref('')
  const isStreaming = ref(false)

  // ── 知识库状态 ──
  const kbStats = ref<any>(null)
  const searchStats = ref<any>(null)

  // ── 计算属性 ──
  const matchScoreColor = computed(() => {
    const s = smartResult.value?.scores?.clip_match
    if (!s) return 'text-gray-400'
    if (s >= 85) return 'text-green-600'
    if (s >= 70) return 'text-lime-600'
    if (s >= 50) return 'text-yellow-600'
    return 'text-red-600'
  })

  const scoreRingColor = computed(() => {
    const s = smartResult.value?.scores?.clip_match
    if (!s) return '#9ca3af'
    if (s >= 85) return '#16a34a'
    if (s >= 70) return '#65a30d'
    if (s >= 50) return '#ca8a04'
    return '#dc2626'
  })

  // ── Actions ──

  async function upload(files: File[], viewTypes: string[]) {
    isUploading.value = true
    error.value = null
    try {
      const result = await uploadImages(files, viewTypes)
      uploadedImages.value = result
      productGroupId.value = result[0]?.product_group_id ?? null
      return result
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    } finally {
      isUploading.value = false
    }
  }

  async function generate() {
    if (uploadedImages.value.length === 0) {
      error.value = '请先上传商品图片'
      return
    }

    isGenerating.value = true
    error.value = null
    stage.value = 'generating'
    smartResult.value = null
    streamText.value = ''
    isStreaming.value = true

    try {
      await smartGenerateStream(
        uploadedImages.value.map((img) => img.id),
        userNotes.value,
        condition.value,
        price.value,
        freeShipping.value,
        {
          onToken(token: string) {
            streamText.value += token
          },
          onDone(result: SmartGenerateResponse) {
            smartResult.value = result
            isStreaming.value = false
          },
          onError(msg: string) {
            error.value = msg
            isStreaming.value = false
          },
        },
      )
      stage.value = 'done'
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      stage.value = 'error'
    } finally {
      isGenerating.value = false
    }
  }

  async function saveToKB() {
    const r = smartResult.value
    if (!r) return
    try {
      const data = await saveToKnowledgeBase(
        uploadedImages.value.map(i => i.id),
        r.title,
        r.description,
        r.category,
        r.tags,
      )
      return data
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    }
  }

  async function loadStats() {
    try {
      const [kb, search] = await Promise.all([getKBStats(), getSearchStats()])
      kbStats.value = kb
      searchStats.value = search
    } catch (_) { /* ignore */ }
  }

  async function seedKB() {
    try {
      await seedKnowledgeBase(false)
      await loadStats()
    } catch (_) { /* ignore */ }
  }

  async function removeImage(imageId: number) {
    try {
      await deleteImage(imageId)
    } catch (_) { /* 后端删除失败不影响前端状态 */ }
    uploadedImages.value = uploadedImages.value.filter(img => img.id !== imageId)
    if (!uploadedImages.value.length) {
      productGroupId.value = null
    }
  }

  function reset() {
    smartResult.value = null
    streamText.value = ''
    isStreaming.value = false
    error.value = null
    stage.value = 'idle'
  }

  return {
    // state
    uploadedImages, productGroupId, isUploading,
    userNotes, condition, price, freeShipping,
    isGenerating, smartResult, streamText, isStreaming, error, stage,
    kbStats, searchStats,
    // computed
    matchScoreColor, scoreRingColor,
    // actions
    upload, generate, saveToKB, loadStats, seedKB, removeImage, reset,
  }
})
