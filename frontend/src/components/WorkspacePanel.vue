<script setup>
import { computed, ref, watch } from 'vue'
import {
  ArrowDownToLine, Check, ChevronLeft, Code2, Copy, FilePlus2, FileText,
  FileType, History, Maximize2, MessageSquareText, Plus, Save, Trash2, X,
} from 'lucide-vue-next'
import CodeEditor from './CodeEditor.vue'
import DocumentViewer from './DocumentViewer.vue'

const props = defineProps({
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
  projectName: { type: String, default: '' },
  theme: { type: String, default: 'light' },
})
const emit = defineEmits(['close', 'ask-ai', 'notice', 'open-files'])
const panelElement = ref(null)
const panelMode = ref('home')
const documentTabs = ref([])
const activeDocumentId = ref(null)
const activePage = ref(1)
const artifacts = ref([])
const artifact = ref(null)
const artifactFilename = ref('')
const artifactKind = ref('writing')
const artifactContent = ref('')
const artifactSelection = ref('')
const artifactBusy = ref(false)
const artifactError = ref('')
const versions = ref([])
const showVersions = ref(false)
const isFullscreen = ref(false)
const artifactReadOnly = ref(false)

const activeDocument = computed(() =>
  documentTabs.value.find(item => item.id === activeDocumentId.value) || null
)
const isGuest = computed(() => props.workspaceId === 'guest')

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(path, {
      ...options,
      headers: {
        'X-MindBridge-Workspace': props.workspaceId,
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...options.headers,
      },
    })
  } catch {
    throw new Error('Unable to connect to the workspace service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Workspace request failed (${response.status}).`)
  }
  return data
}

function openDocument(document, page = 1) {
  if (!document?.id) return
  if (!documentTabs.value.some(item => item.id === document.id)) {
    documentTabs.value.push({
      id: document.id,
      filename: document.filename || 'Document',
      type: document.type || document.filename?.split('.').pop()?.toUpperCase() || '',
      project_id: document.is_shared ? null : document.project_id ?? props.projectId,
      is_shared: Boolean(document.is_shared),
    })
  }
  activeDocumentId.value = document.id
  activePage.value = Math.max(1, Number(page) || 1)
  panelMode.value = 'document'
}

function closeDocumentTab(id) {
  const index = documentTabs.value.findIndex(item => item.id === id)
  documentTabs.value = documentTabs.value.filter(item => item.id !== id)
  if (activeDocumentId.value === id) {
    const next = documentTabs.value[Math.max(0, index - 1)]
    activeDocumentId.value = next?.id || null
    panelMode.value = next ? 'document' : 'home'
  }
}

async function loadArtifacts() {
  const query = props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''
  try {
    const data = await request(`/artifacts${query}`, { cache: 'no-store' })
    if (!Array.isArray(data.artifacts)) throw new Error('Invalid artifact list.')
    artifacts.value = data.artifacts
  } catch (error) {
    artifactError.value = error.message
  }
}

async function openArtifact(id, projectId = props.projectId, readOnly = false) {
  artifactBusy.value = true
  artifactError.value = ''
  try {
    const projectQuery = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
    const data = await request(`/artifacts/${encodeURIComponent(id)}${projectQuery}`, { cache: 'no-store' })
    artifact.value = data
    artifactFilename.value = data.filename
    artifactKind.value = data.kind
    artifactContent.value = data.content
    artifactReadOnly.value = readOnly
    panelMode.value = 'artifact'
    versions.value = []
    await loadArtifacts()
  } catch (error) {
    artifactError.value = error.message
  } finally {
    artifactBusy.value = false
  }
}

function createArtifact(kind = 'writing', filename, content = '') {
  artifactError.value = ''
  artifact.value = {
    id: null,
    project_id: props.projectId,
    kind,
  }
  artifactReadOnly.value = false
  artifactKind.value = kind
  artifactFilename.value = filename || (kind === 'code' ? 'untitled.py' : 'untitled.md')
  artifactContent.value = content
  artifactSelection.value = ''
  versions.value = []
  panelMode.value = 'artifact'
}

