
<script setup>
import {
  ref,
  computed,
  nextTick,
  onMounted,
  onBeforeUnmount,
  watch
} from 'vue'

import {
  Code2,
  Braces,
  FileStack,
  FileText,
  GitBranch,
  House,
  Library,
  Paperclip,
  Sparkles,
  Layers3,
  Network,
  PanelLeft,
  FileUp,
  ArrowUp,
  Plus,
  Bot,
  User,
  LoaderCircle,
  AlertCircle,
  ArrowDown,
  Download,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  Trash2,
  Pencil,
  X,
  Copy,
  Check,
  RefreshCw,
  Search,
  Settings,
  Moon,
  Sun,
  LogOut,
  Square,
  BookOpen,
  CircleUserRound,
  ClipboardList,
  Ellipsis,
  Folder,
  FolderPlus,
  PanelRight,
  Wrench,
} from 'lucide-vue-next'

import DocumentLibrary from './components/DocumentLibrary.vue'
import ChatMarkdown from './components/ChatMarkdown.vue'
import ResponseDetails from './components/ResponseDetails.vue'
import ClipboardFallback from './components/ClipboardFallback.vue'
import ChoiceMenu from './components/ChoiceMenu.vue'
import WorkspacePanel from './components/WorkspacePanel.vue'
import TasksView from './components/TasksView.vue'
import DownloadsView from './components/DownloadsView.vue'
import SpaceView from './components/SpaceView.vue'
import SettingsView from './components/SettingsView.vue'
import ProfileView from './components/ProfileView.vue'
import { loadPreferences, savePreferences } from './aiPreferences.js'
import { creationDate, downloadChat, matchesChat } from './chatArchive.js'
import { archiveAnswer, selectAnswerVersion } from './answerVersions.js'
import { CHAT_STORAGE_KEY, readChatArchive, saveChatUpdate } from './chatStorage.js'
import { messageDocumentIds, resolveDocumentContext } from './documentContext.js'

const props = defineProps({
  account: Object,
  accountBusy: Boolean,
  accountError: String,
})
const emit = defineEmits(['cover', 'sign-in', 'sign-out', 'account-updated'])
const workspaceId = computed(() => props.account?.id || 'guest')
const storageKey = computed(() => props.account ? `${CHAT_STORAGE_KEY}:${workspaceId.value}` : CHAT_STORAGE_KEY)

// ==========================================
// APPLICATION STATE
// ==========================================

const chats = ref([])
const activeChatId = ref(null)
const searchQuery = ref('')
const searchInput = ref(null)
const documentLibrary = ref(null)
const workspacePanel = ref(null)
const draggingFiles = ref(false)
let dragDepth = 0
const question = ref('')
const generating = ref(false)

const attachmentPicker = ref(null)
const attachedFiles = ref([])

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`
  }

  if (bytes < 1048576) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / 1048576).toFixed(1)} MB`
}

function attachmentStatus(file) {
  if (file.status === 'uploading') return 'Uploading…'
  if (file.status === 'indexing') return 'Indexing…'
  if (file.status === 'failed') return `Failed: ${file.error}`
  return `Ready · ${file.chunks} ${file.chunks === 1 ? 'chunk' : 'chunks'} indexed`
}

async function attachDocuments(files) {
  if (!files?.length || generating.value) return

  const validFiles = []
  const seenFiles = new Set()

  for (const file of Array.from(files)) {
    const extension = file.name
      .split('.')
      .pop()
      .toLowerCase()

    if (!['pdf', 'txt', 'md'].includes(extension)) {
      notify(`Unsupported file: ${file.name}`, true)
      continue
    }

    if (file.size >= 5 * 1024 * 1024) {
      notify(`File exceeds the size limit: ${file.name}`, true)
      continue
    }

    if (seenFiles.has(file)) continue
    seenFiles.add(file)
    validFiles.push(file)
  }

  if (!validFiles.length) return

  const pending = new Map()
  for (const file of validFiles) {
    const extension = file.name.split('.').pop().toLowerCase()
    const attachment = {
      id: crypto.randomUUID(),
      documentId: null,
      name: file.name,
      size: file.size,
      type: extension.toUpperCase(),
      status: 'uploading',
      error: '',
    }
    attachedFiles.value.push(attachment)
    pending.set(file, attachedFiles.value[attachedFiles.value.length - 1])
  }

  try {
    await documentLibrary.value.uploadFiles(validFiles, (file, status, result) => {
      const attachment = pending.get(file)
      if (!attachment) return
      attachment.status = status
      if (status === 'ready') {
        attachment.id = result.id
        attachment.documentId = result.id
        attachment.name = result.filename
        attachment.chunks = result.chunks
      } else if (status === 'failed') {
        attachment.error = result
      }
    })
  } catch (uploadError) {
    for (const attachment of pending.values()) {
      if (attachment.status !== 'ready' && attachment.status !== 'failed') {
        attachment.status = 'failed'
        attachment.error = uploadError.message || 'Unable to upload document.'
      }
    }
    notify('Unable to upload documents.', true)
  }
}

function onAttachmentChange(event) {
  attachDocuments(event.target.files)
  event.target.value = ''
}

function removeAttachment(id) {
  attachedFiles.value = attachedFiles.value.filter(
    file => file.id !== id
  )
}

watch(activeChatId, () => {
  attachedFiles.value = []
})

const error = ref('')

const chatArea = ref(null)
const composer = ref(null)
const showScrollButton = ref(false)
const theme = ref('light')
const workspaceView = ref('chat')
const desktop = window.matchMedia('(min-width: 768px)')
const wideDesktop = window.matchMedia('(min-width: 1200px)')
const isDesktop = ref(desktop.matches)
const sidebarOpen = ref(wideDesktop.matches)
const sidebarToggle = ref(null)
const spaceSidebarToggle = ref(null)
const chatHeading = ref(null)
const mobileSidebarClose = ref(null)
const desktopSidebarClose = ref(null)
const toast = ref(null)
const chatDialog = ref(null)
const sidebarAccountMenu = ref(null)
const sidebarAccountTrigger = ref(null)
const sidebarAccountMenuOpen = ref(false)
const sidebarAppearanceOpen = ref(false)
const clipboardFallback = ref(null)
const preferences = ref(loadPreferences(props.account?.id || 'guest'))
const preferenceSyncNotice = ref('')
const projects = ref([])
const selectedProjectId = ref(null)
const projectBusy = ref(false)
const projectError = ref('')
const showProjectForm = ref(false)
const projectNameDraft = ref('')
const renamingProjectId = ref(null)
const renamingProjectName = ref('')
const taskInput = ref('')
const rightPanelOpen = ref(wideDesktop.matches)
const sidebarWidth = ref(270)
const rightPanelWidth = ref(420)
const resizingPanel = ref(null)
const dialogInput = ref(null)
const dialogPanel = ref(null)

const copiedKey = ref('')

const selectedProject = computed(() =>
  projects.value.find(project => project.id === selectedProjectId.value) || null
)
const effectiveRag = computed(() => selectedProject.value?.preferences.rag ?? preferences.value.rag)
const effectiveResponseLength = computed(() =>
  selectedProject.value?.preferences.response_length || preferences.value.response_length
)

let socket = null
let activeRequest = null
let copyTimer = null
let saveTimer = null
let toastTimer = null
let dialogTrigger
let savedChats = new Map()
let storageLoadFailed = false

// ==========================================
// ACTIVE CHAT
// ==========================================

const activeChat = computed(() =>
  chats.value.find(
    chat => chat.id === activeChatId.value
  )
)

const messages = computed(() =>
  activeChat.value?.messages || []
)
const activeDocumentContextIds = computed(() => resolveDocumentContext(
  [],
  messages.value,
  activeChat.value?.documentContextIds,
))

function clearDocumentContext() {
  if (!activeChat.value) return
  activeChat.value.documentContextIds = []
  saveChats({ chat: activeChat.value })
}

const filteredChats = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  return chats.value.filter(chat =>
    (!selectedProjectId.value || chat.projectId === selectedProjectId.value)
    && (!query || matchesChat(chat, query)),
  )
})

const chatGroups = computed(() => {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const yesterday = new Date(today)
  yesterday.setDate(yesterday.getDate() - 1)
  const groups = { Today: [], Yesterday: [], Earlier: [] }
  for (const chat of filteredChats.value) {
    const date = new Date(chat.createdAt)
    groups[date >= today ? 'Today' : date >= yesterday ? 'Yesterday' : 'Earlier'].push(chat)
  }
  return Object.entries(groups).filter(([, entries]) => entries.length)
})

const suggestions = [
  { label: 'Explain Python decorators', icon: Braces },
  { label: 'Write a binary search algorithm', icon: GitBranch },
  { label: 'Explain REST API architecture', icon: Network },
  { label: 'How does RAG work?', icon: Layers3 },
]

const railItems = [
  { id: 'chat', label: 'Home', icon: House },
  { id: 'space', label: 'Files', icon: FileStack },
  { id: 'tasks', label: 'Tasks', icon: ClipboardList },
  { id: 'knowledge', label: 'Knowledge Library', icon: BookOpen },
  { id: 'tools', label: 'Tools', icon: Wrench },
]

const railBottomItems = [
  { id: 'downloads', label: 'Downloads', icon: Download },
  { id: 'settings', label: 'Settings', icon: Settings },
]

function chatPreview(chat) {
  const message = chat.messages.findLast(item => typeof item?.content === 'string' && item.content.trim())
  return message ? message.content.replace(/\s+/g, ' ').trim() : 'Ready for a programming question'
}

async function openDocumentLibrary() {
  workspaceView.value = 'knowledge'
  if (!isDesktop.value) sidebarOpen.value = false
  await nextTick()
  documentLibrary.value?.focusLibrary()
}

async function openChatWorkspace() {
  workspaceView.value = 'chat'
  if (!isDesktop.value) sidebarOpen.value = false
  await nextTick()
  const target = messages.value.length ? chatHeading.value : composer.value
  target?.focus()
}

function navigateWorkspace(destination) {
  workspaceView.value = destination
  if (!isDesktop.value) sidebarOpen.value = false
  if (destination === 'chat') nextTick(() => composer.value?.focus())
}

function selectSpaceProject(projectId) {
  selectedProjectId.value = projectId || null
}

async function openWorkspaceDocument(document, page = 1) {
  rightPanelOpen.value = true
  await nextTick()
  workspacePanel.value?.openDocument(document, page)
}

async function openWorkspaceArtifact(artifact) {
  if (!artifact?.id) return
  rightPanelOpen.value = true
  await nextTick()
  workspacePanel.value?.openArtifact(
    artifact.id,
    artifact.project_id ?? null,
    Boolean(artifact.is_shared),
  )
}

function askAboutSelectedContent({ text, filename }) {
  const context = text.slice(0, 6000)
  question.value = `Using this selected content from "${filename}":\n\n> ${context.replace(/\n/g, '\n> ')}\n\nQuestion: `
  workspaceView.value = 'chat'
  if (!isDesktop.value) sidebarOpen.value = false
  nextTick(() => {
    composer.value?.focus()
    resizeComposer()
  })
}

