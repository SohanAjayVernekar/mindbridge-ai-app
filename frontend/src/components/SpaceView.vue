<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import {
  Archive, Code2, Download, ExternalLink, FilePlus2, FileText, FileUp,
  Folder, Grid2X2, Image, List, LoaderCircle, MoreHorizontal, Pencil,
  Plus, Search, Share2, Sheet, Trash2, RotateCcw, X,
  Shield,
} from 'lucide-vue-next'

const props = defineProps({
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
})
const emit = defineEmits(['open-document', 'open-artifact', 'notice', 'project-select', 'projects-updated'])

const selectedView = ref('all')
const selectedCategory = ref('all')
const layout = ref('list')
const query = ref('')
const documents = ref([])
const artifacts = ref([])
const shared = ref([])
const sentShares = ref([])
const projects = ref([])
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const uploadPicker = ref(null)
const templateMenuOpen = ref(false)
const templateMenu = ref(null)
const uploadStatus = ref('')
const categories = [
  { id: 'pages', label: 'Pages', icon: FileText, supported: true },
  { id: 'slides', label: 'Slides', icon: FilePlus2, supported: false },
  { id: 'sheets', label: 'Sheets', icon: Sheet, supported: false },
  { id: 'images', label: 'Images', icon: Image, supported: false },
  { id: 'sites', label: 'Sites', icon: ExternalLink, supported: false },
  { id: 'code', label: 'Code', icon: Code2, supported: true },
  { id: 'pdf', label: 'PDFs', icon: FileText, supported: true },
]
const views = [
  { id: 'all', label: 'All' },
  { id: 'your', label: 'Your items' },
  { id: 'shared', label: 'Shared with you' },
  { id: 'spaces', label: 'Spaces' },
  { id: 'recent', label: 'Recents' },
  { id: 'trash', label: 'Trash' },
]
const templates = [
  {
    name: 'Technical report',
    filename: 'technical-report.md',
    content: '# Technical Report\n\n## Summary\n\n## Context\n\n## Findings\n\n## Recommendations\n',
  },
  {
    name: 'Project planner',
    filename: 'project-plan.md',
    content: '# Project Plan\n\n## Goal\n\n## Scope\n\n## Milestones\n\n## Risks\n\n## Next actions\n',
  },
  {
    name: 'Knowledge byte',
    filename: 'knowledge-byte.md',
    content: '# Knowledge Byte\n\n## Concept\n\n## Key points\n\n## Example\n\n## References\n',
  },
  {
    name: 'Architecture documentation',
    filename: 'architecture.md',
    content: '# Architecture\n\n## Purpose\n\n## Components\n\n## Data flow\n\n## Trade-offs\n\n## Security\n',
  },
]

