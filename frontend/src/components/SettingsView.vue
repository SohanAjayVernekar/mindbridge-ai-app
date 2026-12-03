<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import {
  Archive, Braces, CircleUserRound, Database, Download, Eye, KeyRound,
  LoaderCircle, LockKeyhole, Moon, Palette, Search, Settings2, Shield,
  SlidersHorizontal, Sun, UserRound, Zap,
} from 'lucide-vue-next'

const props = defineProps({
  account: { type: Object, default: null },
  workspaceId: { type: String, default: 'guest' },
  preferences: { type: Object, required: true },
  syncNotice: { type: String, default: '' },
  theme: { type: String, default: 'light' },
  chats: { type: Array, default: () => [] },
})
const emit = defineEmits(['save-preferences', 'set-theme', 'profile', 'export-data', 'notice'])
const categories = [
  { id: 'account', label: 'Account', description: 'Account identity and sign-in state', keywords: 'email display name username', icon: UserRound },
  { id: 'general', label: 'General', description: 'Default response behavior', keywords: 'answer length language', icon: Settings2 },
  { id: 'appearance', label: 'Appearance', description: 'Light and dark interface themes', keywords: 'theme color', icon: Palette },
  { id: 'models', label: 'AI Models', description: 'Groq model and response generation', keywords: 'temperature inference provider', icon: Zap },
  { id: 'personalization', label: 'Personalization', description: 'Profile biography, username, and showcase', keywords: 'public private profile projects', icon: CircleUserRound },
  { id: 'memory', label: 'Memory', description: 'Conversation history context', keywords: 'context turns history', icon: Archive },
  { id: 'usage', label: 'Usage', description: 'Recorded provider token totals', keywords: 'tokens daily weekly statistics', icon: Database },
  { id: 'security', label: 'Security', description: 'Password and authenticated access', keywords: 'change password sessions sign in', icon: Shield },
  { id: 'shortcuts', label: 'Keyboard shortcuts', description: 'Available keyboard controls', keywords: 'keys keyboard commands', icon: Braces },
  { id: 'archived', label: 'Archived chats', description: 'Conversation archive management', keywords: 'restore delete conversations', icon: Archive },
  { id: 'storage', label: 'Device storage', description: 'Browser workspace storage estimate', keywords: 'quota local browser', icon: Database },
  { id: 'data', label: 'Data controls', description: 'Export your workspace data', keywords: 'download export privacy', icon: Download },
  { id: 'rag', label: 'RAG configuration', description: 'Document retrieval and provider retry settings', keywords: 'filename filter retrieval documents', icon: SlidersHorizontal },
  { id: 'developer', label: 'Developer settings', description: 'Service status and implementation details', keywords: 'health backend api', icon: Braces },
]
const activeCategory = ref('account')
const search = ref('')
const saving = ref(false)
const loading = ref(false)
const error = ref('')
const profile = ref(null)
const projects = ref([])
const documents = ref([])
const models = ref([])
const defaultModel = ref('')
const modelWarning = ref('')
const preferencesDraft = ref({ ...props.preferences })
const currentPassword = ref('')
const newPassword = ref('')
const passwordBusy = ref(false)
const passwordMessage = ref('')
const storage = ref({ chatBytes: 0, quota: null, usage: null })
const health = ref(null)
const healthBusy = ref(false)
const responseLengths = [
  { value: 'short', label: 'Short', description: 'Concise answers' },
  { value: 'standard', label: 'Standard', description: 'Balanced explanations' },
  { value: 'long', label: 'Detailed', description: 'More context and examples' },
]
const filteredCategories = computed(() => {
  const term = search.value.trim().toLocaleLowerCase()
  return categories.filter(item =>
    !term || `${item.label} ${item.description} ${item.keywords}`.toLocaleLowerCase().includes(term),
  )
})
const active = computed(() => categories.find(item => item.id === activeCategory.value) || categories[0])
const selectedModel = computed(() =>
  models.value.find(model => model.id === (preferencesDraft.value.model || defaultModel.value)),
)
const canSetTemperature = computed(() => Boolean(selectedModel.value?.temperature))
const formatNumber = value => new Intl.NumberFormat().format(value || 0)
const formatBytes = value => {
  if (!Number.isFinite(value)) return 'Unavailable'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(path, {
      ...options,
      cache: 'no-store',
      headers: {
        'X-MindBridge-Workspace': props.workspaceId,
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...options.headers,
      },
    })
  } catch {
    throw new Error('Unable to connect to the settings service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Settings request failed (${response.status}).`)
  }
  return data
}