function codeArtifactDetails(message) {
  const match = /```([^\n`]*)\r?\n([\s\S]*?)```/.exec(message?.content || '')
  if (!match) return null
  const language = match[1].trim().toLowerCase()
  const extensions = {
    javascript: 'js', js: 'js', typescript: 'ts', ts: 'ts', python: 'py', py: 'py',
    html: 'html', css: 'css', json: 'json', sql: 'sql', bash: 'sh', shell: 'sh',
    java: 'java', go: 'go', rust: 'rs', csharp: 'cs', cpp: 'cpp', c: 'c',
  }
  return {
    filename: `generated.${extensions[language] || 'txt'}`,
    content: match[2].trim(),
  }
}

function canCreateWritingArtifact(index) {
  const prompt = messages.value[index - 1]?.content || ''
  return messages.value[index]?.role === 'assistant'
    && /\b(write|draft|create|generate|prepare)\b/i.test(prompt)
    && /\b(report|letter|document|essay|proposal|email|readme|guide|plan)\b/i.test(prompt)
}

async function openGeneratedCode(message) {
  const artifact = codeArtifactDetails(message)
  if (!artifact) return
  rightPanelOpen.value = true
  await nextTick()
  workspacePanel.value?.createArtifact('code', artifact.filename, artifact.content)
}

async function openGeneratedWriting(message) {
  rightPanelOpen.value = true
  await nextTick()
  workspacePanel.value?.createArtifact('writing', 'generated.md', message.content)
}

async function createWorkspaceArtifact(kind) {
  rightPanelOpen.value = true
  await nextTick()
  workspacePanel.value?.createArtifact(kind)
}

function clearSearch() {
  searchQuery.value = ''
  searchInput.value?.focus()
}

const exportOptions = [
  { value: 'md', label: 'Markdown', hint: 'Formatted text · .md' },
  { value: 'json', label: 'JSON', hint: 'Structured chat data · .json' },
  { value: 'txt', label: 'Plain text', hint: 'Simple transcript · .txt' },
]

const responseLengthOptions = [
  { value: 'short', label: 'Short', hint: 'A concise answer' },
  { value: 'standard', label: 'Standard', hint: 'A balanced response' },
  { value: 'long', label: 'Detailed', hint: 'More explanation and examples' },
]

function exportConversation(format) {
  if (format && activeChat.value) {
    downloadChat(activeChat.value, format)
    notify('Conversation download started.')
  }
}

function notify(message, isError = false) {
  clearTimeout(toastTimer)
  toast.value = { message, isError }
  toastTimer = setTimeout(() => { toast.value = null }, 3500)
}

async function projectRequest(path, options = {}) {
  let response
  try {
    response = await fetch(path, {
      ...options,
      headers: {
        'X-MindBridge-Workspace': workspaceId.value,
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...options.headers,
      },
    })
  } catch {
    throw new Error('Unable to connect to the project service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    const failure = new Error(typeof data?.detail === 'string' ? data.detail : `Workspace request failed (${response.status}).`)
    failure.status = response.status
    throw failure
  }
  return data
}

async function loadProjects() {
  if (workspaceId.value === 'guest') {
    projects.value = []
    selectedProjectId.value = null
    return
  }
  try {
    const data = await projectRequest('/projects', { cache: 'no-store' })
    if (!Array.isArray(data.projects)) throw new Error('Invalid project list.')
    projects.value = data.projects
    if (!projects.value.some(project => project.id === selectedProjectId.value)) {
      const activeProjectId = activeChat.value?.projectId
      selectedProjectId.value = projects.value.some(project => project.id === activeProjectId)
        ? activeProjectId
        : null
    }
  } catch (loadError) {
    projectError.value = loadError.message
  }
}

async function createProject() {
  const name = projectNameDraft.value.trim()
  if (!name || projectBusy.value) return
  projectBusy.value = true
  projectError.value = ''
  try {
    const project = await projectRequest('/projects', {
      method: 'POST',
      body: JSON.stringify({ name }),
    })
    projects.value.unshift(project)
    selectedProjectId.value = project.id
    projectNameDraft.value = ''
    showProjectForm.value = false
    newChat()
    notify('Project created.')
  } catch (createError) {
    projectError.value = createError.message
  } finally {
    projectBusy.value = false
  }
}

async function saveProjectRename(project) {
  const name = renamingProjectName.value.trim()
  if (!name || projectBusy.value) return
  projectBusy.value = true
  projectError.value = ''
  try {
    const updated = await projectRequest(`/projects/${encodeURIComponent(project.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ name, preferences: project.preferences || {} }),
    })
    Object.assign(project, updated)
    renamingProjectId.value = null
    notify('Project renamed.')
  } catch (renameError) {
    projectError.value = renameError.message
  } finally {
    projectBusy.value = false
  }
}

async function deleteProject(project) {
  if (projectBusy.value || !window.confirm(`Delete project “${project.name}”? Its documents will remain in the workspace.`)) return
  projectBusy.value = true
  projectError.value = ''
  try {
    await projectRequest(`/projects/${encodeURIComponent(project.id)}`, { method: 'DELETE' })
    projects.value = projects.value.filter(item => item.id !== project.id)
    for (const chat of chats.value.filter(item => item.projectId === project.id)) {
      chat.projectId = null
      saveChats({ chat })
    }
    if (selectedProjectId.value === project.id) {
      selectedProjectId.value = null
    }
    notify('Project deleted. Its documents are now unassigned.')
  } catch (deleteError) {
    projectError.value = deleteError.message
  } finally {
    projectBusy.value = false
  }
}