function request(path, options = {}) {
  return fetch(path, {
    ...options,
    headers: {
      'X-MindBridge-Workspace': props.workspaceId,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  }).then(async response => {
    const data = await response.json().catch(() => null)
    if (!response.ok || !data) {
      throw new Error(typeof data?.detail === 'string' ? data.detail : `Space request failed (${response.status}).`)
    }
    return data
  }).catch(error => {
    if (error instanceof TypeError) throw new Error('Unable to connect to the Space service.')
    throw error
  })
}

async function refresh() {
  loading.value = true
  error.value = ''
  const projectQuery = props.projectId ? `&project_id=${encodeURIComponent(props.projectId)}` : ''
  const trashView = selectedView.value === 'trash'
  try {
    const [documentData, artifactData, sharedData, shareData, projectData] = await Promise.all([
      request(`/documents?view=${trashView ? 'trash' : 'all'}${projectQuery}`, { cache: 'no-store' }),
      request(`/artifacts?view=${trashView ? 'trash' : 'all'}${projectQuery}`, { cache: 'no-store' }),
      selectedView.value === 'all' || selectedView.value === 'shared'
        ? request('/space/shared', { cache: 'no-store' })
        : Promise.resolve({ items: [] }),
      selectedView.value !== 'shared' && props.workspaceId !== 'guest'
        ? request('/space/shares', { cache: 'no-store' })
        : Promise.resolve({ shares: [] }),
      selectedView.value === 'spaces'
        ? request('/projects', { cache: 'no-store' })
        : Promise.resolve({ projects: projects.value }),
    ])
    if (!Array.isArray(documentData.documents) || !Array.isArray(artifactData.artifacts)) {
      throw new Error('The Space service returned invalid items.')
    }
    documents.value = documentData.documents
    artifacts.value = artifactData.artifacts
    shared.value = Array.isArray(sharedData.items) ? sharedData.items : []
    sentShares.value = Array.isArray(shareData.shares) ? shareData.shares : []
    if (Array.isArray(projectData.projects)) projects.value = projectData.projects
  } catch (loadError) {
    error.value = loadError.message
  } finally {
    loading.value = false
  }
}

function categoryOf(item) {
  if (item.item_type === 'artifact') return item.kind === 'code' ? 'code' : 'pages'
  const extension = item.filename?.split('.').pop()?.toLowerCase()
  return extension === 'pdf' ? 'pdf' : 'pages'
}

const visibleItems = computed(() => {
  let items = [
    ...documents.value.map(item => ({ ...item, item_type: 'document' })),
    ...artifacts.value.map(item => ({ ...item, item_type: 'artifact' })),
  ]
  if (selectedView.value === 'shared') items = shared.value
  else if (selectedView.value === 'all') items = [...items, ...shared.value]
  if (selectedView.value === 'recent') {
    items = items.sort((left, right) =>
      new Date(right.updated_at || right.created_at || 0) - new Date(left.updated_at || left.created_at || 0),
    ).slice(0, 30)
  }
  const term = query.value.trim().toLocaleLowerCase()
  return items.filter(item =>
    (selectedCategory.value === 'all' || categoryOf(item) === selectedCategory.value)
    && (!term || item.filename.toLocaleLowerCase().includes(term)),
  )
})

const unsupportedCategory = computed(() =>
  categories.find(item => item.id === selectedCategory.value && !item.supported),
)

async function uploadFiles(files) {
  if (busy.value) return
  const accepted = Array.from(files).filter(file => /\.(pdf|txt|md)$/i.test(file.name))
  if (accepted.length !== files.length) emit('notice', 'Only PDF, TXT and Markdown files can be uploaded.', true)
  if (!accepted.length) return
  busy.value = true
  try {
    for (const [index, file] of accepted.entries()) {
      uploadStatus.value = `Uploading and indexing ${index + 1} of ${accepted.length}: ${file.name}`
      const body = new FormData()
      body.append('file', file)
      if (props.projectId) body.append('project_id', props.projectId)
      let response
      try {
        response = await fetch('/upload', {
          method: 'POST',
          headers: { 'X-MindBridge-Workspace': props.workspaceId },
          body,
        })
      } catch {
        throw new Error('Unable to connect to the document service.')
      }
      const data = await response.json().catch(() => null)
      if (!response.ok || typeof data?.document_id !== 'string') {
        throw new Error(typeof data?.detail === 'string' ? data.detail : `Upload failed (${response.status}).`)
      }
    }
    emit('notice', `${accepted.length} document${accepted.length === 1 ? '' : 's'} indexed.`)
    await refresh()
  } catch (uploadError) {
    error.value = uploadError.message
  } finally {
    busy.value = false
    uploadStatus.value = ''
    if (uploadPicker.value) uploadPicker.value.value = ''
  }
}

async function createTemplate(template) {
  busy.value = true
  templateMenuOpen.value = false
  try {
    const artifact = await request('/artifacts', {
      method: 'POST',
      body: JSON.stringify({
        kind: 'writing',
        filename: template.filename,
        content: template.content,
        project_id: props.projectId,
      }),
    })
    emit('open-artifact', artifact)
    emit('notice', `${template.name} created.`)
    await refresh()
  } catch (createError) {
    error.value = createError.message
  } finally {
    busy.value = false
  }
}

async function perform(path, options, successMessage) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await request(path, options)
    emit('notice', successMessage)
    await refresh()
  } catch (operationError) {
    error.value = operationError.message
  } finally {
    busy.value = false
  }
}

async function renameItem(item) {
  const filename = window.prompt('New file name', item.filename)
  if (!filename || filename.trim() === item.filename) return
  if (item.item_type === 'document') {
    await perform(`/documents/${encodeURIComponent(item.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ filename: filename.trim(), project_id: item.project_id || null }),
    }, 'File renamed.')
  } else {
    await perform(`/artifacts/${encodeURIComponent(item.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ filename: filename.trim(), project_id: item.project_id || null }),
    }, 'Artifact renamed.')
  }
}

