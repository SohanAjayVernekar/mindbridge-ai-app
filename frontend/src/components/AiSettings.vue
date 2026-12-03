<script setup>
import { computed, ref } from 'vue'
import { SlidersHorizontal, X } from 'lucide-vue-next'
import ChoiceMenu from './ChoiceMenu.vue'

const props = defineProps({
  preferences: { type: Object, required: true },
  workspaceId: { type: String, default: 'guest' },
})
const emit = defineEmits(['save'])
const dialog = ref(null)
const draft = ref({})
const available = ref([])
const documents = ref([])
const defaultModel = ref('')
const loading = ref(false)
const warning = ref('')
const documentWarning = ref('')
const modelOptions = computed(() => {
  const options = [
    { value: '', label: 'Server default', hint: defaultModel.value ? `Uses ${defaultModel.value}` : 'Use the server-configured model' },
    ...available.value.map(model => ({
      value: model.id,
      label: model.id,
      hint: model.temperature ? 'Temperature controls available' : 'Temperature control unavailable',
    })),
  ]
  if (draft.value.model && !available.value.some(model => model.id === draft.value.model)) {
    options.push({ value: draft.value.model, label: draft.value.model, hint: 'Availability could not be verified' })
  }
  return options
})
const filenameOptions = computed(() => {
  const counts = new Map()
  for (const document of documents.value) {
    counts.set(document.filename, (counts.get(document.filename) || 0) + 1)
  }
  const options = [
    { value: '', label: 'All uploaded documents', hint: 'Search every document in this workspace' },
    ...[...counts].sort(([left], [right]) => left.localeCompare(right)).map(([filename, count]) => ({
      value: filename,
      label: filename,
      hint: count > 1 ? `${count} uploaded documents share this filename` : 'Search this file only',
    })),
  ]
  if (draft.value.filename_filter && !counts.has(draft.value.filename_filter)) {
    options.push({
      value: draft.value.filename_filter,
      label: `${draft.value.filename_filter} (not currently available)`,
      hint: 'Choose all documents or upload this file again',
    })
  }
  return options
})
const responseLengthOptions = [
  { value: 'short', label: 'Short', hint: 'Concise answers' },
  { value: 'standard', label: 'Standard', hint: 'Balanced detail' },
  { value: 'long', label: 'Long', hint: 'More explanation and examples' },
]
const hasTemperature = computed(() =>
  available.value.some(model => model.id === (draft.value.model || defaultModel.value) && model.temperature),
)

async function open() {
  if (dialog.value.open) return
  draft.value = { ...props.preferences, filename_filter: props.preferences.filename_filter || '' }
  warning.value = ''
  documentWarning.value = ''
  available.value = []
  documents.value = []
  defaultModel.value = ''
  loading.value = true
  dialog.value.showModal()
  const [modelsResult, documentsResult] = await Promise.allSettled([
    fetch('/models').then(async response => {
      if (!response.ok) throw new Error()
      return response.json()
    }),
    fetch('/documents', {
      cache: 'no-store',
      headers: { 'X-MindBridge-Workspace': props.workspaceId },
    }).then(async response => {
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (!Array.isArray(data.documents)) throw new Error()
      return data.documents
    }),
  ])
  if (modelsResult.status === 'fulfilled') {
    available.value = modelsResult.value.models
    defaultModel.value = modelsResult.value.default
    if (draft.value.model && !available.value.some(model => model.id === draft.value.model)) {
      draft.value.model = null
      warning.value = 'Your previous model is unavailable. Using the server default.'
    }
  } else {
    warning.value = 'Could not verify Groq models. The server default is available as a fallback.'
    available.value = []
    defaultModel.value = ''
  }
  if (documentsResult.status === 'fulfilled') {
    documents.value = documentsResult.value
  } else {
    documentWarning.value = 'Could not load uploaded filenames. Existing filter settings are preserved.'
  }
  loading.value = false
}