async function saveProjectPreference(key, value) {
  const project = selectedProject.value
  if (!project || projectBusy.value) return
  const preferences = { ...project.preferences, [key]: value }
  projectBusy.value = true
  projectError.value = ''
  try {
    const updated = await projectRequest(`/projects/${encodeURIComponent(project.id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ name: project.name, preferences }),
    })
    Object.assign(project, updated)
    notify('Project AI preferences saved.')
  } catch (saveError) {
    projectError.value = saveError.message
    await loadProjects()
  } finally {
    projectBusy.value = false
  }
}

function changeResponseLength(value) {
  if (selectedProject.value) saveProjectPreference('response_length', value)
  else changePreferences({ ...preferences.value, response_length: value })
}

function toggleDocumentRetrieval() {
  if (selectedProject.value) saveProjectPreference('rag', !effectiveRag.value)
  else changePreferences({ ...preferences.value, rag: !preferences.value.rag })
}

function chooseProject(projectId) {
  selectedProjectId.value = projectId || null
  const nextChat = filteredChats.value[0]
  if (nextChat) activeChatId.value = nextChat.id
  else if (projectId) newChat()
  saveChats()
}

async function changePreferences(value) {
  const accountId = workspaceId.value
  preferences.value = value
  let localSaved = true
  try {
    savePreferences(value, workspaceId.value)
  } catch {
    localSaved = false
  }
  if (props.account) {
    try {
      await projectRequest('/settings/preferences', {
        method: 'PUT',
        body: JSON.stringify({ preferences: value }),
      })
      if (accountId !== workspaceId.value) return
      preferenceSyncNotice.value = ''
      notify(localSaved ? 'Settings saved to your account.' : 'Settings saved to your account. Browser storage is unavailable.')
      return
    } catch (saveError) {
      if (accountId !== workspaceId.value) return
      preferenceSyncNotice.value = saveError.status === 404
        ? 'Account sync requires the MindBridge 3.0 backend.'
        : `Account sync failed. ${saveError.message}`
      notify([localSaved ? 'Settings saved in this browser.' : 'Settings applied for this session.', preferenceSyncNotice.value].join(' '), true)
      return
    }
  }
  notify(localSaved ? 'Settings saved.' : 'Settings applied for this session. Browser storage is unavailable.', !localSaved)
}

async function loadAccountPreferences() {
  const accountId = workspaceId.value
  preferenceSyncNotice.value = ''
  if (!props.account) {
    preferences.value = loadPreferences('guest')
    return
  }
  preferences.value = loadPreferences(accountId)
  try {
    const data = await projectRequest('/settings/preferences', { cache: 'no-store' })
    if (!data.preferences || typeof data.preferences !== 'object') throw new Error('Invalid saved preferences.')
    if (accountId !== workspaceId.value) return
    preferences.value = { ...preferences.value, ...data.preferences }
    if (Object.keys(data.preferences).length) {
      try {
        savePreferences(preferences.value, accountId)
      } catch {
        preferenceSyncNotice.value = 'Account settings loaded. Browser storage is unavailable.'
      }
    }
  } catch (loadError) {
    if (accountId === workspaceId.value) {
      preferenceSyncNotice.value = loadError.status === 404
        ? 'Using browser settings. Account sync requires the MindBridge 3.0 backend.'
        : `Using browser settings. Account sync is unavailable. ${loadError.message}`
    }
  }
}

function setTheme(value) {
  theme.value = value
  document.documentElement.dataset.theme = value
  try {
    localStorage.setItem('devassist_theme', value)
  } catch {
    notify('Unable to save the theme preference.', true)
  }
}

function toggleSidebarAccountMenu() {
  sidebarAccountMenuOpen.value = !sidebarAccountMenuOpen.value
  if (!sidebarAccountMenuOpen.value) sidebarAppearanceOpen.value = false
}

function closeSidebarAccountMenu() {
  sidebarAccountMenuOpen.value = false
  sidebarAppearanceOpen.value = false
}

function closeSidebarAccountMenuOnOutsideClick(event) {
  if (!sidebarAccountMenu.value?.contains(event.target)) closeSidebarAccountMenu()
}

function handleWorkspaceEscape() {
  if (sidebarAccountMenuOpen.value) {
    closeSidebarAccountMenu()
    sidebarAccountTrigger.value?.focus()
  } else if (sidebarOpen.value) {
    closeMobileSidebar()
  }
}

function chooseSidebarAppearance(value) {
  setTheme(value)
  closeSidebarAccountMenu()
}

function onViewportChange(event) {
  isDesktop.value = event.matches
  if (!event.matches) {
    sidebarOpen.value = false
    rightPanelOpen.value = false
  }
}

function onWorkspaceWidthChange(event) {
  sidebarOpen.value = event.matches
  rightPanelOpen.value = event.matches
}

function startPanelResize(event, side) {
  if (!isDesktop.value || event.button !== 0) return
  event.preventDefault()
  resizingPanel.value = side
  document.body.classList.add('resizing-workspace-panel')
  window.addEventListener('pointermove', updatePanelResize)
  window.addEventListener('pointerup', stopPanelResize, { once: true })
  window.addEventListener('pointercancel', stopPanelResize, { once: true })
}

function updatePanelResize(event) {
  if (resizingPanel.value === 'sidebar') {
    sidebarWidth.value = Math.max(220, Math.min(380, event.clientX - 52))
  } else if (resizingPanel.value === 'right') {
    rightPanelWidth.value = Math.max(300, Math.min(700, window.innerWidth - event.clientX))
  }
}

function stopPanelResize() {
  resizingPanel.value = null
  document.body.classList.remove('resizing-workspace-panel')
  window.removeEventListener('pointermove', updatePanelResize)
}

function adjustPanelWidth(event, side) {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  const delta = event.key === 'ArrowLeft' ? -20 : 20
  if (side === 'sidebar') sidebarWidth.value = Math.max(220, Math.min(380, sidebarWidth.value + delta))
  else rightPanelWidth.value = Math.max(300, Math.min(700, rightPanelWidth.value - delta))
}

function closeMobileSidebar() {
  if (isDesktop.value) return
  sidebarOpen.value = false
}

async function toggleSidebar() {
  sidebarOpen.value = !sidebarOpen.value
  await nextTick()
  const focusTarget = !sidebarOpen.value
    ? workspaceView.value === 'chat' ? sidebarToggle.value : spaceSidebarToggle.value
    : isDesktop.value ? desktopSidebarClose.value : mobileSidebarClose.value
  focusTarget?.focus()
}

// ==========================================
// DIALOG STATE
// ==========================================

const dialogType = ref('')
const dialogText = ref('')
const targetChatId = ref(null)
const targetMessageIndex = ref(-1)

const targetChat = computed(() =>
  chats.value.find(
    chat => chat.id === targetChatId.value
  )
)

const dialogTitle = computed(() => {
  switch (dialogType.value) {
    case 'rename':
      return 'Rename conversation'

    case 'delete':
      return 'Delete conversation?'

    case 'edit':
      return 'Edit message'

    case 'regenerate':
      return 'Regenerate response?'

    default:
      return ''
  }
})

// ==========================================
// SAVE CHAT HISTORY
// ==========================================

function restoreMissingSelection() {
  if (!activeChat.value) activeChatId.value = chats.value[0]?.id || null
}

function applyChatArchive(archive, localChat, recovering = false) {
  const previous = new Map(chats.value.map(chat => [chat.id, chat]))
  const current = new Map(archive.chats.map(chat => [chat.id, JSON.stringify(chat)]))
  chats.value = archive.chats.map(chat => {
    if (chat.id === localChat?.id) return localChat
    if (current.get(chat.id) === savedChats.get(chat.id) && previous.has(chat.id)) {
      return previous.get(chat.id)
    }
    if (recovering) {
      for (const message of chat.messages) {
        if (message?.pending) {
          message.pending = false
          message.failed = true
          message.content ||= 'Response interrupted.'
        }
      }
    }
    return chat
  })
  savedChats = current
  restoreMissingSelection()
}

function saveChats({ chat, deletedId } = {}) {
  clearTimeout(saveTimer)
  saveTimer = null
  try {
    // Refuse to overwrite an unrecognized archive even when the UI is usable.
    const archive = readChatArchive(undefined, storageKey.value)
    if (deletedId) archive.chats = archive.chats.filter(item => item.id !== deletedId)
    const result = chat && saveChatUpdate(archive, chat, savedChats.get(chat.id), () => crypto.randomUUID())
    const branched = result && result.id !== chat.id
    archive.activeChatId = branched && activeChatId.value === chat.id ? result.id : activeChatId.value
    if (!archive.chats.some(item => item.id === archive.activeChatId)) {
      archive.activeChatId = archive.chats[0]?.id || null
    }
    localStorage.setItem(storageKey.value, JSON.stringify(archive))
    storageLoadFailed = false
    if (branched) {
      const { id, title, createdAt, parentChatId } = result
      Object.assign(chat, { id, title, createdAt, parentChatId })
      activeChatId.value = archive.activeChatId
      notify('Another tab changed this chat. Your work was saved in a separate branch.')
    }
    applyChatArchive(archive, result === chat || branched ? chat : null)
  } catch {
    error.value = 'Unable to save chat history. Existing browser data has not been replaced.'
  }
}

function savePartialResponse() {
  if (saveTimer === null) saveTimer = setTimeout(flushPartialResponse, 400)
}

function flushPartialResponse() {
  if (saveTimer !== null && activeRequest) saveChats({ chat: activeRequest.chat })
}

function synchronizeChatHistory(event) {
  if (event.key !== storageKey.value || generating.value || dialogType.value || storageLoadFailed) return
  try {
    applyChatArchive(readChatArchive(undefined, storageKey.value))
  } catch {
    error.value = 'Unable to read updated chat history from another tab.'
  }
}

function formatMessageTime(value) {
  return new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
}

// ==========================================
// LOAD CHAT HISTORY
// ==========================================

function loadChats() {
  try {
    const archive = readChatArchive(undefined, storageKey.value)
    activeChatId.value = archive.activeChatId
    applyChatArchive(archive, null, true)
  } catch {
    storageLoadFailed = true
    error.value = 'Unable to load saved chats. Existing browser data will be preserved.'
  }
}

// ==========================================
// CREATE NEW CHAT
// ==========================================

function newChat() {
  if (generating.value) return

  attachedFiles.value = []

  if (
    activeChat.value &&
    messages.value.length === 0 &&
    activeChat.value.projectId === selectedProjectId.value
  ) {
    question.value = ''
    return
  }

  const chat = {
    id: crypto.randomUUID(),
    title: 'New Chat',
    createdAt: Date.now(),
    projectId: selectedProjectId.value,
    messages: []
  }

  chats.value.unshift(chat)

  activeChatId.value = chat.id
  question.value = ''
  error.value = ''

  saveChats({ chat })
}

// ==========================================
// SWITCH CHAT
// ==========================================

function selectChat(id) {
  if (generating.value) return

  if (id !== activeChatId.value) attachedFiles.value = []
  activeChatId.value = id
  selectedProjectId.value = chats.value.find(chat => chat.id === id)?.projectId || null
  question.value = ''
  error.value = ''

  saveChats()
  scrollToBottom()
  closeMobileSidebar()
}

// ==========================================
// CUSTOM DIALOGS
// ==========================================

async function openDialog(
  type,
  chatId,
  text = '',
  index = -1
) {
  if (generating.value) return

  dialogTrigger = document.activeElement
  dialogType.value = type
  dialogText.value = text
  targetChatId.value = chatId
  targetMessageIndex.value = index

  await nextTick()
  chatDialog.value?.showModal()

  if (dialogInput.value) {
    dialogInput.value.focus()
    dialogInput.value.select()
  } else {
    dialogPanel.value?.focus()
  }
}

function closeDialog() {
  chatDialog.value?.close()
  dialogType.value = ''
  dialogText.value = ''
  targetChatId.value = null
  targetMessageIndex.value = -1
  dialogTrigger?.focus()
}

// ==========================================
// RENAME CHAT
// ==========================================

function renameChat(chat) {
  openDialog(
    'rename',
    chat.id,
    chat.title
  )
}

function saveRename() {
  const title = dialogText.value.trim()

  if (!title || !targetChat.value) return

  targetChat.value.title = title.slice(0, 100)

  saveChats({ chat: targetChat.value })
  closeDialog()
}

// ==========================================
// DELETE CHAT
// ==========================================

function deleteChat(id) {
  openDialog('delete', id)
}

function renameFromContextMenu(event, chat) {
  event.currentTarget.closest('details')?.removeAttribute('open')
  renameChat(chat)
}

function deleteFromContextMenu(event, chatId) {
  event.currentTarget.closest('details')?.removeAttribute('open')
  deleteChat(chatId)
}

function confirmDelete() {
  if (generating.value) return

  const id = targetChatId.value

  chats.value = chats.value.filter(
    chat => chat.id !== id
  )

  if (activeChatId.value === id) {
    activeChatId.value =
      chats.value[0]?.id || null

    question.value = ''
  }

  closeDialog()

  saveChats({ deletedId: id })

  if (chats.value.length === 0) {
    newChat()
  }

  scrollToBottom()
}

// ==========================================
// COPY ENTIRE MESSAGE
// ==========================================

async function copyResponse(content, index, event) {
  const key = `${activeChatId.value}-${index}`
  const trigger = event.currentTarget
  try {
    await navigator.clipboard.writeText(
      content
    )

    copiedKey.value = key
    notify('Message copied.')

    clearTimeout(copyTimer)

    copyTimer = setTimeout(() => {
      copiedKey.value = ''
    }, 1800)

  } catch {
    showCopyFallback(content, trigger)
  }
}

function showCopyFallback(content, trigger) {
  clipboardFallback.value?.open(content, trigger)
}

function isCopied(index) {
  return copiedKey.value ===
    `${activeChatId.value}-${index}`
}

// ==========================================
// AUTO SCROLL
// ==========================================

async function scrollToBottom() {
  await nextTick()

  if (chatArea.value) {
    chatArea.value.scrollTop =
      chatArea.value.scrollHeight
  }
}

function trackScroll() {
  const area = chatArea.value
  showScrollButton.value = area.scrollHeight - area.scrollTop - area.clientHeight > 100
}

function resizeComposer() {
  if (!composer.value) return
  composer.value.style.height = 'auto'
  composer.value.style.height = `${Math.min(composer.value.scrollHeight, 180)}px`
}

watch(question, resizeComposer, { flush: 'post' })

// ==========================================
// CONVERSATION MEMORY
// ==========================================

function getConversationHistory(
  chatMessages
) {
  if (!preferences.value.memory_turns) return []
  const history = []

  for (let i = 0; i + 1 < chatMessages.length; i += 1) {
    const user = chatMessages[i]
    const assistant = chatMessages[i + 1]

    if (
      user.role === 'user' &&
      user.content.trim() &&
      assistant.role === 'assistant' &&
      assistant.content.trim() &&
      !assistant.failed &&
      !assistant.pending &&
      !assistant.stopped
    ) {
      history.push({
        role: 'user',
        content: user.content.slice(0, 2000)
      })

      history.push({
        role: 'assistant',
        content: assistant.content.slice(0, 2000)
      })
    }
  }

  return history.slice(-2 * preferences.value.memory_turns)
}

// ==========================================
// FINISH GENERATION
// ==========================================

function finishGeneration(
  request,
  message = '',
  stopped = false
) {
  if (activeRequest !== request) return

  const assistant = request.assistant
  const connection = request.connection

  activeRequest = null
  socket = null

  generating.value = false
  assistant.pending = false

  if (stopped) {
    assistant.stopped = true

    if (!assistant.content) {
      assistant.content = 'Generation stopped.'
    }
  }

  if (message) {
    assistant.failed = true
    error.value = message

    if (!assistant.content) {
      assistant.content = message
    }
  }

  if (
    !assistant.content &&
    !stopped &&
    !message
  ) {
    assistant.failed = true
    assistant.content =
      'No response received. Please regenerate.'
  }

  if (connection) {
    connection.close()
  }

  saveChats({ chat: request.chat })
  if (!showScrollButton.value) scrollToBottom()
}

// ==========================================
// GENERATE AI RESPONSE
// ==========================================

function generateAnswer(
  chat,
  text,
  history,
  versions = [],
  selectedDocumentIds = [],
) {
  if (generating.value) return

  error.value = ''

  chat.messages.push({
    role: 'assistant',
    content: '',
    pending: true,
    failed: false,
    stopped: false,
    createdAt: Date.now(),
    ...(versions.length ? { versions, versionIndex: versions.length } : {})
  })

  const assistant =
    chat.messages[chat.messages.length - 1]

  generating.value = true

  const request = {
    assistant,
    connection: null,
    chat
  }

  activeRequest = request

  const options = {
    ...preferences.value,
    ...(selectedDocumentIds.length ? { selected_document_ids: selectedDocumentIds } : {}),
    metadata: true,
  }
  const projectId = chat.projectId || null
  saveChats({ chat })
  scrollToBottom()

  const protocol =
    window.location.protocol === 'https:'
      ? 'wss:'
      : 'ws:'

  try {
    const connection = new WebSocket(
      `${protocol}//${window.location.host}/ws/chat`
    )

    socket = connection
    request.connection = connection

    // Send question and conversation history

    connection.onopen = () => {
      if (activeRequest !== request) return

      connection.send(
        JSON.stringify({
          message: text,
          history,
          options,
          workspace_id: workspaceId.value,
          ...(projectId ? { project_id: projectId } : {}),
        })
      )
    }

    // Receive response tokens

    connection.onmessage = (event) => {
      if (activeRequest !== request) return

      try {
        const data = JSON.parse(event.data)

        if (data.status === 'streaming') {
          assistant.content += data.token || ''
          savePartialResponse()
          if (!showScrollButton.value) scrollToBottom()
        }

        else if (data.status === 'done') {
          finishGeneration(request)
        }

        else if (data.status === 'metadata') {
          if (typeof data.model === 'string') assistant.model = data.model
          if (Array.isArray(data.sources)) assistant.sources = data.sources
          if (data.usage) assistant.usage = data.usage
        }

        else if (data.status === 'usage_warning') {
          notify(data.message || 'This response usage could not be saved to your profile.', true)
        }

        else if (data.status === 'error') {
          const missing = Array.isArray(data.missing_document_ids) ? data.missing_document_ids : []
          const names = new Map(chat.messages.flatMap(turn =>
            (turn.attachments || []).map(file => [file.documentId, file.name])
          ))
          const files = missing.map(id => names.get(id) || ('Document ' + String(id).slice(0, 8)))
          finishGeneration(
            request,
            [data.message || 'Unable to generate response.', files.join(', ')].filter(Boolean).join(' ')
          )
        }

      } catch {
        finishGeneration(
          request,
          'Invalid backend response.'
        )
      }
    }

    // Handle connection failure

    connection.onerror = () => {
      finishGeneration(
        request,
        'Unable to connect to the backend.'
      )
    }

    // Handle unexpected disconnection

    connection.onclose = () => {
      if (activeRequest === request) {
        finishGeneration(
          request,
          'Connection closed unexpectedly.'
        )
      }
    }

  } catch {
    finishGeneration(
      request,
      'Unable to create WebSocket connection.'
    )
  }
}

