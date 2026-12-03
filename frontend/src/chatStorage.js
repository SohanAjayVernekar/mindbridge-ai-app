export const CHAT_STORAGE_KEY = 'devassist_chats_v1'

export function readChatArchive(storage = localStorage, key = CHAT_STORAGE_KEY) {
  const raw = storage.getItem(key)
  if (raw === null) return { chats: [], activeChatId: null }

  const archive = JSON.parse(raw)
  if (!Array.isArray(archive?.chats) || archive.chats.some(chat =>
    typeof chat?.id !== 'string' || !Array.isArray(chat.messages)
  )) {
    throw new Error('Unrecognized chat history format.')
  }
  return archive
}

export function saveChatUpdate(archive, chat, baseline, createId) {
  const stored = archive.chats.find(item => item.id === chat.id)
  const current = JSON.stringify(chat)
  if (current === baseline) return stored
  if (stored && current === JSON.stringify(stored)) return stored

  if (JSON.stringify(stored) !== baseline) {
    // If another tab changed or deleted this chat, save the local work as
    // a separate branch instead of replacing or silently restoring their copy.
    const branch = {
      ...chat,
      id: createId(),
      title: `${(chat.title || 'Conversation').slice(0, 76)} (recovered branch)`,
      createdAt: Date.now(),
      parentChatId: chat.id,
    }
    archive.chats.unshift(branch)
    return branch
  }

  if (stored) archive.chats[archive.chats.indexOf(stored)] = chat
  else archive.chats.unshift(chat)
  return chat
}
