<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { Check, ChevronDown } from 'lucide-vue-next'

const props = defineProps({
  label: { type: String, required: true },
  text: { type: String, default: '' },
  options: { type: Array, required: true },
  selected: { type: String, default: null },
  placement: { type: String, default: 'below' },
  align: { type: String, default: 'start' },
  disabled: Boolean,
})
const emit = defineEmits(['choose'])
const root = ref(null)
const trigger = ref(null)
const menu = ref(null)
const open = ref(false)
const menuId = useId()
const selectedIndex = computed(() => props.options.findIndex(option => option.value === props.selected))
const triggerText = computed(() => props.options[selectedIndex.value]?.label || props.text || props.label)

function close(restoreFocus = false) {
  open.value = false
  if (restoreFocus) trigger.value?.focus()
}

function focusOption(index) {
  menu.value?.querySelectorAll('button')[index]?.focus()
}

async function show(index = Math.max(0, selectedIndex.value)) {
  if (props.disabled) return
  open.value = true
  await nextTick()
  focusOption(index)
}

function toggle() {
  if (open.value) close()
  else show()
}

function choose(value) {
  emit('choose', value)
  close(true)
}

function onTriggerKey(event) {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    show(event.key === 'ArrowUp' ? props.options.length - 1 : undefined)
  }
}

function onMenuKey(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    close(true)
    return
  }

  const buttons = [...menu.value.querySelectorAll('button')]
  const index = buttons.indexOf(document.activeElement)
  const last = buttons.length - 1
  const next = {
    ArrowDown: (index + 1) % buttons.length,
    ArrowUp: (index + last) % buttons.length,
    Home: 0,
    End: last,
  }[event.key]
  if (next === undefined) return
  event.preventDefault()
  focusOption(next)
}

function onOutsidePointer(event) {
  if (open.value && !root.value?.contains(event.target)) close()
}

function onFocusOut(event) {
  if (open.value && !root.value?.contains(event.relatedTarget)) close()
}

onMounted(() => document.addEventListener('pointerdown', onOutsidePointer))
onBeforeUnmount(() => document.removeEventListener('pointerdown', onOutsidePointer))
</script>

<template>
  <div ref="root" class="choice-menu" :data-placement="placement" :data-align="align" @focusout="onFocusOut">
    <button ref="trigger" type="button" class="choice-trigger" :aria-label="label" :disabled="disabled" aria-haspopup="menu"
            :aria-expanded="open" :aria-controls="open ? menuId : undefined" @click="toggle" @keydown="onTriggerKey">
      <slot name="icon" />
      <span>{{ triggerText }}</span>
      <ChevronDown :size="13" class="choice-chevron" aria-hidden="true" />
    </button>

    <div v-if="open" :id="menuId" ref="menu" class="choice-panel" role="menu" :aria-label="label" @keydown="onMenuKey">
      <p class="choice-heading" aria-hidden="true">{{ label }}</p>
      <button v-for="option in options" :key="option.value" type="button" tabindex="-1"
              :role="selected === null ? 'menuitem' : 'menuitemradio'"
              :aria-checked="selected === null ? undefined : selected === option.value"
              class="choice-option" @click="choose(option.value)">
        <span><strong>{{ option.label }}</strong><small>{{ option.hint }}</small></span>
        <Check v-if="selected === option.value" :size="15" aria-hidden="true" />
      </button>
    </div>
  </div>
</template>
