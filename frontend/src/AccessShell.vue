<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Code2, Eye, EyeOff, FileStack, GitBranch, LoaderCircle, Sparkles } from 'lucide-vue-next'
import Workspace from './App.vue'
import ProfileView from './components/ProfileView.vue'

const routes = new Set(['/', '/login', '/register', '/workspace'])
const sessionEventKey = 'mindbridge_auth_changed'
const path = ref(readPath())
const account = ref(null)
const checking = ref(true)
const busy = ref(false)
const error = ref('')
const name = ref('')
const email = ref('')
const password = ref('')
const confirmation = ref('')
const reveal = ref(false)
let sessionRead = 0

function readPath() {
  const current = window.location.pathname.replace(/\/+$/, '') || '/'
  return routes.has(current) || /^\/profiles\/[a-z0-9_]{3,30}$/i.test(current) ? current : '/'
}

function onHistory() {
  path.value = readPath()
}

function go(target) {
  if (target === path.value) return
  window.history.pushState(null, '', target)
  path.value = target
}

watch(path, value => {
  const title = { '/login': 'Sign in', '/register': 'Create an account', '/workspace': 'Workspace' }[value]
  document.title = title ? `${title} · MindBridge AI` : 'MindBridge AI'
  password.value = ''
  confirmation.value = ''
  reveal.value = false
  error.value = ''
}, { immediate: true })

