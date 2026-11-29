<script>
  // The run page's investigation report: the agent's structured copy laid out as cards, confirmed bugs first, or,
  // for a report without one, its markdown as formatted text.
  // NOTE. Every string here is written by the agent or its model, and is rendered only as text, never as HTML.
  // NOTE. The dashboard checks each key's type but not that it is present, so a missing key is shown as absent.
  import { markdownBlocks, diffLines } from './markdown.js';

  let { details, report, status, placeholder } = $props();
  const CHECK_LABELS = {
    scope: "It changes only the recipe's sources, within the patch size cap",
    builds: 'The patched project builds',
    poc: 'The PoC no longer triggers a sanitizer report',
    engine: 'The verifier no longer lists the site, and lists no new one'
  };
  const CAUSE_TONES = { 'likely bug': 'rose', 'missing precondition or invariant': 'amber', 'engine limitation': 'violet',
    'unreachable from the harness': 'cyan' };
  const ANALYSIS_FIELDS = [['To prove', 'obligation'], ['The code', 'code'], ['Path', 'path'], ['Why', 'cause_detail']];
  const findings = $derived(details?.findings ?? []);
  const confirmed = $derived(findings.filter((finding) => finding.verdict === 'confirmed'));
  const groups = $derived(details?.investigation ?? []);
  const summary = $derived(details && [
    `${groups.filter((group) => group.entry).length} of ${count(groups.length, 'failed proof', 'failed proofs')} investigated`,
    `${count(groups.filter((group) => group.entry?.cause === 'likely bug').length, 'likely bug', 'likely bugs')} (model's claim)`,
    `${confirmed.length} confirmed by a sanitizer`,
    `${count(findings.filter((finding) => finding.patch_checked).length, 'patch', 'patches')} checked`,
    details.usd != null && `$${details.usd.toFixed(2)} model cost`,
    details.wall_s != null && `${Math.floor(details.wall_s / 60)} min ${Math.floor(details.wall_s % 60)} s`
  ].filter(Boolean).join(' · '));
  let copiedHex = $state('');

  function count(number, singular, plural) {
    return `${number} ${number === 1 ? singular : plural}`;
  }

  async function copyHex(hex) {
    await navigator.clipboard.writeText(hex);
    copiedHex = hex;
  }
</script>

