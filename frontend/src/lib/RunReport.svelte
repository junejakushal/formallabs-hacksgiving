<script module>
  export function formatDuration(seconds) {
    return `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s`;
  }
</script>

<script>
  // The run page's investigation report: an outcome banner, then the agent's structured copy laid out as cards,
  // confirmed bugs first, or, for a report without one, its markdown as formatted text.
  // NOTE. Every report string here is written by the agent, its model or the worker, and is rendered only as text, never as HTML.
  // NOTE. The dashboard requires findings and investigation and checks each key's type; another key may be missing, shown as absent.
  // NOTE. Two marks keep trust levels apart, whatever the colour: a solid badge with a shield is a fact the host
  //       checked (a sanitizer report, the patch checks); a dashed outline with a spark is the model's unchecked claim
  //       (a cause, a confidence, an argument, the patch's text). Colour says the outcome: red a bug, green passed.
  import { markdownBlocks, diffLines, hexRows } from './markdown.js';

  // unprovenCount: the engine's count of unproven obligations; investigationStartedAt: when the proofs finished
  let { details, report, status, placeholder, unprovenCount, investigationStartedAt } = $props();
  const CHECK_LABELS = {
    scope: "It changes only the recipe's sources, within the patch size cap",
    builds: 'The harness builds from the patched sources',
    poc: 'The PoC no longer triggers a sanitizer report',
    engine: 'The verifier no longer lists the site, and lists no new one'
  };
  const ANALYSIS_FIELDS = [['To prove', 'obligation'], ['The code', 'code'], ['Path', 'path'], ['Why', 'cause_detail']];
  // The banner's headline when there is no structured copy, by report status
  const STATE_HEADLINES = { investigating: 'Investigating the failed proofs', skipped: 'Investigation skipped',
    'timed out': 'No investigation report', failed: 'The investigation failed', ready: 'Investigation report' };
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
  const uninvestigatedGroups = $derived(groups.filter((group) => !group.entry));
  // "Not investigated": each group without an entry under the agent's status for it, then the entries none of them holds
  // (same harness, file and kind, one of its lines, its status as reason) under their reason; true marks a list of groups
  const notInvestigatedSections = $derived([...groupByReason(uninvestigatedGroups, (group) => group.status).map((list) => [...list, true]),
    ...groupByReason((details?.not_investigated ?? []).filter((entry) => !uninvestigatedGroups.some((group) => group.status === entry.reason
      && group.harness === entry.harness && group.file === entry.file && group.kind === entry.kind && group.lines?.includes(entry.line))),
    (entry) => entry.reason).map((list) => [...list, false])]);
  // PoC sessions shown in no investigated group's row, listed on their own so that none is left out
  const sessionsWithoutRow = $derived(findings.filter((finding) => finding.verdict !== 'confirmed'
    && !investigated.some((group) => attemptsAt(group).includes(finding))));
  const funnel = $derived(details ? [
    [unprovenCount, 'unproven'], [groups.length, groups.length === 1 ? 'group' : 'groups'], [investigated.length, 'investigated'],
    [findings.length, findings.length === 1 ? 'PoC session' : 'PoC sessions'], [confirmed.length, 'sanitizer-confirmed', confirmed.length ? 'bug' : ''],
    [patchesPassed, patchesPassed === 1 ? 'patch passed' : 'patches passed', patchesPassed ? 'passed' : '']
  ].filter(([number]) => number != null) : []);
  const likelyBugCount = $derived(investigated.filter((group) => group.entry.cause === 'likely bug').length);
  const reportSummaryParagraph = $derived(report ? markdownBlocks(report).find((block) => block.kind === 'paragraph') : null);
  let copiedHex = $state('');
  let nowMilliseconds = $state(Date.now());
  const reportStatusNote = $derived(status === 'ready' ? "This run's worker sent the report without its structured copy, so it is "
    + 'shown below as written.' : placeholder);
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

  // Line numbers with each run of consecutive lines as one range: 825, 826, 827, 831 as "825–827, 831"
  function formatLineRanges(lines) {
    const ranges = [];
    for (const line of [...(lines ?? [])].sort((firstLine, secondLine) => firstLine - secondLine)) {
      if (ranges.at(-1)?.[1] === line - 1) ranges.at(-1)[1] = line;
      else ranges.push([line, line]);
    }
    return ranges.map(([rangeStart, rangeEnd]) => (rangeStart === rangeEnd ? `${rangeStart}` : `${rangeStart}–${rangeEnd}`)).join(', ');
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

<!-- The host's mark (a shield with a check) and the model's mark (a four-point spark) -->
{#snippet hostMark()}<svg class="mark" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5l8 3.2v5.6c0 4.9-3.3 9-8 10.7-4.7-1.7-8-5.8-8-10.7V5.7z" fill="currentColor" opacity="0.28"/><path d="M8.2 12.2l2.6 2.6 5-5.2" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>{/snippet}
{#snippet modelMark()}<svg class="mark" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5l2.3 7.2 7.2 2.3-7.2 2.3L12 21.5l-2.3-7.2L2.5 12l7.2-2.3z" fill="currentColor"/></svg>{/snippet}

{#snippet inline(parts)}{#each parts as part}{#if part.style === 'code'}<code>{part.text}</code>{:else if part.style === 'strong'}<strong>{@render inline(part.parts)}</strong>{:else}{part.text}{/if}{/each}{/snippet}

{#snippet diff(lines)}
  <pre class="diff">{#each lines as line, lineIndex (lineIndex)}<span class={line.role}>{#if line.parts}{line.parts[0]}<mark>{line.parts[1]}</mark>{line.parts[2]}{:else}{line.text}{/if}</span>{/each}</pre>
{/snippet}

<!-- headingBase: markdown's level-1 heading becomes h(headingBase + 1), so it sits under the page's own headings -->
{#snippet markdown(text, headingBase)}
  <div class="markdown">
    {#each markdownBlocks(text) as block, index (index)}
      {#if block.kind === 'code' && block.language === 'diff'}{@render diff(diffLines(block.text))}
      {:else if block.kind === 'code'}<pre>{block.text}</pre>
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
{#snippet attemptChip(attempt, includeLine)}
  {#if attempt.verdict === 'confirmed'}<span class="host bug small">{@render hostMark()}{includeLine ? `${attempt.line}: ` : ''}confirmed</span>
  {:else if attempt.verdict === 'claimed unreachable'}<span class="model small">{@render modelMark()}{includeLine ? `${attempt.line}: ` : ''}unreachable</span>
  {:else}<span class="tag">{includeLine ? `${attempt.line}: ` : ''}{attempt.verdict}</span>{/if}
  {#if attempt.submits != null}<span class="quiet">{count(attempt.submits, 'input', 'inputs')}</span>{/if}
{/snippet}
<!-- One PoC session in an opened row (group) or in the list below the rows (no group): a confirmed one links to its card;
     another shows the model's argument once, in the first row at its line, which another row at that line points to -->
{#snippet attemptDetail(attempt, group)}
  {#if attempt.verdict === 'confirmed'}
    <a class="host bug" href="#confirmed-{confirmed.indexOf(attempt)}">{@render hostMark()}PoC at line {attempt.line}: sanitizer-confirmed, see its card above ↑</a>
  {:else}
    <p class="attempt-line">PoC session at line {attempt.line}: {attempt.verdict}{#if attempt.submits != null}, {count(attempt.submits, 'input', 'inputs')} tried{/if}</p>
    {#if attempt.claim && (!group || investigated.find((candidateGroup) => attemptsAt(candidateGroup).includes(attempt)) === group)}
      <div class="model-panel"><p class="panel-label">{@render modelMark()}The model's argument that no input reaches line {attempt.line}, not checked</p>{@render markdown(attempt.claim, 5)}</div>
    {:else if attempt.claim}<p class="quiet">The model's argument for this session is under the first row at line {attempt.line}.</p>{/if}
  {/if}
{/snippet}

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
      <p class="note">No PoC input was confirmed by a sanitizer report. A failed proof without one is not a bug, and not a proof of safety.{status === 'failed' ? ' The investigation stopped early; the raw report says why.' : ''}</p>
    {/if}
    {#if !details && reportSummaryParagraph}
      <blockquote class="report-summary"><p class="panel-label">From the report</p><p>{@render inline(reportSummaryParagraph.parts)}</p></blockquote>
    {/if}
    {#if funnel.length}
      <div class="decisive">
        {#if unprovenCount != null}<p><strong>{unprovenCount}</strong> failed {unprovenCount === 1 ? 'proof' : 'proofs'}</p>{/if}
        <p class:bug={confirmed.length}><strong>{confirmed.length}</strong> confirmed by a sanitizer</p>
        <ol class="funnel" aria-label="From failed proofs to confirmed bugs">
          {#each funnel as [number, label, tone] (label)}
            <li class={tone}><b>{number}</b> {#if label.startsWith('group')}<abbr title="A group is the unproven obligations of one kind in one function">{label}</abbr>{:else}{label}{/if}</li>
          {/each}
          {#if likelyBugCount}<li class="claimed">{@render modelMark()}{likelyBugCount} likely {likelyBugCount === 1 ? 'bug' : 'bugs'}, the model's claim</li>{/if}
        </ol>
      </div>
    {/if}
  </header>

  {#if details}
    {#if confirmed.length}
      <h5>Confirmed by a sanitizer <span class="count">· {confirmed.length}</span></h5>
    {/if}
    {#each confirmed as finding, index (index)}
      {@const [message, ...frames] = (finding.sanitizer ?? '').split('\n')}
      {@const checkResults = Object.values(finding.patch_checks ?? {})}
      <!-- The host's patch badge and bar show only when it ran its checks, and say "failed" only when one failed -->
      {@const patchCheckSummary = finding.patch_checked ? 'Patch passed every check'
        : checkResults.some((result) => result.startsWith('failed')) ? 'Patch failed a check' : 'Not every patch check ran'}
      <article class="card" id="confirmed-{index}">
        <div class="card-head">
          <p>{@render location(finding.file, finding.line)} <span class="meta">in <code>{finding.function}</code> · {finding.kind}</span></p>
          <p class="badges">
            <span class="host bug">{@render hostMark()}Sanitizer-confirmed</span>
            {#if checkResults.length}<span class="host {finding.patch_checked ? 'passed' : 'warn'}">{@render hostMark()}{patchCheckSummary}</span>{/if}
          </p>
        </div>
        {#if message}<p class="headline">{message}</p>{/if}
        <div class="grid">
          <div>
            {#if frames.length}
              <h6>Sanitizer report <span class="by">{@render hostMark()}run by the host</span></h6>
              <ol class="frames">{#each frames as frame, frameIndex (frameIndex)}<li>{frame.trim()}</li>{/each}</ol>
            {/if}
            {#if finding.poc_hex}
              <h6>PoC input <span class="by">{finding.poc_hex.length / 2} bytes</span>
                <button onclick={() => copyHex(finding.poc_hex)}>{copiedHex === finding.poc_hex ? 'Copied' : 'Copy hex'}</button></h6>
              <pre class="hex">{#each hexRows(finding.poc_hex, HEX_ROW_BYTES) as row, rowIndex (rowIndex)}<span>{row.hex}  <span class="ascii">{row.ascii}</span></span>{/each}</pre>
            {/if}
          </div>
          <div>
            {#if finding.patch}
              {@const lines = diffLines(finding.patch)}
              {@const caption = patchCaption(lines)}
              <div class="model-panel patch">
                <h6>{@render modelMark()}Suggested patch <span class="by">written by the model</span>
                  <span class="caption">{#if caption.removedText}Changes <code>{caption.removedText}</code> to <code>{caption.addedText}</code> on one line{:else}{caption.counts}{/if}</span></h6>
                {@render diff(lines)}
              </div>
            {:else}<h6>No patch was written.</h6>{/if}
          </div>
        </div>
        {#if checkResults.length}
          <div class="host-bar" class:passed={finding.patch_checked}>
            <p class="host-bar-title">{@render hostMark()}The patch, checked by the host: {checkResults.filter((result) => result === 'passed').length} of {count(checkResults.length, 'check', 'checks')} passed</p>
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

    <h5>Every failed proof <span class="count">· {investigated.length} of {count(groups.length, 'group', 'groups')} investigated</span></h5>
    {#each groupByReason(uninvestigatedGroups, (group) => group.status) as [reason, groupsSkipped] (reason)}
      <p class="section-note">{count(groupsSkipped.length, 'group was', 'groups were')} not investigated. The agent's reason: “{reason}”. They are listed under “Not investigated” below.</p>
    {/each}
    {#if investigated.length}
      <p class="legend"><span><span class="model small">{@render modelMark()}model</span> the model's claim, not checked</span>
        <span><span class="host passed small">{@render hostMark()}host</span> checked by the host</span>
        <span class="quiet">Open a row for the model's analysis and its PoC sessions.</span></p>
      <div class="rows">
        <div class="row-columns" aria-hidden="true"><span>Location</span><span>Function</span><span>Kind</span><span>Model's cause</span><span>PoC session</span></div>
        {#each investigated as group, index (index)}
          {@const attempts = attemptsAt(group)}
          <details class="row" class:likely={group.entry.cause === 'likely bug'}>
            <summary class="row-summary">
              {@render location(group.file, formatLineRanges(group.lines))}
              <code class="function">{group.function}</code>
              <span class="kind">{group.kind}</span>
              <span class="verdict"><span class="confidence">{group.entry.confidence != null ? `${Math.round(group.entry.confidence * 100)}%` : ''}</span><span class="model">{@render modelMark()}{group.entry.cause}</span></span>
              <span class="sessions">{#each attempts as attempt, attemptIndex (attemptIndex)}<span class="session">{@render attemptChip(attempt, attempts.length > 1)}</span>{:else}<span class="quiet">no session</span>{/each}</span>
            </summary>
            <div class="row-body">
              <div class="model-panel">
                <p class="panel-label">{@render modelMark()}The model's analysis, not checked</p>
                <dl>
                  {#each ANALYSIS_FIELDS as [label, key] (key)}<dt>{label}</dt><dd>{group.entry[key]}</dd>{/each}
                  <dt>Cited lines</dt><dd class="font-mono-code">{group.entry.lines?.join(', ')}</dd>
                </dl>
              </div>
              {#each attempts as attempt, attemptIndex (attemptIndex)}{@render attemptDetail(attempt, group)}{/each}
            </div>
          </details>
        {/each}
      </div>
    {/if}

    {#if sessionsWithoutRow.length}
      <h5>Other PoC sessions <span class="count">· {sessionsWithoutRow.length}</span></h5>
      <ul class="plain-list">
        {#each sessionsWithoutRow as finding, index (index)}
          <li>{@render location(finding.file, finding.line)} <span class="meta">in <code>{finding.function}</code> · {finding.kind}</span> {@render attemptChip(finding, false)}
            {#if finding.claim}<details><summary>The model's argument, not checked</summary>{@render attemptDetail(finding, null)}</details>{/if}</li>
        {/each}
      </ul>
    {/if}

    {#if notInvestigatedSections.length}
      <h5>Not investigated <span class="count">· {uninvestigatedGroups.length ? `${count(uninvestigatedGroups.length, 'group', 'groups')} (${count(details.not_investigated?.length ?? 0, 'entry', 'entries')})` : count(details.not_investigated.length, 'entry', 'entries')}</span></h5>
      {#each notInvestigatedSections as [reason, skippedItems, itemsAreGroups], sectionIndex (sectionIndex)}
        <details><summary>{count(skippedItems.length, ...(itemsAreGroups ? ['group', 'groups'] : ['entry', 'entries']))}. The agent's reason: “{reason}”</summary>
          <ul class="compact">{#each skippedItems as item, itemIndex (itemIndex)}<li><span class="font-mono-code">{item.file}:{itemsAreGroups ? formatLineRanges(item.lines) : item.line}</span> <span class="quiet">{itemsAreGroups ? `${item.function} · ` : ''}{item.kind}</span></li>{/each}</ul></details>
      {/each}
    {/if}
    <details open={status === 'failed'}><summary>Raw report (source)</summary>
      <div class="model-panel raw"><p class="panel-label">{@render modelMark()}The agent's report as it wrote it; its model's text is not checked</p>{@render markdown(report ?? '', 4)}</div></details>
  {:else if report}
    <details open><summary>The report as written</summary>
      <div class="model-panel"><p class="panel-label">{@render modelMark()}The report as written; any model's text in it is not checked</p>{@render markdown(report, 4)}</div></details>
  {:else if status === 'investigating'}
    <div class="placeholder"><p>Results will appear here: confirmed bugs with their PoC and patch, then every failed proof.</p></div>
  {/if}
</section>

<style>
  /* No ligatures: code, diffs and paths show the characters as written, `>=` not one glyph */
  .run-report { display: flex; flex-direction: column; gap: 12px; margin: 0 0 24px; font-size: 15px; color: #e4e4e7;
    font-feature-settings: 'liga' 0, 'calt' 0; }
  .report-head { padding: 14px 24px 16px; border: 1px solid var(--border-strong); border-radius: 16px; background: rgba(255, 255, 255, 0.03); }
  .report-head.bug { border-color: rgba(244, 63, 94, 0.55); background: rgba(244, 63, 94, 0.07); }
  .outcome { font-size: 30px; font-weight: 650; line-height: 1.25; letter-spacing: -0.01em; color: #fafafa; }
  .patch-outcome { color: #d4d4d8; }
  .patch-outcome.passed { color: #6ee7b7; }
  .note { margin-top: 8px; max-width: 75ch; font-size: 15px; color: #d4d4d8; }
  .report-summary { margin-top: 14px; max-width: 90ch; padding: 10px 16px; border: 2px dashed #71717a; border-radius: 10px; font-size: 17px; }
  /* Two numbers decide the run: the failed proofs in, the confirmed bugs out; the funnel between them is one line */
  .decisive { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 28px; margin-top: 10px; }
  .decisive > p { font-size: 15px; color: #d4d4d8; }
  .decisive strong { margin-right: 4px; font-size: 34px; font-weight: 650; font-variant-numeric: tabular-nums; color: #fafafa; }
  .decisive .bug strong { color: #fb7185; }
  .funnel { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 0; list-style: none; font-size: 14px; color: #d4d4d8; }
  .funnel li + li::before { content: '→'; margin: 0 9px; color: #a1a1aa; }
  .funnel b { font-weight: 650; color: #fafafa; }
  .funnel .bug b { color: #fb7185; }
  .funnel .passed, .funnel .passed b { color: #6ee7b7; }
  .funnel .claimed::before { content: '·'; }
  .funnel .mark { margin-right: 4px; vertical-align: -2px; }
  abbr { text-decoration: underline dotted #a1a1aa; cursor: help; }
  .run-report > h5 { margin-top: 4px; font-size: 18px; font-weight: 600; color: #fafafa; }
  .count { color: #a1a1aa; font-weight: 500; }
  .section-note, .legend { max-width: 95ch; font-size: 14px; color: #d4d4d8; }
  .legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 22px; }
  .legend > span { display: inline-flex; align-items: center; gap: 8px; }
  .card { min-width: 0; padding: 16px 20px; border: 1px solid var(--border-strong); border-left: 4px solid #e11d48; border-radius: 14px; background: rgba(255, 255, 255, 0.025); }
  .card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px; }
  .badges { display: flex; flex-wrap: wrap; gap: 8px; }
  .location { font-size: 15px; color: #fafafa; }
  .card .location { font-size: 17px; }
  .meta { font-size: 14px; color: #a1a1aa; }
  .headline { margin: 6px 0 10px; font-family: var(--font-mono); font-size: 15px; font-weight: 600; color: #fecdd3; overflow-wrap: anywhere; }
  .grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.45fr); gap: 18px; }
  @media (max-width: 900px) { .grid { grid-template-columns: minmax(0, 1fr); } }
  /* A card's sub-heading: what the block is, then who wrote or ran it */
  h6 { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin-bottom: 6px; font-size: 15.5px; font-weight: 600; color: #f4f4f5; }
  .by { display: inline-flex; align-items: center; gap: 4px; font-size: 14px; font-weight: 500; color: #a1a1aa; }
  h6 button, .caption { margin-left: auto; }
  .caption { font-size: 14px; font-weight: 500; }
  /* Code scrolls inside its box; a soft edge shows on the side with more to see */
  pre, .frames { margin-bottom: 12px; padding: 10px 12px; border: 1px solid var(--border-hairline); border-radius: 10px;
    font-family: var(--font-mono); font-size: 14px; line-height: 1.45; overflow-x: auto; white-space: pre;
    background: linear-gradient(to right, #000 40%, rgba(0, 0, 0, 0)) left / 28px 100% no-repeat local,
      linear-gradient(to left, #000 40%, rgba(0, 0, 0, 0)) right / 28px 100% no-repeat local,
      linear-gradient(to right, rgba(255, 255, 255, 0.28), rgba(255, 255, 255, 0)) left / 14px 100% no-repeat scroll,
      linear-gradient(to left, rgba(255, 255, 255, 0.28), rgba(255, 255, 255, 0)) right / 14px 100% no-repeat scroll, #000; }
  .hex span { display: block; color: #fcd34d; }
  .hex .ascii { display: inline; color: #d4d4d8; }
  .frames { list-style: none; color: #d4d4d8; }
  .diff { margin-bottom: 0; }
  .diff span { display: block; min-width: max-content; }
  .added { color: #a7f3d0; background: rgba(16, 185, 129, 0.2); }
  .removed { color: #fecdd3; background: rgba(244, 63, 94, 0.2); }
  .added mark, .removed mark { padding: 0 1px; border-radius: 3px; color: #fff; font-weight: 700; }
  .added mark { background: #047857; }
  .removed mark { background: #be123c; }
  .hunk { color: #7dd3fc; }
  .file { color: #76767e; } /* dimmer than the code, still 4.5:1 on black */
  .quiet { color: #a1a1aa; }
  /* The two marks. Host: a solid fill with the shield. Model: a dashed outline with the spark. */
  .mark { flex: none; width: 15px; height: 15px; }
  .host, .model { display: inline-flex; align-items: center; gap: 5px; border-radius: 999px; font-size: 14px; white-space: nowrap; }
  .host { padding: 3px 12px 3px 8px; font-weight: 600; color: #fff; text-decoration: none; }
  .host.bug { background: #be123c; }
  .host.passed { background: #047857; }
  .host.warn { background: #92400e; }
  .model { padding: 1px 10px 1px 7px; border: 2px dashed #a1a1aa; font-weight: 500; color: #e4e4e7; }
  .small { padding-top: 1px; padding-bottom: 1px; font-size: 13.5px; }
  .tag { display: inline-block; padding: 2px 9px; border-radius: 6px; background: rgba(255, 255, 255, 0.08); font-size: 14px; font-weight: 500; color: #d4d4d8; }
  .model-panel { padding: 10px 14px 12px; border: 2px dashed #71717a; border-radius: 12px; }
  .patch { padding-bottom: 12px; }
  .panel-label { display: flex; align-items: center; gap: 6px; font-size: 14px; font-weight: 600; color: #d4d4d8; }
  .host-bar { margin-top: 10px; padding: 8px 14px 10px; border: 1px solid #b45309; border-radius: 12px; background: rgba(180, 83, 9, 0.14); }
  .host-bar.passed { border-color: #047857; background: rgba(4, 120, 87, 0.16); }
  .host-bar-title { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; font-size: 15px; font-weight: 600; color: #fff; }
  .checks { list-style: none; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2px 16px; font-size: 14px; }
  @media (max-width: 900px) { .checks { grid-template-columns: minmax(0, 1fr); } }
  .checks li::before { content: '✓'; display: inline-block; width: 1.4em; color: #34d399; font-weight: 700; }
  .checks .failed::before { content: '✗'; color: #fb7185; }
  .checks .not-run::before { content: '–'; color: #a1a1aa; }
  /* Every investigated group is one row of fixed columns; opening it shows the model's analysis and the PoC sessions */
  .rows { border: 1px solid var(--border-hairline); border-radius: 14px; overflow: hidden; }
  .row-columns, .row-summary { display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr) minmax(0, 0.9fr) 19.5rem minmax(0, 1.25fr) 1rem;
    align-items: center; gap: 12px; padding: 10px 16px; }
  .row-columns { font-size: 13px; font-weight: 500; color: #a1a1aa; background: rgba(255, 255, 255, 0.03); }
  .row { border-top: 1px solid rgba(255, 255, 255, 0.07); }
  .row.likely { box-shadow: inset 4px 0 0 #f59e0b; }
  .row.likely .verdict .model { border-color: #f59e0b; color: #fcd34d; }
  .row-summary { margin: 0; border: none; border-radius: 0; background: none; font-size: 14px; overflow-wrap: anywhere; }
  .row-summary::before { display: none; }
  .row-summary::after { content: '›'; grid-column: 6; font-size: 20px; line-height: 1; color: #a1a1aa; transition: transform 0.15s; }
  .row[open] > .row-summary::after { transform: rotate(90deg); }
  .row-summary .location { font-size: 14px; }
  .function { justify-self: start; }
  .session { display: flex; align-items: center; gap: 8px; white-space: nowrap; }
  .verdict { display: flex; align-items: center; gap: 8px; }
  .sessions { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
  .confidence { flex: none; width: 2.6em; text-align: right; font-size: 14px; font-variant-numeric: tabular-nums; color: #d4d4d8; }
  .row-body { display: flex; flex-direction: column; gap: 10px; padding: 4px 16px 16px; }
  .attempt-line { font-size: 14px; font-weight: 600; }
  .plain-list { list-style: none; display: flex; flex-direction: column; gap: 10px; }
  .compact { list-style: none; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 2px 16px; margin-top: 8px; font-size: 13.5px; }
  /* A collapsible reads as a button: a bordered row with a chevron that turns when it opens */
  summary { display: inline-flex; align-items: center; gap: 8px; margin-top: 10px; padding: 5px 12px; border: 1px solid var(--border-strong);
    border-radius: 8px; background: rgba(255, 255, 255, 0.04); font-size: 14px; color: #e4e4e7; cursor: pointer; list-style: none; }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: '›'; font-size: 17px; line-height: 1; transition: transform 0.15s; }
  details[open] > summary::before { transform: rotate(90deg); }
  summary:hover { background: rgba(255, 255, 255, 0.1); }
  summary:focus-visible, button:focus-visible, a:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; } /* the ring follows each shape */
  .row-summary:focus-visible { outline-offset: -3px; }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 16px; margin-top: 8px; font-size: 14px; }
  dt { color: #a1a1aa; }
  @media (max-width: 600px) { dl { grid-template-columns: minmax(0, 1fr); } dd { margin-bottom: 6px; } }
  button { padding: 3px 10px; border: 1px solid var(--border-strong); border-radius: 8px; background: rgba(255, 255, 255, 0.05); font-size: 13px; font-weight: 500; cursor: pointer; }
  code { padding: 0 4px; border-radius: 4px; background: rgba(255, 255, 255, 0.07); font-family: var(--font-mono); font-size: 0.92em; }
  .markdown { margin-top: 8px; line-height: 1.6; overflow-wrap: anywhere; }
  .markdown > :global(*) { margin-bottom: 8px; }
  .markdown :global(h4), .markdown :global(h5), .markdown :global(h6) { margin-top: 12px; font-size: 15px; font-weight: 700; }
  .markdown ul { padding-left: 1.2em; }
  .raw { max-height: 34rem; overflow-y: auto; }
  .table-scroll { overflow-x: auto; }
  .markdown table { border-collapse: collapse; font-size: 14px; }
  .markdown th, .markdown td { padding: 4px 10px; border: 1px solid var(--border-hairline); text-align: left; vertical-align: top; }
  /* While the investigation runs: one neutral block that shimmers, with no section named before it has data */
  .placeholder { display: flex; align-items: center; min-height: 140px; padding: 20px 24px; border: 1px solid #3f3f46; border-radius: 14px; color: #d4d4d8;
    background: linear-gradient(100deg, #27272a 30%, #3f3f46 50%, #27272a 70%) 0 0 / 300% 100%; animation: shimmer 1.8s linear infinite; }
  @keyframes shimmer { from { background-position: 100% 0; } to { background-position: 0 0; } }
  @media (prefers-reduced-motion: reduce) { .placeholder { animation: none; } }
  @media (max-width: 760px) {
    .row-columns { display: none; }
    .row-summary { display: flex; flex-wrap: wrap; gap: 6px 10px; padding: 12px 14px; }
    .row-summary .location { flex: 1 1 calc(100% - 30px); }
    .row-summary::after { order: -1; margin-left: auto; }
    .row-summary .location { order: -2; }
    .verdict .model { min-width: 0; white-space: normal; border-radius: 12px; }
  }
  @media (max-width: 640px) { .caption { flex-basis: 100%; margin-left: 0; } .report-head { padding: 16px; } .outcome { font-size: 24px; } .decisive strong { font-size: 28px; }
    .card { padding: 14px; } .card .location { font-size: 15px; } .host { font-size: 13.5px; } }
</style>
