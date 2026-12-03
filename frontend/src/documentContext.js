function uniqueIds(values) {
  return [...new Set((values || []).filter(value => typeof value === 'string' && value.trim()))]
}

export function messageDocumentIds(message) {
  const attached = uniqueIds((message?.attachments || []).map(file => file.documentId))
  return attached.length ? attached : uniqueIds(message?.documentIds)
}

export function resolveDocumentContext(attachedDocumentIds, messages = [], existingContext) {
  const newlyAttached = uniqueIds(attachedDocumentIds)
  if (newlyAttached.length) return newlyAttached
  if (Array.isArray(existingContext)) return uniqueIds(existingContext)

  const previousUserMessage = [...messages].reverse().find(message =>
    message?.role === 'user' && messageDocumentIds(message).length,
  )
  return messageDocumentIds(previousUserMessage)
}