async function moveItem(item, projectId) {
  const target = projectId || null
  if (item.item_type === 'document') {
    await perform(`/documents/${encodeURIComponent(item.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ project_id: target }),
    }, 'File moved.')
  } else {
    await perform(`/artifacts/${encodeURIComponent(item.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ filename: item.filename, project_id: target }),
    }, 'Artifact moved.')
  }
}

async function duplicateItem(item) {
  const type = item.item_type
  await perform(
    `/${type === 'document' ? 'documents' : 'artifacts'}/${encodeURIComponent(item.id)}/duplicate`,
    { method: 'POST', body: JSON.stringify({ project_id: props.projectId }) },
    'Copy created.',
  )
}

async function trashItem(item) {
  if (!window.confirm(`Move “${item.filename}” to Trash?`)) return
  const type = item.item_type
  await perform(`/${type === 'document' ? 'documents' : 'artifacts'}/${encodeURIComponent(item.id)}/trash`,
    { method: 'POST' }, 'Moved to Trash.')
}

async function restoreItem(item) {
  const type = item.item_type
  await perform(`/${type === 'document' ? 'documents' : 'artifacts'}/${encodeURIComponent(item.id)}/restore`,
    { method: 'POST' }, 'Item restored.')
}

async function permanentlyDelete(item) {
  if (!window.confirm(`Permanently delete “${item.filename}”? This cannot be undone.`)) return
  const type = item.item_type
  await perform(`/${type === 'document' ? 'documents' : 'artifacts'}/${encodeURIComponent(item.id)}`,
    { method: 'DELETE' }, 'Permanently deleted.')
}

async function shareItem(item) {
  const username = window.prompt('Share with a MindBridge username')
  if (!username?.trim()) return
  await perform('/space/shares', {
    method: 'POST',
    body: JSON.stringify({ item_type: item.item_type, item_id: item.id, username: username.trim() }),
  }, 'Item shared.')
}

function sharesFor(item) {
  return sentShares.value.filter(share =>
    share.item_type === item.item_type && share.item_id === item.id,
  )
}

async function revokeShare(share) {
  if (!window.confirm(`Stop sharing with @${share.shared_with_username || 'this account'}?`)) return
  await perform(`/space/shares/${encodeURIComponent(share.id)}`, { method: 'DELETE' }, 'Sharing revoked.')
}

async function removeSharedItem(item) {
  if (!window.confirm(`Remove “${item.filename}” from Shared with you?`)) return
  await perform(`/space/shared/${encodeURIComponent(item.share_id)}`, { method: 'DELETE' }, 'Shared item removed.')
}

