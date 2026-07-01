import axios from 'axios'

const api = axios.create({
  baseURL: '/api/v1',
  timeout: 120000,
})

// ── Types ──────────────────────────────────────────────

export interface UploadedImage {
  id: number
  filename: string
  view_type: string
  product_group_id: string
  width?: number
  height?: number
  thumbnail_url?: string
}

export interface ClaimVerification {
  claim: string
  verdict: 'matched' | 'mismatched' | 'uncertain'
  evidence: string
  confidence: number
}

export interface SmartGenerateResponse {
  ok: boolean
  title: string
  description: string
  category: string
  tags: string[]
  specs_visible: Record<string, string>
  image_summary: string
  claim_verification: ClaimVerification[]
  rag_similar: { title: string; category: string; similarity: number; source: string }[]
  scores: {
    clip_match: number
    clip_label: string
    desc_match: number
    desc_label: string
    claim_health: number
    matched_count: number
    uncertain_count: number
    mismatched_count: number
    overall: number
    overall_label: string
  }
  processing_time_ms: number
  cached: boolean
}

export interface SearchRequest {
  image_id?: number
  query_text?: string
  top_k?: number
  category_filter?: string
  fusion_weight?: number
}

export interface SearchResultItem {
  id: string
  sql_id: number
  title: string
  category: string
  brand?: string
  similarity_score: number
  image_path?: string
  source: string
}

export interface SearchResponse {
  query_type: 'image' | 'text' | 'cross-modal'
  results: SearchResultItem[]
  total_in_collection: number
}

// ── Upload ─────────────────────────────────────────────

export async function uploadImages(
  files: File[],
  viewTypes: string[]
): Promise<UploadedImage[]> {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  form.append('view_types', JSON.stringify(viewTypes))
  const { data } = await api.post('/uploads/images', form)
  return data
}

export async function deleteImage(imageId: number) {
  const { data } = await api.delete(`/uploads/images/${imageId}`)
  return data
}

// ── Smart Generate ─────────────────────────────────────

export async function smartGenerateStream(
  imageIds: number[],
  userNotes: string,
  condition: string,
  price: string,
  freeShipping: boolean,
  callbacks: {
    onToken: (token: string) => void
    onDone: (result: SmartGenerateResponse) => void
    onError: (error: string) => void
  },
): Promise<void> {
  const resp = await fetch('/api/v1/smart/generate-stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image_ids: imageIds,
      user_notes: userNotes,
      condition,
      price,
      free_shipping: freeShipping,
    }),
  })

  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    callbacks.onError(err.detail || '请求失败')
    return
  }

  const reader = resp.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''

    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try {
          const data = JSON.parse(line.slice(6))
          if (data.type === 'done') {
            callbacks.onDone(data as SmartGenerateResponse)
          } else if (data.type === 'error') {
            callbacks.onError(data.message || '未知错误')
          } else if (data.token) {
            callbacks.onToken(data.token)
          }
        } catch { /* skip malformed */ }
      }
    }
  }
}

// ── Knowledge Base ─────────────────────────────────────

export async function saveToKnowledgeBase(
  imageIds: number[],
  editedTitle: string,
  editedDescription: string,
  category: string,
  tags: string[],
) {
  const { data } = await api.post('/smart/save', {
    image_ids: imageIds,
    edited_title: editedTitle,
    edited_description: editedDescription,
    category,
    tags,
  })
  return data
}

export async function seedKnowledgeBase(force = false) {
  const { data } = await api.post('/kb/seed', null, { params: { force } })
  return data
}

export async function getKBStats() {
  const { data } = await api.get('/kb/stats')
  return data
}

export async function getSearchStats() {
  const { data } = await api.get('/search/stats')
  return data
}

export async function testLLMConnection() {
  const { data } = await api.get('/ping')
  return data
}

// ── Search ─────────────────────────────────────────────

export async function searchSimilar(req: SearchRequest): Promise<SearchResponse> {
  const { data } = await api.post('/search/similar', req)
  return data
}
