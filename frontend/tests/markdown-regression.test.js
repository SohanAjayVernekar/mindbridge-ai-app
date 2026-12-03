import assert from 'node:assert/strict'
import test from 'node:test'
import { renderMarkdown } from '../src/markdownCore.js'

test('response renderer preserves readable paragraphs, headings and tables', () => {
  const html = renderMarkdown('# Summary\n\nA clear answer.\n\n| A | B |\n| - | - |\n| 1 | 2 |', true)
  assert.match(html, /<h1>Summary<\/h1>/)
  assert.match(html, /A clear answer\./)
  assert.match(html, /role="region" aria-label="Scrollable table"/)
  assert.match(html, /<td>1<\/td>/)
})

test('code answers include copy, preview and download actions', () => {
  const html = renderMarkdown('```python\nprint("hello")\n```', true)
  assert.match(html, /data-language="python"/)
  assert.match(html, /data-code-action="copy"/)
  assert.match(html, /data-code-action="fullscreen"/)
  assert.match(html, /data-code-action="download"/)
  assert.match(html, /class="hljs-string">&quot;hello&quot;/)
})

test('Mermaid gets an explicit render action and math renders through KaTeX', () => {
  const html = renderMarkdown('```mermaid\nsequenceDiagram\nA->>B: request\n```\n\n$E=mc^2$', true)
  assert.match(html, /data-code-action="diagram"/)
  assert.match(html, /class="katex"/)
})

test('raw HTML and embedded images are not emitted as active markup', () => {
  const html = renderMarkdown('<script>alert(1)</script>\n\n![secret](https://example.invalid/secret.png)', true)
  assert.doesNotMatch(html, /<script>/)
  assert.doesNotMatch(html, /<img\b/i)
  assert.match(html, /&lt;script&gt;/)
})
