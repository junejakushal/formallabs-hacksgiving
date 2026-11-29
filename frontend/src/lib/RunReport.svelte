<script>
  // The run page's investigation report: an outcome banner, then the agent's structured copy laid out as cards,
  // confirmed bugs first, or, for a report without one, its markdown as formatted text.
  // NOTE. Every string here is written by the agent or its model, and is rendered only as text, never as HTML.
  // NOTE. The dashboard checks each key's type but not that it is present, so a missing key is shown as absent.
  // NOTE. Three styles keep trust levels apart: a filled badge is a fact the host checked (a sanitizer report, the
  //       patch checks), a dashed "model:" badge and a panel with a grey rule are the model's unchecked claims, and a
  //       grey tag is neutral (the engine's kind, a PoC that did not reproduce).
  import { markdownBlocks, diffLines, hexRows } from './markdown.js';

  // unprovenCount: the engine's count of unproven obligations; investigationStartedAt: when the proofs finished
  let { details, report, status, placeholder, unprovenCount, investigationStartedAt } = $props();
  const CHECK_LABELS = {
    scope: "It changes only the recipe's sources, within the patch size cap",
    builds: 'The patched project builds',
    poc: 'The PoC no longer triggers a sanitizer report',
    engine: 'The verifier no longer lists the site, and lists no new one'
  };
  const ANALYSIS_FIELDS = [['To prove', 'obligation'], ['The code', 'code'], ['Path', 'path'], ['Why', 'cause_detail']];
  // The banner's headline when there is no structured copy, by report status
  const STATE_HEADLINES = { investigating: 'Investigating the failed proofs', skipped: 'Investigation skipped',
    'timed out': 'No investigation report', failed: 'The investigation failed', ready: 'Investigation report, as text only' };
  const HEX_ROW_BYTES = 8; // a hexdump row with its ASCII still fits a phone's width
  const findings = $derived(details?.findings ?? []);
  const confirmed = $derived(findings.filter((finding) => finding.verdict === 'confirmed'));
  const patchesPassed = $derived(confirmed.filter((finding) => finding.patch_checked).length);
  const patchesWritten = $derived(confirmed.filter((finding) => finding.patch).length);
  // The banner's second clause: what became of the confirmed bugs' patches, green only when every bug has a passing one
  const patchOutcome = $derived(!patchesWritten ? (confirmed.length === 1 ? 'no patch was written' : 'no patches were written')
    : confirmed.length === 1 ? `its patch ${patchesPassed ? 'passed' : 'did not pass'} every check`
    : `${patchesPassed} of ${count(patchesWritten, 'patch', 'patches')} passed every check`);
  const groups = $derived(details?.investigation ?? []);
  // The investigated groups: one with a sanitizer-confirmed PoC first, then the model's likely bugs, else in the engine's order
  const investigated = $derived(groups.filter((group) => group.entry).sort((first, second) => groupSortRank(first) - groupSortRank(second)));
  const funnel = $derived(details ? [
    ['unproven (engine)', unprovenCount], ['groups', groups.length], ['investigated', groups.filter((group) => group.entry).length],
    ['PoC attempts', findings.length], ['sanitizer-confirmed', confirmed.length], ['patches passed', patchesPassed]
  ].filter(([, number]) => number != null) : []);
  const metaLine = $derived(details && [
    `Model's claims, not checked: ${count(groups.filter((group) => group.entry?.cause === 'likely bug').length, 'likely bug', 'likely bugs')}`,
    details.wall_s != null && `investigation ${formatDuration(details.wall_s)}`,
    details.usd != null && `$${details.usd.toFixed(2)} model cost`
  ].filter(Boolean).join(' · '));
  let copiedHex = $state('');
  let nowMilliseconds = $state(Date.now());
  const reportStatusNote = $derived(status === 'ready' ? "This run's worker sent the report without its structured copy, so the page "
    + 'cannot count or lay out its results. The report is below.' : placeholder);
  const elapsedSinceProofs = $derived(status === 'investigating' && investigationStartedAt
    ? formatDuration(Math.max(0, nowMilliseconds - Date.parse(investigationStartedAt)) / 1000) : null);

  $effect(() => { // while the investigation runs, the elapsed time ticks
    if (status !== 'investigating') return;
    const timer = setInterval(() => { nowMilliseconds = Date.now(); }, 1000);
    return () => clearInterval(timer);
  });

  function count(number, singular, plural) {
    return `${number} ${number === 1 ? singular : plural}`;
  }

  function formatDuration(seconds) {
    return `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s`;
  }

  // The PoC attempts at one of the group's lines, for the same harness
  function attemptsAt(group) {
    return findings.filter((finding) => finding.harness === group.harness && finding.file === group.file && group.lines?.includes(finding.line));
  }

  function groupSortRank(group) {
    return attemptsAt(group).some((finding) => finding.verdict === 'confirmed') ? 0 : group.entry.cause === 'likely bug' ? 1 : 2;
  }

  // The items in lists by their reason, each reason once, in the order first seen
  function groupByReason(items, reasonOf) {
    const itemsByReason = new Map();
    for (const item of items) {
      if (!itemsByReason.has(reasonOf(item))) itemsByReason.set(reasonOf(item), []);
      itemsByReason.get(reasonOf(item)).push(item);
    }
    return [...itemsByReason];
  }

  // A one-line change's caption: the tokens it replaces and their replacement, else how many lines it changes
  function patchCaption(lines) {
    const [removed, added] = ['removed', 'added'].map((role) => lines.filter((line) => line.role === role));
    const [removedText, addedText] = [removed[0]?.parts?.[1].trim(), added[0]?.parts?.[1].trim()];
    return removed.length === 1 && added.length === 1 && removedText && addedText ? { removedText, addedText }
      : { counts: `${count(removed.length, 'line', 'lines')} removed, ${added.length} added` };
  }

  async function copyHex(hex) {
    await navigator.clipboard.writeText(hex);
    copiedHex = hex;
  }
