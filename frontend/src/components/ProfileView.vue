<script setup>
import { computed, onMounted, ref } from 'vue'
import { CircleUserRound, LoaderCircle, LockKeyhole, Save, ShieldCheck } from 'lucide-vue-next'

const props = defineProps({
  account: { type: Object, default: null },
  workspaceId: { type: String, default: 'guest' },
  publicUsername: { type: String, default: '' },
})
const emit = defineEmits(['sign-in', 'account-updated', 'notice'])
const profile = ref(null)
const projects = ref([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const editOpen = ref(false)
const draft = ref({ display_name: '', username: '', bio: '', is_public: false, project_ids: [] })
const isPublicPage = computed(() => Boolean(props.publicUsername))
const heatmap = computed(() => profile.value?.usage?.heatmap || [])
const heatmapMaximum = computed(() => Math.max(1, ...heatmap.value.map(day => day.tokens)))
const formatNumber = value => new Intl.NumberFormat().format(value || 0)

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
    throw new Error('Unable to connect to the profile service.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Profile request failed (${response.status}).`)
  }
  return data
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    if (isPublicPage.value) {
      profile.value = await request(`/profiles/${encodeURIComponent(props.publicUsername)}`)
      return
    }
    if (!props.account) return
    const data = await request('/profile')
    profile.value = data
    draft.value = {
      display_name: data.display_name,
      username: data.username,
      bio: data.bio || '',
      is_public: Boolean(data.is_public),
      project_ids: data.projects.map(project => project.id),
    }
    const projectData = await request('/projects')
    projects.value = Array.isArray(projectData.projects) ? projectData.projects : []
  } catch (loadError) {
    error.value = loadError.message
  } finally {
    loading.value = false
  }
}

async function save() {
  if (saving.value || !props.account) return
  saving.value = true
  error.value = ''
  try {
    const updated = await request('/profile', {
      method: 'PATCH',
      body: JSON.stringify(draft.value),
    })
    profile.value = updated
    draft.value = {
      display_name: updated.display_name,
      username: updated.username,
      bio: updated.bio,
      is_public: updated.is_public,
      project_ids: updated.projects.map(project => project.id),
    }
    editOpen.value = false
    emit('account-updated', { ...props.account, name: updated.display_name })
    emit('notice', 'Profile updated.')
  } catch (saveError) {
    error.value = saveError.message
  } finally {
    saving.value = false
  }
}

function toggleProject(projectId) {
  if (draft.value.project_ids.includes(projectId)) {
    draft.value.project_ids = draft.value.project_ids.filter(id => id !== projectId)
  } else if (draft.value.project_ids.length < 12) {
    draft.value.project_ids = [...draft.value.project_ids, projectId]
  }
}

function intensity(tokens) {
  if (!tokens) return 0
  return Math.min(4, Math.max(1, Math.ceil(tokens / heatmapMaximum.value * 4)))
}

onMounted(load)
</script>