async function load() {
  preferencesDraft.value = { ...props.preferences }
  if (!props.account) {
    await loadStorage()
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [profileData, projectData, documentData] = await Promise.all([
      request('/profile'),
      request('/projects'),
      request('/documents'),
    ])
    profile.value = profileData
    projects.value = projectData.projects
    documents.value = documentData.documents
    try {
      const modelData = await request('/models')
      models.value = modelData.models
      defaultModel.value = modelData.default
      modelWarning.value = ''
    } catch (modelError) {
      models.value = []
      defaultModel.value = ''
      modelWarning.value = modelError.message
    }
  } catch (loadError) {
    error.value = loadError.message
  } finally {
    loading.value = false
    await loadStorage()
  }
}

async function loadStorage() {
  const chatBytes = new Blob([JSON.stringify(props.chats)]).size
  let quota = null
  let usage = null
  if (navigator.storage?.estimate) {
    try {
      const estimate = await navigator.storage.estimate()
      quota = estimate.quota ?? null
      usage = estimate.usage ?? null
    } catch {
      quota = null
      usage = null
    }
  }
  storage.value = { chatBytes, quota, usage }
}

function updatePreference(key, value) {
  preferencesDraft.value = { ...preferencesDraft.value, [key]: value }
}

async function savePreferences() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    const value = {
      ...preferencesDraft.value,
      temperature: canSetTemperature.value ? preferencesDraft.value.temperature : null,
      filename_filter: preferencesDraft.value.filename_filter || null,
    }
    emit('save-preferences', value)
  } finally {
    saving.value = false
  }
}

async function changePassword() {
  if (passwordBusy.value || !props.account) return
  passwordBusy.value = true
  passwordMessage.value = ''
  error.value = ''
  try {
    await request('/auth/password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword.value, new_password: newPassword.value }),
    })
    currentPassword.value = ''
    newPassword.value = ''
    passwordMessage.value = 'Password updated. Other active sessions have been signed out.'
  } catch (changeError) {
    error.value = changeError.message
  } finally {
    passwordBusy.value = false
  }
}

