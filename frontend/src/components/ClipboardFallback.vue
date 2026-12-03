<script setup>
import { nextTick, ref } from 'vue'

const dialog = ref(null)
const field = ref(null)
const content = ref('')
let previousFocus

async function open(text, trigger) {
  content.value = text
  previousFocus = trigger
  await nextTick()
  if (!dialog.value.open) dialog.value.showModal()
  field.value.select()
}

function finish() {
  content.value = ''
  previousFocus?.focus()
}

defineExpose({ open })
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="devassist-dialog m-auto w-[calc(100%-2rem)] max-w-2xl rounded-2xl p-5"
            aria-labelledby="copy-fallback-title" @close="finish">
      <h2 id="copy-fallback-title" class="mb-2 text-xl font-semibold">Copy text manually</h2>
      <p class="mb-3 text-sm text-gray-400">
        The browser did not allow automatic clipboard access. The text is selected; press Ctrl+C or Command+C to copy it.
      </p>
      <textarea ref="field" :value="content" readonly autofocus rows="8" aria-label="Text to copy"
                class="dialog-input font-mono text-sm"></textarea>
      <div class="dialog-buttons">
        <button type="button" class="cancel-button" @click="dialog.close()">Close</button>
      </div>
    </dialog>
  </Teleport>
</template>
