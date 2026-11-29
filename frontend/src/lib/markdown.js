// A small reader for the run page that splits the agent's markdown and diffs into plain-text pieces. The page renders
// each piece as text, so nothing written by the agent or its model ever becomes HTML.
// Markdown: headings, lists (with each item's depth), fenced code and paragraphs; inline `code` and **bold** are parts.

export function markdownBlocks(text) {
  const blocks = [];
  let fence = null; // the lines of an open code block
  let previousBlank = true;
  for (const line of text.split('\n')) {
    const lastBlock = blocks.at(-1);
    if (line.trimStart().startsWith('```')) { // a fence opens or closes a code block
      if (fence) blocks.push({ kind: 'code', text: fence.join('\n') });
      fence = fence ? null : [];
    } else if (fence) fence.push(line);
    else if (/^#{1,6} /.test(line)) {
      blocks.push({ kind: 'heading', level: line.indexOf(' '), parts: inlineParts(line.slice(line.indexOf(' ') + 1)) });
    } else if (/^\s*([-*]|\d+\.) /.test(line)) {
      const item = { depth: Math.floor(line.search(/\S/) / 2), parts: inlineParts(line.replace(/^\s*([-*]|\d+\.) /, '')) };
      if (lastBlock?.kind === 'list') lastBlock.items.push(item);
      else blocks.push({ kind: 'list', items: [item] });
    } else if (line.trim() && !previousBlank && /^\s/.test(line) && lastBlock?.kind === 'list') {
      lastBlock.items.at(-1).parts.push(...inlineParts(` ${line.trim()}`)); // an indented line continues its item
    } else if (line.trim() && !previousBlank && lastBlock?.kind === 'paragraph') {
      lastBlock.parts.push(...inlineParts(` ${line.trim()}`)); // a wrapped line continues its paragraph
    } else if (line.trim()) blocks.push({ kind: 'paragraph', parts: inlineParts(line) });
    previousBlank = !line.trim();
  }
  if (fence) blocks.push({ kind: 'code', text: fence.join('\n') }); // an unclosed fence runs to the end
  return blocks;
}

function inlineParts(text) {
  // With one capture group, split puts the matched spans at the odd indices.
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((part, index) =>
    index % 2 === 0 ? { style: 'text', text: part }
      : part.startsWith('`') ? { style: 'code', text: part.slice(1, -1) } : { style: 'strong', text: part.slice(2, -2) });
}

// Each line of a unified diff with its role, for colouring; a file header is shown without its timestamp.
export function diffLines(patch) {
  return patch.replace(/\n$/, '').split('\n').map((line) =>
    /^(---|\+\+\+) /.test(line) ? { role: 'file', text: line.split('\t')[0] }
      : { role: { '+': 'added', '-': 'removed', '@': 'hunk' }[line[0]] ?? 'context', text: line });
}
