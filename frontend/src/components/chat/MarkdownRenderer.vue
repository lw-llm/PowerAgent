<template>
  <div class="md-content" v-html="rendered" />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js'

const props = defineProps<{ content: string }>()

const md: MarkdownIt = new MarkdownIt({
  html: false,
  linkify: true,
  typographer: true,
  highlight(str: string, lang: string): string {
    if (lang && hljs.getLanguage(lang)) {
      try {
        return (
          '<pre class="hljs"><code>' +
          hljs.highlight(str, { language: lang, ignoreIllegals: true }).value +
          '</code></pre>'
        )
      } catch { /* ignore */ }
    }
    return '<pre class="hljs"><code>' + md.utils.escapeHtml(str) + '</code></pre>'
  },
})

const rendered = computed(() => md.render(props.content))
</script>

<style scoped>
.md-content {
  color: inherit;
  font-size: inherit;
  line-height: 1.75;
}

.md-content :deep(p) { margin: 0 0 9px; }
.md-content :deep(p:last-child) { margin-bottom: 0; }
.md-content :deep(h1),
.md-content :deep(h2),
.md-content :deep(h3) {
  margin: 14px 0 7px;
  color: var(--pa-ink);
  font-weight: 750;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.md-content :deep(h1) { font-size: 18px; }
.md-content :deep(h2) { font-size: 16px; }
.md-content :deep(h3) { font-size: 14px; }
.md-content :deep(pre.hljs) {
  padding: 12px 14px;
  margin: 9px 0;
  overflow-x: auto;
  font-size: 12px;
  background: #101828;
  border: 1px solid #273449;
  border-radius: 9px;
}
.md-content :deep(pre.hljs code) {
  color: #e5e7eb;
  background: transparent;
}
.md-content :deep(code:not(pre code)) {
  padding: 1px 5px;
  font-size: 12px;
  color: #92400e;
  background: #fef3c7;
  border-radius: 4px;
}
.md-content :deep(ul),
.md-content :deep(ol) {
  padding-left: 19px;
  margin: 5px 0 9px;
}
.md-content :deep(li) {
  margin: 3px 0;
}
.md-content :deep(blockquote) {
  padding: 8px 12px;
  margin: 9px 0;
  color: var(--pa-text-soft);
  background: #f8f3e9;
  border-left: 3px solid var(--pa-amber);
  border-radius: 0 8px 8px 0;
}
.md-content :deep(a) {
  color: var(--pa-primary-strong);
  text-decoration: underline;
  text-underline-offset: 2px;
}
.md-content :deep(table) {
  width: 100%;
  margin: 10px 0;
  font-size: 12px;
  border-collapse: collapse;
}
.md-content :deep(th),
.md-content :deep(td) {
  padding: 7px 9px;
  text-align: left;
  border: 1px solid var(--pa-line);
}
.md-content :deep(th) {
  color: var(--pa-text-soft);
  font-weight: 700;
  background: #f4eee1;
}
.md-content :deep(hr) {
  margin: 14px 0;
  border: 0;
  border-top: 1px solid var(--pa-line);
}
</style>