// ==========================================
// SEND MESSAGE
// ==========================================

function sendMessage() {
  const text = question.value.trim()

  if (!text || generating.value) return

  if (attachedFiles.value.some(file => file.status !== 'ready' || !file.documentId)) {
    notify('Wait for document indexing to finish or remove failed attachments.', true)
    return
  }

  // Creating the initial chat resets the composer. Keep the indexed files for this turn.
  const filesForMessage = [...attachedFiles.value]
  if (!activeChat.value) {
    newChat()
  }

  const chat = activeChat.value

  if (!chat) return

  const history = getConversationHistory(
    chat.messages
  )

  // Generate chat title from first question

  if (
    chat.messages.length === 0 &&
    chat.title === 'New Chat'
  ) {
    chat.title = text
      .replace(/\s+/g, ' ')
      .slice(0, 40)
  }

  const attachments = filesForMessage.map(file => ({
    id: file.id,
    documentId: file.documentId,
    name: file.name,
    size: file.size,
    type: file.type,
    chunks: file.chunks,
    status: file.status,
  }))
  const selectedDocumentIds = resolveDocumentContext(
    attachments.map(file => file.documentId),
    chat.messages,
    chat.documentContextIds,
  )
  chat.documentContextIds = selectedDocumentIds
  chat.messages.push({
    role: 'user',
    content: text,
    createdAt: Date.now(),
    documentIds: selectedDocumentIds,
    attachments,
  })

  question.value = ''
  attachedFiles.value = []

  generateAnswer(
    chat,
    text,
    history,
    [],
    selectedDocumentIds,
  )
}

// ==========================================
// STOP GENERATION
// ==========================================

function stopGeneration() {
  if (!activeRequest) return

  finishGeneration(
    activeRequest,
    '',
    true
  )
}

// ==========================================
// REGENERATE RESPONSE
// ==========================================

function regenerateResponse(index) {
  if (generating.value) return

  const chat = activeChat.value

  if (!chat || index < 1) return

  if (
    chat.messages[index]?.role !== 'assistant' ||
    chat.messages[index - 1]?.role !== 'user'
  ) {
    return
  }

  // Keep later messages intact by branching from an earlier answer.

  if (index < chat.messages.length - 1) {
    openDialog(
      'regenerate',
      chat.id,
      '',
      index
    )

    return
  }

  performRegeneration(chat, index)
}

function makeBranch(chat, length) {
  const branch = {
    id: crypto.randomUUID(),
    title: `${chat.title.slice(0, 90)} (branch)`,
    createdAt: Date.now(),
    projectId: chat.projectId || null,
    parentChatId: chat.id,
    messages: JSON.parse(JSON.stringify(chat.messages.slice(0, length))),
  }
  chats.value.unshift(branch)
  activeChatId.value = branch.id
  return activeChat.value
}

function changeAnswerVersion(index, offset) {
  const message = messages.value[index]
  const version = (message.versionIndex ?? 0) + offset
  messages.value[index] = selectAnswerVersion(message, version)
  saveChats({ chat: activeChat.value })
}

function performRegeneration(chat, index) {
  if (generating.value) return

  const userMessage = chat.messages[index - 1]

  if (!userMessage) return

  const text = userMessage.content

  const history = getConversationHistory(
    chat.messages.slice(0, index - 1)
  )

  const versions = archiveAnswer(chat.messages[index])
  chat.messages.splice(index)

  generateAnswer(
    chat,
    text,
    history,
    versions,
    messageDocumentIds(userMessage),
  )
}

function confirmRegeneration() {
  const chat = targetChat.value
  const index = targetMessageIndex.value

  closeDialog()

  if (chat) {
    performRegeneration(makeBranch(chat, index + 1), index)
  }
}

// ==========================================
// EDIT USER MESSAGE
// ==========================================

function editMessage(index) {
  if (generating.value) return

  const message = messages.value[index]

  if (!message || message.role !== 'user') {
    return
  }

  openDialog(
    'edit',
    activeChatId.value,
    message.content,
    index
  )
}

function saveEditedMessage() {
  if (generating.value) return

  const text = dialogText.value.trim()
  const chat = targetChat.value
  const index = targetMessageIndex.value

  if (!text || !chat || index < 0) return

  if (chat.messages[index]?.role !== 'user') {
    return
  }

  const branch = makeBranch(chat, index)
  const history = getConversationHistory(branch.messages)
  const selectedDocumentIds = messageDocumentIds(chat.messages[index])
  const attachments = chat.messages[index].attachments || []
  branch.messages.push({
    role: 'user',
    content: text,
    createdAt: Date.now(),
    documentIds: selectedDocumentIds,
    attachments,
  })

  closeDialog()

  generateAnswer(
    branch,
    text,
    history,
    [],
    selectedDocumentIds,
  )
}

// ==========================================
// DOCUMENT UPLOAD
// ==========================================

function isFileDrag(event) {
  return event.dataTransfer?.types.includes('Files')
}

function onDragEnter(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  dragDepth += 1
  draggingFiles.value = true
}

function onDragOver(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
}

function onDragLeave(event) {
  if (!isFileDrag(event)) return
  dragDepth = Math.max(0, dragDepth - 1)
  draggingFiles.value = dragDepth > 0
}

function onDrop(event) {
  if (!isFileDrag(event)) return
  event.preventDefault()
  dragDepth = 0
  draggingFiles.value = false
  if (workspaceView.value === 'chat') {
    attachDocuments(event.dataTransfer.files)
  } else {
    documentLibrary.value?.uploadFiles(
      event.dataTransfer.files
    )
  }
}

// ==========================================
// KEYBOARD SHORTCUTS
// ==========================================

function handleKeydown(event) {
  if (
    event.key !== 'Enter' ||
    event.isComposing
  ) {
    return
  }

  // Shift + Enter creates a new line

  if (event.shiftKey) return

  // Enter sends message

  event.preventDefault()

  if (
    !generating.value &&
    question.value.trim()
  ) {
    sendMessage()
  }
}

// ==========================================
// COMPONENT CLEANUP
// ==========================================

onMounted(() => {
  window.addEventListener('pagehide', flushPartialResponse)
  window.addEventListener('storage', synchronizeChatHistory)
  document.addEventListener('pointerdown', closeSidebarAccountMenuOnOutsideClick)
  desktop.addEventListener('change', onViewportChange)
  wideDesktop.addEventListener('change', onWorkspaceWidthChange)
  loadProjects()
  loadAccountPreferences()
  try {
    if (localStorage.getItem('devassist_theme') === 'dark') theme.value = 'dark'
  } catch {
    // The default theme remains available when storage is blocked.
  }
  document.documentElement.dataset.theme = theme.value
})

onBeforeUnmount(() => {
  window.removeEventListener('pagehide', flushPartialResponse)
  window.removeEventListener('storage', synchronizeChatHistory)
  document.removeEventListener('pointerdown', closeSidebarAccountMenuOnOutsideClick)
  desktop.removeEventListener('change', onViewportChange)
  wideDesktop.removeEventListener('change', onWorkspaceWidthChange)
  window.removeEventListener('pointermove', updatePanelResize)
  window.removeEventListener('pointerup', stopPanelResize)
  window.removeEventListener('pointercancel', stopPanelResize)
  document.body.classList.remove('resizing-workspace-panel')
  clearTimeout(toastTimer)
  clearTimeout(copyTimer)

  if (activeRequest) {
    stopGeneration()
  } else if (socket) {
    socket.close()
    socket = null
  }

  flushPartialResponse()
})

// ==========================================
// INITIALIZE APPLICATION
// ==========================================

loadChats()
selectedProjectId.value = activeChat.value?.projectId || null

if (chats.value.length === 0) {
  newChat()
}

watch(() => props.account?.id, () => {
  if (activeRequest) {
    activeRequest.assistant.pending = false
    activeRequest.assistant.failed = true
    activeRequest.connection?.close()
    activeRequest = null
    socket = null
    generating.value = false
  }
  chats.value = []
  activeChatId.value = null
  selectedProjectId.value = null
  storageLoadFailed = false
  loadChats()
  selectedProjectId.value = activeChat.value?.projectId || null
  if (!chats.value.length) newChat()
  loadProjects()
  loadAccountPreferences()
})

scrollToBottom()
</script>


