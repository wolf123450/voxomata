import MarkdownIt from 'markdown-it'

// `html: false` turns tags into text, and markdown-it refuses script links, so what a session wrote is safe to show.
const md = new MarkdownIt({ html: false, linkify: false, breaks: true }).disable('image')
md.renderer.rules.table_open = () => '<div class="table"><table>'
md.renderer.rules.table_close = () => '</table></div>'

export function renderMarkdown(text: string): string {
  return md.render(text)
}