function save() {
  emit('save', {
    ...draft.value,
    temperature: hasTemperature.value ? draft.value.temperature : null,
    filename_filter: draft.value.filename_filter || null,
  })
  dialog.value.close()
}

defineExpose({ open })
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="devassist-dialog ai-settings-dialog m-auto max-h-[95dvh] w-[calc(100%-2rem)] max-w-md rounded-2xl p-5"
            aria-labelledby="ai-settings-title">
      <form @submit.prevent="save">
        <header class="settings-header mb-4 flex items-start justify-between gap-3">
          <div class="flex items-center gap-3">
            <span class="settings-mark"><SlidersHorizontal :size="19" aria-hidden="true" /></span>
            <div>
              <h2 id="ai-settings-title" class="text-xl font-semibold">AI settings</h2>
              <p>Customize how MindBridge AI responds.</p>
            </div>
          </div>
          <button type="button" class="action-button" title="Close settings" aria-label="Close settings"
                  @click="dialog.close()"><X :size="20" /></button>
        </header>

        <div class="space-y-4 text-sm">
          <label class="settings-field grid gap-1.5">
            <span>Groq model</span>
            <ChoiceMenu class="settings-choice" label="Groq model" :options="modelOptions"
                        :selected="draft.model || ''" :disabled="loading"
                        @choose="draft.model = $event || null" />
            <span v-if="loading" class="text-xs text-gray-400" role="status">Verifying available models…</span>
            <span v-else-if="warning" class="text-xs text-yellow-400" role="status">{{ warning }}</span>
          </label>
          <label class="settings-field grid gap-1.5">
            <span>Response length</span>
            <ChoiceMenu class="settings-choice" label="Response length" :options="responseLengthOptions"
                        :selected="draft.response_length"
                        @choose="draft.response_length = $event" />
          </label>

          <div class="settings-field space-y-2">
            <label class="flex items-center gap-2">
              <input type="checkbox" :disabled="!hasTemperature"
                     :checked="hasTemperature && draft.temperature !== null"
                     @change="draft.temperature = $event.target.checked ? 0.5 : null" />
              <span>Set temperature</span>
            </label>
            <label v-if="hasTemperature && draft.temperature !== null" class="grid gap-1">
              <span>Temperature: {{ draft.temperature }}</span>
              <input v-model.number="draft.temperature" type="range" min="0" max="1" step="0.1" />
            </label>
          </div>

          <label class="settings-field grid gap-1.5">
            <span>Previous turns to remember: {{ draft.memory_turns }}</span>
            <input v-model.number="draft.memory_turns" type="range" min="0" max="8" />
          </label>
          <label class="settings-field flex items-center gap-2">
            <input v-model="draft.rag" type="checkbox" />
            <span>Use uploaded documents (RAG)</span>
          </label>
          <label class="settings-field grid gap-1.5">
            <span class="flex items-center gap-2">
              <input v-model="draft.provider_retry_after" type="checkbox" />
              Use Groq's retry delay when rate-limited
            </span>
            <span class="pl-6 text-xs text-gray-400">
              Off uses the PDF's fixed 10-second wait. Turn on to use Groq's Retry-After value.
            </span>
          </label>
          <label class="settings-field grid gap-1.5">
            <span>Restrict document search to a filename (optional)</span>
            <ChoiceMenu class="settings-choice" label="Document filename filter" :options="filenameOptions"
                        :selected="draft.filename_filter" :disabled="loading"
                        @choose="draft.filename_filter = $event" />
            <span class="text-xs text-gray-400">
              Files with the same filename are searched together. Select all documents to remove the filter.
            </span>
            <span v-if="documentWarning" class="text-xs text-yellow-400" role="status">{{ documentWarning }}</span>
          </label>
        </div>

        <div class="dialog-buttons">
          <button type="button" class="cancel-button" @click="dialog.close()">Cancel</button>
          <button type="submit" class="primary-button" :disabled="loading">Save settings</button>
        </div>
      </form>
    </dialog>
  </Teleport>
</template>