</script>

{#snippet inline(parts)}{#each parts as part}{#if part.style === 'code'}<code>{part.text}</code>{:else if part.style === 'strong'}<strong>{@render inline(part.parts)}</strong>{:else}{part.text}{/if}{/each}{/snippet}

<!-- headingBase: markdown's level-1 heading becomes h(headingBase + 1), so it sits under the page's own headings -->
{#snippet markdown(text, headingBase)}
  <div class="markdown">
    {#each markdownBlocks(text) as block, index (index)}
      {#if block.kind === 'code'}<pre>{block.text}</pre>
      {:else if block.kind === 'heading'}<svelte:element this={`h${Math.min(block.level + headingBase, 6)}`}>{@render inline(block.parts)}</svelte:element>
      {:else if block.kind === 'list'}<ul>{#each block.items as item, itemIndex (itemIndex)}<li style:margin-left="{item.depth * 1.2}em">{@render inline(item.parts)}</li>{/each}</ul>
      {:else if block.kind === 'table'}
        <div class="table-scroll"><table>
          <thead><tr>{#each block.headerCells as cell, cellIndex (cellIndex)}<th>{@render inline(cell)}</th>{/each}</tr></thead>
          <tbody>{#each block.rows as row, rowIndex (rowIndex)}<tr>{#each row as cell, cellIndex (cellIndex)}<td>{@render inline(cell)}</td>{/each}</tr>{/each}</tbody>
        </table></div>
      {:else}<p>{@render inline(block.parts)}</p>{/if}
    {/each}
  </div>
{/snippet}

{#snippet location(file, lines)}<span class="location font-mono-code">{file}:{lines}</span>{/snippet}
{#snippet meta(item)}<p class="meta">in <code>{item.function}</code> · {item.kind}</p>{/snippet}

<section class="run-report" aria-labelledby="report-heading">
  <header class="report-head" class:bug={confirmed.length}>
    <h4 id="report-heading" class="outcome">
      {#if !details}{STATE_HEADLINES[status] ?? 'Investigation'}
      {:else if confirmed.length}{count(confirmed.length, 'bug', 'bugs')} confirmed by a sanitizer <span class="patch-outcome" class:passed={patchesPassed === confirmed.length}>· {patchOutcome}</span>
      {:else}No bug confirmed{/if}
    </h4>
    {#if !details && (reportStatusNote || elapsedSinceProofs)}
      <p class="note">{reportStatusNote}{elapsedSinceProofs ? ` ${elapsedSinceProofs} since the proofs finished; this page updates by itself.` : ''}</p>
    {:else if details && !confirmed.length}
      <p class="note">No PoC input was confirmed by a sanitizer report. A failed proof without one is not a bug, and not a proof of safety.{status === 'failed' ? ' The investigation stopped early; the full report says why.' : ''}</p>
    {/if}
    {#if funnel.length}
      <ol class="funnel" aria-label="From failed proofs to confirmed bugs">
        {#each funnel as [label, number] (label)}<li class:hit={label === 'sanitizer-confirmed' && number}><strong>{number}</strong><span>{label}</span></li>{/each}
      </ol>
      <p class="meta-line">A group is the unproven obligations of one kind in one function. {metaLine}</p>
    {/if}
  </header>

  {#if details}
    {#if confirmed.length}
      <h5>Confirmed by a sanitizer <span class="count">· {confirmed.length}</span></h5>
    {/if}
    {#each confirmed as finding, index (index)}
      {@const [message, ...frames] = (finding.sanitizer ?? '').split('\n')}
      <article class="card" id="confirmed-{index}">
        <div class="card-head">{@render location(finding.file, finding.line)}<span class="fact bug">✓ Sanitizer-confirmed</span></div>
        {#if message}<h6 class="headline">{message}</h6>{/if}
        {@render meta(finding)}
        <div class="grid">
          <div>
            {#if finding.poc_hex}
              <p class="label">PoC input · {finding.poc_hex.length / 2} bytes
                <button onclick={() => copyHex(finding.poc_hex)}>{copiedHex === finding.poc_hex ? 'Copied' : 'Copy hex'}</button></p>
              <pre class="hex">{#each hexRows(finding.poc_hex, HEX_ROW_BYTES) as row, rowIndex (rowIndex)}<span>{row.hex}  <span class="ascii">{row.ascii}</span></span>{/each}</pre>
            {/if}
            {#if finding.sanitizer}
              <p class="label">Sanitizer report, project frames</p>
              <div class="frames"><p>{message}</p><ol>{#each frames as frame, frameIndex (frameIndex)}<li>{frame.trim()}</li>{/each}</ol></div>
            {/if}
          </div>
          <div>
            {#if finding.patch}
              {@const lines = diffLines(finding.patch)}
              {@const caption = patchCaption(lines)}
              <p class="label">Suggested patch, written by the model</p>
              <p class="caption">{#if caption.removedText}Changes <code>{caption.removedText}</code> to <code>{caption.addedText}</code> on one line{:else}{caption.counts}{/if}</p>
              <pre class="diff">{#each lines as line, lineIndex (lineIndex)}<span class={line.role}>{#if line.parts}{line.parts[0]}<mark>{line.parts[1]}</mark>{line.parts[2]}{:else}{line.text}{/if}</span>{/each}</pre>
            {:else}<p class="label">No patch was written.</p>{/if}
          </div>
        </div>
        {#if finding.patch_checks}
          <div class="checks-block">
            <p class="label">Patch checks, run by the host
              <span class="fact {finding.patch_checked ? 'ok' : 'warn'}">{finding.patch_checked ? '✓ All checks passed' : 'Not all checks passed'}</span></p>
            <ul class="checks">
              {#each Object.entries(finding.patch_checks) as [name, result] (name)}
                <li class={result === 'passed' ? 'passed' : result.startsWith('failed') ? 'failed' : 'not-run'}>
                  {CHECK_LABELS[name] ?? name}{#if result !== 'passed'}: <span class="quiet">{result}</span>{/if}</li>
              {/each}
            </ul>
          </div>
        {/if}
      </article>
    {/each}

    <h5>Every failed proof <span class="count">· {groups.length}</span></h5>
    {#if investigated.length}
      <ul class="rows">
        {#each investigated as group, index (index)}
          {@const attempts = attemptsAt(group)}
          <li>
            <div class="row-head">
              {@render location(group.file, (group.lines ?? []).join(', '))}
              <span class="claim">model: {group.entry.cause}{group.entry.confidence != null ? ` · ${Math.round(group.entry.confidence * 100)}%` : ''}</span>
            </div>
            {@render meta(group)}
            {#if attempts.length}
              <div class="attempts">
                {#each attempts as attempt, attemptIndex (attemptIndex)}
                  {#if attempt.verdict === 'confirmed'}<a class="fact bug small" href="#confirmed-{confirmed.indexOf(attempt)}">PoC at line {attempt.line}: sanitizer-confirmed, see above ↑</a>
                  {:else}<span class={attempt.verdict === 'claimed unreachable' ? 'claim' : 'tag'}>PoC session at line {attempt.line}: {attempt.verdict}{#if attempt.submits != null}, {count(attempt.submits, 'input', 'inputs')} tried{/if}</span>{/if}
                {/each}
              </div>
            {/if}
            <details>
              <summary>Model's analysis, not checked</summary>
              <div class="model-text">
                <p class="model-label">Model's claim, not checked</p>
                <dl>
                  {#each ANALYSIS_FIELDS as [label, key] (key)}<dt>{label}</dt><dd>{group.entry[key]}</dd>{/each}
                  <dt>Cited lines</dt><dd class="font-mono-code">{group.entry.lines?.join(', ')}</dd>
                </dl>
              </div>
            </details>
          </li>
        {/each}
      </ul>
    {/if}
    {#each groupByReason(groups.filter((group) => !group.entry), (group) => group.status) as [reason, uninvestigated] (reason)}
      <p class="quiet">{count(uninvestigated.length, 'group was', 'groups were')} not investigated: {reason}. Their sites are under "Not investigated".</p>
    {/each}

    {#if findings.length > confirmed.length}
      <h5>Other PoC attempts <span class="count">· {findings.length - confirmed.length}</span></h5>
      <ul class="rows">
        {#each findings.filter((finding) => finding.verdict !== 'confirmed') as finding, index (index)}
          <li>
            <div class="row-head">
              {@render location(finding.file, finding.line)}
              {#if finding.verdict === 'claimed unreachable'}<span class="claim">model: unreachable</span>{:else}<span class="tag">{finding.verdict}</span>{/if}
              {#if finding.submits != null}<span class="quiet">{count(finding.submits, 'input', 'inputs')} tried</span>{/if}
            </div>
            {@render meta(finding)}
            {#if finding.claim}
              <details><summary>The model's claim that no input reaches it, not checked</summary>
                <div class="model-text"><p class="model-label">Model's claim, not checked</p>{@render markdown(finding.claim, 5)}</div></details>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}

    {#if details.not_investigated?.length}
      <h5>Not investigated <span class="count">· {details.not_investigated.length}</span></h5>
      {#each groupByReason(details.not_investigated, (entry) => entry.reason) as [reason, entries] (reason)}
        <details><summary>{count(entries.length, 'unproven entry', 'unproven entries')}: {reason}</summary>
          <ul class="compact">
            {#each entries as entry, index (index)}<li><span class="font-mono-code">{entry.file}:{entry.line}</span> <span class="quiet">{entry.kind}</span></li>{/each}
          </ul></details>
      {/each}
    {/if}
    <details open={status === 'failed'}><summary>The full report, as the agent wrote it</summary>
      <div class="model-text"><p class="model-label">The agent's report; its model's text is not checked</p>{@render markdown(report ?? '', 4)}</div></details>
  {:else if report}
    <details open={status === 'failed'}><summary>The agent's report</summary>
      <div class="model-text"><p class="model-label">The agent's report; its model's text is not checked</p>{@render markdown(report, 4)}</div></details>
  {:else if status === 'investigating'}
    {#each ['Confirmed by a sanitizer', 'Every failed proof'] as label (label)}
      <p class="label">{label}</p><div class="skeleton" aria-hidden="true"></div>
    {/each}
  {/if}
</section>

<style>
  /* No ligatures: code, diffs and paths show the characters as written, `>=` not one glyph */
  .run-report { display: flex; flex-direction: column; gap: 12px; margin: 0 0 24px; font-size: 14px; color: #e4e4e7;
    font-feature-settings: 'liga' 0, 'calt' 0; }
  .report-head { padding: 22px 24px; border: 1px solid var(--border-strong); border-radius: 16px; background: rgba(255, 255, 255, 0.03); }
  .report-head.bug { border-color: rgba(244, 63, 94, 0.55); background: rgba(244, 63, 94, 0.07); }
  .outcome { font-size: 30px; font-weight: 650; line-height: 1.25; letter-spacing: -0.01em; color: #fafafa; }
  .patch-outcome { color: #d4d4d8; }
  .patch-outcome.passed { color: #6ee7b7; }
  .note { margin-top: 8px; max-width: 75ch; font-size: 15px; color: #d4d4d8; }
  .funnel { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 14px; margin-top: 18px; list-style: none; }
  .funnel li { position: relative; padding: 10px 12px; border: 1px solid var(--border-hairline); border-radius: 12px; background: rgba(0, 0, 0, 0.25); }
  .funnel li + li::before { content: '→'; position: absolute; left: -7px; top: 50%; transform: translate(-50%, -50%); color: #a1a1aa; }
  .funnel strong { display: block; font-size: 28px; font-weight: 650; font-variant-numeric: tabular-nums; }
  .funnel span { font-size: 13px; color: #a1a1aa; }
  .funnel .hit { border-color: #e11d48; background: rgba(225, 29, 72, 0.18); }
  .meta-line { margin-top: 12px; font-size: 13px; color: #a1a1aa; }
  .run-report > h5 { margin-top: 14px; font-size: 18px; font-weight: 600; color: #fafafa; }
  .count { color: #a1a1aa; font-weight: 500; }
  .card { min-width: 0; padding: 20px; border: 1px solid rgba(244, 63, 94, 0.45); border-radius: 14px; background: rgba(244, 63, 94, 0.04); }
  .card-head, .row-head, .attempts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
  .card-head { justify-content: space-between; }
  .attempts { margin-top: 8px; }
  .location { font-size: 15px; color: #fafafa; }
  .card .location { font-size: 17px; }
  .headline { margin-top: 10px; font-family: var(--font-mono); font-size: 17px; font-weight: 600; color: #fecdd3; overflow-wrap: anywhere; }
  .meta { margin-top: 4px; font-size: 13.5px; color: #a1a1aa; }
  .card > .meta { margin-bottom: 16px; }
  .grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr); gap: 18px; }
  @media (max-width: 900px) { .grid { grid-template-columns: minmax(0, 1fr); } }
  .label { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 6px; font-size: 13px; color: #a1a1aa; }
  .caption { margin-bottom: 6px; font-size: 14px; }
  pre, .frames { margin-bottom: 14px; padding: 12px; border: 1px solid var(--border-hairline); border-radius: 10px; background: #000;
    font-family: var(--font-mono); font-size: 12.5px; line-height: 1.6; overflow-x: auto; }
  .hex span { display: block; color: #fcd34d; }
  .hex .ascii { display: inline; color: #d4d4d8; }
  .frames p { font-weight: 700; color: #fafafa; }
  .frames ol { list-style: none; color: #a1a1aa; }
  .diff span { display: block; min-width: max-content; }
  .added { color: #a7f3d0; background: rgba(16, 185, 129, 0.2); }
  .removed { color: #fecdd3; background: rgba(244, 63, 94, 0.2); }
  .added mark, .removed mark { padding: 0 1px; border-radius: 3px; color: #fff; font-weight: 700; }
  .added mark { background: #047857; }
  .removed mark { background: #be123c; }
  .hunk { color: #7dd3fc; }
  .file { color: #76767e; } /* dimmer than the code, still 4.5:1 on black */
  @media (max-width: 640px) { .diff span { min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; } }
  .quiet { color: #a1a1aa; }
  .fact { display: inline-flex; align-items: center; padding: 3px 12px; border-radius: 999px; font-size: 14px; font-weight: 600; color: #fff; white-space: nowrap; }
  .fact.bug { background: #be123c; }
  .fact.ok { background: #047857; }
  .fact.warn { background: #92400e; }
  .fact.small { border-radius: 10px; font-size: 13px; text-decoration: none; white-space: normal; }
  .claim, .tag { display: inline-block; padding: 2px 9px; font-size: 12.5px; color: #d4d4d8; }
  .claim { border: 1px dashed #71717a; border-radius: 10px; }
  .tag { border-radius: 6px; background: rgba(255, 255, 255, 0.07); }
  .checks-block { padding-top: 14px; border-top: 1px solid rgba(244, 63, 94, 0.2); }
  .checks { list-style: none; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 380px), 1fr)); gap: 4px 18px; font-size: 14px; }
  .checks li::before { content: '✓'; display: inline-block; width: 1.4em; color: #34d399; font-weight: 700; }
  .checks .failed::before { content: '✗'; color: #fb7185; }
  .checks .not-run::before { content: '–'; color: #a1a1aa; }
  .rows { list-style: none; border: 1px solid var(--border-hairline); border-radius: 14px; }
  .rows > li { padding: 14px 16px; border-top: 1px solid rgba(255, 255, 255, 0.07); overflow-wrap: anywhere; }
  .rows > li:first-child { border-top: none; }
  .compact { list-style: none; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr)); gap: 2px 16px; margin-top: 8px; font-size: 12.5px; }
  /* A collapsible reads as a button: a bordered row with a chevron that turns when it opens */
  summary { display: inline-flex; align-items: center; gap: 8px; margin-top: 10px; padding: 5px 12px; border: 1px solid var(--border-strong);
    border-radius: 8px; background: rgba(255, 255, 255, 0.04); font-size: 13.5px; color: #e4e4e7; cursor: pointer; list-style: none; }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: '›'; font-size: 17px; line-height: 1; transition: transform 0.15s; }
  details[open] > summary::before { transform: rotate(90deg); }
  summary:hover { background: rgba(255, 255, 255, 0.1); }
  summary:focus-visible, button:focus-visible, a:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; } /* the ring follows each shape */
  /* The model's own words: a tinted panel with a grey rule, its label kept in view, its headings no larger than bold text */
  .model-text { margin-top: 10px; padding: 12px 16px; border-left: 3px solid #52525b; border-radius: 0 10px 10px 0; background: rgba(255, 255, 255, 0.035); }
  .model-label { font-size: 12px; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase; color: #a1a1aa; }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 16px; margin-top: 8px; font-size: 13.5px; }
  dt { color: #a1a1aa; }
  @media (max-width: 600px) { dl { grid-template-columns: minmax(0, 1fr); } dd { margin-bottom: 6px; } }
  button { padding: 3px 10px; border: 1px solid var(--border-strong); border-radius: 8px; background: rgba(255, 255, 255, 0.05); font-size: 12px; cursor: pointer; }
  code { padding: 0 4px; border-radius: 4px; background: rgba(255, 255, 255, 0.07); font-family: var(--font-mono); font-size: 0.92em; }
  .markdown { margin-top: 8px; line-height: 1.6; overflow-wrap: anywhere; }
  .markdown > :global(*) { margin-bottom: 8px; }
  .markdown :global(h4), .markdown :global(h5), .markdown :global(h6) { margin-top: 12px; font-size: 14px; font-weight: 700; }
  .markdown ul { padding-left: 1.2em; }
  .table-scroll { overflow-x: auto; }
  .markdown table { border-collapse: collapse; font-size: 13px; }
  .markdown th, .markdown td { padding: 4px 10px; border: 1px solid var(--border-hairline); text-align: left; vertical-align: top; }
  .skeleton { height: 90px; border-radius: 14px; background: rgba(255, 255, 255, 0.05); animation: pending 1.6s ease-in-out infinite; }
  @keyframes pending { 50% { opacity: 0.45; } }
  @media (prefers-reduced-motion: reduce) { .skeleton { animation: none; } }
  @media (max-width: 640px) { .report-head { padding: 16px; } .outcome { font-size: 24px; } .funnel { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
    .funnel li { padding: 6px 8px; } .funnel li::before { display: none; } .funnel strong { font-size: 22px; } .funnel span { font-size: 12px; }
    .card { padding: 14px; } .card .location { font-size: 15px; } .fact { padding: 3px 10px; font-size: 13px; } }
</style>
