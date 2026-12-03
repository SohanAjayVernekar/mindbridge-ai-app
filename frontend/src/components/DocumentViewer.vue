<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Download, FileText, Maximize2, Minus, Plus, Search, X } from 'lucide-vue-next'
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import ChatMarkdown from './ChatMarkdown.vue'

GlobalWorkerOptions.workerSrc = pdfWorkerUrl

const props = defineProps({
  document: { type: Object, default: null },
  page: { type: Number, default: 1 },
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
  theme: { type: String, default: 'light' },
})
const emit = defineEmits(['ask-ai', 'notice'])
const canvas = ref(null)
const pageTextLayer = ref(null)
const viewerElement = ref(null)
const loading = ref(false)
const error = ref('')
const pageCount = ref(0)
const currentPage = ref(1)
const zoom = ref(1)
const textContent = ref('')
const searchQuery = ref('')
const searchMatches = ref([])
const searchIndex = ref(-1)
const selectedText = ref('')
const isFullscreen = ref(false)
let pdfDocument = null
let loadSequence = 0

const isPdf = computed(() => props.document?.filename?.toLowerCase().endsWith('.pdf'))
const isMarkdown = computed(() => props.document?.filename?.toLowerCase().endsWith('.md'))
const pageLabel = computed(() => `${currentPage.value} / ${pageCount.value || 1}`)

