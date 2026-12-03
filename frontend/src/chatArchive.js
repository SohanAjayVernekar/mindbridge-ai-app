import { downloadFile } from './download.js'

export function matchesChat(chat, query) {
  const matches = value => typeof value === 'string' && value.toLowerCase().includes(query)
  return matches(chat.title) || chat.messages.some(message =>
    matches(message.content) || message.versions?.some(version => matches(version.content)),
  )
}

export function creationDate(value) {
  if (value == null) return 'Unknown'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Unknown' : date.toISOString()
}

function exportName(title) {
  const slug = (title || '').normalize('NFKC')
    .replace(/[^\p{L}\p{N}_-]+/gu, '-')
    .replace(/^-+|-+$/g, '')
  return `mindbridge-ai-${Array.from(slug).slice(0, 80).join('') || 'conversation'}`
}

function escapeMarkdown(text) {
  return text.replace(/[\\`*_{}[\]()<>#+.!|~&-]/g, '\\$&')
}

function closeOpenFence(content) {
  let fence
  for (const line of content.split(/\r?\n/)) {
    const match = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line)
    if (!match) continue
    const [, marker, rest] = match
    if (!fence && (marker[0] === '~' || !rest.includes('`'))) fence = marker
    else if (fence && marker[0] === fence[0] && marker.length >= fence.length && !rest.trim()) {
      fence = undefined
    }
  }
  return fence ? `${content}\n${fence}` : content
}

export function serializeChat(chat, format) {
  const filename = `${exportName(chat.title)}.${format}`
  if (format === 'json') {
    return { filename, type: 'application/json', content: JSON.stringify(chat, null, 2) }
  }

  const markdown = format === 'md'
  const title = String(chat.title || 'Conversation').replace(/\s+/g, ' ')
  const header = markdown ? `# ${escapeMarkdown(title)}` : title
  const sections = [header, `Created: ${creationDate(chat.createdAt)}`]
  for (const { role, content, ...metadata } of chat.messages) {
    const label = role === 'user' ? 'User' : 'MindBridge AI'
    const heading = markdown ? `## ${label}` : `${label}:`
    const { versions, ...detailsMetadata } = metadata
    const details = Object.keys(detailsMetadata).length
      ? `\n\nMetadata: ${markdown ? escapeMarkdown(JSON.stringify(detailsMetadata)) : JSON.stringify(detailsMetadata)}`
      : ''
    const body = markdown ? closeOpenFence(content || '') : content || ''
    sections.push(`${heading}${details}\n\n${body}`)
    for (const [index, version] of (versions || []).entries()) {
      const label = `Answer version ${index >= metadata.versionIndex ? index + 2 : index + 1}`
      const { content: answer, ...versionMetadata } = version
      const metadataText = JSON.stringify(versionMetadata)
      sections.push([
        markdown ? `### ${label}` : `${label}:`,
        `Metadata: ${markdown ? escapeMarkdown(metadataText) : metadataText}`,
        markdown ? closeOpenFence(answer || '') : answer || '',
      ].join('\n\n'))
    }
  }
  return {
    filename,
    type: `${markdown ? 'text/markdown' : 'text/plain'};charset=utf-8`,
    content: `${sections.join('\n\n')}\n`,
  }
}

export function downloadChat(chat, format) {
  const { filename, type, content } = serializeChat(chat, format)
  downloadFile(filename, type, content)
}