<template>

  <!-- MAIN APPLICATION -->

  <div class="workspace"
       @keydown.esc="handleWorkspaceEscape"
       @dragenter="onDragEnter" @dragover="onDragOver" @dragleave="onDragLeave" @drop="onDrop">

    <div v-if="draggingFiles" class="pointer-events-none absolute inset-2 z-40 grid place-items-center rounded-2xl border-2 border-dashed border-blue-400 bg-[#0d1117]/95 text-blue-200">
      <div class="flex flex-col items-center gap-3">
        <FileUp :size="38" />
        <p class="text-xl font-semibold">Drop documents to upload</p>
        <p class="text-sm">PDF, TXT or Markdown · Under 5 MB per file</p>
      </div>
    </div>

    <header class="desktop-bar">
      <button type="button" class="action-button" aria-label="Toggle sidebar" title="Toggle sidebar"
              aria-controls="devassist-sidebar" :aria-expanded="sidebarOpen" @click="toggleSidebar">
        <PanelLeft :size="16" />
      </button>
      <button type="button" class="desktop-bar-path" title="Back to cover page" @click="emit('cover')">MindBridge AI Workspace</button>
    </header>

    <nav class="workspace-rail" aria-label="Primary navigation">
      <button type="button" class="rail-toggle" :aria-label="sidebarOpen ? 'Collapse secondary sidebar' : 'Open secondary sidebar'"
              :aria-expanded="sidebarOpen" aria-controls="devassist-sidebar" title="Toggle sidebar"
              @click="toggleSidebar"><PanelLeft :size="18" /></button>
      <span class="rail-divider" aria-hidden="true"></span>
      <button v-for="item in railItems" :key="item.id" type="button" class="rail-link"
              :class="{ 'rail-link-active': workspaceView === item.id }"
              :aria-current="workspaceView === item.id ? 'page' : undefined"
              :data-tooltip="item.label" :aria-label="item.label"
              @click="navigateWorkspace(item.id)"><component :is="item.icon" :size="19" aria-hidden="true" /></button>
      <span class="rail-spacer"></span>
      <button v-for="item in railBottomItems" :key="item.id" type="button" class="rail-link"
              :class="{ 'rail-link-active': workspaceView === item.id }"
              :aria-current="workspaceView === item.id ? 'page' : undefined"
              :data-tooltip="item.label" :aria-label="item.label"
              @click="navigateWorkspace(item.id)"><component :is="item.icon" :size="19" aria-hidden="true" /></button>
      <button type="button" class="rail-profile"
              :class="{ 'rail-link-active': workspaceView === 'profile' }"
              data-tooltip="Profile" :aria-current="workspaceView === 'profile' ? 'page' : undefined"
              :aria-label="account?.name ? `Profile: ${account.name}` : 'Guest profile'"
              @click="navigateWorkspace('profile')">
        <CircleUserRound v-if="!account" :size="19" />
        <span v-else>{{ (account.name || 'A').slice(0, 1).toUpperCase() }}</span>
      </button>
    </nav>

    <!-- ================================== -->
    <!-- SIDEBAR -->
    <!-- ================================== -->

    <button v-if="sidebarOpen" type="button" class="absolute inset-0 z-10 bg-black/40 md:hidden"
            tabindex="-1" aria-hidden="true" @click="closeMobileSidebar"></button>

    <aside id="devassist-sidebar" v-show="sidebarOpen" class="workspace-sidebar"
           :style="isDesktop ? { width: `${sidebarWidth}px` } : undefined"
           :aria-label="workspaceView === 'chat' ? 'Chat sidebar' : 'Workspace navigation sidebar'">
      <div v-if="sidebarOpen && isDesktop" class="workspace-resize-handle workspace-resize-left" role="separator"
           aria-label="Resize navigation sidebar" aria-orientation="vertical" tabindex="0"
           @pointerdown="startPanelResize($event, 'sidebar')"
           @keydown="adjustPanelWidth($event, 'sidebar')"></div>

      <div class="sidebar-heading">
        <button ref="mobileSidebarClose" type="button" class="action-button mobile-sidebar-close" title="Close sidebar" aria-label="Close sidebar"
                @click="closeMobileSidebar"><X :size="19" /></button>
        <button ref="desktopSidebarClose" type="button" class="action-button desktop-sidebar-close"
                aria-label="Collapse chat sidebar" title="Collapse chat sidebar" @click="toggleSidebar">
          <PanelLeft :size="18" />
        </button>

      </div>

      <!-- NEW CHAT -->

      <button
        v-if="workspaceView === 'chat'"
        type="button"
        @click="newChat(); closeMobileSidebar()"
        :disabled="generating"
        class="new-chat-button"
      >
        <span class="new-chat-icon"><Plus :size="16" aria-hidden="true" /></span>
        <span>New Chat</span>
      </button>

      <button v-if="workspaceView === 'chat'" type="button" class="history-search-trigger"
              @click="searchInput?.focus()"><Search :size="16" /> Search chats</button>

      <section class="sidebar-projects" aria-label="Projects">
        <div class="sidebar-section-heading">
          <h2><Folder :size="14" /> Projects</h2>
          <button type="button" class="action-button" aria-label="Create project" title="Create project"
                  @click="showProjectForm = !showProjectForm; projectNameDraft = ''"><FolderPlus :size="16" /></button>
        </div>
        <form v-if="showProjectForm" class="project-create-form" @submit.prevent="createProject">
          <input v-model="projectNameDraft" type="text" maxlength="80" aria-label="New project name"
                 placeholder="Project name" />
          <button type="submit" class="primary-button" :disabled="projectBusy || !projectNameDraft.trim()">Create</button>
          <p v-if="workspaceId === 'guest'" class="project-help">Sign in to create account-scoped projects.</p>
        </form>
        <button type="button" class="project-all-button" :class="{ 'project-row-active': !selectedProjectId }"
                @click="chooseProject(null)"><Folder :size="15" /><span>All chats</span></button>
        <div v-for="project in projects" :key="project.id" class="project-row"
             :class="{ 'project-row-active': selectedProjectId === project.id }">
          <button type="button" class="project-row-open" :title="project.name" @click="chooseProject(project.id)">
            <Folder :size="15" /><span>{{ project.name }}</span>
          </button>
          <div class="project-row-actions">
            <button type="button" class="action-button" :aria-label="`Rename project ${project.name}`" title="Rename project"
                    @click="renamingProjectId = project.id; renamingProjectName = project.name"><Pencil :size="13" /></button>
            <button type="button" class="action-button" :aria-label="`Delete project ${project.name}`" title="Delete project"
                    :disabled="projectBusy" @click="deleteProject(project)"><Trash2 :size="13" /></button>
          </div>
          <form v-if="renamingProjectId === project.id" class="project-rename-form"
                @submit.prevent="saveProjectRename(project)">
            <input v-model="renamingProjectName" type="text" maxlength="80" :aria-label="`Rename ${project.name}`" />
            <button type="submit" class="primary-button" :disabled="projectBusy || !renamingProjectName.trim()">Save</button>
          </form>
        </div>
        <p v-if="projectError" class="sidebar-account-error" role="alert">{{ projectError }}</p>
        <details v-if="selectedProject" class="project-preferences">
          <summary>Project AI preferences</summary>
          <label>
            <span>Response length</span>
            <select :value="selectedProject.preferences.response_length || preferences.response_length"
                    :disabled="projectBusy" @change="saveProjectPreference('response_length', $event.target.value)">
              <option value="short">Short</option>
              <option value="standard">Standard</option>
              <option value="long">Detailed</option>
            </select>
          </label>
          <label class="project-rag-setting">
            <input type="checkbox" :checked="selectedProject.preferences.rag ?? preferences.rag"
                   :disabled="projectBusy" @change="saveProjectPreference('rag', $event.target.checked)" />
            <span>Use project documents</span>
          </label>
        </details>
      </section>

      <template v-if="workspaceView === 'chat'">

      <!-- SEARCH AND CHAT HISTORY -->

      <div class="history-search">
        <Search :size="16" class="shrink-0" aria-hidden="true" />
        <input ref="searchInput" v-model="searchQuery" type="text" aria-label="Search chat history"
               placeholder="Search chats…" class="min-w-0 flex-1 py-2 text-sm outline-none"
               @keydown.esc.stop="clearSearch" />
        <button v-if="searchQuery" type="button" class="action-button" title="Clear search" aria-label="Clear search"
                @click="clearSearch"><X :size="15" /></button>
      </div>

      <section class="history-list" aria-label="Chat history">

        <p v-if="!filteredChats.length" role="status" class="history-empty">
          No conversations match your search.
        </p>

        <section v-for="[group, entries] in chatGroups" :key="group" class="history-group">
          <h2>{{ group }}</h2>
          <article v-for="chat in entries" :key="chat.id" class="history-card"
                   :class="{ 'history-card-active': activeChatId === chat.id }">

            <button
              @click="selectChat(chat.id)"
              :disabled="generating"
              :title="`${chat.title} — ${chatPreview(chat)}`"
              :aria-label="chat.title"
              :aria-current="activeChatId === chat.id ? 'true' : undefined"
              class="history-card-open"
            >
              <span class="history-card-icon"><MessageSquare :size="13" aria-hidden="true" /></span>
              <span class="min-w-0">
                <span class="block truncate font-semibold">{{ chat.title }}</span>
              </span>
            </button>
            <details class="history-card-menu">
              <summary :aria-label="`Conversation actions for ${chat.title}`" title="Conversation actions">
                <Ellipsis :size="17" />
              </summary>
              <div role="menu" :aria-label="`Actions for ${chat.title}`">
                <button type="button" role="menuitem" :disabled="generating" @click="renameFromContextMenu($event, chat)">
                  <Pencil :size="14" /> Rename
                </button>
                <button type="button" role="menuitem" :disabled="generating" @click="deleteFromContextMenu($event, chat.id)">
                  <Trash2 :size="14" /> Delete
                </button>
              </div>
            </details>
          </article>
        </section>

      </section>

      <!-- ================================== -->
      <!-- DOCUMENT UPLOAD -->
      <!-- ================================== -->

      </template>
      <template v-else-if="workspaceView === 'space' || workspaceView === 'knowledge'">
        <button type="button" class="sidebar-space-link sidebar-space-current"
                @click="workspaceView === 'knowledge' ? documentLibrary?.showAll() : navigateWorkspace('knowledge')">
          <FileStack :size="16" /><span>{{ workspaceView === 'knowledge' ? 'All documents' : 'Knowledge Library' }}</span>
          <span v-if="workspaceView === 'knowledge'" class="sidebar-file-count">{{ documentLibrary?.documentCount ?? 0 }}</span>
        </button>
        <button type="button" class="sidebar-space-link" @click="openChatWorkspace">
          <House :size="16" /><span>Back to chat</span>
        </button>
        <div class="space-sidebar-summary">
          <h2 class="history-label">Library</h2>
          <p>Local files indexed for retrieval in your conversations.</p>
          <p>{{ documentLibrary?.chunkCount ?? 0 }} indexed chunks</p>
        </div>
      </template>
      <template v-else>
        <div class="sidebar-quicklinks">
          <button type="button" class="sidebar-space-link" @click="navigateWorkspace('chat')"><House :size="16" />Home</button>
          <button type="button" class="sidebar-space-link" @click="navigateWorkspace('space')"><FileStack :size="16" />Files</button>
          <button type="button" class="sidebar-space-link" @click="navigateWorkspace('downloads')"><Download :size="16" />Downloads</button>
        </div>
      </template>

      <div ref="sidebarAccountMenu" class="sidebar-profile-area">
        <button
          ref="sidebarAccountTrigger"
          type="button"
          class="sidebar-profile-trigger"
          :aria-label="`${account?.name || 'Guest'} account menu`"
          aria-haspopup="true"
          aria-controls="sidebar-account-menu"
          :aria-expanded="sidebarAccountMenuOpen"
          @click="toggleSidebarAccountMenu"
        >
          <span class="sidebar-profile-avatar" aria-hidden="true">
            {{ account?.name ? account.name.trim().slice(0, 1).toUpperCase() : 'G' }}
          </span>
          <span class="sidebar-profile-name">{{ account?.name || 'Guest' }}</span>
        </button>
        <div
          v-if="sidebarAccountMenuOpen"
          id="sidebar-account-menu"
          class="sidebar-profile-popover"
          aria-label="Account menu"
        >
          <button
            type="button"
            aria-haspopup="true"
            :aria-expanded="sidebarAppearanceOpen"
            @click="sidebarAppearanceOpen = !sidebarAppearanceOpen"
          >
            <component :is="theme === 'dark' ? Moon : Sun" :size="16" aria-hidden="true" />
            <span>Appearance</span>
            <small>{{ theme === 'dark' ? 'Dark' : 'Light' }}</small>
            <ChevronRight :size="14" aria-hidden="true" />
          </button>
          <div v-if="sidebarAppearanceOpen" class="sidebar-appearance-options" aria-label="Appearance">
            <button type="button" :aria-pressed="theme === 'light'" @click="chooseSidebarAppearance('light')">
              <Sun :size="15" aria-hidden="true" /> Light
            </button>
            <button type="button" :aria-pressed="theme === 'dark'" @click="chooseSidebarAppearance('dark')">
              <Moon :size="15" aria-hidden="true" /> Dark
            </button>
          </div>
          <div class="sidebar-profile-divider" aria-hidden="true"></div>
          <button v-if="account" type="button" :disabled="accountBusy" @click="emit('sign-out')">
            <LogOut :size="16" aria-hidden="true" /> <span>Sign out</span>
          </button>
          <button v-else type="button" @click="emit('sign-in')">
            <CircleUserRound :size="16" aria-hidden="true" /> <span>Sign in</span>
          </button>
          <p v-if="accountError" class="sidebar-account-error" role="alert">{{ accountError }}</p>
        </div>
      </div>

    </aside>

    <!-- ================================== -->
    <!-- MAIN CHAT AREA -->
    <!-- ================================== -->

    <main v-show="workspaceView === 'chat'" class="workspace-main chat-workspace"
          :class="{ 'workspace-new-chat': !messages.length }" :inert="sidebarOpen && !isDesktop">

      <!-- HEADER -->

      <header class="workspace-header">

        <button v-show="!sidebarOpen" ref="sidebarToggle" type="button" class="action-button shrink-0"
                :data-tooltip="sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'"
                :aria-label="sidebarOpen ? 'Collapse sidebar' : 'Open sidebar'"
                aria-controls="devassist-sidebar" :aria-expanded="sidebarOpen" @click="toggleSidebar">
          <PanelLeft :size="19" />
        </button>
        <button v-if="!sidebarOpen" type="button" class="action-button" title="New conversation" aria-label="New conversation"
                :disabled="generating" @click="newChat()"><Plus :size="19" /></button>

        <div class="header-title">
          <div class="model-pill" aria-label="Current AI model">
            <span class="model-mark"><Sparkles :size="13" aria-hidden="true" /></span>
            <span>{{ preferences.model || 'MindBridge AI' }}</span>
          </div>
          <h2 v-show="messages.length" ref="chatHeading" tabindex="-1" :title="activeChat?.title">{{ activeChat?.title || 'MindBridge AI' }}</h2>
        </div>

        <div class="header-actions">
          <div class="header-utilities" role="group" aria-label="Workspace tools">
            <button type="button" class="action-button" title="Show document library"
                    aria-label="Show document library" @click="openDocumentLibrary"><FileStack :size="16" /></button>
            <button type="button" class="action-button" :aria-label="rightPanelOpen ? 'Close document workspace' : 'Open document workspace'"
                    :title="rightPanelOpen ? 'Close document workspace' : 'Open document workspace'"
                    @click="rightPanelOpen = !rightPanelOpen"><PanelRight :size="16" /></button>
            <button type="button" class="action-button" :data-tooltip="`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`"
                    :aria-label="`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`"
                    @click="setTheme(theme === 'dark' ? 'light' : 'dark')">
              <Sun v-if="theme === 'dark'" :size="16" />
              <Moon v-else :size="16" />
            </button>
          </div>

          <button v-if="sidebarOpen" type="button" class="header-new-chat" :disabled="generating" @click="newChat()">
            <Plus :size="15" /><span>New chat</span>
          </button>

          <ChoiceMenu v-if="activeChat" class="header-export" label="Export conversation" text="Export"
                      align="end" :options="exportOptions" @choose="exportConversation">
            <template #icon><Download :size="14" class="choice-leading-icon" aria-hidden="true" /></template>
          </ChoiceMenu>
          <div class="header-status" role="group" aria-label="Chat status">
            <span :data-enabled="effectiveRag"><i aria-hidden="true"></i> RAG {{ effectiveRag ? 'on' : 'off' }}</span>
            <span :data-enabled="preferences.memory_turns > 0"><i aria-hidden="true"></i> Memory {{ preferences.memory_turns ? 'on' : 'off' }}</span>
          </div>

        </div>

      </header>

      <div class="workspace-content">
      <!-- ================================== -->
      <!-- CHAT MESSAGES -->
      <!-- ================================== -->

      <div
        ref="chatArea"
        @scroll="trackScroll"
        class="conversation-scroll flex-1 overflow-y-auto"
      >

        <!-- WELCOME SCREEN -->

        <div
          v-if="messages.length === 0"
          class="workspace-welcome"
        >
          <div class="welcome-orb" aria-hidden="true"></div>
          <h1>Welcome to MindBridge AI.<br /><span>What are we building today?</span></h1>
        </div>

        <!-- MESSAGE HISTORY -->

        <div class="conversation-thread">

          <div
            v-for="(message, index) in messages"
            :key="`${activeChatId}-${index}`"
            class="message-row"
            :class="{ 'message-row-user': message.role === 'user' }"
          >

            <!-- AVATAR -->

            <div
              class="message-avatar"
              :class="message.role === 'user' ? 'avatar-user' : 'avatar-assistant'"
            >

              <User
                v-if="message.role === 'user'"
                :size="20"
              />

              <Bot v-else :size="20" />

            </div>

            <!-- MESSAGE CONTENT -->

            <div class="message-body">

              <p class="mb-2 font-semibold">

                {{ message.role === 'user'
                  ? 'You'
                  : 'MindBridge AI'
                }}
                <time v-if="message.createdAt" :datetime="creationDate(message.createdAt)"
                      class="ml-2 text-xs font-normal text-gray-400">
                  {{ formatMessageTime(message.createdAt) }}
                </time>

              </p>

              <!-- USER MESSAGE -->

              <div
                v-if="message.role === 'user'"
                class="user-bubble"
              >

                {{ message.content }}

              </div>

              <div
                v-if="message.attachments?.length"
                class="message-attachment-list"
                aria-label="Attached documents"
              >
                <button
                  type="button"
                  v-for="file in message.attachments"
                  :key="file.documentId || file.id"
                  class="attachment-card attachment-card-clickable"
                  :disabled="!file.documentId"
                  :aria-label="`Open attachment ${file.name}`"
                  @click="openWorkspaceDocument({ id: file.documentId, filename: file.name })"
                >
                  <div class="attachment-icon" :data-type="file.type">
                    <FileStack :size="21" />
                  </div>
                  <div class="attachment-info">
                    <strong :title="file.name">{{ file.name }}</strong>
                    <small>{{ file.type }} · {{ formatFileSize(file.size) }}</small>
                    <span class="attachment-status" :data-state="file.status" role="status">
                      {{ attachmentStatus(file) }}
                    </span>
                  </div>
                </button>
              </div>

              <!-- AI RESPONSE -->

              <ChatMarkdown
                v-else-if="message.role === 'assistant' && message.content"
                :content="message.content"
                :pending="message.pending"
                :sources="message.sources"
                @open-document="openWorkspaceDocument($event, $event.page)"
                @notice="notify"
                @copy-fallback="showCopyFallback"
              />

              <!-- LOADING INDICATOR -->

              <div
                v-else-if="message.pending"
                class="flex items-center
                       gap-2 text-gray-400"
              >

                <LoaderCircle
                  :size="18"
                  class="animate-spin"
                />

                Generating response...

              </div>

              <!-- STREAMING INDICATOR -->

              <div
                v-if="message.pending && message.content"
                class="mt-3 flex items-center
                       gap-2 text-xs text-gray-500"
              >

                <LoaderCircle
                  :size="14"
                  class="animate-spin"
                />

                Generating...

              </div>

              <!-- STOPPED RESPONSE -->

              <p
                v-if="message.stopped"
                class="mt-2 text-xs text-yellow-400"
              >

                Generation stopped.

              </p>

              <!-- FAILED RESPONSE -->

              <p
                v-if="message.failed"
                class="mt-2 text-xs text-red-400"
              >

                Response incomplete or failed.

              </p>

              <ResponseDetails
                v-if="!message.pending && (message.model || message.usage || message.sources?.length)"
                :model="message.model" :usage="message.usage"
                :sources="message.sources"
                @open-document="openWorkspaceDocument($event, $event.page)"
              />
              <div v-if="message.role === 'assistant' && !message.pending" class="response-artifact-actions">
                <button v-if="codeArtifactDetails(message)" type="button" @click="openGeneratedCode(message)">
                  <Code2 :size="14" /> Open code in workspace
                </button>
                <button v-if="canCreateWritingArtifact(index)" type="button" @click="openGeneratedWriting(message)">
                  <FileText :size="14" /> Open writing in workspace
                </button>
              </div>

              <!-- ================================== -->
              <!-- MESSAGE ACTION BUTTONS -->
              <!-- ================================== -->

              <div class="mt-2 flex flex-wrap items-center gap-1">

                <!-- COPY MESSAGE -->

                <button
                  v-if="message.content && !message.pending"
                  @click="copyResponse(message.content, index, $event)"
                  class="action-button"
                  :title="isCopied(index)
                    ? 'Copied!'
                    : 'Copy message'"
                  aria-label="Copy message"
                >

                  <Check
                    v-if="isCopied(index)"
                    :size="17"
                    class="text-green-400"
                  />

                  <Copy v-else :size="17" />

                </button>

                <!-- EDIT USER MESSAGE -->

                <button
                  v-if="message.role === 'user'"
                  @click="editMessage(index)"
                  :disabled="generating"
                  class="action-button"
                  data-tooltip="Edit message"
                  aria-label="Edit message"
                >

                  <Pencil :size="17" />

                </button>

                <!-- REGENERATE AI RESPONSE -->

                <button
                  v-if="
                    message.role === 'assistant' &&
                    !message.pending
                  "
                  @click="regenerateResponse(index)"
                  :disabled="generating"
                  class="action-button"
                  :data-tooltip="message.failed ? 'Retry response' : 'Regenerate response'"
                  :aria-label="message.failed ? 'Retry response' : 'Regenerate response'"
                >

                  <RefreshCw :size="17" />

                </button>

                <div v-if="message.versions?.length" class="flex items-center gap-1 text-xs text-gray-400">
                  <button type="button" class="action-button" title="Previous answer version" aria-label="Previous answer version"
                          :disabled="generating || !message.versionIndex" @click="changeAnswerVersion(index, -1)">
                    <ChevronLeft :size="16" />
                  </button>
                  <span aria-live="polite">{{ message.versionIndex + 1 }} / {{ message.versions.length + 1 }}</span>
                  <button type="button" class="action-button" title="Next answer version" aria-label="Next answer version"
                          :disabled="generating || message.versionIndex === message.versions.length" @click="changeAnswerVersion(index, 1)">
                    <ChevronRight :size="16" />
                  </button>
                </div>

                <!-- COPY SUCCESS LABEL -->

                <span
                  v-if="isCopied(index)"
                  class="text-xs text-green-400"
                >

                  Copied!

                </span>

              </div>

            </div>

          </div>

        </div>

      </div>

      <!-- ================================== -->
      <!-- ERROR MESSAGE -->
      <!-- ================================== -->

      <div
        v-if="error"
        class="mx-6 mb-2 flex items-center
               gap-2 rounded-lg border
               border-red-900 bg-red-950/40
               p-3 text-sm text-red-300"
      >

        <AlertCircle
          :size="18"
          class="shrink-0"
        />

        {{ error }}

        <button
          class="ml-auto"
          @click="error = ''"
        >
          Dismiss
        </button>

      </div>

      <!-- ================================== -->
      <!-- MESSAGE INPUT -->
      <!-- ================================== -->

      <div class="composer-region">
        <button v-if="showScrollButton" type="button" class="scroll-latest"
                title="Scroll to bottom" aria-label="Scroll to bottom" @click="scrollToBottom">
          <ArrowDown :size="18" />
        </button>

        <div class="composer-inner">
          <div v-if="!messages.length" class="prompt-grid" aria-label="Suggested programming questions">
            <button v-for="{ label, icon } in suggestions" :key="label" type="button"
                    class="prompt-card" @click="question = label; sendMessage()">
              <component :is="icon" :size="16" aria-hidden="true" />
              <span>{{ label }}</span>
            </button>
          </div>
          <div v-if="!attachedFiles.length && activeDocumentContextIds.length" class="composer-document-context" role="status">
            <span>Using {{ activeDocumentContextIds.length }} document{{ activeDocumentContextIds.length === 1 ? '' : 's' }} from earlier in this chat.</span>
            <button type="button" @click="clearDocumentContext">Stop using them</button>
          </div>
          <p v-if="documentLibrary?.progress" class="composer-upload-status" role="status">{{ documentLibrary.progress }}</p>
          <button v-else-if="documentLibrary?.errorCount" type="button" class="composer-upload-status" @click="openDocumentLibrary">
            View document errors ({{ documentLibrary.errorCount }})
          </button>
          <div class="composer-frame">

            <input
              ref="attachmentPicker"
              type="file"
              accept=".pdf,.txt,.md"
              multiple
              hidden
              @change="onAttachmentChange"
            />

            <div
              v-if="attachedFiles.length"
              class="attachment-list"
              aria-label="Selected documents"
            >
              <div
                v-for="file in attachedFiles"
                :key="file.id"
                class="attachment-card"
              >
                <div
                  class="attachment-icon"
                  :data-type="file.type"
                >
                  <FileStack :size="21" />
                </div>

                <div class="attachment-info">
                  <strong :title="file.name">
                    {{ file.name }}
                  </strong>

                  <small>
                    {{ file.type }} ·
                    {{ formatFileSize(file.size) }}
                  </small>

                  <span class="attachment-status" :data-state="file.status" role="status">
                    <LoaderCircle
                      v-if="file.status === 'uploading' || file.status === 'indexing'"
                      :size="12"
                      class="animate-spin"
                      aria-hidden="true"
                    />
                    {{ attachmentStatus(file) }}
                  </span>
                </div>

                <button
                  type="button"
                  class="attachment-remove"
                  title="Hide attachment preview"
                  :aria-label="`Hide ${file.name} preview`"
                  @click="removeAttachment(file.id)"
                >
                  <X :size="15" />
                </button>

              </div>
            </div>

            <div class="composer-input">
              <Sparkles :size="17" aria-hidden="true" />
              <textarea ref="composer" v-model="question" @keydown="handleKeydown" aria-label="Programming question"
                        placeholder="Ask a programming question or paste a code snippet…"
                        rows="1" maxlength="12000"></textarea>
            </div>
            <div class="composer-toolbar">
              <button type="button" class="composer-chip composer-attach" title="Attach a document"
                      aria-label="Attach a document" :disabled="generating" @click="attachmentPicker?.click()"><Paperclip :size="16" /></button>
                  <ChoiceMenu class="composer-length" label="Response length" placement="above"
                              :options="responseLengthOptions" :selected="effectiveResponseLength"
                              @choose="changeResponseLength" />
                  <button type="button" class="composer-chip" :aria-pressed="effectiveRag"
                          @click="toggleDocumentRetrieval">
                <Library :size="15" /> <span>Use documents</span>
              </button>
              <button v-if="generating" type="button" class="send-control stop-control" title="Stop generation"
                      aria-label="Stop generation" @click="stopGeneration"><Square :size="16" fill="currentColor" /></button>
              <button v-else type="button" class="send-control" title="Send message" aria-label="Send message"
                      :disabled="!question.trim()" @click="sendMessage"><ArrowUp :size="21" /></button>
            </div>
          </div>
          <div class="composer-footnote">
            <span>Enter to send · Shift + Enter for new line</span>
             <span>MindBridge AI is designed exclusively for programming assistance.</span>
          </div>
        </div>

      </div>
      </div>

    </main>

    <main v-show="workspaceView === 'space'" class="workspace-main space-workspace" :inert="sidebarOpen && !isDesktop">
      <header class="workspace-header space-header">
        <button v-show="!sidebarOpen" ref="spaceSidebarToggle" type="button" class="action-button"
                aria-label="Open Space sidebar" title="Open sidebar" aria-controls="devassist-sidebar"
                :aria-expanded="sidebarOpen" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Space</h2></div>
        <button type="button" class="action-button" aria-label="Back to chat" title="Back to chat"
                @click="openChatWorkspace"><MessageSquare :size="19" /></button>
        <button type="button" class="action-button" :aria-label="rightPanelOpen ? 'Close document workspace' : 'Open document workspace'"
                :title="rightPanelOpen ? 'Close document workspace' : 'Open document workspace'"
                @click="rightPanelOpen = !rightPanelOpen"><PanelRight :size="16" /></button>
      </header>
      <div class="space-content space-content-rich">
        <SpaceView :workspace-id="workspaceId" :project-id="selectedProjectId"
                   @open-document="openWorkspaceDocument($event)"
                   @open-artifact="openWorkspaceArtifact"
                   @notice="notify"
                   @projects-updated="loadProjects"
                   @project-select="selectSpaceProject" />
      </div>
    </main>

    <main v-show="workspaceView === 'knowledge'" class="workspace-main space-workspace" :inert="sidebarOpen && !isDesktop">
      <header class="workspace-header space-header">
        <button v-show="!sidebarOpen" ref="spaceSidebarToggle" type="button" class="action-button"
                aria-label="Open Knowledge Library sidebar" title="Open sidebar" aria-controls="devassist-sidebar"
                :aria-expanded="sidebarOpen" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Knowledge Library</h2></div>
        <button type="button" class="action-button" aria-label="Back to chat" title="Back to chat"
                @click="openChatWorkspace"><MessageSquare :size="19" /></button>
      </header>
      <div class="space-content">
        <DocumentLibrary ref="documentLibrary" :workspace-id="workspaceId" :project-id="selectedProjectId"
                         @open-document="openWorkspaceDocument($event)" />
      </div>
    </main>

    <main v-show="workspaceView === 'tasks'" class="workspace-main navigation-workspace">
      <header class="workspace-header">
        <button v-show="!sidebarOpen" ref="spaceSidebarToggle" type="button" class="action-button"
                aria-label="Open secondary sidebar" title="Open sidebar" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Tasks</h2></div>
      </header>
      <TasksView :workspace-id="workspaceId" :project-id="selectedProjectId" :project-name="selectedProject?.name || ''"
                 @notice="notify" />
    </main>

    <main v-show="workspaceView === 'downloads'" class="workspace-main navigation-workspace">
      <header class="workspace-header">
        <button v-show="!sidebarOpen" type="button" class="action-button" aria-label="Open secondary sidebar"
                title="Open sidebar" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Downloads</h2></div>
      </header>
      <DownloadsView :workspace-id="workspaceId" :project-id="selectedProjectId" />
    </main>

    <main v-show="workspaceView === 'tools'" class="workspace-main navigation-workspace">
      <header class="workspace-header">
        <button v-show="!sidebarOpen" type="button" class="action-button" aria-label="Open secondary sidebar"
                title="Open sidebar" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Tools</h2></div>
      </header>
      <section class="tools-view">
        <p class="workspace-eyebrow">MIND BRIDGE AI WORKSPACE</p>
        <h1>Tools</h1>
        <p>Create code and writing artifacts or open a document workspace.</p>
        <div class="tools-grid">
          <button type="button" @click="createWorkspaceArtifact('code')"><Code2 :size="19" /><span><strong>Code editor</strong><small>Create and edit source artifacts without executing them</small></span></button>
          <button type="button" @click="createWorkspaceArtifact('writing')"><FileText :size="19" /><span><strong>Writing workspace</strong><small>Draft, revise and export written artifacts</small></span></button>
          <button type="button" @click="rightPanelOpen = true"><PanelRight :size="19" /><span><strong>Document workspace</strong><small>Open a document preview or saved artifact</small></span></button>
        </div>
      </section>
    </main>

    <main v-show="workspaceView === 'profile'" class="workspace-main navigation-workspace">
      <header class="workspace-header">
        <button v-show="!sidebarOpen" type="button" class="action-button" aria-label="Open secondary sidebar"
                title="Open sidebar" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Profile</h2></div>
      </header>
      <ProfileView :account="account" :workspace-id="workspaceId"
                   @sign-in="emit('sign-in')" @notice="notify"
                   @account-updated="emit('account-updated', $event)" />
    </main>

    <main v-show="workspaceView === 'settings'" class="workspace-main navigation-workspace">
      <header class="workspace-header">
        <button v-show="!sidebarOpen" type="button" class="action-button" aria-label="Open secondary sidebar"
                title="Open sidebar" @click="toggleSidebar"><PanelLeft :size="19" /></button>
        <div class="header-title"><h2>Settings</h2></div>
      </header>
      <SettingsView :account="account" :workspace-id="workspaceId" :preferences="preferences"
                    :theme="theme" :chats="chats"
                    :sync-notice="preferenceSyncNotice"
                    @save-preferences="changePreferences" @set-theme="setTheme"
                    @profile="navigateWorkspace('profile')" @notice="notify" />
    </main>

    <div v-if="rightPanelOpen && isDesktop" class="workspace-resize-handle workspace-resize-right" role="separator"
         aria-label="Resize document workspace" aria-orientation="vertical" tabindex="0"
         @pointerdown="startPanelResize($event, 'right')" @keydown="adjustPanelWidth($event, 'right')"></div>
    <WorkspacePanel v-show="rightPanelOpen" ref="workspacePanel" class="workspace-right-panel"
                    :style="isDesktop ? { width: `${rightPanelWidth}px` } : undefined"
                    :workspace-id="workspaceId" :project-id="selectedProjectId"
                    :project-name="selectedProject?.name || ''" :theme="theme"
                    @close="rightPanelOpen = false" @ask-ai="askAboutSelectedContent"
                    @notice="notify" @open-files="navigateWorkspace('space')" />

  </div>

  <ClipboardFallback ref="clipboardFallback" />

  <!-- ================================== -->
  <!-- CUSTOM DIALOG SYSTEM -->
  <!-- ================================== -->

  <Teleport to="body">

    <dialog
      v-if="dialogType"
      ref="chatDialog"
      class="devassist-dialog m-auto max-h-[95dvh] w-[calc(100%-2rem)] rounded-2xl"
      :class="dialogType === 'edit' ? 'max-w-2xl' : 'max-w-md'"
      :aria-label="dialogTitle"
      @click.self="closeDialog"
      @cancel.prevent="closeDialog"
    >

      <div
        ref="dialogPanel"
        tabindex="-1"
        class="p-6 outline-none"
      >

        <!-- DIALOG HEADER -->

        <div class="mb-5 flex items-center
                    justify-between gap-3">

          <div class="flex items-center gap-3">

            <Trash2
              v-if="dialogType === 'delete'"
              :size="23"
              class="text-red-400"
            />

            <RefreshCw
              v-else-if="dialogType === 'regenerate'"
              :size="23"
              class="text-blue-400"
            />

            <Pencil
              v-else
              :size="23"
              class="text-blue-400"
            />

            <h2 class="text-xl font-bold">
              {{ dialogTitle }}
            </h2>

          </div>

          <button
            @click="closeDialog"
            aria-label="Close dialog"
            class="action-button"
          >
            <X :size="20" />
          </button>

        </div>

        <!-- ================================== -->
        <!-- RENAME DIALOG -->
        <!-- ================================== -->

        <template v-if="dialogType === 'rename'">

          <p class="mb-4 text-sm text-gray-400">

            Enter a new name for this conversation.

          </p>

          <input
            ref="dialogInput"
            v-model="dialogText"
            @keydown.enter.prevent="saveRename"
            type="text"
            maxlength="100"
            placeholder="Enter conversation name"
            aria-label="Conversation name"
            class="dialog-input"
          />

          <p class="mt-2 text-right
                    text-xs text-gray-500">

            {{ dialogText.length }}/100

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="saveRename"
              :disabled="!dialogText.trim()"
              class="primary-button"
            >
              Save Changes
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- DELETE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'delete'">

          <p class="text-sm text-gray-300">

            Are you sure you want to delete

            <strong class="break-words text-white">

              "{{ targetChat?.title }}"

            </strong>?

          </p>

          <p class="mt-3 text-sm text-gray-400">

            This action cannot be undone.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="confirmDelete"
              class="danger-button"
            >
              Delete Chat
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- EDIT MESSAGE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'edit'">

          <p class="mb-4 text-sm text-gray-400">

            Modify your question and generate
            a new AI response.

          </p>

          <textarea
            ref="dialogInput"
            v-model="dialogText"
            rows="8"
            aria-label="Edit message"
            class="dialog-input resize-y"
            placeholder="Edit your question..."
          ></textarea>

          <p class="mt-3 text-xs text-yellow-400">

            This starts a branch from the edited message. The original conversation is kept.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="saveEditedMessage"
              :disabled="!dialogText.trim()"
              class="primary-button"
            >
              Save & Generate
            </button>

          </div>

        </template>

        <!-- ================================== -->
        <!-- REGENERATE DIALOG -->
        <!-- ================================== -->

        <template v-else-if="dialogType === 'regenerate'">

          <p class="text-sm text-gray-300">

            Generate a new answer to this question?

          </p>

          <p class="mt-3 text-sm text-yellow-400">

            The new answer will be generated in a branch, keeping the original conversation and later messages.

          </p>

          <div class="dialog-buttons">

            <button
              @click="closeDialog"
              class="cancel-button"
            >
              Cancel
            </button>

            <button
              @click="confirmRegeneration"
              class="primary-button"
            >
              Regenerate
            </button>

          </div>

        </template>

      </div>

    </dialog>

    <Transition name="toast">
      <div v-if="toast" class="devassist-toast fixed bottom-5 right-5 z-50 flex max-w-[90vw] items-center gap-3 rounded-xl border p-3 shadow-lg"
           :role="toast.isError ? 'alert' : 'status'">
        <span>{{ toast.message }}</span>
        <button type="button" class="action-button" title="Dismiss notification" aria-label="Dismiss notification"
                @click="toast = null"><X :size="16" /></button>
      </div>
    </Transition>
  </Teleport>

