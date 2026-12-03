export function answerSnapshot({ role, versions, versionIndex, ...answer }) {
  return { ...answer, pending: false }
}

export function archiveAnswer(message) {
  const versions = [...(message.versions || [])]
  versions.splice(message.versionIndex ?? versions.length, 0, answerSnapshot(message))
  return versions
}

export function selectAnswerVersion(message, index) {
  const versions = archiveAnswer(message)
  const answer = versions[index]
  if (!answer) return message

  // Keep a single copy of the current version at the top level.
  versions.splice(index, 1)
  return { ...answer, role: 'assistant', versions, versionIndex: index }
}
