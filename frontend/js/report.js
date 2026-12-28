/* Small Markdown renderer. Builds DOM nodes with textContent only, so model output can never inject HTML. */
function inline(parent, text) {
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
    if (!part) continue;
    const tag = part.startsWith('**') && part.endsWith('**') ? 'strong' : part.startsWith('`') && part.endsWith('`') ? 'code' : null;
    if (!tag) { parent.append(part); continue; }
    const el = document.createElement(tag);
    el.textContent = tag === 'strong' ? part.slice(2, -2) : part.slice(1, -1);
    parent.append(el);
  }
}

export function renderReport(target, markdown) {
  target.replaceChildren();
  let list = null;
  for (const raw of markdown.split('\n')) {
    const line = raw.trim();
    const heading = line.match(/^(#{1,6})\s+(.*)/);
    const item = line.match(/^(?:([-*])|\d+\.)\s+(.*)/);
    if (item) {
      const type = item[1] ? 'UL' : 'OL';
      if (list?.tagName !== type) target.append((list = document.createElement(type)));
      const li = document.createElement('li');
      inline(li, item[2]);
      list.append(li);
      continue;
    }
    list = null;
    if (!line) continue;
    const el = document.createElement(heading ? `h${Math.min(heading[1].length + 1, 4)}` : 'p');
    inline(el, heading ? heading[2] : line);
    target.append(el);
  }
}