</template>


<style>

/* ========================================== */
/* MARKDOWN STYLING */
/* ========================================== */

.markdown-content {
  line-height: 1.7;
  color: var(--app-fg);
  overflow-wrap: anywhere;
}

.markdown-content p {
  margin: 10px 0;
}

.markdown-content h1,
.markdown-content h2,
.markdown-content h3,
.markdown-content h4 {
  font-weight: 700;
  margin: 22px 0 12px;
  color: var(--app-fg);
}

.markdown-content h1 {
  font-size: 26px;
}

.markdown-content h2 {
  font-size: 22px;
}

.markdown-content h3 {
  font-size: 18px;
}

.markdown-content h4 {
  font-size: 16px;
}

.markdown-content ul {
  list-style: disc;
  padding-left: 26px;
}

.markdown-content ol {
  list-style: decimal;
  padding-left: 26px;
}

.markdown-content li {
  margin: 6px 0;
}

.markdown-content strong {
  color: var(--app-fg);
  font-weight: 700;
}

/* ========================================== */
/* CODE BLOCKS */
/* ========================================== */

.markdown-content pre {
  overflow-x: auto;
  padding: 18px 20px;
  background: #0d1117;
  line-height: 1.7;
}

.markdown-content pre code {
  background: transparent;
  padding: 0;
  font-size: 0.875rem;
  tab-size: 4;
}