async function request(method, endpoint, body) {
  const response = await fetch(`/auth/${endpoint}`, {
    method,
    credentials: 'same-origin',
    cache: 'no-store',
    ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Unable to reach the account service.')
  }
  return data.account
}

async function refreshSession() {
  const call = ++sessionRead
  try {
    const session = await request('GET', 'session')
    if (call === sessionRead) account.value = session
  } catch {
    // Offline visitors can still access their local guest chats.
  } finally {
    if (call === sessionRead) checking.value = false
  }
}

function notifyOtherTabs() {
  try {
    localStorage.setItem(sessionEventKey, crypto.randomUUID())
  } catch {
    // Workspace constraints are checked on each API request.
  }
}

function onStorage(event) {
  if (event.key === sessionEventKey) refreshSession()
}

async function authenticate() {
  if (busy.value) return
  const register = path.value === '/register'
  error.value = ''
  if (register && password.value !== confirmation.value) {
    error.value = 'The passwords do not match.'
    return
  }

  busy.value = true
  const submittedPath = path.value
  sessionRead += 1
  try {
    account.value = await request('POST', register ? 'register' : 'login', {
      email: email.value,
      password: password.value,
      ...(register ? { name: name.value } : {}),
    })
    notifyOtherTabs()
    if (path.value === submittedPath) go('/workspace')
  } catch (cause) {
    if (path.value === submittedPath) error.value = cause.message
  } finally {
    busy.value = false
    checking.value = false
  }
}

async function leaveAccount(target) {
  if (busy.value) return
  if (!account.value) {
    go(target)
    return
  }

  busy.value = true
  sessionRead += 1
  try {
    await request('POST', 'logout')
    account.value = null
    notifyOtherTabs()
    go(target)
  } catch {
    error.value = 'Could not sign out. Please try again.'
  } finally {
    busy.value = false
    checking.value = false
  }
}

onMounted(() => {
  window.addEventListener('popstate', onHistory)
  window.addEventListener('storage', onStorage)
  try {
    document.documentElement.dataset.theme = localStorage.getItem('devassist_theme') === 'dark' ? 'dark' : 'light'
  } catch {
    document.documentElement.dataset.theme = 'light'
  }
  refreshSession()
})
onBeforeUnmount(() => {
  window.removeEventListener('popstate', onHistory)
  window.removeEventListener('storage', onStorage)
})
</script>

<template>
  <template v-if="path === '/workspace'">
    <div v-if="checking" class="access-wait" role="status"><LoaderCircle :size="19" class="animate-spin" /> Opening your workspace…</div>
    <Workspace v-else :key="account?.id || 'guest'" :account="account" :account-busy="busy"
               :account-error="error" @cover="go('/')" @sign-out="leaveAccount('/')" @sign-in="go('/login')"
               @account-updated="account = $event" />
  </template>

  <div v-else class="access-shell">
    <header class="access-header">
      <a class="access-brand" href="/" @click.prevent="go('/')">
        <span><Code2 :size="21" aria-hidden="true" /></span> MindBridge AI
      </a>
      <nav aria-label="Account navigation">
        <a v-if="account" class="access-button access-primary" href="/workspace" @click.prevent="go('/workspace')">Open workspace</a>
        <template v-else>
          <a href="/login" @click.prevent="go('/login')">Sign in</a>
          <a class="access-button access-primary" href="/register" @click.prevent="go('/register')">Create account</a>
        </template>
      </nav>
    </header>

    <main v-if="path.startsWith('/profiles/')" class="public-profile-shell">
      <ProfileView :public-username="path.split('/').pop()" />
    </main>

    <main v-else-if="path === '/'" class="access-cover">
      <section class="cover-copy">
        <span class="access-kicker"><Sparkles :size="15" aria-hidden="true" /> Your programming workspace</span>
        <h1>Bring your <span>ideas and code</span> together.</h1>
        <p>Work through a bug, explore an algorithm, or ask a question about your documents. Keep your coding conversations and reference files in one place.</p>
        <div class="cover-actions">
          <a class="access-button access-primary" :href="account ? '/workspace' : '/register'"
             @click.prevent="go(account ? '/workspace' : '/register')">
            {{ account ? 'Open workspace' : 'Get started' }} <ArrowRight :size="17" aria-hidden="true" />
          </a>
          <button class="access-button access-secondary" :disabled="busy || checking" @click="leaveAccount('/workspace')">
            Continue as guest
          </button>
        </div>
        <p v-if="error" class="access-error" role="alert">{{ error }}</p>
      </section>
      <aside class="cover-features" aria-label="Workspace features">
        <div class="cover-orb" aria-hidden="true"></div>
        <div class="cover-feature"><Code2 :size="21" /><div><strong>Programming chat</strong><span>Brainstorm, explain, and debug</span></div></div>
        <div class="cover-feature"><FileStack :size="21" /><div><strong>Document space</strong><span>Bring PDFs, notes, and project docs</span></div></div>
        <div class="cover-feature"><GitBranch :size="21" /><div><strong>Conversation history</strong><span>Continue a thread or explore a branch</span></div></div>
      </aside>
    </main>

    <main v-else class="access-form-page">
      <section class="access-card" :aria-label="path === '/register' ? 'Create account' : 'Sign in'">
        <a href="/" class="access-back" @click.prevent="go('/')"><ArrowLeft :size="16" aria-hidden="true" /> Back to home</a>
        <h1>{{ path === '/register' ? 'Create your account' : 'Welcome back' }}</h1>
        <p>{{ path === '/register' ? 'Set up your MindBridge AI workspace.' : 'Sign in to open your MindBridge AI workspace.' }}</p>
        <form class="access-form" @submit.prevent="authenticate">
          <label v-if="path === '/register'">
            <span>Display name</span>
            <input v-model.trim="name" name="name" autocomplete="name" required maxlength="80" />
          </label>
          <label>
            <span>Email address</span>
            <input v-model.trim="email" name="email" type="email" autocomplete="email" required maxlength="254" />
          </label>
          <label>
            <span>Password</span>
            <span class="access-password">
              <input v-model="password" name="password" :type="reveal ? 'text' : 'password'"
                     :autocomplete="path === '/register' ? 'new-password' : 'current-password'"
                     required minlength="12" maxlength="128" />
              <button type="button" :aria-label="reveal ? 'Hide password' : 'Show password'" @click="reveal = !reveal">
                <EyeOff v-if="reveal" :size="17" /><Eye v-else :size="17" />
              </button>
            </span>
            <small v-if="path === '/register'">Use at least 12 characters.</small>
          </label>
          <label v-if="path === '/register'">
            <span>Confirm password</span>
            <input v-model="confirmation" name="confirmation" type="password" autocomplete="new-password"
                   required minlength="12" maxlength="128" />
          </label>
          <p v-if="error" class="access-error" role="alert">{{ error }}</p>
          <button type="submit" class="access-button access-primary" :disabled="busy">
            <LoaderCircle v-if="busy" :size="16" class="animate-spin" aria-hidden="true" />
            {{ path === '/register' ? 'Create account' : 'Sign in' }}
          </button>
        </form>
        <p class="access-switch" v-if="path === '/register'">Already have an account? <a href="/login" @click.prevent="go('/login')">Sign in</a></p>
        <p class="access-switch" v-else>New to MindBridge AI? <a href="/register" @click.prevent="go('/register')">Create an account</a></p>
      </section>
    </main>
  </div>
</template>