async function downloadItem(item) {
  try {
    const path = item.item_type === 'document'
      ? `/documents/${encodeURIComponent(item.id)}/content?download=true`
      : `/artifacts/${encodeURIComponent(item.id)}`
    const response = await fetch(path, {
      cache: 'no-store',
      headers: { 'X-MindBridge-Workspace': props.workspaceId },
    })
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      throw new Error(typeof data?.detail === 'string' ? data.detail : `Download failed (${response.status}).`)
    }
    const blob = item.item_type === 'document'
      ? await response.blob()
      : new Blob([(await response.json()).content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const anchor = window.document.createElement('a')
    anchor.href = url
    anchor.download = item.filename
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (downloadError) {
    error.value = downloadError.message
  }
}

async function createProject() {
  const name = window.prompt('Space name')
  if (!name?.trim()) return
  try {
    const project = await request('/projects', {
      method: 'POST',
      body: JSON.stringify({ name: name.trim() }),
    })
    projects.value.unshift(project)
    emit('projects-updated')
    emit('notice', 'Space created.')
  } catch (createError) {
    error.value = createError.message
  }
}

async function renameProject(project) {
  const name = window.prompt('Rename space', project.name)
  if (!name?.trim() || name.trim() === project.name) return
  try {
    const updated = await request(`/projects/${encodeURIComponent(project.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ name: name.trim() }),
    })
    Object.assign(project, updated)
    emit('projects-updated')
    emit('notice', 'Space renamed.')
  } catch (renameError) {
    error.value = renameError.message
  }
}

async function deleteProject(project) {
  if (!window.confirm(`Delete space “${project.name}”? Its files remain in the library.`)) return
  try {
    await request(`/projects/${encodeURIComponent(project.id)}`, { method: 'DELETE' })
    projects.value = projects.value.filter(item => item.id !== project.id)
    emit('projects-updated')
    emit('notice', 'Space deleted.')
  } catch (deleteError) {
    error.value = deleteError.message
  }
}

function openItem(item) {
  if (item.item_type === 'document') emit('open-document', item)
  else emit('open-artifact', item)
}

watch(() => [props.projectId, props.workspaceId, selectedView.value], refresh)
onMounted(refresh)
</script>

<template>
  <section class="space-view">
    <div class="space-view-heading">
      <div>
        <p class="space-eyebrow">MIND BRIDGE AI</p>
        <h1>Space</h1>
        <p class="space-subtitle">Manage your reference files, projects, and saved work.</p>
      </div>
      <div class="space-primary-actions">
        <input ref="uploadPicker" type="file" accept=".pdf,.txt,.md" multiple hidden @change="uploadFiles($event.target.files)" />
        <button type="button" class="space-secondary-button" :disabled="busy" @click="uploadPicker?.click()">
          <FileUp :size="16" /> Upload
        </button>
        <div ref="templateMenu" class="space-template-control">
          <button type="button" class="space-primary-button" :disabled="busy || workspaceId === 'guest'"
                  :title="workspaceId === 'guest' ? 'Sign in to save templates' : 'Create a writing template'"
                  @click="templateMenuOpen = !templateMenuOpen"><Plus :size="16" /> Create</button>
          <div v-if="templateMenuOpen" class="space-template-menu" role="menu" aria-label="Create from template">
            <button v-for="template in templates" :key="template.filename" type="button" role="menuitem"
                    @click="createTemplate(template)">{{ template.name }}</button>
          </div>
        </div>
      </div>
    </div>

    <p v-if="uploadStatus" class="space-status" role="status"><LoaderCircle :size="15" class="space-spinner" />{{ uploadStatus }}</p>
    <p v-if="error" class="space-error" role="alert">{{ error }}</p>

    <nav class="space-view-tabs" aria-label="Space sections">
      <button v-for="view in views" :key="view.id" type="button"
              :aria-current="selectedView === view.id ? 'page' : undefined"
              :class="{ 'space-view-tab-active': selectedView === view.id }"
              @click="selectedView = view.id; selectedCategory = 'all'">
        {{ view.label }}
      </button>
    </nav>

    <template v-if="selectedView !== 'spaces'">
      <nav class="space-category-list" aria-label="File categories">
        <button type="button" :aria-pressed="selectedCategory === 'all'" @click="selectedCategory = 'all'">Everything</button>
        <button v-for="category in categories" :key="category.id" type="button"
                :aria-pressed="selectedCategory === category.id" @click="selectedCategory = category.id">
          <component :is="category.icon" :size="15" /> {{ category.label }}
        </button>
      </nav>

      <div class="space-list-toolbar">
        <label class="space-view-search">
          <Search :size="16" aria-hidden="true" />
          <input v-model="query" type="search" aria-label="Search Space items" placeholder="Search items" />
        </label>
        <div class="space-layout-switch" role="group" aria-label="Layout">
          <button type="button" :aria-pressed="layout === 'grid'" aria-label="Grid view" @click="layout = 'grid'"><Grid2X2 :size="16" /></button>
          <button type="button" :aria-pressed="layout === 'list'" aria-label="List view" @click="layout = 'list'"><List :size="16" /></button>
        </div>
      </div>

      <p v-if="unsupportedCategory" class="space-planned-note">
        {{ unsupportedCategory.label }} files are not supported for upload yet. PDF, TXT, Markdown, code, and writing artifacts are available.
      </p>
      <p v-if="loading" class="space-empty-message" role="status">Loading Space items…</p>
      <div v-else-if="!visibleItems.length" class="space-empty-state">
        <Archive :size="25" />
        <strong>{{ selectedView === 'trash' ? 'Trash is empty' : selectedView === 'shared' ? 'Nothing has been shared with you' : 'No items found' }}</strong>
        <span>{{ selectedView === 'shared' ? 'Items shared to your account will appear here.' : 'Upload a reference file or create a writing template to get started.' }}</span>
      </div>
      <ul v-else class="space-item-list" :class="{ 'space-item-grid': layout === 'grid' }">
        <li v-for="item in visibleItems" :key="`${item.item_type}-${item.id}`" class="space-item">
          <div class="space-item-icon" :data-kind="categoryOf(item)">
            <Code2 v-if="categoryOf(item) === 'code'" :size="19" />
            <FileText v-else :size="19" />
          </div>
          <button type="button" class="space-item-open" :disabled="selectedView === 'trash'" @click="openItem(item)">
            <strong :title="item.filename">{{ item.filename }}</strong>
            <small>
              {{ item.item_type === 'document' ? categoryOf(item).toUpperCase() : item.kind }}
              <span v-if="item.is_shared"> · Shared by {{ item.shared_by ? `@${item.shared_by}` : 'another user' }}</span>
              <span v-else-if="item.updated_at"> · Updated {{ new Date(item.updated_at).toLocaleDateString() }}</span>
            </small>
          </button>
          <select v-if="!item.is_shared && selectedView !== 'shared' && selectedView !== 'trash'"
                  class="space-item-move" :value="item.project_id || ''" aria-label="Move item to a Space"
                  @change="moveItem(item, $event.target.value)">
            <option value="">All items</option>
            <option v-for="project in projects" :key="project.id" :value="project.id">{{ project.name }}</option>
          </select>
          <div class="space-item-actions">
            <button v-if="selectedView === 'trash'" type="button" class="space-icon-button" :disabled="busy"
                    title="Restore" aria-label="Restore item" @click="restoreItem(item)"><RotateCcw :size="16" /></button>
            <button v-if="selectedView === 'trash'" type="button" class="space-icon-button" :disabled="busy"
                    title="Delete permanently" aria-label="Delete permanently" @click="permanentlyDelete(item)"><Trash2 :size="16" /></button>
            <template v-else>
              <button type="button" class="space-icon-button" title="Download" :aria-label="`Download ${item.filename}`"
                      @click="downloadItem(item)"><Download :size="16" /></button>
              <button v-if="item.is_shared" type="button" class="space-icon-button" title="Remove shared item"
                      :aria-label="`Remove ${item.filename} from shared items`" @click="removeSharedItem(item)"><X :size="16" /></button>
              <button v-if="!item.is_shared" type="button" class="space-icon-button" title="Rename"
                      :aria-label="`Rename ${item.filename}`" @click="renameItem(item)"><Pencil :size="16" /></button>
              <button v-if="!item.is_shared && selectedView !== 'shared'" type="button" class="space-icon-button" title="Duplicate"
                      :aria-label="`Duplicate ${item.filename}`" @click="duplicateItem(item)"><MoreHorizontal :size="16" /></button>
              <button v-if="!item.is_shared && selectedView !== 'shared'" type="button" class="space-icon-button" title="Share"
                      :aria-label="`Share ${item.filename}`" @click="shareItem(item)"><Share2 :size="16" /></button>
              <button v-for="share in sharesFor(item)" :key="share.id" type="button" class="space-icon-button"
                      :title="`Revoke sharing with @${share.shared_with_username || 'user'}`"
                      :aria-label="`Revoke share with ${share.shared_with_username || 'user'}`" @click="revokeShare(share)"><Shield :size="16" /></button>
              <button v-if="!item.is_shared && selectedView !== 'shared'" type="button" class="space-icon-button" title="Move to Trash"
                      :aria-label="`Move ${item.filename} to Trash`" @click="trashItem(item)"><Trash2 :size="16" /></button>
            </template>
          </div>
        </li>
      </ul>
    </template>

    <section v-else class="space-projects">
      <div class="space-project-heading">
        <div><h2>Spaces</h2><p>Organize chats and documents by project.</p></div>
        <button type="button" class="space-secondary-button" :disabled="workspaceId === 'guest'" @click="createProject">
          <Plus :size="16" /> New space
        </button>
      </div>
      <p v-if="workspaceId === 'guest'" class="space-planned-note">Sign in to create and manage account-owned Spaces.</p>
      <article v-for="project in projects" :key="project.id" class="space-project-row">
        <button type="button" class="space-project-open" @click="emit('project-select', project.id)">
          <Folder :size="18" />
          <span><strong>{{ project.name }}</strong><small>Updated {{ new Date(project.updated_at).toLocaleDateString() }}</small></span>
        </button>
        <div class="space-project-actions">
          <button type="button" :aria-label="`Rename ${project.name}`" title="Rename Space"
                  @click="renameProject(project)"><Pencil :size="15" /></button>
          <button type="button" :aria-label="`Delete ${project.name}`" title="Delete Space"
                  @click="deleteProject(project)"><X :size="15" /></button>
        </div>
      </article>
      <p v-if="!projects.length" class="space-empty-message">No Spaces yet.</p>
    </section>
  </section>
</template>

<style scoped>
.space-view { width: min(1120px, 100%); margin: 0 auto; padding: 28px clamp(18px, 4vw, 42px) 48px; color: var(--app-fg); }
.space-view-heading, .space-project-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; }
.space-eyebrow { margin: 0 0 5px; color: var(--muted); font-size: .68rem; font-weight: 700; letter-spacing: .12em; }
.space-view h1 { margin: 0; font-size: clamp(1.65rem, 3vw, 2.15rem); font-weight: 650; letter-spacing: -.035em; }
.space-subtitle, .space-project-heading p { margin: 5px 0 0; color: var(--muted); font-size: .88rem; }
.space-primary-actions { display: flex; gap: 8px; }
.space-primary-button, .space-secondary-button { display: inline-flex; min-height: 36px; align-items: center; justify-content: center; gap: 7px; padding: 0 12px; border: 1px solid var(--edge); border-radius: 9px; background: var(--sheet); color: var(--app-fg); font-size: .82rem; font-weight: 550; white-space: nowrap; }
.space-primary-button { border-color: #2563eb; background: #2563eb; color: #fff; }
.space-primary-button:disabled, .space-secondary-button:disabled { opacity: .5; cursor: not-allowed; }
.space-template-control { position: relative; }
.space-template-menu { position: absolute; top: calc(100% + 6px); right: 0; z-index: 4; width: 220px; padding: 5px; border: 1px solid var(--edge); border-radius: 10px; background: var(--sidebar); box-shadow: 0 10px 24px #0002; }
.space-template-menu button { width: 100%; padding: 9px 10px; border-radius: 7px; text-align: left; font-size: .8rem; }
.space-template-menu button:hover { background: var(--hover); }
.space-status { display: flex; align-items: center; gap: 8px; margin: 14px 0 0; color: var(--muted); font-size: .82rem; }
.space-spinner { animation: space-spin 1s linear infinite; }
@keyframes space-spin { to { transform: rotate(360deg); } }
.space-error { margin: 13px 0 0; padding: 10px 12px; border: 1px solid #ef444466; border-radius: 8px; color: #dc2626; font-size: .82rem; }
[data-theme="dark"] .space-error { color: #fca5a5; }
.space-view-tabs { display: flex; gap: 4px; overflow-x: auto; margin: 25px 0 14px; padding-bottom: 5px; border-bottom: 1px solid var(--edge); }
.space-view-tabs button { flex: 0 0 auto; padding: 8px 11px 10px; border-bottom: 2px solid transparent; color: var(--muted); font-size: .82rem; }
.space-view-tabs button.space-view-tab-active { border-color: var(--accent); color: var(--app-fg); font-weight: 600; }
.space-category-list { display: flex; flex-wrap: wrap; gap: 7px; margin: 0 0 16px; }
.space-category-list button { display: inline-flex; align-items: center; gap: 6px; padding: 7px 10px; border: 1px solid var(--edge); border-radius: 8px; color: var(--muted); font-size: .77rem; }
.space-category-list button[aria-pressed="true"] { border-color: var(--accent); background: var(--selected); color: var(--app-fg); }
.space-list-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.space-view-search { display: flex; width: min(390px, 100%); min-height: 36px; align-items: center; gap: 8px; padding: 0 10px; border: 1px solid var(--edge); border-radius: 9px; color: var(--muted); }
.space-view-search input { width: 100%; background: transparent; color: var(--app-fg); outline: none; font-size: .8rem; }
.space-layout-switch { display: flex; padding: 3px; border: 1px solid var(--edge); border-radius: 8px; }
.space-layout-switch button { display: grid; width: 29px; height: 27px; place-items: center; border-radius: 5px; color: var(--muted); }
.space-layout-switch button[aria-pressed="true"] { background: var(--selected); color: var(--app-fg); }
.space-planned-note { margin: 10px 0; padding: 10px 12px; border: 1px solid var(--edge); border-radius: 8px; color: var(--muted); font-size: .8rem; }
.space-item-list { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--edge); }
.space-item { display: flex; min-height: 62px; align-items: center; gap: 12px; padding: 9px 5px; border-bottom: 1px solid var(--edge); }
.space-item-icon { display: grid; width: 35px; height: 35px; flex: 0 0 auto; place-items: center; border: 1px solid var(--edge); border-radius: 9px; color: var(--muted); }
.space-item-icon[data-kind="code"] { color: #2563eb; }
.space-item-open { display: grid; min-width: 0; flex: 1; gap: 3px; text-align: left; }
.space-item-open strong { overflow: hidden; font-size: .84rem; font-weight: 550; text-overflow: ellipsis; white-space: nowrap; }
.space-item-open small { color: var(--muted); font-size: .7rem; }
.space-item-move { max-width: 150px; padding: 5px 7px; border: 1px solid var(--edge); border-radius: 7px; background: var(--canvas); color: var(--muted); font-size: .72rem; }
.space-item-actions { display: flex; align-items: center; gap: 2px; }
.space-icon-button { display: grid; width: 31px; height: 31px; place-items: center; border-radius: 7px; color: var(--muted); }
.space-icon-button:hover { background: var(--hover); color: var(--app-fg); }
.space-icon-button:disabled { opacity: .45; }
.space-empty-state { display: grid; justify-items: center; gap: 8px; padding: 52px 14px; color: var(--muted); text-align: center; }
.space-empty-state strong { color: var(--app-fg); font-size: .93rem; }
.space-empty-state span, .space-empty-message { font-size: .8rem; }
.space-empty-message { padding: 26px 8px; color: var(--muted); }
.space-projects { display: grid; gap: 10px; }
.space-project-heading { align-items: center; margin-bottom: 7px; }
.space-project-heading h2 { margin: 0; font-size: 1.05rem; font-weight: 600; }
.space-project-row { display: flex; min-height: 60px; align-items: center; gap: 11px; padding: 6px 8px 6px 11px; border: 1px solid var(--edge); border-radius: 10px; }
.space-project-open { display: flex; min-width: 0; min-height: 44px; flex: 1; align-items: center; gap: 11px; text-align: left; }
.space-project-open > span { display: grid; min-width: 0; flex: 1; gap: 3px; }
.space-project-row strong { font-size: .84rem; font-weight: 550; }
.space-project-row small { color: var(--muted); font-size: .7rem; }
.space-project-actions { display: flex; gap: 4px; color: var(--muted); }
.space-project-actions button { display: grid; width: 30px; height: 30px; place-items: center; border-radius: 6px; }
.space-project-actions button:hover { background: var(--hover); color: var(--app-fg); }
.space-project-actions button:focus-visible, .space-project-open:focus-visible { outline: 2px solid #3b82f6; outline-offset: 2px; }
.space-item-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; border: 0; }
.space-item-grid .space-item { min-width: 0; flex-wrap: wrap; padding: 12px; border: 1px solid var(--edge); border-radius: 10px; }
.space-item-grid .space-item-open { min-width: calc(100% - 55px); }
.space-item-grid .space-item-move { max-width: 120px; }
.space-item-grid .space-item-actions { margin-left: auto; }
@media (max-width: 640px) {
  .space-view { padding: 22px 14px 35px; }
  .space-view-heading { flex-direction: column; }
  .space-primary-actions { width: 100%; }
  .space-primary-actions > *, .space-primary-actions button { flex: 1; }
  .space-item { gap: 8px; }
  .space-item-move { display: none; }
  .space-item-actions { gap: 0; }
  .space-icon-button { width: 28px; }
}
</style>
