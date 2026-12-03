import assert from 'node:assert/strict'
import test from 'node:test'
import { resolveDocumentContext } from '../src/documentContext.js'

test('follow-up turns retain selected attachment document IDs', () => {
  const messages = [
    { role: 'user', content: 'Compare these PDFs', documentIds: ['pdf-a', 'pdf-b'] },
    { role: 'assistant', content: 'Here is the comparison.' },
  ]
  assert.deepEqual(resolveDocumentContext([], messages), ['pdf-a', 'pdf-b'])
})

test('newly attached documents replace the previous selected set and remove duplicates', () => {
  const messages = [{ role: 'user', documentIds: ['old-pdf'] }]
  assert.deepEqual(resolveDocumentContext(['new-pdf', 'new-pdf'], messages), ['new-pdf'])
})

test('an explicitly cleared conversation context stays clear', () => {
  const messages = [{ role: 'user', documentIds: ['old-pdf'] }]
  assert.deepEqual(resolveDocumentContext([], messages, []), [])
})

test('legacy chats without selected document IDs keep global retrieval behavior', () => {
  assert.deepEqual(resolveDocumentContext([], [
    { role: 'user', content: 'Explain this error', attachments: [] },
    { role: 'assistant', content: 'Check the traceback.' },
  ]), [])
})
