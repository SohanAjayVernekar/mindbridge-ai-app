<script setup>
import { computed } from 'vue'

const props = defineProps({
  model: String,
  sources: Array,
  usage: Object,
})
const emit = defineEmits(['open-document'])

const groupedSources = computed(() => {
  const groups = new Map()
  for (const source of props.sources || []) {
    const key = `${source.document_id}\u0000${source.filename}`
    if (!groups.has(key)) {
      groups.set(key, {
        document_id: source.document_id,
        filename: source.filename,
        excerpts: [],
      })
    }
    groups.get(key).excerpts.push({
      page: source.page,
    })
  }
  const filenameCounts = new Map()
  for (const group of groups.values()) {
    filenameCounts.set(group.filename, (filenameCounts.get(group.filename) || 0) + 1)
  }
  return Array.from(groups.values(), group => ({
    ...group,
    duplicateFilename: filenameCounts.get(group.filename) > 1,
    pages: [...new Set(group.excerpts.map(excerpt => excerpt.page).filter(Number.isInteger))],
  }))
})
</script>

<template>
  <div class="mt-3 space-y-2 break-words text-xs text-gray-400">
    <details v-if="sources?.length" class="rounded-lg border border-gray-700 p-2">
      <summary class="cursor-pointer font-semibold">Sources ({{ groupedSources.length }})</summary>
      <ul class="mt-2 space-y-2">
        <li v-for="source in groupedSources" :key="`${source.document_id}-${source.filename}`">
          <button type="button" class="source-open-link font-medium"
                  @click="emit('open-document', { id: source.document_id, filename: source.filename, page: source.pages[0] || 1 })">
            {{ source.filename }}
          </button>
          <p v-if="source.duplicateFilename" class="mt-0.5 text-gray-500">
            Document {{ source.document_id?.slice(0, 8) || 'unknown' }}
          </p>
          <span v-if="source.pages.length" class="ml-2 text-gray-500">
            Pages {{ source.pages.join(', ') }}
          </span>
        </li>
      </ul>
    </details>
    <p v-if="model || usage">
      <span v-if="model">{{ model }}</span>
      <span v-if="model && usage"> · </span>
      <span v-if="usage">{{ usage.total_tokens }} tokens ({{ usage.prompt_tokens }} input, {{ usage.completion_tokens }} output)</span>
    </p>
  </div>
</template>
