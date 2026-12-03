const STORAGE_KEY = 'devassist_ai_settings'
const LEGACY_MIGRATION_KEY = `${STORAGE_KEY}:account-migrated`
const defaults = {
  model: null,
  response_length: 'standard',
  temperature: null,
  memory_turns: 3,
  rag: true,
  filename_filter: null,
  provider_retry_after: false,
}

function preferenceStorageKey(workspaceId) {
  return workspaceId && workspaceId !== 'guest'
    ? `${STORAGE_KEY}:${workspaceId}`
    : STORAGE_KEY
}

export function loadPreferences(workspaceId = 'guest') {
  try {
    const key = preferenceStorageKey(workspaceId)
    let raw = localStorage.getItem(key)
    if (!raw && workspaceId !== 'guest' && !localStorage.getItem(LEGACY_MIGRATION_KEY)) {
      raw = localStorage.getItem(STORAGE_KEY)
      if (raw) {
        localStorage.setItem(key, raw)
        localStorage.setItem(LEGACY_MIGRATION_KEY, 'true')
      }
    }
    const value = JSON.parse(raw)
    if (!value || typeof value !== 'object') return { ...defaults }
    return {
      model: typeof value.model === 'string' && value.model.length <= 100 ? value.model : null,
      response_length: ['short', 'standard', 'long'].includes(value.response_length)
        ? value.response_length : defaults.response_length,
      temperature: Number.isFinite(value.temperature) && value.temperature >= 0 && value.temperature <= 1
        ? value.temperature : null,
      memory_turns: Number.isInteger(value.memory_turns) && value.memory_turns >= 0 && value.memory_turns <= 8
        ? value.memory_turns : defaults.memory_turns,
      rag: typeof value.rag === 'boolean' ? value.rag : defaults.rag,
      filename_filter: typeof value.filename_filter === 'string' && value.filename_filter.length <= 255
        ? value.filename_filter : null,
      provider_retry_after: typeof value.provider_retry_after === 'boolean'
        ? value.provider_retry_after : defaults.provider_retry_after,
    }
  } catch {
    return { ...defaults }
  }
}

export function savePreferences(preferences, workspaceId = 'guest') {
  localStorage.setItem(preferenceStorageKey(workspaceId), JSON.stringify(preferences))
}