async function exportWorkspace() {
  if (!props.account) return
  saving.value = true
  error.value = ''
  try {
    const [profileData, projectData, documentData, artifactData] = await Promise.all([
      request('/profile'),
      request('/projects'),
      request('/documents'),
      request('/artifacts'),
    ])
    const artifactContents = await Promise.all(artifactData.artifacts.map(async artifact => {
      const data = await request(`/artifacts/${encodeURIComponent(artifact.id)}`)
      return { id: data.id, filename: data.filename, kind: data.kind, content: data.content }
    }))
    const payload = {
      exported_at: new Date().toISOString(),
      profile: {
        username: profileData.username,
        display_name: profileData.display_name,
        bio: profileData.bio,
        is_public: profileData.is_public,
      },
      projects: projectData.projects,
      preferences: props.preferences,
      documents: documentData.documents.map(({ id, filename, project_id, chunks, page_count }) =>
        ({ id, filename, project_id, chunks, page_count })),
      artifacts: artifactContents,
      chats: props.chats,
      note: 'Original uploaded files are listed by metadata and can be downloaded individually from Space.',
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
    const anchor = window.document.createElement('a')
    anchor.href = url
    anchor.download = 'mindbridge-workspace-export.json'
    anchor.click()
    URL.revokeObjectURL(url)
    emit('notice', 'Workspace export downloaded.')
  } catch (exportError) {
    error.value = exportError.message
  } finally {
    saving.value = false
  }
}

async function checkHealth() {
  healthBusy.value = true
  health.value = null
  error.value = ''
  try {
    health.value = await request('/health')
  } catch (healthError) {
    error.value = healthError.message
  } finally {
    healthBusy.value = false
  }
}

watch(() => props.preferences, value => {
  preferencesDraft.value = { ...value }
}, { deep: true })
watch(() => props.workspaceId, load)
onMounted(load)
</script>

<template>
  <section class="settings-workspace">
    <header class="settings-page-heading">
      <div><p>WORKSPACE PREFERENCES</p><h1>Settings</h1></div>
      <label class="settings-search"><Search :size="16" /><input v-model="search" type="search" aria-label="Search settings" placeholder="Search settings" /></label>
    </header>
    <p v-if="error" class="settings-error" role="alert">{{ error }}</p>
    <p v-if="syncNotice" class="settings-subtle" role="status">{{ syncNotice }}</p>
    <div class="settings-layout">
      <nav class="settings-categories" aria-label="Settings categories">
        <button v-for="category in filteredCategories" :key="category.id" type="button"
                :aria-current="activeCategory === category.id ? 'page' : undefined"
                :class="{ 'settings-category-active': activeCategory === category.id }"
                @click="activeCategory = category.id">
          <component :is="category.icon" :size="16" /><span>{{ category.label }}</span>
        </button>
        <p v-if="!filteredCategories.length" class="settings-no-results">No matching categories.</p>
      </nav>

      <main class="settings-panel">
        <div class="settings-panel-heading">
          <h2>{{ active.label }}</h2>
          <p>{{ active.description }}</p>
        </div>

        <section v-if="activeCategory === 'account'" class="settings-section">
          <template v-if="account">
            <div class="settings-account-row"><span>Display name</span><strong>{{ account.name }}</strong></div>
            <div class="settings-account-row"><span>Email</span><strong>{{ account.email }}</strong></div>
            <div class="settings-account-row"><span>Account ID</span><code>{{ account.id }}</code></div>
            <button type="button" class="settings-action" @click="emit('profile')">Edit profile details</button>
          </template>
          <div v-else class="settings-info-card"><LockKeyhole :size="18" /><span>Sign in to manage account settings.</span></div>
        </section>

        <section v-else-if="activeCategory === 'general'" class="settings-section">
          <label class="settings-field"><span>Default response length</span>
            <select :value="preferencesDraft.response_length" @change="updatePreference('response_length', $event.target.value)">
              <option v-for="option in responseLengths" :key="option.value" :value="option.value">{{ option.label }} — {{ option.description }}</option>
            </select>
          </label>
          <button type="button" class="settings-action" :disabled="saving" @click="savePreferences">Save general settings</button>
        </section>

        <section v-else-if="activeCategory === 'appearance'" class="settings-section">
          <p class="settings-copy">Choose the theme used across Chat, Space, Profile, and Settings.</p>
          <div class="settings-appearance">
            <button type="button" :aria-pressed="theme === 'light'" @click="emit('set-theme', 'light')"><Sun :size="18" /> Light</button>
            <button type="button" :aria-pressed="theme === 'dark'" @click="emit('set-theme', 'dark')"><Moon :size="18" /> Dark</button>
          </div>
        </section>

        <section v-else-if="activeCategory === 'models'" class="settings-section">
          <label class="settings-field"><span>Groq model</span>
            <select :value="preferencesDraft.model || ''" :disabled="loading"
                    @change="updatePreference('model', $event.target.value || null)">
              <option value="">Server default{{ defaultModel ? ` (${defaultModel})` : '' }}</option>
              <option v-for="model in models" :key="model.id" :value="model.id">{{ model.id }}</option>
            </select>
          </label>
          <p v-if="loading" class="settings-subtle" role="status">Checking provider model availability…</p>
          <p v-else-if="modelWarning" class="settings-subtle">{{ modelWarning }} The server default remains selected.</p>
          <label v-if="canSetTemperature" class="settings-field">
            <span>Temperature: {{ preferencesDraft.temperature ?? 'Provider default' }}</span>
            <input type="range" min="0" max="1" step="0.1" :value="preferencesDraft.temperature ?? 0.5"
                   @input="updatePreference('temperature', Number($event.target.value))" />
          </label>
          <button type="button" class="settings-action" :disabled="saving" @click="savePreferences">Save model settings</button>
        </section>

        <section v-else-if="activeCategory === 'personalization'" class="settings-section">
          <p class="settings-copy">Your username, biography, profile visibility, and project showcase are managed on your profile.</p>
          <button type="button" class="settings-action" @click="emit('profile')">Open profile settings</button>
          <p v-if="profile" class="settings-subtle">Visibility: {{ profile.is_public ? 'Public' : 'Private' }}</p>
        </section>

        <section v-else-if="activeCategory === 'memory'" class="settings-section">
          <label class="settings-field"><span>Previous conversation turns: {{ preferencesDraft.memory_turns }}</span>
            <input type="range" min="0" max="8" :value="preferencesDraft.memory_turns"
                   @input="updatePreference('memory_turns', Number($event.target.value))" />
          </label>
          <p class="settings-subtle">Only recent conversation context is sent with a follow-up. Older turns are summarized when needed.</p>
          <button type="button" class="settings-action" :disabled="saving" @click="savePreferences">Save memory settings</button>
        </section>

        <section v-else-if="activeCategory === 'usage'" class="settings-section">
          <div v-if="profile?.usage" class="settings-usage-grid">
            <div><span>Lifetime tokens</span><strong>{{ formatNumber(profile.usage.lifetime_tokens) }}</strong></div>
            <div><span>Today</span><strong>{{ formatNumber(profile.usage.today_tokens) }}</strong></div>
            <div><span>Last 7 days</span><strong>{{ formatNumber(profile.usage.weekly_tokens) }}</strong></div>
            <div><span>Peak daily</span><strong>{{ formatNumber(profile.usage.peak_daily_tokens) }}</strong></div>
          </div>
          <p class="settings-subtle">Totals include only Groq usage metadata successfully reported and saved by the backend. No estimates are added.</p>
          <p v-if="!account" class="settings-subtle">Sign in to see account-level usage.</p>
        </section>

        <section v-else-if="activeCategory === 'security'" class="settings-section">
          <template v-if="account">
            <label class="settings-field"><span>Current password</span><input v-model="currentPassword" type="password" autocomplete="current-password" /></label>
            <label class="settings-field"><span>New password</span><input v-model="newPassword" type="password" minlength="12" maxlength="128" autocomplete="new-password" /></label>
            <p class="settings-subtle">Changing a password requires your current password and signs out other active sessions.</p>
            <button type="button" class="settings-action" :disabled="passwordBusy || currentPassword.length < 12 || newPassword.length < 12" @click="changePassword">
              <LoaderCircle v-if="passwordBusy" :size="15" class="settings-spin" /> {{ passwordBusy ? 'Updating…' : 'Update password' }}
            </button>
            <p v-if="passwordMessage" class="settings-success" role="status">{{ passwordMessage }}</p>
          </template>
          <div v-else class="settings-info-card"><LockKeyhole :size="18" /><span>Sign in to change your password.</span></div>
        </section>

        <section v-else-if="activeCategory === 'shortcuts'" class="settings-section">
          <div class="settings-shortcut-row"><span>Send message</span><kbd>Enter</kbd></div>
          <div class="settings-shortcut-row"><span>Insert a line break</span><kbd>Shift + Enter</kbd></div>
          <p class="settings-subtle">These are the keyboard controls currently supported by the composer.</p>
        </section>

        <section v-else-if="activeCategory === 'archived'" class="settings-section">
          <div class="settings-planned"><Archive :size="19" /><strong>Planned</strong><p>Chat archiving and restoration are not implemented yet. Existing chat history and delete behavior are unchanged.</p></div>
        </section>

        <section v-else-if="activeCategory === 'storage'" class="settings-section">
          <div class="settings-account-row"><span>Current browser chat data</span><strong>{{ formatBytes(storage.chatBytes) }}</strong></div>
          <div class="settings-account-row"><span>Browser storage used (origin)</span><strong>{{ formatBytes(storage.usage) }}</strong></div>
          <div class="settings-account-row"><span>Browser storage quota (origin)</span><strong>{{ formatBytes(storage.quota) }}</strong></div>
          <button type="button" class="settings-action" @click="loadStorage">Refresh estimate</button>
          <p class="settings-subtle">Browser quota is origin-wide; chat size is calculated from the conversations loaded in this workspace.</p>
        </section>

        <section v-else-if="activeCategory === 'data'" class="settings-section">
          <p class="settings-copy">Export profile details, projects, saved artifact contents, browser chat history, and document metadata as JSON.</p>
          <button type="button" class="settings-action" :disabled="saving || !account" @click="exportWorkspace">
            <Download :size="15" /> {{ saving ? 'Preparing export…' : 'Export workspace data' }}
          </button>
          <p class="settings-subtle">Original documents can be downloaded individually from Space. Permanent account deletion is planned; no deletion action is exposed until data removal can be verified across all stores.</p>
        </section>

        <section v-else-if="activeCategory === 'rag'" class="settings-section">
          <label class="settings-check"><input type="checkbox" :checked="preferencesDraft.rag" @change="updatePreference('rag', $event.target.checked)" /> Use uploaded documents (RAG)</label>
          <label class="settings-field"><span>Restrict by filename (optional)</span>
            <select :value="preferencesDraft.filename_filter || ''" :disabled="loading"
                    @change="updatePreference('filename_filter', $event.target.value || null)">
              <option value="">All available documents</option>
              <option v-for="doc in documents" :key="doc.id" :value="doc.filename">{{ doc.filename }}</option>
            </select>
          </label>
          <label class="settings-check"><input type="checkbox" :checked="preferencesDraft.provider_retry_after"
                                               @change="updatePreference('provider_retry_after', $event.target.checked)" />
            Use Groq's Retry-After delay when rate-limited</label>
          <p class="settings-subtle">Identical filenames refer to all documents with that name. Comparison requests can still select exact document IDs in the composer.</p>
          <button type="button" class="settings-action" :disabled="saving" @click="savePreferences">Save retrieval settings</button>
        </section>

        <section v-else class="settings-section">
          <div class="settings-account-row"><span>Frontend</span><strong>Vue 3</strong></div>
          <div class="settings-account-row"><span>Backend</span><strong>{{ health?.version || 'Not checked' }}</strong></div>
          <div class="settings-account-row"><span>Service health</span><strong>{{ health?.status || 'Not checked' }}</strong></div>
          <button type="button" class="settings-action" :disabled="healthBusy" @click="checkHealth">
            <LoaderCircle v-if="healthBusy" :size="15" class="settings-spin" /> {{ healthBusy ? 'Checking…' : 'Check backend health' }}
          </button>
        </section>

        <p v-if="loading" class="settings-subtle" role="status"><LoaderCircle :size="15" class="settings-spin" /> Loading account settings…</p>
      </main>
    </div>
  </section>
</template>

<style scoped>
.settings-workspace { display: flex; width: min(1120px, 100%); min-height: 0; flex: 1; flex-direction: column; margin: 0 auto; padding: 28px clamp(16px, 3vw, 34px) 25px; color: var(--app-fg); }
.settings-page-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; padding-bottom: 20px; border-bottom: 1px solid var(--edge); }
.settings-page-heading > div > p { margin: 0 0 4px; color: var(--muted); font-size: .64rem; font-weight: 700; letter-spacing: .12em; }
.settings-page-heading h1 { margin: 0; font-size: 1.8rem; font-weight: 650; letter-spacing: -.03em; }
.settings-search { display: flex; width: min(320px, 48%); min-height: 37px; align-items: center; gap: 8px; padding: 0 10px; border: 1px solid var(--edge); border-radius: 9px; color: var(--muted); }
.settings-search input { width: 100%; background: transparent; color: var(--app-fg); outline: none; font-size: .78rem; }
.settings-layout { display: grid; min-height: 0; flex: 1; grid-template-columns: 220px minmax(0, 1fr); gap: 26px; padding-top: 20px; }
.settings-categories { display: flex; min-height: 0; flex-direction: column; gap: 2px; overflow-y: auto; padding-right: 5px; }
.settings-categories button { display: flex; min-height: 35px; align-items: center; gap: 9px; padding: 0 9px; border-radius: 7px; color: var(--muted); text-align: left; font-size: .78rem; }
.settings-categories button:hover, .settings-categories button.settings-category-active { background: var(--selected); color: var(--app-fg); }
.settings-categories button.settings-category-active { font-weight: 600; }
.settings-panel { min-width: 0; overflow-y: auto; padding: 2px 6px 30px 0; }
.settings-panel-heading { padding-bottom: 15px; border-bottom: 1px solid var(--edge); }
.settings-panel-heading h2 { margin: 0; font-size: 1.12rem; font-weight: 620; }
.settings-panel-heading p { margin: 5px 0 0; color: var(--muted); font-size: .76rem; }
.settings-section { display: grid; max-width: 720px; gap: 15px; padding-top: 19px; }
.settings-account-row, .settings-shortcut-row { display: flex; min-height: 37px; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid var(--edge); font-size: .78rem; }
.settings-account-row > span, .settings-subtle { color: var(--muted); }
.settings-account-row > strong { font-weight: 550; text-align: right; overflow-wrap: anywhere; }
.settings-account-row code { max-width: 68%; overflow-wrap: anywhere; color: var(--muted); font-size: .68rem; }
.settings-field { display: grid; gap: 7px; font-size: .78rem; font-weight: 550; }
.settings-field input:not([type="range"]), .settings-field select { width: 100%; min-height: 37px; padding: 7px 10px; border: 1px solid var(--edge); border-radius: 8px; background: var(--canvas); color: var(--app-fg); font-size: .78rem; }
.settings-field input[type="range"] { width: 100%; accent-color: #2563eb; }
.settings-check { display: flex; align-items: center; gap: 9px; font-size: .8rem; }
.settings-check input { accent-color: #2563eb; }
.settings-action { display: inline-flex; width: fit-content; min-height: 35px; align-items: center; justify-content: center; gap: 7px; padding: 0 11px; border: 1px solid var(--edge); border-radius: 8px; background: var(--sheet); font-size: .78rem; font-weight: 550; }
.settings-action:hover:not(:disabled) { background: var(--hover); }
.settings-action:disabled { opacity: .5; cursor: not-allowed; }
.settings-copy, .settings-subtle { margin: 0; font-size: .75rem; line-height: 1.55; }
.settings-appearance { display: flex; gap: 9px; }
.settings-appearance button { display: flex; min-width: 120px; min-height: 45px; align-items: center; gap: 9px; padding: 0 12px; border: 1px solid var(--edge); border-radius: 8px; font-size: .8rem; }
.settings-appearance button[aria-pressed="true"] { border-color: var(--accent); background: var(--selected); }
.settings-usage-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
.settings-usage-grid div { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--edge); border-radius: 9px; }
.settings-usage-grid span { color: var(--muted); font-size: .72rem; }
.settings-usage-grid strong { font-size: 1.05rem; }
.settings-info-card, .settings-planned { display: grid; justify-items: start; gap: 9px; padding: 16px; border: 1px solid var(--edge); border-radius: 9px; color: var(--muted); font-size: .78rem; }
.settings-planned strong { color: var(--app-fg); }
.settings-planned p { margin: 0; font-size: .75rem; line-height: 1.5; }
.settings-shortcut-row kbd { padding: 3px 7px; border: 1px solid var(--edge); border-radius: 5px; background: var(--sidebar); font-size: .7rem; }
.settings-success { color: #15803d; font-size: .78rem; }
.settings-error { margin: 12px 0 0; padding: 9px 11px; border: 1px solid #ef444466; border-radius: 8px; color: #dc2626; font-size: .78rem; }
[data-theme="dark"] .settings-error { color: #fca5a5; }
.settings-no-results { padding: 8px; color: var(--muted); font-size: .75rem; }
.settings-spin { animation: settings-spin 1s linear infinite; }
@keyframes settings-spin { to { transform: rotate(360deg); } }
@media (max-width: 760px) {
  .settings-workspace { padding: 20px 14px; }
  .settings-layout { grid-template-columns: 1fr; gap: 16px; padding-top: 13px; }
  .settings-categories { display: flex; flex-direction: row; overflow-x: auto; padding-bottom: 7px; }
  .settings-categories button { flex: 0 0 auto; padding-inline: 9px; }
  .settings-categories button span { white-space: nowrap; }
  .settings-panel { overflow-y: visible; }
}
@media (max-width: 520px) {
  .settings-page-heading { align-items: flex-start; flex-direction: column; }
  .settings-search { width: 100%; }
}
</style>
