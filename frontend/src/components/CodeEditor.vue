<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as monaco from 'monaco-editor'
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'
import JsonWorker from 'monaco-editor/esm/vs/language/json/json.worker?worker'
import CssWorker from 'monaco-editor/esm/vs/language/css/css.worker?worker'
import HtmlWorker from 'monaco-editor/esm/vs/language/html/html.worker?worker'
import TypeScriptWorker from 'monaco-editor/esm/vs/language/typescript/ts.worker?worker'

globalThis.MonacoEnvironment = {
  getWorker(_moduleId, label) {
    if (label === 'json') return new JsonWorker()
    if (label === 'css' || label === 'scss' || label === 'less') return new CssWorker()
    if (label === 'html' || label === 'handlebars' || label === 'razor') return new HtmlWorker()
    if (label === 'typescript' || label === 'javascript') return new TypeScriptWorker()
    return new EditorWorker()
  },
}

const props = defineProps({
  modelValue: { type: String, default: '' },
  filename: { type: String, default: '' },
  theme: { type: String, default: 'light' },
  readOnly: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'selection'])
const container = ref(null)
let editor

const languageFromFilename = filename => {
  const extension = filename.split('.').pop()?.toLowerCase()
  return ({
    js: 'javascript', jsx: 'javascript', ts: 'typescript', tsx: 'typescript',
    py: 'python', html: 'html', css: 'css', json: 'json', md: 'markdown',
    sh: 'shell', sql: 'sql', yaml: 'yaml', yml: 'yaml', java: 'java',
    go: 'go', rs: 'rust', c: 'c', cpp: 'cpp', cs: 'csharp',
  })[extension] || 'plaintext'
}

onMounted(() => {
  editor = monaco.editor.create(container.value, {
    value: props.modelValue,
    language: languageFromFilename(props.filename),
    theme: props.theme === 'dark' ? 'vs-dark' : 'vs',
    automaticLayout: true,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    fontSize: 13,
    lineNumbers: 'on',
    wordWrap: 'on',
    tabSize: 2,
    readOnly: props.readOnly,
    ariaLabel: props.readOnly ? 'Read-only code artifact' : 'Editable code artifact',
  })
  editor.onDidChangeModelContent(() => emit('update:modelValue', editor.getValue()))
  editor.onDidChangeCursorSelection(() => {
    emit('selection', editor.getModel()?.getValueInRange(editor.getSelection()) || '')
  })
})

watch(() => props.modelValue, value => {
  if (editor && editor.getValue() !== value) editor.setValue(value)
})
watch(() => props.filename, value => {
  if (editor) monaco.editor.setModelLanguage(editor.getModel(), languageFromFilename(value))
})
watch(() => props.theme, value => {
  monaco.editor.setTheme(value === 'dark' ? 'vs-dark' : 'vs')
})
watch(() => props.readOnly, value => {
  editor?.updateOptions({ readOnly: value })
})

onBeforeUnmount(() => editor?.dispose())
</script>

<template>
  <div ref="container" class="monaco-editor-host"></div>
</template>