.markdown-content :not(pre) > code {
  background: #262e38;
  padding: 3px 6px;
  border-radius: 4px;
  color: #93c5fd;
}

.code-container {
  overflow: hidden;
  margin: 18px 0;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: #0d1117;
}

.code-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  border-bottom: 1px solid #303744;
  background: #171717;
  padding: 7px 12px 7px 16px;
  color: #aab4c5;
  font-size: 0.75rem;
}

.code-header > span {
  overflow: hidden;
  color: #c7d0df;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-actions {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 5px;
}

.code-actions button {
  min-height: 29px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  padding: 4px 8px;
  color: #c4ccda;
  font-size: 0.72rem;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.code-actions button:hover:not(:disabled) {
  border-color: #3a4556;
  background: #2a3240;
  color: #fff;
}

.code-actions button:focus-visible {
  outline: 2px solid #c5c5c5;
  outline-offset: 2px;
}

.code-actions button:disabled {
  cursor: wait;
  opacity: 0.55;
}

@media (max-width: 560px) {
  .code-header {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .code-actions {
    justify-content: flex-start;
    width: 100%;
  }

  .markdown-content pre {
    padding: 14px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .code-actions button { transition: none; }
}

/* ========================================== */
/* MARKDOWN TABLES */
/* ========================================== */

.markdown-content table {
  width: 100%;
  min-width: 100%;
  table-layout: auto;
  border-collapse: collapse;
  margin: 0;
}

.markdown-table {
  max-width: 100%;
  min-width: 0;
  margin: 15px 0;
  overflow-x: auto;
  overscroll-behavior-x: contain;
  border-radius: 8px;
}

.markdown-content tbody tr:nth-child(even) {
  background: rgb(125 138 153 / 8%);
}

.markdown-content .katex-display {
  overflow-x: auto;
  overflow-y: hidden;
  padding: 4px 0;
}
.markdown-content th,
.markdown-content td {
  min-width: 120px;
  max-width: 32rem;
  border-bottom: 1px solid var(--app-border);
  padding: 10px 12px;
  text-align: left;
  vertical-align: top;
  overflow-wrap: anywhere;
  word-break: normal;
}

.markdown-content td code {
  white-space: pre-wrap;
  overflow-wrap: normal;
}

.markdown-content th {
  background: var(--app-control);
}

.document-citation {
  display: inline;
  padding: .13em .55em;
  border-radius: .7em;
  background: var(--app-control);
  color: var(--app-fg);
  font-size: .78em;
  overflow-wrap: anywhere;
}
.document-citation:hover { text-decoration: underline; }
.document-citation:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

.architecture-table table { border-collapse: separate; border-spacing: .35rem; }
.architecture-table :is(th, td) { border: 0; padding: .55rem .7rem; }
.architecture-table td:first-child { font-weight: 600; }
.architecture-table tbody tr { background: transparent; }
.architecture-table td:not(:first-child) {
  border-radius: .45rem;
  background: var(--app-control);
  box-shadow: inset 0 0 0 1px var(--app-border);
}

/* ========================================== */
/* LINKS AND BLOCKQUOTES */
/* ========================================== */

.markdown-content blockquote {
  border-left: 3px solid #3b82f6;
  padding-left: 15px;
  color: #9ca3af;
}

.markdown-content a {
  color: #60a5fa;
  text-decoration: underline;
}

.markdown-content hr {
  margin: 20px 0;
  border-color: #374151;
}

/* ========================================== */
/* MESSAGE ACTION BUTTONS */
/* ========================================== */

.action-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 6px;
  border-radius: 7px;
  color: #9ca3af;
  transition: background-color 0.2s,
              color 0.2s;
}

.action-button:hover:not(:disabled) {
  background: var(--app-control);
  color: var(--app-fg);
}

/* ========================================== */
/* CUSTOM DIALOGS */
/* ========================================== */

.dialog-input {
  width: 100%;
  padding: 12px;
  background: #0d1117;
  border: 1px solid #4b5563;
  border-radius: 8px;
  color: #ffffff;
  outline: none;
}

.dialog-input:focus {
  border-color: #3b82f6;
}

.dialog-buttons {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 24px;
}

.cancel-button {
  padding: 10px 16px;
  border: 1px solid #4b5563;
  border-radius: 8px;
}

.cancel-button:hover {
  background: #21262d;
}

.primary-button {
  padding: 10px 16px;
  background: #2563eb;
  border-radius: 8px;
  color: white;
}

.primary-button:hover:not(:disabled) {
  background: #1d4ed8;
}

.danger-button {
  padding: 10px 16px;
  background: #dc2626;
  border-radius: 8px;
  color: white;
}

.danger-button:hover {
  background: #b91c1c;
}

/* ========================================== */
/* SCROLLBAR */
/* ========================================== */

::-webkit-scrollbar {
  width: 7px;
  height: 7px;
}

::-webkit-scrollbar-thumb {
  background: #374151;
  border-radius: 10px;
}

::-webkit-scrollbar-thumb:hover {
  background: #4b5563;
}

/* ========================================== */
/* BUTTONS */
/* ========================================== */

button:not(:disabled) {
  cursor: pointer;
}

button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}


/* ==========================================
   DOCUMENT ATTACHMENTS
   ========================================== */

.attachment-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 9px;
  padding: 12px 14px 5px;
  max-height: 180px;
  overflow-y: auto;
}

