<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowDownToLine, Code2, FileText, RefreshCw } from 'lucide-vue-next'

const props = defineProps({
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
})
const documents = ref([])
const artifacts = ref([])
const loading = ref(false)
const error = ref('')
const busyId = ref('')
const items = computed(() => [
  ...documents.value.map(item => ({ ...item, kind: 'document' })),
  ...artifacts.value.map(item => ({ ...item, artifactKind: item.kind, kind: 'artifact' })),
])

async function getJson(path) {
  let response
  try {
    response = await fetch(path, { cache: 'no-store', headers: { 'X-MindBridge-Workspace': props.workspaceId } })
  } catch {
    throw new Error('Unable to connect to the workspace service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status}).`)
  }
  return data
}

async function refresh() {
  loading.value = true
  error.value = ''
  const projectQuery = props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''
  try {
    const [documentData, artifactData] = await Promise.all([
      getJson(`/documents${projectQuery}`),
      getJson(`/artifacts${projectQuery}`),
    ])
    if (!Array.isArray(documentData.documents) || !Array.isArray(artifactData.artifacts)) {
      throw new Error('Invalid download list.')
    }
    documents.value = documentData.documents
    artifacts.value = artifactData.artifacts
  } catch (loadError) {
    error.value = loadError.message
  } finally {
    loading.value = false
  }
}

async function download(item) {
  busyId.value = item.id
  error.value = ''
  try {
    const path = item.kind === 'document'
      ? `/documents/${encodeURIComponent(item.id)}/content?download=true${props.projectId ? `&project_id=${encodeURIComponent(props.projectId)}` : ''}`
      : `/artifacts/${encodeURIComponent(item.id)}${props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''}`
    let response
    try {
      response = await fetch(path, { cache: 'no-store', headers: { 'X-MindBridge-Workspace': props.workspaceId } })
    } catch {
      throw new Error('Unable to connect to the workspace service.')
    }
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      throw new Error(typeof data?.detail === 'string' ? data.detail : `Download failed (${response.status}).`)
    }
    let blob
    if (item.kind === 'artifact') {
      const data = await response.json()
      blob = new Blob([data.content], { type: data.kind === 'code' ? 'text/plain' : 'text/markdown' })
    } else {
      blob = await response.blob()
    }
    const url = URL.createObjectURL(blob)
    const anchor = window.document.createElement('a')
    anchor.href = url
    anchor.download = item.filename
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (downloadError) {
    error.value = downloadError.message
  } finally {
    busyId.value = ''
  }
}

watch(() => [props.projectId, props.workspaceId], refresh)
onMounted(refresh)
</script>

<template>
  <section class="downloads-view">
    <header class="downloads-heading">
      <div>
        <p class="workspace-eyebrow">MIND BRIDGE AI WORKSPACE</p>
        <h1>Downloads</h1>
        <p>Original documents and saved artifacts available in this workspace.</p>
      </div>
      <button type="button" class="action-button" aria-label="Refresh downloads" title="Refresh"
              :disabled="loading" @click="refresh"><RefreshCw :size="17" /></button>
    </header>
    <p v-if="error" class="right-panel-error" role="alert">{{ error }}</p>
    <p v-if="loading" class="download-status" role="status">Loading available files…</p>
    <ul v-else-if="items.length" class="download-list">
      <li v-for="item in items" :key="`${item.kind}-${item.id}`">
        <span class="download-icon"><Code2 v-if="item.artifactKind === 'code'" :size="17" /><FileText v-else :size="17" /></span>
        <span class="download-name"><strong>{{ item.filename }}</strong><small>{{ item.kind }}{{ item.project_id ? ' · project' : '' }}</small></span>
        <button type="button" class="action-button" :aria-label="`Download ${item.filename}`" title="Download"
                :disabled="busyId === item.id" @click="download(item)"><ArrowDownToLine :size="16" /></button>
      </li>
    </ul>
    <div v-else class="downloads-empty">
      <FileText :size="23" />
      <strong>No files available to download</strong>
      <p>Uploaded documents and saved artifacts will appear here.</p>
    </div>
  </section>
</template>
