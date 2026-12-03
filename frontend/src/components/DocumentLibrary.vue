<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ExternalLink, FileText, FileType, FileUp, LoaderCircle, RefreshCw, Search, Trash2, X } from 'lucide-vue-next'

const props = defineProps({
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
})
const emit = defineEmits(['open-document'])
const documents = ref([])
const busy = ref(false)
const loading = ref(true)
const progress = ref('')
const errors = ref([])
const needsRefresh = ref(false)
const fileInput = ref(null)
const uploadButton = ref(null)
const library = ref(null)
const confirmation = ref(null)
const pendingDelete = ref(null)
const query = ref('')
const selectedType = ref('all')
const formats = [
  { id: 'pdf', label: 'PDF', description: 'Technical guides and manuals' },
  { id: 'txt', label: 'Text', description: 'Notes and reference material' },
  { id: 'md', label: 'Markdown', description: 'READMEs and project documentation' },
]
const documentCount = computed(() => documents.value.length)
const errorCount = computed(() => errors.value.length)
const chunkCount = computed(() => documents.value.reduce((total, doc) => total + doc.chunks, 0))
const extension = filename => filename.slice(filename.lastIndexOf('.') + 1).toLowerCase()
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return documents.value.filter(doc =>
    (selectedType.value === 'all' || extension(doc.filename) === selectedType.value)
    && doc.filename.toLowerCase().includes(term),
  )
})
let refreshRequest