.attachment-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px;
  min-width: 0;
  width: 255px;
  max-width: 100%;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-control);
  transition: background 150ms ease;
}

.attachment-card:hover {
  background: var(--hover);
}

.attachment-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 44px;
  flex-shrink: 0;
  background: var(--app-border);
  color: var(--app-fg);
  border-radius: 9px;
}

.attachment-info {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  gap: 3px;
}

.attachment-info strong {
  color: var(--app-fg);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.composer-document-context {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 2px 8px;
  color: var(--muted);
  font-size: 11px;
}

.composer-document-context button {
  flex: 0 0 auto;
  color: var(--app-fg);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.composer-document-context button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.attachment-info small {
  color: var(--muted);
  font-size: 11px;
  opacity: 0.75;
}

.attachment-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  font-weight: 500;
  opacity: 0.75;
  overflow-wrap: anywhere;
}

.attachment-status[data-state="ready"] {
  color: #15803d;
}

.attachment-status[data-state="failed"] {
  color: #b91c1c;
}

.message-attachment-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 100%;
  margin-top: 8px;
}

.attachment-remove {
  display: grid;
  place-items: center;
  align-self: flex-start;
  flex-shrink: 0;
  height: 23px;
  width: 23px;
  border-radius: 6px;
  opacity: 0.65;
}

.attachment-remove:hover {
  opacity: 1;
  background: var(--hover);
}

.attachment-remove:focus-visible {
  outline: 2px solid #9a9a9a;
}

[data-theme="dark"] .attachment-status[data-state="ready"] {
  color: #86efac;
}

[data-theme="dark"] .attachment-status[data-state="failed"] {
  color: #fca5a5;
}

@media (max-width: 560px) {
  .attachment-card {
    width: 100%;
  }

  .attachment-list {
    padding: 10px;
  }
}


</style>