{#snippet inline(parts)}{#each parts as part}{#if part.style === 'code'}<code>{part.text}</code>{:else if part.style === 'strong'}<strong>{part.text}</strong>{:else}{part.text}{/if}{/each}{/snippet}

<!-- headingBase: markdown's level-1 heading becomes h(headingBase + 1), so it sits under the page's own headings -->
{#snippet markdown(text, headingBase)}
  <div class="markdown">
    {#each markdownBlocks(text) as block, index (index)}
      {#if block.kind === 'code'}<pre>{block.text}</pre>
      {:else if block.kind === 'heading'}<svelte:element this={`h${Math.min(block.level + headingBase, 6)}`}>{@render inline(block.parts)}</svelte:element>
      {:else if block.kind === 'list'}<ul>{#each block.items as item, itemIndex (itemIndex)}<li style:margin-left="{item.depth * 1.2}em">{@render inline(item.parts)}</li>{/each}</ul>
      {:else}<p>{@render inline(block.parts)}</p>{/if}
    {/each}
  </div>
{/snippet}

{#snippet site(item, lines)}<span class="font-mono-code">{item.file}:{lines}</span> <span class="quiet">in</span> <code>{item.function}</code>{/snippet}

<section class="run-report" aria-labelledby="report-heading">
  <header class="report-head">
    <h4 id="report-heading">Investigation <span class="badge neutral">{status}</span></h4>
    {#if summary}<p class="summary">{summary}</p>{/if}
  </header>

  {#if details}
    <h5>Confirmed by a sanitizer</h5>
    {#each confirmed as finding, index (index)}
      <article class="card">
        <div class="card-head">
          <h6>{@render site(finding, finding.line)}</h6>
          <span class="tag">{finding.kind}</span>
          <span class="badge rose">Confirmed by sanitizer</span>
        </div>
        <div class="grid">
          <div>
            {#if finding.poc_hex}
              <p class="label">PoC input · {finding.poc_hex.length / 2} bytes
                <button onclick={() => copyHex(finding.poc_hex)}>{copiedHex === finding.poc_hex ? 'Copied' : 'Copy hex'}</button></p>
              <pre class="hex">{finding.poc_hex.match(/../g).join(' ')}</pre>
            {/if}
            {#if finding.sanitizer}
              {@const [message, ...frames] = finding.sanitizer.split('\n')}
              <p class="label">Sanitizer report, project frames</p>
              <div class="frames"><p>{message}</p><ol>{#each frames as frame, frameIndex (frameIndex)}<li>{frame.trim()}</li>{/each}</ol></div>
            {/if}
          </div>
          <div>
            {#if finding.patch}
              <p class="label">Suggested patch, written by the model
                <span class="badge {finding.patch_checked ? 'emerald' : 'amber'}">{finding.patch_checked ? 'All checks passed' : 'Not all checks passed'}</span></p>
              <pre class="diff">{#each diffLines(finding.patch) as line, lineIndex (lineIndex)}<span class={line.role}>{line.text}</span>{/each}</pre>
            {:else}<p class="label">No patch was written.</p>{/if}
            <ul class="checks">
              {#each Object.entries(finding.patch_checks ?? {}) as [name, result] (name)}
                <li class={result === 'passed' ? 'passed' : result.startsWith('failed') ? 'failed' : 'not-run'}>
                  {CHECK_LABELS[name] ?? name}{#if result !== 'passed'}: <span class="quiet">{result}</span>{/if}</li>
              {/each}
            </ul>
          </div>
        </div>
      </article>
    {:else}
      <p class="empty">No PoC input was confirmed by a sanitizer report. A failed proof without one is not a bug, and not a proof of safety.</p>
    {/each}

    <h5>Every failed proof</h5>
    <ul class="rows">
      {#each groups as group, index (index)}
        <li>
          <div class="row-head">
            <span>{@render site(group, (group.lines ?? []).join(', '))}</span>
            <span class="tag">{group.kind}</span>
            {#if group.entry}
              <span class="badge {CAUSE_TONES[group.entry.cause] ?? 'neutral'}">{group.entry.cause}</span>
              {#if group.entry.confidence != null}<span class="quiet">{Math.round(group.entry.confidence * 100)}% confidence</span>{/if}
            {:else}<span class="quiet">{group.status}</span>{/if}
          </div>
          {#if group.entry}
            <details>
              <summary>Model's analysis, not checked</summary>
              <dl>
                {#each ANALYSIS_FIELDS as [label, key] (key)}<dt>{label}</dt><dd>{group.entry[key]}</dd>{/each}
                <dt>Cited lines</dt><dd class="font-mono-code">{group.entry.lines?.join(', ')}</dd>
              </dl>
            </details>
          {/if}
        </li>
      {/each}
    </ul>

    {#if findings.length > confirmed.length}
      <h5>Other PoC attempts</h5>
      <ul class="rows">
        {#each findings.filter((finding) => finding.verdict !== 'confirmed') as finding, index (index)}
          <li>
            <div class="row-head">
              <span>{@render site(finding, finding.line)}</span>
              <span class="tag">{finding.kind}</span>
              <span class="badge {finding.verdict === 'claimed unreachable' ? 'cyan' : 'neutral'}">{finding.verdict}</span>
              {#if finding.submits != null}<span class="quiet">{count(finding.submits, 'input', 'inputs')} tried</span>{/if}
            </div>
            {#if finding.claim}
              <details><summary>The model's claim that no input reaches it, not checked</summary>{@render markdown(finding.claim, 5)}</details>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}

    {#if details.not_investigated?.length}
      <h5>Not investigated</h5>
      <details><summary>{count(details.not_investigated.length, 'unproven entry', 'unproven entries')} without an investigation, and why</summary>
        <ul class="rows">
          {#each details.not_investigated as uninvestigated, index (index)}
            <li><span class="font-mono-code">{uninvestigated.file}:{uninvestigated.line}</span> <span class="tag">{uninvestigated.kind}</span> <span class="quiet">{uninvestigated.reason}</span></li>
          {/each}
        </ul></details>
    {/if}
    <details open={status === 'failed'}><summary>The full report, as the agent wrote it</summary>{@render markdown(report ?? '', 4)}</details>
  {:else if report}
    {@render markdown(report, 4)}
  {:else}
    <p class="empty">{placeholder}</p>
  {/if}
</section>

<style>
  /* No ligatures: code, diffs and paths show the characters as written, `>=` not one glyph */
  .run-report { display: flex; flex-direction: column; gap: 12px; margin: 0 0 20px; font-size: 14px; color: #e4e4e7;
    font-feature-settings: 'liga' 0, 'calt' 0; }
  .report-head { padding: 16px 18px; border: 1px solid var(--border-hairline); border-radius: 14px; background: rgba(255, 255, 255, 0.02); }
  h4 { font-size: 17px; font-weight: 600; display: flex; align-items: center; gap: 10px; }
  .run-report > h5 { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-secondary); margin-top: 10px; }
  h6, .markdown :global(h6) { font-size: 15px; font-weight: 600; }
  .summary { margin-top: 6px; font-size: 15px; }
  .card { min-width: 0; padding: 18px; border: 1px solid rgba(244, 63, 94, 0.35); border-radius: 14px; background: rgba(244, 63, 94, 0.04); }
  .card-head, .row-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
  .card-head { margin-bottom: 14px; }
  .grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr); gap: 18px; }
  @media (max-width: 900px) { .grid { grid-template-columns: minmax(0, 1fr); } }
  .label { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 6px; font-size: 12.5px; color: var(--text-secondary); }
  pre, .frames { margin-bottom: 14px; padding: 12px; border: 1px solid var(--border-hairline); border-radius: 10px; background: #000;
    font-family: var(--font-mono); font-size: 12.5px; line-height: 1.6; overflow-x: auto; }
  .hex { white-space: pre-wrap; overflow-wrap: anywhere; color: #fcd34d; }
  .frames ol { list-style: none; color: var(--text-secondary); }
  .diff span { display: block; min-width: max-content; }
  .added { color: #6ee7b7; background: rgba(16, 185, 129, 0.14); }
  .removed { color: #fda4af; background: rgba(244, 63, 94, 0.14); }
  .hunk { color: #7dd3fc; }
  .file, .quiet { color: var(--text-secondary); }
  .badge { padding: 2px 9px; border: 1px solid; border-radius: 999px; font-size: 12px; font-weight: 500; white-space: nowrap; }
  .rose { color: #fda4af; border-color: rgba(244, 63, 94, 0.45); background: rgba(244, 63, 94, 0.12); }
  .amber { color: #fcd34d; border-color: rgba(245, 158, 11, 0.4); background: rgba(245, 158, 11, 0.1); }
  .violet { color: #d8b4fe; border-color: rgba(168, 85, 247, 0.4); background: rgba(168, 85, 247, 0.1); }
  .cyan { color: #7dd3fc; border-color: rgba(56, 189, 248, 0.4); background: rgba(56, 189, 248, 0.1); }
  .emerald { color: #6ee7b7; border-color: rgba(16, 185, 129, 0.4); background: rgba(16, 185, 129, 0.1); }
  .neutral { color: #d4d4d8; border-color: var(--border-strong); background: rgba(255, 255, 255, 0.04); }
  .tag { padding: 2px 8px; border-radius: 6px; background: rgba(255, 255, 255, 0.07); font-size: 12.5px; }
  .checks { list-style: none; display: grid; gap: 4px; font-size: 13.5px; }
  .checks li::before { content: '✓'; display: inline-block; width: 1.4em; color: #34d399; font-weight: 700; }
  .checks .failed::before { content: '✗'; color: #fb7185; }
  .checks .not-run::before { content: '–'; color: var(--text-secondary); }
  .rows { list-style: none; border: 1px solid var(--border-hairline); border-radius: 14px; }
  .rows > li { padding: 12px 16px; border-top: 1px solid rgba(255, 255, 255, 0.06); overflow-wrap: anywhere; }
  .rows > li:first-child { border-top: none; }
  summary { margin-top: 6px; cursor: pointer; font-size: 13px; color: var(--text-secondary); }
  summary:focus-visible, button:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; border-radius: 4px; }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 16px; margin-top: 8px; font-size: 13.5px; }
  dt { color: var(--text-secondary); }
  @media (max-width: 600px) { dl { grid-template-columns: minmax(0, 1fr); } dd { margin-bottom: 6px; } }
  button { padding: 3px 10px; border: 1px solid var(--border-strong); border-radius: 8px; background: rgba(255, 255, 255, 0.05); font-size: 12px; cursor: pointer; }
  code { padding: 0 4px; border-radius: 4px; background: rgba(255, 255, 255, 0.07); font-family: var(--font-mono); font-size: 0.92em; }
  .markdown { margin-top: 8px; line-height: 1.6; overflow-wrap: anywhere; }
  .markdown > :global(*) { margin-bottom: 8px; }
  .markdown :global(h4), .markdown :global(h5) { font-size: 15px; font-weight: 600; margin-top: 14px; }
  .markdown ul { padding-left: 1.2em; }
  .empty { color: var(--text-secondary); }
</style>