async function requestContent(documentId) {
  const projectQuery = props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''
  let response
  try {
    response = await fetch(`/documents/${encodeURIComponent(documentId)}/content${projectQuery}`, {
      cache: 'no-store',
      headers: { 'X-MindBridge-Workspace': props.workspaceId },
    })
  } catch {
    throw new Error('Unable to connect to the document service.')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Unable to load document (${response.status}).`)
  }
  return response
}

function clearDocument() {
  loadSequence += 1
  if (pdfDocument) pdfDocument.destroy()
  pdfDocument = null
  pageCount.value = 0
  currentPage.value = 1
  textContent.value = ''
  searchMatches.value = []
  searchIndex.value = -1
  selectedText.value = ''
  error.value = ''
}

async function loadDocument() {
  clearDocument()
  if (!props.document?.id) return
  const sequence = loadSequence
  loading.value = true
  try {
    const response = await requestContent(props.document.id)
    if (sequence !== loadSequence) return
    if (!isPdf.value) {
      textContent.value = await response.text()
      return
    }
    const bytes = new Uint8Array(await response.arrayBuffer())
    if (sequence !== loadSequence) return
    pdfDocument = await getDocument({ data: bytes }).promise
    pageCount.value = pdfDocument.numPages
    currentPage.value = Math.max(1, Math.min(props.page || 1, pageCount.value))
    await renderPage()
    await loadSearchText()
  } catch (loadError) {
    if (sequence === loadSequence) error.value = loadError.message || 'Unable to preview this document.'
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

async function renderPage() {
  if (!pdfDocument || !canvas.value) return
  const page = await pdfDocument.getPage(currentPage.value)
  const viewport = page.getViewport({ scale: zoom.value })
  const outputScale = window.devicePixelRatio || 1
  const context = canvas.value.getContext('2d')
  canvas.value.width = Math.ceil(viewport.width * outputScale)
  canvas.value.height = Math.ceil(viewport.height * outputScale)
  canvas.value.style.width = `${Math.ceil(viewport.width)}px`
  canvas.value.style.height = `${Math.ceil(viewport.height)}px`
  await page.render({
    canvasContext: context,
    viewport,
    transform: outputScale !== 1 ? [outputScale, 0, 0, outputScale, 0, 0] : null,
  }).promise
  const content = await page.getTextContent()
  const pageText = pageTextLayer.value
  if (pageText) {
    pageText.replaceChildren()
    pageText.style.width = `${Math.ceil(viewport.width)}px`
    pageText.style.height = `${Math.ceil(viewport.height)}px`
    for (const item of content.items) {
      if (!item.str?.trim() || !item.transform) continue
      const span = document.createElement('span')
      const point = viewport.convertToViewportPoint(item.transform[4], item.transform[5])
      const fontSize = Math.max(1, Math.abs(item.transform[3] * viewport.scale))
      span.textContent = item.str
      if (searchQuery.value && item.str.toLowerCase().includes(searchQuery.value.trim().toLowerCase())) {
        span.classList.add('pdf-text-match')
      }
      span.style.left = `${point[0]}px`
      span.style.top = `${point[1] - fontSize}px`
      span.style.width = `${Math.max(item.width * viewport.scale, fontSize)}px`
      span.style.fontSize = `${fontSize}px`
      pageText.append(span)
    }
  }
}

async function loadSearchText() {
  if (!pdfDocument) return
  const pages = []
  for (let index = 1; index <= pdfDocument.numPages; index += 1) {
    const page = await pdfDocument.getPage(index)
    const content = await page.getTextContent()
    pages.push(content.items.map(item => item.str || '').join(' '))
  }
  textContent.value = pages.join('\n')
}

function changePage(value) {
  if (!pdfDocument || !Number.isFinite(value)) return
  currentPage.value = Math.max(1, Math.min(pageCount.value, value))
  renderPage().catch(renderError => { error.value = renderError.message })
}

function changeZoom(delta) {
  zoom.value = Math.min(2.5, Math.max(0.5, Math.round((zoom.value + delta) * 10) / 10))
  renderPage().catch(renderError => { error.value = renderError.message })
}

function searchDocument() {
  const term = searchQuery.value.trim().toLowerCase()
  if (!term) {
    searchMatches.value = []
    searchIndex.value = -1
    return
  }
  const matches = []
  const pages = textContent.value.split('\n')
  pages.forEach((text, index) => {
    if (text.toLowerCase().includes(term)) matches.push(index + 1)
  })
  searchMatches.value = matches
  searchIndex.value = matches.length ? 0 : -1
  if (matches.length) changePage(matches[0])
}

function nextMatch(direction) {
  if (!searchMatches.value.length) return
  searchIndex.value = (searchIndex.value + direction + searchMatches.value.length) % searchMatches.value.length
  changePage(searchMatches.value[searchIndex.value])
}

async function downloadOriginal() {
  if (!props.document?.id) return
  try {
    const projectQuery = props.projectId ? `&project_id=${encodeURIComponent(props.projectId)}` : ''
    const response = await fetch(`/documents/${encodeURIComponent(props.document.id)}/content?download=true${projectQuery}`, {
      cache: 'no-store',
      headers: { 'X-MindBridge-Workspace': props.workspaceId },
    })
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      throw new Error(typeof data?.detail === 'string' ? data.detail : `Download failed (${response.status}).`)
    }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = window.document.createElement('a')
    anchor.href = url
    anchor.download = props.document.filename
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (downloadError) {
    emit('notice', downloadError.message || 'Unable to download the document.', true)
  }
}

function updateSelection() {
  const selection = window.getSelection()
  if (!selection || !viewerElement.value?.contains(selection.anchorNode)) {
    selectedText.value = ''
    return
  }
  selectedText.value = selection.toString().trim().slice(0, 6000)
}

function askAboutSelection() {
  if (selectedText.value) {
    emit('ask-ai', { text: selectedText.value, filename: props.document?.filename || '' })
  }
}

async function toggleFullscreen() {
  try {
    if (!window.document.fullscreenElement) await viewerElement.value?.requestFullscreen()
    else await window.document.exitFullscreen()
  } catch {
    emit('notice', 'Fullscreen is unavailable in this browser.', true)
  }
}

function syncFullscreen() {
  isFullscreen.value = window.document.fullscreenElement === viewerElement.value
}

watch(() => [props.document?.id, props.page], loadDocument, { immediate: true })
watch(() => props.theme, value => {
  const pdfCanvas = canvas.value
  if (pdfCanvas) pdfCanvas.dataset.theme = value
})

window.document.addEventListener('selectionchange', updateSelection)
window.document.addEventListener('fullscreenchange', syncFullscreen)
onBeforeUnmount(() => {
  clearDocument()
  window.document.removeEventListener('selectionchange', updateSelection)
  window.document.removeEventListener('fullscreenchange', syncFullscreen)
})
</script>

<template>
  <section ref="viewerElement" class="document-viewer" aria-label="Document preview">
    <header class="document-viewer-toolbar">
      <div class="document-viewer-name" :title="document?.filename">
        <FileText :size="16" aria-hidden="true" />
        <span>{{ document?.filename || 'Select a document' }}</span>
      </div>
      <div class="document-viewer-controls">
        <template v-if="isPdf && !loading && !error">
          <label class="document-search">
            <Search :size="14" aria-hidden="true" />
            <input v-model="searchQuery" type="search" aria-label="Search document" placeholder="Find in document"
                   @keydown.enter.prevent="searchDocument" />
          </label>
          <span v-if="searchMatches.length" class="document-search-count">
            {{ searchIndex + 1 }} / {{ searchMatches.length }}
          </span>
          <button v-if="searchMatches.length" type="button" class="action-button" aria-label="Previous search match"
                  title="Previous match" @click="nextMatch(-1)">↑</button>
          <button v-if="searchMatches.length" type="button" class="action-button" aria-label="Next search match"
                  title="Next match" @click="nextMatch(1)">↓</button>
          <span class="document-page-controls">
            <button type="button" class="action-button" aria-label="Previous page" :disabled="currentPage <= 1"
                    @click="changePage(currentPage - 1)">‹</button>
            <label><input v-model.number="currentPage" type="number" min="1" :max="pageCount" aria-label="Page number"
                          @change="changePage(currentPage)" /> / {{ pageCount }}</label>
            <button type="button" class="action-button" aria-label="Next page" :disabled="currentPage >= pageCount"
                    @click="changePage(currentPage + 1)">›</button>
          </span>
          <span class="document-zoom-controls">
            <button type="button" class="action-button" aria-label="Zoom out" @click="changeZoom(-0.1)"><Minus :size="14" /></button>
            <span>{{ Math.round(zoom * 100) }}%</span>
            <button type="button" class="action-button" aria-label="Zoom in" @click="changeZoom(0.1)"><Plus :size="14" /></button>
          </span>
        </template>
        <button type="button" class="action-button" aria-label="Download document" title="Download original"
                :disabled="!document?.id" @click="downloadOriginal"><Download :size="16" /></button>
        <button type="button" class="action-button" :aria-label="isFullscreen ? 'Exit fullscreen' : 'View fullscreen'"
                :title="isFullscreen ? 'Exit fullscreen' : 'View fullscreen'" @click="toggleFullscreen">
          <X v-if="isFullscreen" :size="16" /><Maximize2 v-else :size="16" />
        </button>
      </div>
    </header>
    <div v-if="selectedText" class="selected-text-action">
      <span>Selected text ready to use as context.</span>
      <button type="button" @click="askAboutSelection">Ask MindBridge AI</button>
    </div>
    <p v-if="loading" class="document-viewer-message" role="status">Loading document preview…</p>
    <p v-else-if="error" class="document-viewer-message document-viewer-error" role="alert">{{ error }}</p>
    <p v-else-if="!document" class="document-viewer-message">Choose a document from Files or click an attachment/source.</p>
    <div v-else-if="isPdf" class="document-canvas-scroll">
      <div class="document-page" :class="{ 'document-page-dark': theme === 'dark' }">
        <canvas ref="canvas" aria-label="PDF page"></canvas>
        <div ref="pageTextLayer" class="pdf-text-layer" aria-label="Selectable PDF text"></div>
      </div>
    </div>
    <ChatMarkdown v-if="isMarkdown" :content="textContent" class="document-markdown-preview" />
    <pre v-else class="document-text-preview">{{ textContent }}</pre>
  </section>
</template>
