import assert from 'node:assert/strict'
import test from 'node:test'
import { archiveAnswer, selectAnswerVersion } from '../src/answerVersions.js'
import { matchesChat, serializeChat } from '../src/chatArchive.js'
import { CHAT_STORAGE_KEY, readChatArchive, saveChatUpdate } from '../src/chatStorage.js'

const createChat = (id, title = id) => ({ id, title, createdAt: 12345, messages: [] })
const stored = value => ({ getItem: key => key === CHAT_STORAGE_KEY ? value : null })

test('reads legacy saved history and rejects an unrecognized archive before writing', () => {
  const archive = { chats: [createChat('original')], activeChatId: 'original' }
  assert.deepEqual(readChatArchive(stored(JSON.stringify(archive))), archive)
  assert.throws(() => readChatArchive(stored('{"chats":[{"title":"old data"}]}')))
})

test('a stale tab saves only its edited chat and leaves unrelated records intact', () => {
  const first = createChat('first')
  const other = createChat('other', 'Changed elsewhere')
  const archive = { chats: [first, other] }
  const update = { ...first, title: 'Changed here' }
  saveChatUpdate(archive, update, JSON.stringify(first))
  assert.deepEqual(archive.chats, [update, other])
})

test('conflicting same-chat updates preserve both copies; a stale selection does not resurrect a deletion', () => {
  const before = createChat('first')
  const elsewhere = { ...before, title: 'Remote version' }
  const local = { ...before, title: 'Local version' }
  const archive = { chats: [elsewhere] }
  const branch = saveChatUpdate(archive, local, JSON.stringify(before), () => 'recovered')
  assert.equal(branch.id, 'recovered')
  assert.equal(branch.parentChatId, 'first')
  assert.deepEqual(archive.chats, [branch, elsewhere])
  const deletedArchive = { chats: [] }
  assert.equal(saveChatUpdate(deletedArchive, before, JSON.stringify(before)), undefined)
  assert.deepEqual(deletedArchive.chats, [])
})

test('answer versions, search and exports keep the selected and previous answers', () => {
  const message = {
    role: 'assistant',
    content: 'Latest answer',
    versions: [{ content: 'Previous answer\n\n```python\nprint(1)', stopped: true }],
    versionIndex: 1,
  }
  const older = selectAnswerVersion(message, 0)
  assert.equal(older.content, message.versions[0].content)
  assert.deepEqual(archiveAnswer(older).map(item => item.content), [older.content, message.content])
  const chat = { ...createChat('conversation', '../CON?'), messages: [{ role:'user', content:'Python question' }, message] }
  for (const term of ['con', 'python question', 'previous answer', 'latest answer']) {
    assert.equal(matchesChat(chat, term), true)
  }
  assert.equal(matchesChat(chat, 'absent'), false)
  const markdown = serializeChat(chat, 'md')
  assert.equal(markdown.filename, 'mindbridge-ai-CON.md')
  assert.ok(markdown.content.endsWith('print(1)\n```\n'))
  assert.match(serializeChat(chat, 'txt').content, /"stopped":true/)
  assert.deepEqual(JSON.parse(serializeChat(chat, 'json').content), chat)
})
