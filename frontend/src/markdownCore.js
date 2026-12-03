import MarkdownIt from 'markdown-it'
import { katex } from '@mdit/plugin-katex'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import cpp from 'highlight.js/lib/languages/cpp'
import csharp from 'highlight.js/lib/languages/csharp'
import css from 'highlight.js/lib/languages/css'
import go from 'highlight.js/lib/languages/go'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import markdown from 'highlight.js/lib/languages/markdown'
import php from 'highlight.js/lib/languages/php'
import plaintext from 'highlight.js/lib/languages/plaintext'
import python from 'highlight.js/lib/languages/python'
import ruby from 'highlight.js/lib/languages/ruby'
import rust from 'highlight.js/lib/languages/rust'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import xml from 'highlight.js/lib/languages/xml'
import yaml from 'highlight.js/lib/languages/yaml'

const common = { bash, cpp, csharp, css, go, java, javascript, json, markdown, php, plaintext, python, ruby, rust, sql, typescript, xml, yaml }
for (const [name, language] of Object.entries(common)) hljs.registerLanguage(name, language)

let allLanguages
let loadingLanguages

const md = new MarkdownIt({
  html: false,
  breaks: true,
  linkify: true,
  highlight(code, language) {
    const highlighter = allLanguages || hljs
    if (!highlighter.getLanguage(language)) return ''
    return highlighter.highlight(code, { language, ignoreIllegals: true }).value
  },
})
md.disable('image')
md.use(katex, { trust: false, throwOnError: false, maxExpand: 100, maxSize: 20 })

const fence = md.renderer.rules.fence
md.renderer.rules.fence = (tokens, index, options, env, renderer) => {
  const language = tokens[index].info.trim().split(/\s+/)[0].toLowerCase()
  const label = md.utils.escapeHtml(language || 'Code')
  return `
    <div class="code-container" data-language="${label}">
      <div class="code-header">
        <span>${label}</span>
        <div class="code-actions">
          ${language === 'mermaid' ? '<button type="button" data-code-action="diagram">Render diagram</button>' : ''}
          <button type="button" data-code-action="copy">Copy code</button>
          <button type="button" data-code-action="fullscreen">Full screen</button>
          <button type="button" data-code-action="download">Download code</button>
        </div>
      </div>
      ${fence(tokens, index, options, env, renderer)}
    </div>
  `
}

md.renderer.rules.table_open = (tokens, i) => {
  // The first inline token after table_open holds the first column heading.
  const firstHeader = tokens[i + 4]?.content.trim().toLowerCase()
  const architecture = firstHeader === 'architecture layer'
  const style = architecture ? 'markdown-table architecture-table' : 'markdown-table'
  const label = architecture ? 'Architecture by document' : 'Scrollable table'
  return '<div class="' + style + '" tabindex="0" role="region" aria-label="' + label + '"><table>'
}
md.renderer.rules.table_close = () => '</table></div>'

// Convert only citation links whose ordinal resolves in this answer's own source list.
md.core.ruler.after('inline', 'document_citations', state => {
  for (const block of state.tokens) {
    if (block.type !== 'inline') continue
    const tokens = block.children
    for (let i = 0; i < tokens.length; i++) {
      if (tokens[i].type !== 'link_open') continue
      const match = /^#source-([1-9]\d*)$/.exec(tokens[i].attrGet('href') || '')
      if (!match) continue
      const index = Number(match[1]) - 1
      let close = i + 1
      while (close < tokens.length && tokens[close].type !== 'link_close') close++
      if (close === tokens.length) continue
      const source = state.env.sources?.[index]
      if (!source?.document_id || !source.filename) {
        tokens.splice(close, 1)
        tokens.splice(i, 1)
        continue
      }
      const citation = new state.Token('document_citation', '', 0)
      citation.meta = { index, source }
      tokens.splice(i, close - i + 1, citation)
    }
  }
})

md.renderer.rules.document_citation = (tokens, i) => {
  const { index, source } = tokens[i].meta
  const filename = md.utils.escapeHtml(source.filename)
  const page = Number.isInteger(source.page) && source.page > 0 ? ', p. ' + source.page : ''
  return '<button type="button" class="document-citation" data-source-index="' + index
    + '" aria-label="Open ' + filename + page + '">' + filename + page + '</button>'
}

export function renderMarkdown(content, complete, reload, sources = []) {
  const env = { sources }
  const tokens = md.parse(content || '', env)
  const missingLanguage = token => {
    const language = token.info.trim().split(/\s+/)[0].toLowerCase()
    return token.type === 'fence' && language && language !== 'mermaid' && !hljs.getLanguage(language)
  }
  if (complete && !allLanguages && tokens.some(missingLanguage)) {
    loadingLanguages ??= import('highlight.js').then(module => { allLanguages = module.default })
    loadingLanguages.then(reload).catch(() => {})
  }
  return md.renderer.render(tokens, md.options, env)
}