async function saveArtifact() {
  if (artifactReadOnly.value) return
  if (isGuest.value) {
    artifactError.value = 'Sign in to save workspace artifacts.'
    return
  }
  if (!artifactFilename.value.trim()) {
    artifactError.value = 'Enter a filename before saving.'
    return
  }
  artifactBusy.value = true
  artifactError.value = ''
  try {
    const payload = {
      kind: artifactKind.value,
      filename: artifactFilename.value,
      content: artifactContent.value,
      project_id: props.projectId,
    }
    const isNew = !artifact.value?.id
    const data = await request(isNew ? '/artifacts' : `/artifacts/${encodeURIComponent(artifact.value.id)}`, {
      method: isNew ? 'POST' : 'PUT',
      body: JSON.stringify(payload),
    })
    artifact.value = data
    artifactFilename.value = data.filename
    await loadArtifacts()
    emit('notice', isNew ? 'Artifact saved.' : 'Artifact version saved.')
  } catch (error) {
    artifactError.value = error.message
  } finally {
    artifactBusy.value = false
  }
}

async function loadVersions() {
  if (!artifact.value?.id) return
  try {
    const projectQuery = props.projectId ? `?project_id=${encodeURIComponent(props.projectId)}` : ''
    const data = await request(`/artifacts/${encodeURIComponent(artifact.value.id)}/versions${projectQuery}`)
    if (!Array.isArray(data.versions)) throw new Error('Invalid artifact version history.')
    versions.value = data.versions
  } catch (error) {
    artifactError.value = error.message
  }
}

function restoreVersion(version) {
  artifactContent.value = version.content
  showVersions.value = false
}

async function deleteArtifact() {
  if (artifactReadOnly.value) return
  if (!artifact.value?.id || !window.confirm(`Delete “${artifactFilename.value}”?`)) return
  artifactBusy.value = true
  try {
    await request(`/artifacts/${encodeURIComponent(artifact.value.id)}`, { method: 'DELETE' })
    artifact.value = null
    panelMode.value = 'artifact-list'
    await loadArtifacts()
    emit('notice', 'Artifact deleted.')
  } catch (error) {
    artifactError.value = error.message
  } finally {
    artifactBusy.value = false
  }
}

async function copyArtifact() {
  try {
    await navigator.clipboard.writeText(artifactContent.value)
    emit('notice', 'Artifact copied.')
  } catch {
    artifactError.value = 'Unable to access the clipboard.'
  }
}

function downloadArtifact() {
  const blob = new Blob([artifactContent.value], { type: artifactKind.value === 'code' ? 'text/plain' : 'text/markdown' })
  const url = URL.createObjectURL(blob)
  const anchor = window.document.createElement('a')
  anchor.href = url
  anchor.download = artifactFilename.value || 'artifact.txt'
  anchor.click()
  URL.revokeObjectURL(url)
}

function askAboutSelection() {
  if (!artifactSelection.value.trim()) return
  emit('ask-ai', {
    text: artifactSelection.value.trim(),
    filename: artifactFilename.value,
  })
}

function onDocumentNotice(message, isError = false) {
  emit('notice', message, isError)
}

async function toggleFullscreen() {
  try {
    if (!window.document.fullscreenElement) await panelElement.value?.requestFullscreen()
    else await window.document.exitFullscreen()
    isFullscreen.value = window.document.fullscreenElement === panelElement.value
  } catch {
    emit('notice', 'Fullscreen is unavailable in this browser.', true)
  }
}

watch(() => props.projectId, () => {
  documentTabs.value = []
  activeDocumentId.value = null
  activePage.value = 1
  artifact.value = null
  panelMode.value = 'home'
  loadArtifacts()
})
watch(() => props.workspaceId, () => {
  artifact.value = null
  panelMode.value = 'home'
  loadArtifacts()
})