<template>
  <section class="profile-page">
    <div v-if="loading" class="profile-loading" role="status"><LoaderCircle :size="19" class="profile-spin" /> Loading profile…</div>
    <p v-if="error" class="profile-error" role="alert">{{ error }}</p>

    <template v-if="!account && !isPublicPage">
      <div class="profile-guest">
        <span class="profile-avatar"><CircleUserRound :size="30" /></span>
        <h1>Guest workspace</h1>
        <p>Sign in to create a private profile and see verified usage statistics.</p>
        <button type="button" class="profile-primary" @click="emit('sign-in')">Sign in</button>
      </div>
    </template>

    <template v-else-if="profile">
      <header class="profile-header">
        <span class="profile-avatar">{{ (profile.display_name || 'M').trim().slice(0, 1).toUpperCase() }}</span>
        <div class="profile-heading-copy">
          <p class="profile-eyebrow">{{ isPublicPage ? 'PUBLIC PROFILE' : 'PERSONAL PROFILE' }}</p>
          <h1>{{ profile.display_name }}</h1>
          <p class="profile-username">@{{ profile.username }}</p>
        </div>
        <button v-if="!isPublicPage" type="button" class="profile-secondary" @click="editOpen = !editOpen">
          {{ editOpen ? 'Close editor' : 'Edit profile' }}
        </button>
        <span v-else class="profile-visibility"><ShieldCheck :size="15" /> Public</span>
      </header>

      <p v-if="profile.bio" class="profile-bio">{{ profile.bio }}</p>
      <p v-else-if="!isPublicPage" class="profile-bio profile-muted">Add a short biography to introduce your work.</p>
      <p v-if="!isPublicPage" class="profile-privacy-note">
        <LockKeyhole :size="15" />
        {{ profile.is_public
          ? 'Your public profile shows only your name, username, bio, selected project names, and usage totals.'
          : 'Your profile is private. Email, documents, conversations, and credentials are never included in public profiles.' }}
      </p>

      <form v-if="editOpen && !isPublicPage" class="profile-edit-form" @submit.prevent="save">
        <label>Display name<input v-model="draft.display_name" required maxlength="80" autocomplete="name" /></label>
        <label>Username<input v-model="draft.username" required minlength="3" maxlength="30" pattern="[A-Za-z0-9_]{3,30}" autocomplete="username" /><small>3–30 letters, numbers, or underscores</small></label>
        <label>Biography<textarea v-model="draft.bio" maxlength="500" rows="3" placeholder="A short introduction (optional)" /></label>
        <label class="profile-check"><input v-model="draft.is_public" type="checkbox" /> Make my profile public</label>
        <fieldset v-if="projects.length">
          <legend>Project showcase <span>(up to 12)</span></legend>
          <label v-for="project in projects" :key="project.id" class="profile-check">
            <input type="checkbox" :checked="draft.project_ids.includes(project.id)" :disabled="!draft.project_ids.includes(project.id) && draft.project_ids.length >= 12" @change="toggleProject(project.id)" />
            {{ project.name }}
          </label>
        </fieldset>
        <div class="profile-form-actions">
          <button type="button" class="profile-secondary" @click="editOpen = false">Cancel</button>
          <button type="submit" class="profile-primary" :disabled="saving"><Save :size="15" /> {{ saving ? 'Saving…' : 'Save profile' }}</button>
        </div>
      </form>

      <section class="profile-stats" aria-label="Verified Groq token usage">
        <div><span>Lifetime tokens</span><strong>{{ formatNumber(profile.usage.lifetime_tokens) }}</strong></div>
        <div><span>Peak daily tokens</span><strong>{{ formatNumber(profile.usage.peak_daily_tokens) }}</strong></div>
        <div><span>Today</span><strong>{{ formatNumber(profile.usage.today_tokens) }}</strong></div>
        <div><span>Last 7 days</span><strong>{{ formatNumber(profile.usage.weekly_tokens) }}</strong></div>
        <div><span>Current streak</span><strong>{{ profile.usage.current_streak }} days</strong></div>
        <div><span>Longest streak</span><strong>{{ profile.usage.longest_streak }} days</strong></div>
      </section>
      <p class="profile-stat-footnote">Statistics use actual token counts and timestamps reported by Groq. Responses without provider usage metadata are not counted.</p>

      <section class="profile-project-showcase">
        <h2>Project showcase</h2>
        <div v-if="profile.projects.length" class="profile-project-list">
          <article v-for="project in profile.projects" :key="project.id">
            <strong>{{ project.name }}</strong>
            <small>Updated {{ new Date(project.updated_at).toLocaleDateString() }}</small>
          </article>
        </div>
        <p v-else class="profile-muted">{{ isPublicPage ? 'No projects have been showcased.' : 'Choose projects to showcase when editing your profile.' }}</p>
      </section>

      <section class="profile-activity">
        <div><h2>Token activity</h2><p>Past 365 days</p></div>
        <div class="profile-heatmap" role="img" aria-label="Daily Groq token usage over the past year">
          <span v-for="day in heatmap" :key="day.date" :data-level="intensity(day.tokens)"
                :title="`${day.date}: ${formatNumber(day.tokens)} tokens`"></span>
        </div>
        <div class="profile-heatmap-legend"><span>Less</span><i data-level="0"></i><i data-level="1"></i><i data-level="2"></i><i data-level="3"></i><i data-level="4"></i><span>More</span></div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.profile-page { width: min(850px, 100%); min-height: 0; flex: 1; overflow-y: auto; margin: 0 auto; padding: 38px clamp(18px, 5vw, 52px) 55px; color: var(--app-fg); }