async function request(path, options) {
  let response
  try {
    response = await fetch(path, {
      ...options,
      headers: { 'X-MindBridge-Workspace': props.workspaceId },
    })
  } catch {
    throw new Error('Unable to connect to the document service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Document request failed (${response.status}).`)
  }
  return data
}

function uploadDocument(file, onState) {
  return new Promise((resolve, reject) => {
    const body = new FormData()
    body.append('file', file)
    if (props.projectId) body.append('project_id', props.projectId)
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/upload')
    xhr.setRequestHeader('X-MindBridge-Workspace', props.workspaceId)
    xhr.upload.addEventListener('load', () => onState('indexing'))
    xhr.addEventListener('error', () => reject(new Error('Unable to connect to the document service.')))
    xhr.addEventListener('abort', () => reject(new Error('The upload was cancelled.')))
    xhr.addEventListener('load', () => {
      let data
      try {
        data = JSON.parse(xhr.responseText)
      } catch {
        reject(new Error(`Document request failed (${xhr.status}).`))
        return
      }
      if (
        xhr.status < 200
        || xhr.status >= 300
        || !data
        || typeof data.document_id !== 'string'
        || typeof data.filename !== 'string'
        || !Number.isInteger(data.chunks_processed)
      ) {
        reject(new Error(typeof data?.detail === 'string'
          ? data.detail
          : `Document request failed (${xhr.status}).`))
        return
      }
      resolve(data)
    })
    xhr.send(body)
  })
}

function refresh() {
  if (refreshRequest) return refreshRequest

  loading.value = true
  const query = props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''
  refreshRequest = request(`/documents${query}`, { cache: 'no-store' })
    .then(data => {
      if (!Array.isArray(data.documents)) throw new Error('Invalid document list.')
      documents.value = data.documents
      needsRefresh.value = false
    })
    .catch(error => {
      needsRefresh.value = true
      errors.value.push(`Unable to refresh documents: ${error.message}`)
    })
    .finally(() => {
      loading.value = false
      refreshRequest = null
    })
  return refreshRequest
}

function retryRefresh() {
  errors.value = []
  return refresh()
}

async function uploadFiles(files, onStatus) {
  if (!files.length) return []
  if (busy.value || pendingDelete.value) {
    for (const file of Array.from(files)) {
      onStatus?.(file, 'failed', 'Another document operation is in progress.')
    }
    return []
  }
  const batch = Array.from(files)
  busy.value = true
  errors.value = []
  const seen = new Set()
  const uploaded = []

  try {
    if (refreshRequest) {
      progress.value = 'Preparing uploads…'
      await refreshRequest
    }
    for (const [index, file] of batch.entries()) {
      progress.value = `Uploading ${index + 1} of ${batch.length}: ${file.name}`
      onStatus?.(file, 'uploading')
      try {
        if (!/\.(pdf|txt|md)$/i.test(file.name)) throw new Error('Only PDF, TXT and MD files are allowed.')
        if (file.size >= 5 * 1024 * 1024) throw new Error('File must be smaller than 5 MB.')
        // A batch can contain same-name files from different locations.
        if (seen.has(file)) continue
        seen.add(file)
        const doc = await uploadDocument(file, status => onStatus?.(file, status))
        const uploadedDocument = {
          id: doc.document_id,
          filename: doc.filename,
          chunks: doc.chunks_processed,
          file,
        }
        documents.value.push({
          id: uploadedDocument.id,
          filename: uploadedDocument.filename,
          chunks: uploadedDocument.chunks,
        })
        uploaded.push(uploadedDocument)
        onStatus?.(file, 'ready', uploadedDocument)
      } catch (error) {
        errors.value.push(`${file.name}: ${error.message}`)
        onStatus?.(file, 'failed', error.message)
      }
    }
    await refresh()
    return uploaded
  } finally {
    progress.value = ''
    busy.value = false
  }
}

function onPick(event) {
  const files = Array.from(event.target.files)
  event.target.value = ''
  uploadFiles(files)
}

let deleteTrigger

function askDelete(event, doc) {
  deleteTrigger = event.currentTarget
  pendingDelete.value = doc ?? 'all'
  confirmation.value.showModal()
}

function onDialogClose() {
  pendingDelete.value = null
  if (deleteTrigger?.isConnected && !deleteTrigger.disabled) deleteTrigger.focus()
  else uploadButton.value?.focus()
}

async function deleteDocuments() {
  if (!pendingDelete.value || busy.value) return
  const target = pendingDelete.value
  busy.value = true
  errors.value = []
  try {
    if (target === 'all' && props.projectId) {
      for (const doc of documents.value) {
        await request(`/documents/${encodeURIComponent(doc.id)}`, { method: 'DELETE' })
      }
    } else {
      const path = target === 'all' ? '/documents?confirm=true' : `/documents/${encodeURIComponent(target.id)}`
      await request(path, { method: 'DELETE' })
    }
    await refresh()
  } catch (error) {
    errors.value.push(`Unable to delete ${target === 'all' ? 'documents' : target.filename}: ${error.message}`)
    await refresh()
  } finally {
    busy.value = false
    confirmation.value.close()
  }
}

function openPicker() {
  if (!busy.value && !pendingDelete.value) fileInput.value?.click()
}

function focusLibrary() {
  const target = uploadButton.value?.disabled ? library.value : uploadButton.value
  target?.focus()
}

function showAll() {
  selectedType.value = 'all'
  query.value = ''
}

defineExpose({ uploadFiles, openPicker, focusLibrary, showAll, documentCount, chunkCount, progress, errorCount })

function refreshOnFocus() {
  if (!busy.value && !loading.value && !pendingDelete.value && !needsRefresh.value) refresh()
}

onMounted(() => {
  refresh()
  window.addEventListener('focus', refreshOnFocus)
})
watch(() => props.projectId, () => {
  errors.value = []
  refresh()
})
onBeforeUnmount(() => window.removeEventListener('focus', refreshOnFocus))
</script>

<template>
  <section ref="library" class="workspace-library" aria-label="Document library" tabindex="-1">
    <input ref="fileInput" type="file" accept=".pdf,.txt,.md" multiple class="hidden" @change="onPick" />
    <div class="space-title-row">
      <div>
        <h1>{{ projectId ? 'Project documents' : 'Documents' }}</h1>
        <p>{{ projectId ? 'Files scoped to the selected project' : 'Reference files for MindBridge AI' }}</p>
      </div>
      <label class="space-search">
        <Search :size="16" aria-hidden="true" />
        <input v-model="query" type="search" aria-label="Search documents" placeholder="Search documents" />
      </label>
    </div>
    <div class="space-filters" role="group" aria-label="Document type">
      <button type="button" :aria-pressed="selectedType === 'all'" @click="selectedType = 'all'">All</button>
      <button v-for="format in formats" :key="format.id" type="button"
              :aria-pressed="selectedType === format.id" @click="selectedType = format.id">{{ format.label }}</button>
    </div>
    <div class="space-types">
      <button v-for="format in formats" :key="format.id" type="button" class="space-type-card"
              :aria-label="`Show ${format.label} files`" :aria-pressed="selectedType === format.id"
              @click="selectedType = format.id">
        <span class="space-type-visual" :data-format="format.id" aria-hidden="true">
          <span class="space-type-page"><FileType :size="29" /><i></i><i></i></span>
        </span>
        <strong>{{ format.label }} files</strong>
        <span>{{ format.description }}</span>
      </button>
    </div>
    <p v-if="progress" role="status" class="mt-2 break-words text-xs text-blue-300">{{ progress }}</p>
    <div v-if="errors.length" role="alert" class="mt-2 flex gap-1 rounded border border-red-900 p-2 text-xs text-red-300">
      <ul class="max-h-24 min-w-0 flex-1 space-y-1 overflow-y-auto break-words">
        <li v-for="(error, index) in errors" :key="index">{{ error }}</li>
      </ul>
      <button type="button" class="self-start" aria-label="Dismiss document errors" @click="errors = []"><X :size="16" /></button>
    </div>

    <div class="space-file-heading">
      <div>
        <h2>Uploaded Documents</h2>
        <p v-if="loading" role="status">Refreshing documents…</p>
        <p v-else-if="!needsRefresh" aria-live="polite">
          {{ documentCount }} {{ documentCount === 1 ? 'document' : 'documents' }} ·
          {{ chunkCount }} {{ chunkCount === 1 ? 'chunk' : 'chunks' }}
        </p>
      </div>
      <div class="space-file-actions">
      <button v-if="needsRefresh" type="button" class="action-button" title="Refresh documents" aria-label="Refresh documents"
              :disabled="busy || loading" @click="retryRefresh"><RefreshCw :size="15" /></button>
      <button v-if="documentCount" type="button" class="action-button" title="Clear all documents" aria-label="Clear all documents"
              :disabled="busy || loading" @click="askDelete($event)"><Trash2 :size="15" /></button>
      <button ref="uploadButton" type="button" :disabled="busy || loading" class="library-upload" @click="openPicker">
        <LoaderCircle v-if="progress" :size="17" class="animate-spin" />
        <FileUp v-else :size="17" />
        Upload Document
      </button>
      </div>
    </div>
    <div v-if="!filtered.length && !loading && !needsRefresh" class="space-empty">
      <FileText :size="23" aria-hidden="true" />
      <strong>{{ documentCount ? 'No matching documents' : 'No documents uploaded.' }}</strong>
      <p v-if="documentCount">Try a different search or file type.</p>
      <p v-else>Drop files anywhere · PDF, TXT, MD · Under 5 MB</p>
      <button v-if="documentCount" type="button" class="space-reset" @click="showAll">Show all documents</button>
    </div>
    <ul class="space-files">
      <li v-for="doc in filtered" :key="doc.id"
          class="library-file">
        <span class="space-file-icon"><FileText :size="18" /></span>
        <div class="min-w-0 flex-1">
          <p class="truncate" :title="doc.filename">{{ doc.filename }}</p>
          <p class="space-file-meta">{{ extension(doc.filename).toUpperCase() }} · {{ doc.chunks }} {{ doc.chunks === 1 ? 'chunk' : 'chunks' }} indexed</p>
        </div>
        <button type="button" class="action-button" :aria-label="`Open document ${doc.filename}`" title="Open preview"
                @click="emit('open-document', doc)"><ExternalLink :size="15" /></button>
        <button type="button" class="action-button" :aria-label="`Delete document ${doc.filename}`" title="Delete document"
                :disabled="busy || loading" @click="askDelete($event, doc)"><Trash2 :size="15" /></button>
      </li>
    </ul>

    <Teleport to="body">
      <dialog ref="confirmation" aria-labelledby="document-confirmation-title"
              class="devassist-dialog m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl p-6 shadow-2xl"
              @close="onDialogClose" @cancel="busy && $event.preventDefault()">
        <h2 id="document-confirmation-title" class="text-xl font-bold">
          {{ pendingDelete === 'all' ? 'Clear all documents?' : 'Delete document?' }}
        </h2>
        <p class="mt-3 break-words text-sm text-gray-300">
          {{ pendingDelete === 'all' ? `Remove all ${projectId ? 'project' : 'workspace'} documents from the knowledge base?` : `Remove “${pendingDelete?.filename ?? ''}” from the knowledge base?` }}
        </p>
        <div class="dialog-buttons">
          <button type="button" class="cancel-button" autofocus :disabled="busy" @click="confirmation.close()">Cancel</button>
          <button type="button" class="danger-button" :disabled="busy" @click="deleteDocuments">
            {{ busy ? 'Deleting…' : pendingDelete === 'all' ? 'Clear all documents' : 'Delete document' }}
          </button>
        </div>
      </dialog>
    </Teleport>
  </section>
</template>
