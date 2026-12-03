<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { X } from 'lucide-vue-next'
import { downloadFile } from '../download.js'
import { renderMarkdown } from '../markdown.js'

const props = defineProps({
  content: { type: String, required: true },
  pending: Boolean,
  sources: { type: Array, default: () => [] },
})
const emit = defineEmits(['notice', 'copy-fallback', 'open-document'])
const codeDialog = ref(null)
const preview = ref(null)
const highlighterVersion = ref(0)
const rendered = computed(() => {
  const refresh = () => { highlighterVersion.value += 1 }
  return { html: renderMarkdown(props.content, !props.pending, refresh, props.sources), revision: highlighterVersion.value }
})
const extensions = {
  bash: 'sh', sh: 'sh', c: 'c', cpp: 'cpp', cs: 'cs', csharp: 'cs', css: 'css',
  go: 'go', html: 'html', java: 'java', javascript: 'js', js: 'js', json: 'json',
  markdown: 'md', md: 'md', mermaid: 'mmd', php: 'php', python: 'py', py: 'py',
  ruby: 'rb', rust: 'rs', sql: 'sql', typescript: 'ts', ts: 'ts', xml: 'xml', yaml: 'yaml',
}
let trigger
let diagramUrl
let renderingDiagram = false
const copyTimers = new Map()

function releaseDiagram() {
  if (diagramUrl) URL.revokeObjectURL(diagramUrl)
  diagramUrl = null
}

function closePreview() {
  releaseDiagram()
  preview.value = null
  trigger?.focus()
}

async function showPreview(value, button) {
  trigger = button
  preview.value = value
  await nextTick()
  codeDialog.value?.showModal()
}

async function renderDiagram(code, button) {
  if (code.length > 12000 || /^\s*---/.test(code) || /%%\s*\{/.test(code)) {
    throw new Error('Diagram configuration directives and oversized diagrams are disabled.')
  }
  const { default: mermaid } = await import('mermaid')
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: 'strict',
    htmlLabels: false,
    maxTextSize: 12000,
    maxEdges: 150,
    suppressErrorRendering: true,
  })
  const { svg } = await mermaid.render(`diagram-${crypto.randomUUID()}`, code)
  if (!button.isConnected) return
  diagramUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  await showPreview({ diagram: diagramUrl, language: 'Mermaid diagram' }, button)
}

async function onAnswerAction(event) {
  const citation = event.target.closest('button[data-source-index]')
  if (citation) {
    const source = props.sources[Number(citation.dataset.sourceIndex)]
    if (source) emit('open-document', { id: source.document_id, filename: source.filename, page: source.page || 1 })
    return
  }
  const button = event.target.closest('button[data-code-action]')
  const block = button?.closest('.code-container')
  const code = block?.querySelector('pre code')?.textContent
  if (code == null) return
  const language = block.dataset.language
  try {
    switch (button.dataset.codeAction) {
      case 'copy':
        await navigator.clipboard.writeText(code)
        clearTimeout(copyTimers.get(button))
        button.textContent = 'Copied!'
        copyTimers.set(button, setTimeout(() => {
          button.textContent = 'Copy code'
          copyTimers.delete(button)
        }, 1500))
        emit('notice', 'Code copied.')
        break
      case 'download':
        downloadFile(`mindbridge-ai-code.${extensions[language] || 'txt'}`, 'text/plain;charset=utf-8', code)
        emit('notice', 'Code download started.')
        break
      case 'fullscreen':
        await showPreview({ code, language }, button)
        break
      case 'diagram':
        if (renderingDiagram) return
        renderingDiagram = true
        button.disabled = true
        try {
          await renderDiagram(code, button)
        } finally {
          renderingDiagram = false
          button.disabled = false
        }
        break
    }
  } catch (error) {
    if (button.dataset.codeAction === 'copy') {
      emit('copy-fallback', code, button)
      return
    }
    const message = button.dataset.codeAction === 'diagram'
      ? 'Unable to render this Mermaid diagram. Check its syntax and remove configuration directives.'
      : 'Unable to complete the code action.'
    emit('notice', message, true)
  }
}

onBeforeUnmount(() => {
  releaseDiagram()
  for (const timer of copyTimers.values()) clearTimeout(timer)
  copyTimers.clear()
})
</script>

<template>
  <div class="markdown-content" @click="onAnswerAction" v-html="rendered.html"></div>
  <Teleport to="body">
    <dialog v-if="preview" ref="codeDialog" class="devassist-dialog m-auto h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-none rounded-2xl p-4"
            aria-label="Code preview" @close="closePreview">
      <header class="mb-3 flex items-center justify-between">
        <h2 class="text-lg font-semibold">{{ preview.language }}</h2>
        <button type="button" class="action-button" title="Close code preview" aria-label="Close code preview"
                autofocus @click="codeDialog.close()"><X :size="20" /></button>
      </header>
      <img v-if="preview.diagram" :src="preview.diagram" alt="Rendered Mermaid diagram"
           class="mx-auto max-h-[78dvh] max-w-full rounded-lg bg-white p-3" />
      <pre v-else class="h-[calc(100%-3.5rem)] overflow-auto rounded-lg bg-[#0d1117] p-4 text-gray-100"><code>{{ preview.code }}</code></pre>
    </dialog>
  </Teleport>
</template>
