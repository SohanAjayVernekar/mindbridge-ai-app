
from pathlib import Path

path = Path(__file__).resolve().parent / "src" / "App.vue"

if not path.exists():
    raise SystemExit("App.vue not found.")

source = path.read_text(encoding="utf-8-sig")
original = source

if "const attachedFiles = ref([])" in source:
    raise SystemExit("Attachment upgrade already installed.")


def replace(old, new):
    global source

    if source.count(old) != 1:
        raise RuntimeError(
            f"Could not locate unique code: {old[:100]}"
        )

    source = source.replace(old, new, 1)


# ==========================================
# ATTACHMENT STATE AND FUNCTIONS
# ==========================================

replace(
    "const generating = ref(false)",
    """const generating = ref(false)

const attachmentPicker = ref(null)
const attachedFiles = ref([])

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`
  }

  if (bytes < 1048576) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / 1048576).toFixed(1)} MB`
}

async function attachDocuments(files) {
  if (!files?.length || generating.value) return

  const validFiles = []

  for (const file of Array.from(files)) {
    const extension = file.name
      .split('.')
      .pop()
      .toLowerCase()

    if (!['pdf', 'txt', 'md'].includes(extension)) {
      notify(`Unsupported file: ${file.name}`, true)
      continue
    }

    if (file.size >= 5 * 1024 * 1024) {
      notify(`File exceeds the size limit: ${file.name}`, true)
      continue
    }

    validFiles.push(file)

    attachedFiles.value.push({
      id: crypto.randomUUID(),
      name: file.name,
      size: file.size,
      type: extension.toUpperCase()
    })
  }

  if (!validFiles.length) return

  try {
    await documentLibrary.value.uploadFiles(validFiles)
  } catch {
    notify('Unable to upload documents.', true)
  }
}

function onAttachmentChange(event) {
  attachDocuments(event.target.files)
  event.target.value = ''
}

function removeAttachment(id) {
  attachedFiles.value = attachedFiles.value.filter(
    file => file.id !== id
  )
}

watch(activeChatId, () => {
  attachedFiles.value = []
})
"""
)


# ==========================================
# DOCUMENT DRAG AND DROP
# ==========================================

replace(
    "documentLibrary.value?.uploadFiles(event.dataTransfer.files)",
    """if (workspaceView.value === 'chat') {
    attachDocuments(event.dataTransfer.files)
  } else {
    documentLibrary.value?.uploadFiles(
      event.dataTransfer.files
    )
  }"""
)


# ==========================================
# CLEAR ATTACHMENTS AFTER SENDING
# ==========================================

replace(
    """  question.value = ''

  generateAnswer(
    chat,
    text,
    history
  )""",
    """  question.value = ''
  attachedFiles.value = []

  generateAnswer(
    chat,
    text,
    history
  )"""
)


# ==========================================
# CLEAR ATTACHMENTS ON NEW CHAT
# ==========================================

replace(
    """function newChat() {
  if (generating.value) return""",
    """function newChat() {
  if (generating.value) return

  attachedFiles.value = []"""
)


# ==========================================
# ATTACHMENT CARD TEMPLATE
# ==========================================

replace(
    '<div class="composer-frame">',
    """<div class="composer-frame">

            <input
              ref="attachmentPicker"
              type="file"
              accept=".pdf,.txt,.md"
              multiple
              hidden
              @change="onAttachmentChange"
            />

            <div
              v-if="attachedFiles.length"
              class="attachment-list"
              aria-label="Selected documents"
            >
              <div
                v-for="file in attachedFiles"
                :key="file.id"
                class="attachment-card"
              >
                <div
                  class="attachment-icon"
                  :data-type="file.type"
                >
                  <FileStack :size="21" />
                </div>

                <div class="attachment-info">
                  <strong :title="file.name">
                    {{ file.name }}
                  </strong>

                  <small>
                    {{ file.type }} ·
                    {{ formatFileSize(file.size) }}
                  </small>

                  <span class="attachment-status">
                    Selected
                  </span>
                </div>

                <button
                  type="button"
                  class="attachment-remove"
                  title="Hide attachment preview"
                  :aria-label="`Hide ${file.name} preview`"
                  @click="removeAttachment(file.id)"
                >
                  <X :size="15" />
                </button>

              </div>
            </div>
"""
)


# ==========================================
# CONNECT PAPERCLIP BUTTON
# ==========================================

replace(
    '@click="documentLibrary?.openPicker()"',
    ':disabled="generating" @click="attachmentPicker?.click()"'
)


# ==========================================
# LIGHT AND DARK THEME STYLING
# ==========================================

css = """
/* ==========================================
   DOCUMENT ATTACHMENTS
   ========================================== */

.attachment-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 9px;
  padding: 12px 14px 5px;
  max-height: 180px;
  overflow-y: auto;
}

.attachment-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px;
  min-width: 0;
  width: 255px;
  max-width: 100%;
  border: 1px solid rgb(130 130 160 / 25%);
  border-radius: 12px;
  background: rgb(130 130 160 / 8%);
  transition: background 150ms ease;
}

.attachment-card:hover {
  background: rgb(130 130 160 / 13%);
}

.attachment-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 44px;
  flex-shrink: 0;
  background: #dc5264;
  color: #ffffff;
  border-radius: 9px;
}

.attachment-icon[data-type="TXT"] {
  background: #4778db;
}

.attachment-icon[data-type="MD"] {
  background: #7861d7;
}

.attachment-info {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  gap: 3px;
}

.attachment-info strong {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.attachment-info small {
  font-size: 11px;
  opacity: 0.75;
}

.attachment-status {
  font-size: 10px;
  font-weight: 500;
  opacity: 0.75;
}

.attachment-remove {
  display: grid;
  place-items: center;
  align-self: flex-start;
  flex-shrink: 0;
  height: 23px;
  width: 23px;
  border-radius: 6px;
  opacity: 0.65;
}

.attachment-remove:hover {
  opacity: 1;
  background: rgb(130 130 160 / 20%);
}

.attachment-remove:focus-visible {
  outline: 2px solid #8b7cff;
}

[data-theme="dark"] .attachment-card {
  background: #303346;
  border-color: #41465a;
}

[data-theme="dark"] .attachment-info strong {
  color: #f1f1fa;
}

[data-theme="dark"] .attachment-info small {
  color: #aab0c4;
}

@media (max-width: 560px) {
  .attachment-card {
    width: 100%;
  }

  .attachment-list {
    padding: 10px;
  }
}

"""

replace("</style>", css + "\n</style>")


# ==========================================
# SAVE COMPLETE UPDATED APP.VUE
# ==========================================

backup = path.with_name("App.vue.bak")

if not backup.exists():
    backup.write_text(original, encoding="utf-8")

path.write_text(source, encoding="utf-8")

print()
print("======================================")
print(" ATTACHMENT UPGRADE SUCCESSFUL")
print("======================================")
print("Updated:", path)
print("Backup:", backup)
print()
print("Run npm.cmd run dev")