loadArtifacts()

defineExpose({ openDocument, openArtifact, createArtifact })
</script>

<template>
  <aside ref="panelElement" class="workspace-right-panel" aria-label="Document and artifact workspace">
    <header class="right-panel-header">
      <div class="right-panel-heading">
        <button v-if="panelMode !== 'home'" type="button" class="action-button" aria-label="Back to workspace"
                title="Back to workspace" @click="panelMode = 'home'; artifact = null"><ChevronLeft :size="17" /></button>
        <h2>{{ panelMode === 'document' ? 'Document preview' : panelMode === 'artifact' ? 'Editor' : panelMode === 'artifact-list' ? 'Artifacts' : 'Workspace' }}</h2>
        <span v-if="projectName" class="right-panel-project">{{ projectName }}</span>
      </div>
      <div class="right-panel-actions">
        <button type="button" class="action-button" aria-label="Toggle fullscreen" :title="isFullscreen ? 'Exit fullscreen' : 'View fullscreen'"
                @click="toggleFullscreen"><Maximize2 :size="16" /></button>
        <button type="button" class="action-button" aria-label="Collapse workspace panel" title="Collapse panel"
                @click="emit('close')"><X :size="17" /></button>
      </div>
    </header>

    <div v-if="documentTabs.length" class="document-tab-strip" role="tablist" aria-label="Open documents">
      <div v-for="tab in documentTabs" :key="tab.id" class="document-tab" :class="{ 'document-tab-active': panelMode === 'document' && activeDocumentId === tab.id }">
        <button type="button" role="tab" :aria-selected="panelMode === 'document' && activeDocumentId === tab.id"
                :title="tab.filename" @click="openDocument(tab, tab.id === activeDocumentId ? activePage : 1)">
          <FileText :size="14" /><span>{{ tab.filename }}</span>
        </button>
        <button type="button" class="document-tab-close" :aria-label="`Close ${tab.filename}`" @click="closeDocumentTab(tab.id)"><X :size="13" /></button>
      </div>
    </div>

    <DocumentViewer v-if="panelMode === 'document'" :document="activeDocument" :page="activePage"
                    :workspace-id="workspaceId"
                    :project-id="activeDocument?.is_shared ? null : (activeDocument?.project_id ?? projectId)"
                    :theme="theme"
                    @ask-ai="emit('ask-ai', $event)" @notice="onDocumentNotice" />

    <section v-else-if="panelMode === 'artifact'" class="artifact-editor-view">
      <div class="artifact-toolbar">
        <label class="artifact-filename">
          <span>Filename</span>
          <input v-model="artifactFilename" maxlength="160" aria-label="Artifact filename" :readonly="artifactReadOnly" />
        </label>
        <div class="artifact-actions">
          <button type="button" class="action-button" title="Copy artifact" aria-label="Copy artifact" @click="copyArtifact"><Copy :size="15" /></button>
          <button type="button" class="action-button" title="Download artifact" aria-label="Download artifact" @click="downloadArtifact"><ArrowDownToLine :size="15" /></button>
          <button v-if="artifact?.id && !artifactReadOnly" type="button" class="action-button" title="Version history" aria-label="Version history"
                  @click="showVersions = !showVersions; loadVersions()"><History :size="15" /></button>
          <button v-if="artifact?.id && !artifactReadOnly" type="button" class="action-button danger-action" title="Delete artifact" aria-label="Delete artifact"
                  :disabled="artifactBusy" @click="deleteArtifact"><Trash2 :size="15" /></button>
          <button v-if="!artifactReadOnly" type="button" class="primary-button artifact-save" :disabled="artifactBusy" @click="saveArtifact">
            <Save :size="14" /> {{ artifactBusy ? 'Saving…' : 'Save' }}
          </button>
        </div>
      </div>
      <div v-if="showVersions" class="artifact-versions" aria-label="Artifact versions">
        <strong>Previous versions</strong>
        <p v-if="!versions.length" class="artifact-empty">No saved versions yet.</p>
        <button v-for="version in versions" :key="version.id" type="button" @click="restoreVersion(version)">
          <span>{{ new Date(version.created_at).toLocaleString() }}</span><span>Restore</span>
        </button>
      </div>
      <CodeEditor v-if="artifactKind === 'code'" v-model="artifactContent" :filename="artifactFilename" :theme="theme"
                  :read-only="artifactReadOnly"
                  @selection="artifactSelection = $event" />
      <textarea v-else v-model="artifactContent" class="writing-editor" aria-label="Editable writing artifact"
                :readonly="artifactReadOnly" placeholder="Write or revise your document here…"
                @select="artifactSelection = $event.target.value.slice($event.target.selectionStart, $event.target.selectionEnd)" />
      <div class="artifact-footer">
        <span>{{ artifactReadOnly ? 'Shared artifact · read only' : artifactKind === 'code' ? 'Code editor · generated code is not executed' : 'Writing editor · changes are saved explicitly' }}</span>
        <button type="button" class="artifact-ask-button" :disabled="!artifactSelection.trim()"
                @click="askAboutSelection"><MessageSquareText :size="14" /> Ask AI to revise selection</button>
      </div>
      <p v-if="artifactError" class="right-panel-error" role="alert">{{ artifactError }}</p>
    </section>

    <section v-else-if="panelMode === 'artifact-list'" class="artifact-list-view">
      <div class="artifact-list-heading">
        <div><h3>Saved artifacts</h3><p>Editable code and writing documents</p></div>
        <button type="button" class="action-button" title="Refresh artifacts" aria-label="Refresh artifacts" @click="loadArtifacts"><History :size="16" /></button>
      </div>
      <p v-if="artifactError" class="right-panel-error" role="alert">{{ artifactError }}</p>
      <button v-for="item in artifacts" :key="item.id" type="button" class="artifact-list-item" @click="openArtifact(item.id)">
        <span class="artifact-list-icon"><Code2 v-if="item.kind === 'code'" :size="16" /><FileText v-else :size="16" /></span>
        <span><strong>{{ item.filename }}</strong><small>{{ item.kind }} · updated {{ new Date(item.updated_at).toLocaleDateString() }}</small></span>
      </button>
      <p v-if="!artifacts.length" class="artifact-empty">No saved artifacts yet.</p>
    </section>

    <section v-else class="workspace-panel-home">
      <div class="workspace-panel-intro">
        <span class="workspace-panel-icon"><FileType :size="21" /></span>
        <h3>Your workspace</h3>
        <p>Open reference documents, inspect sources, or edit code and writing artifacts.</p>
      </div>
      <div class="workspace-panel-shortcuts">
        <button type="button" @click="emit('open-files')"><FileText :size="17" /><span><strong>Browse documents</strong><small>Open a file in the document viewer</small></span></button>
        <button type="button" @click="createArtifact('code')"><Code2 :size="17" /><span><strong>New code artifact</strong><small>Edit with syntax highlighting</small></span></button>
        <button type="button" @click="createArtifact('writing')"><FilePlus2 :size="17" /><span><strong>New writing artifact</strong><small>Draft and export a document</small></span></button>
        <button type="button" @click="panelMode = 'artifact-list'; loadArtifacts()"><History :size="17" /><span><strong>Saved artifacts</strong><small>Browse versions and previous work</small></span></button>
      </div>
      <div v-if="documentTabs.length" class="workspace-recent-docs">
        <h4>Open documents</h4>
        <button v-for="tab in documentTabs" :key="tab.id" type="button" @click="openDocument(tab)">
          <FileText :size="15" /><span>{{ tab.filename }}</span>
        </button>
      </div>
      <p v-if="isGuest" class="workspace-signin-note">Sign in to save code and writing artifacts to your account.</p>
    </section>
  </aside>
</template>