.profile-loading, .profile-visibility { display: flex; align-items: center; gap: 8px; color: var(--muted); font-size: .82rem; }
.profile-spin { animation: profile-spin 1s linear infinite; }
@keyframes profile-spin { to { transform: rotate(360deg); } }
.profile-error { padding: 10px 12px; border: 1px solid #ef444466; border-radius: 8px; color: #dc2626; font-size: .82rem; }
[data-theme="dark"] .profile-error { color: #fca5a5; }
.profile-guest { display: grid; justify-items: center; gap: 11px; padding: 50px 12px; text-align: center; }
.profile-guest h1 { margin: 0; font-size: 1.6rem; }
.profile-guest p { max-width: 430px; margin: 0 0 8px; color: var(--muted); font-size: .86rem; }
.profile-header { display: flex; align-items: center; gap: 16px; }
.profile-avatar { display: grid; width: 68px; height: 68px; flex: 0 0 auto; place-items: center; border: 1px solid var(--edge); border-radius: 50%; background: var(--selected); color: var(--app-fg); font-size: 1.6rem; font-weight: 650; }
.profile-heading-copy { min-width: 0; flex: 1; }
.profile-eyebrow { margin: 0 0 4px; color: var(--muted); font-size: .65rem; font-weight: 700; letter-spacing: .12em; }
.profile-header h1 { margin: 0; font-size: 1.65rem; font-weight: 650; letter-spacing: -.03em; }
.profile-username { margin: 3px 0 0; color: var(--muted); font-size: .86rem; }
.profile-secondary, .profile-primary { display: inline-flex; min-height: 35px; align-items: center; justify-content: center; gap: 7px; padding: 0 12px; border: 1px solid var(--edge); border-radius: 8px; background: var(--sheet); color: var(--app-fg); font-size: .8rem; }
.profile-primary { border-color: #2563eb; background: #2563eb; color: white; }
.profile-primary:disabled { opacity: .6; }
.profile-bio { margin: 20px 0 0; white-space: pre-wrap; font-size: .91rem; line-height: 1.6; }
.profile-muted { color: var(--muted); font-size: .82rem; }
.profile-privacy-note { display: flex; align-items: flex-start; gap: 8px; margin: 16px 0 0; padding: 10px 12px; border: 1px solid var(--edge); border-radius: 9px; color: var(--muted); font-size: .75rem; line-height: 1.5; }
.profile-privacy-note svg { flex: 0 0 auto; margin-top: 1px; }
.profile-edit-form { display: grid; gap: 13px; margin-top: 18px; padding: 16px; border: 1px solid var(--edge); border-radius: 11px; background: var(--sidebar); }
.profile-edit-form > label { display: grid; gap: 5px; font-size: .77rem; font-weight: 550; }
.profile-edit-form input:not([type="checkbox"]), .profile-edit-form textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--edge); border-radius: 7px; background: var(--canvas); color: var(--app-fg); font-size: .82rem; outline-color: var(--accent); }
.profile-edit-form small, .profile-edit-form legend span { color: var(--muted); font-size: .68rem; font-weight: 400; }
.profile-edit-form fieldset { display: flex; flex-wrap: wrap; gap: 6px 15px; padding: 10px; border: 1px solid var(--edge); border-radius: 8px; }
.profile-edit-form legend { padding: 0 4px; font-size: .77rem; font-weight: 600; }
.profile-edit-form .profile-check { display: flex; align-items: center; gap: 7px; font-size: .77rem; font-weight: 450; }
.profile-edit-form input[type="checkbox"] { accent-color: #2563eb; }
.profile-form-actions { display: flex; justify-content: flex-end; gap: 8px; }
.profile-stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; margin-top: 25px; }
.profile-stats > div { display: grid; min-height: 83px; align-content: space-between; gap: 12px; padding: 12px; border: 1px solid var(--edge); border-radius: 9px; }
.profile-stats span { color: var(--muted); font-size: .72rem; }
.profile-stats strong { font-size: 1.17rem; font-weight: 620; }
.profile-stat-footnote { margin: 9px 0 0; color: var(--muted); font-size: .69rem; line-height: 1.5; }
.profile-project-showcase, .profile-activity { margin-top: 27px; padding-top: 18px; border-top: 1px solid var(--edge); }
.profile-project-showcase h2, .profile-activity h2 { margin: 0; font-size: 1rem; font-weight: 600; }
.profile-project-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px; margin-top: 12px; }
.profile-project-list article { display: grid; gap: 5px; padding: 11px; border: 1px solid var(--edge); border-radius: 9px; }
.profile-project-list strong { font-size: .81rem; }
.profile-project-list small, .profile-activity p { color: var(--muted); font-size: .69rem; }
.profile-activity > div:first-child { display: flex; align-items: baseline; gap: 10px; }
.profile-activity p { margin: 0; }
.profile-heatmap { display: grid; grid-auto-flow: column; grid-template-rows: repeat(7, 9px); grid-auto-columns: 9px; gap: 3px; overflow-x: auto; margin-top: 14px; padding-bottom: 5px; }
.profile-heatmap span, .profile-heatmap-legend i { width: 9px; height: 9px; border-radius: 2px; background: var(--edge); }
.profile-heatmap [data-level="1"], .profile-heatmap-legend [data-level="1"] { background: #9be9a8; }
.profile-heatmap [data-level="2"], .profile-heatmap-legend [data-level="2"] { background: #40c463; }
.profile-heatmap [data-level="3"], .profile-heatmap-legend [data-level="3"] { background: #30a14e; }
.profile-heatmap [data-level="4"], .profile-heatmap-legend [data-level="4"] { background: #216e39; }
.profile-heatmap-legend { display: flex; align-items: center; gap: 4px; margin-top: 8px; color: var(--muted); font-size: .64rem; }
.profile-heatmap-legend span:first-child { margin-right: 3px; }
.profile-heatmap-legend span:last-child { margin-left: 3px; }
@media (max-width: 570px) {
  .profile-page { padding: 25px 14px 40px; }
  .profile-header { flex-wrap: wrap; gap: 12px; }
  .profile-avatar { width: 56px; height: 56px; font-size: 1.3rem; }
  .profile-header h1 { font-size: 1.35rem; }
  .profile-header > .profile-secondary { margin-left: 68px; }
  .profile-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
