<script setup>
import { computed, ref, watch } from 'vue'
import { Check, Circle, Plus, Trash2 } from 'lucide-vue-next'

const props = defineProps({
  workspaceId: { type: String, default: 'guest' },
  projectId: { type: String, default: null },
  projectName: { type: String, default: '' },
})
const emit = defineEmits(['notice'])
const tasks = ref([])
const title = ref('')
const error = ref('')
const remaining = computed(() => tasks.value.filter(task => !task.done).length)

function storageKey() {
  return `mindbridge_tasks_v1:${props.workspaceId}:${props.projectId || 'workspace'}`
}

function load() {
  try {
    const stored = localStorage.getItem(storageKey())
    const parsed = stored ? JSON.parse(stored) : []
    if (!Array.isArray(parsed) || parsed.some(task =>
      typeof task?.id !== 'string' || typeof task.title !== 'string' || typeof task.done !== 'boolean'
    )) throw new Error('Stored task data is invalid.')
    tasks.value = parsed
    error.value = ''
  } catch (loadError) {
    error.value = loadError.message === 'Stored task data is invalid.'
      ? 'Saved tasks could not be read because the stored data is invalid.'
      : 'Browser storage is unavailable. Tasks cannot be saved.'
    tasks.value = []
  }
}

function save() {
  try {
    localStorage.setItem(storageKey(), JSON.stringify(tasks.value))
    error.value = ''
  } catch {
    error.value = 'Unable to save tasks in browser storage.'
    emit('notice', error.value, true)
  }
}

function addTask() {
  const taskTitle = title.value.trim()
  if (!taskTitle) return
  tasks.value.unshift({ id: crypto.randomUUID(), title: taskTitle.slice(0, 180), done: false, createdAt: Date.now() })
  title.value = ''
  save()
}

function toggleTask(task) {
  task.done = !task.done
  save()
}

function deleteTask(id) {
  tasks.value = tasks.value.filter(task => task.id !== id)
  save()
}

watch(() => [props.workspaceId, props.projectId], load, { immediate: true })
</script>

<template>
  <section class="tasks-view">
    <header class="tasks-heading">
      <div>
        <p class="workspace-eyebrow">MIND BRIDGE AI WORKSPACE</p>
        <h1>Tasks</h1>
        <p>{{ projectName ? `Tasks for ${projectName}` : 'A lightweight checklist for your work' }} · {{ remaining }} remaining</p>
      </div>
    </header>
    <form class="task-create-form" @submit.prevent="addTask">
      <input v-model="title" type="text" maxlength="180" aria-label="New task" placeholder="Add a task…" />
      <button type="submit" class="primary-button" :disabled="!title.trim()"><Plus :size="16" /> Add task</button>
    </form>
    <p v-if="error" class="right-panel-error" role="alert">{{ error }}</p>
    <ul v-if="tasks.length" class="task-list">
      <li v-for="task in tasks" :key="task.id" :class="{ 'task-complete': task.done }">
        <button type="button" class="task-toggle" :aria-label="task.done ? 'Mark task as active' : 'Complete task'"
                :aria-pressed="task.done" @click="toggleTask(task)">
          <Check v-if="task.done" :size="16" /><Circle v-else :size="16" />
        </button>
        <span>{{ task.title }}</span>
        <button type="button" class="action-button" :aria-label="`Delete task ${task.title}`"
                title="Delete task" @click="deleteTask(task.id)"><Trash2 :size="15" /></button>
      </li>
    </ul>
    <div v-else class="tasks-empty">
      <Check :size="22" />
      <strong>No tasks yet</strong>
      <p>Add a task to keep track of the next step in your work.</p>
    </div>
  </section>
</template>
