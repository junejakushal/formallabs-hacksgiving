// A small reader for the run page that splits the agent's markdown, diffs and PoC bytes into plain-text pieces. The
// page renders each piece as text, so nothing written by the agent or its model ever becomes HTML.
// Markdown: headings, lists (with each item's depth), fenced code (with its fence's language, such as `diff`), tables and
// paragraphs; inline `code` and **bold** (which may hold code) are parts.
// NOTE. A code block closes only on a fence at least as long as the one that opened it, so a block fenced with four
// backticks keeps the three-backtick fences inside it.

export function markdownBlocks(text) {
  const blocks = [];
  let fence = null; // the open code block: its opening fence's delimiter, its language and its lines
  let previousBlank = true;
  for (const line of text.split('\n')) {
    const lastBlock = blocks.at(-1);
    const fenceDelimiter = line.trimStart().match(/^`{3,}/)?.[0];
    if (fence) {
      // only a fence alone on its line, as long as the opening one or longer, closes the block
      if (fenceDelimiter?.length >= fence.delimiter.length && !line.trim().slice(fenceDelimiter.length)) {
        blocks.push({ kind: 'code', language: fence.language, text: fence.lines.join('\n') });
        fence = null;
      } else fence.lines.push(line);
    } else if (fenceDelimiter) fence = { delimiter: fenceDelimiter, language: line.trim().slice(fenceDelimiter.length).trim(), lines: [] };
    else if (/^#{1,6} /.test(line)) {
      blocks.push({ kind: 'heading', level: line.indexOf(' '), parts: inlineParts(line.slice(line.indexOf(' ') + 1)) });
    } else if (line.trimStart().startsWith('|')) { // a table row; the first row is the header
      const cells = line.trim().replace(/^\||\|$/g, '').split('|').map((cell) => cell.trim());
      if (lastBlock?.kind !== 'table') blocks.push({ kind: 'table', headerCells: cells.map(inlineParts), rows: [] });
      else if (!cells.every((cell) => /^:?-+:?$/.test(cell))) lastBlock.rows.push(cells.map(inlineParts)); // not the rule under the header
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
  if (fence) blocks.push({ kind: 'code', language: fence.language, text: fence.lines.join('\n') }); // an unclosed fence runs to the end
  return blocks;
}

function inlineParts(text) {
  // With one capture group, split puts the matched spans at the odd indices; bold text is split again for its code.
  return text.split(/(`[^`]+`|\*\*.+?\*\*)/).map((part, index) =>
    index % 2 === 0 ? { style: 'text', text: part }
      : part.startsWith('`') ? { style: 'code', text: part.slice(1, -1) } : { style: 'strong', parts: inlineParts(part.slice(2, -2)) });
}

// Each line of a unified diff with its role, for colouring; a file header is shown without its timestamp. A removed
// line and the added line in the same place of the same change also carry `parts`: the text before, in and after the
// tokens that differ, so the page can mark the change itself.
export function diffLines(patch) {
  const lines = patch.replace(/\n$/, '').split('\n').map((line) =>
    /^(---|\+\+\+) /.test(line) ? { role: 'file', text: line.split('\t')[0] }
      : { role: { '+': 'added', '-': 'removed', '@': 'hunk' }[line[0]] ?? 'context', text: line });
  lines.forEach((line, removedStart) => {
    if (line.role !== 'removed' || lines[removedStart - 1]?.role === 'removed') return; // only the first line of a run of removals
    let addedStart = removedStart;
    while (lines[addedStart]?.role === 'removed') addedStart++;
    // pair the run's removed lines in order with the added lines right after it
    for (let pairOffset = 0; lines[removedStart + pairOffset].role === 'removed' && lines[addedStart + pairOffset]?.role === 'added'; pairOffset++) {
      markChangedTokens(lines[removedStart + pairOffset], lines[addedStart + pairOffset]);
    }
  });
  return lines;
}

function markChangedTokens(removedLine, addedLine) {
  // words, runs of spaces and runs of punctuation, so that `>` and `>=` differ as whole tokens
  const [removedTokens, addedTokens] = [removedLine, addedLine].map((line) => line.text.slice(1).match(/\w+|\s+|[^\w\s]+/g) ?? []);
  const shorterTokenCount = Math.min(removedTokens.length, addedTokens.length);
  let sharedPrefixTokens = 0; // tokens the two lines share at the start
  while (sharedPrefixTokens < shorterTokenCount && removedTokens[sharedPrefixTokens] === addedTokens[sharedPrefixTokens]) sharedPrefixTokens++;
  let sharedSuffixTokens = 0; // and at the end, not overlapping the start
  while (sharedSuffixTokens < shorterTokenCount - sharedPrefixTokens
         && removedTokens.at(-1 - sharedSuffixTokens) === addedTokens.at(-1 - sharedSuffixTokens)) sharedSuffixTokens++;
  for (const [line, tokens] of [[removedLine, removedTokens], [addedLine, addedTokens]]) {
    line.parts = [line.text[0] + tokens.slice(0, sharedPrefixTokens).join(''),
      tokens.slice(sharedPrefixTokens, tokens.length - sharedSuffixTokens).join(''), tokens.slice(tokens.length - sharedSuffixTokens).join('')];
  }
}

// The PoC's bytes as hexdump rows of `width` bytes, each beside its printable ASCII ('.' for any other byte).
export function hexRows(hex, width) {
  const bytes = hex.match(/../g) ?? [];
  return Array.from({ length: Math.ceil(bytes.length / width) }, (_, row) => {
    const rowBytes = bytes.slice(row * width, (row + 1) * width);
    const ascii = rowBytes.map((byte) => parseInt(byte, 16)).map((code) => (code >= 0x20 && code < 0x7f ? String.fromCharCode(code) : '.'));
    return { hex: rowBytes.join(' ').padEnd(width * 3 - 1), ascii: ascii.join('') };
  });
}
