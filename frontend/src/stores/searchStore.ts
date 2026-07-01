import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import {
  searchSimilar,
  uploadImages,
  type SearchResultItem,
  type UploadedImage,
} from '../api/client'

export type SearchMode = 'image' | 'text' | 'cross-modal'

export const useSearchStore = defineStore('search', () => {
  // ── 搜索输入 ──
  const searchMode = ref<SearchMode>('cross-modal')
  const selectedImageId = ref<number | null>(null)
  const queryText = ref('')
  const topK = ref(5)
  const fusionWeight = ref(0.7)
  const categoryFilter = ref('')

  // ── 图片上传（搜索页内嵌）──
  const uploadedImages = ref<UploadedImage[]>([])
  const isUploading = ref(false)

  // ── 搜索状态 ──
  const results = ref<SearchResultItem[]>([])
  const totalInCollection = ref(0)
  const queryType = ref<string>('')
  const isSearching = ref(false)
  const error = ref<string | null>(null)

  // ── 计算属性 ──
  const hasQuery = computed(() => {
    if (searchMode.value === 'image') return selectedImageId.value !== null
    if (searchMode.value === 'text') return queryText.value.trim().length > 0
    return selectedImageId.value !== null && queryText.value.trim().length > 0
  })

  const modeLabel = computed(() => {
    switch (searchMode.value) {
      case 'image': return '以图搜图'
      case 'text': return '以文搜图'
      case 'cross-modal': return '图文联合'
    }
  })

  // ── Actions ──

  async function uploadForSearch(files: File[]) {
    isUploading.value = true
    error.value = null
    try {
      const result = await uploadImages(files, files.map(() => 'main'))
      uploadedImages.value = result
      // 自动选中第一张
      if (result.length > 0) {
        selectedImageId.value = result[0].id
      }
      return result
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
      throw e
    } finally {
      isUploading.value = false
    }
  }

  async function search() {
    if (!hasQuery.value) {
      error.value = '请提供搜索条件'
      return
    }

    isSearching.value = true
    error.value = null
    results.value = []

    try {
      const resp = await searchSimilar({
        image_id: (searchMode.value === 'image' || searchMode.value === 'cross-modal')
          ? selectedImageId.value ?? undefined
          : undefined,
        query_text: (searchMode.value === 'text' || searchMode.value === 'cross-modal')
          ? queryText.value.trim()
          : undefined,
        top_k: topK.value,
        category_filter: categoryFilter.value.trim() || undefined,
        fusion_weight: searchMode.value === 'cross-modal' ? fusionWeight.value : undefined,
      })

      results.value = resp.results
      totalInCollection.value = resp.total_in_collection
      queryType.value = resp.query_type
    } catch (e: any) {
      error.value = e.response?.data?.detail || e.message
    } finally {
      isSearching.value = false
    }
  }

  function clearImage() {
    selectedImageId.value = null
    uploadedImages.value = []
  }

  function reset() {
    results.value = []
    queryType.value = ''
    error.value = null
  }

  return {
    // state
    searchMode, selectedImageId, queryText, topK, fusionWeight, categoryFilter,
    uploadedImages, isUploading,
    results, totalInCollection, queryType, isSearching, error,
    // computed
    hasQuery, modeLabel,
    // actions
    uploadForSearch, search, clearImage, reset,
  }
})
