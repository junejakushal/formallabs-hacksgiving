# FormalLabs

FormalLabs verifies a GitHub push at its exact SHA: the C sources named by its build recipe, or a submitted VIR artifact. The Fly Machine serves run history, and the Sprite runs Forma SMT.

## Enable self-serve GitHub onboarding

1. In GitHub Developer Settings, register a GitHub App named FormalLabs. Use the dashboard as the homepage and set the callback URL to `https://formallabs-juneja.fly.dev/github/callback`. Enable expiring user tokens. Disable webhooks, grant repository Contents read-only access (Metadata read-only is automatic), and allow installation by any account. Generate a client secret and private key.
2. On the Fly Machine, set `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, `GITHUB_APP_SLUG`, and `GITHUB_APP_PRIVATE_KEY` using Fly Secrets. Also set `FORMALLABS_SESSION_KEY` to a Fernet key generated with `Fernet.generate_key()` and `FORMALLABS_WORKFLOW_SHA` to the full commit SHA containing the published `.github/workflows/verify.yml`. Set `FORMALLABS_LEGACY_REPO_ID=1475403690` to migrate the existing demo history. Back up the volume before enabling the migration. Install the app on the legacy demo repository before turning onboarding on.
3. Sign in, connect selected repositories and copy the pinned snippet from the dashboard. New repositories require no CI key. Keep the legacy demo key until an OIDC push passes, then replace its old caller workflow and revoke the key.
4. Pilot with a second GitHub account and both a public and a private repository. Verify direct run URLs are inaccessible to accounts without repository access. A commit with neither `.formallabs/build.json` nor `.formallabs/vir.json` produces a skipped run.

The GitHub App credentials and encrypted browser sessions live on the Fly Machine. The Sprite receives a fresh token for the individual repository when it executes a run.

## Source verification

A commit with a build recipe at `.formallabs/build.json` is verified from its source. The Sprite downloads the commit's tarball at the pushed SHA with the repository's token (at most 64 MiB, 30,000 entries and 1 GiB unpacked; links are refused) and runs forma's private engine, `$FORMALLABS_FORMA_ROOT/bin/formallabs-verify`, with a 25-second deadline. The engine validates the recipe. An obligation whose proof fails at a line of the sources is counted as unproven; anything else it does not prove, such as work left at its deadline or a failed proof with no source line, is reported as inconclusive. Neither is a confirmed bug, and a line that is not listed is not thereby proved. The run page lists the first 100 unproven sites by file and line, and the Actions summary the first 20. A commit with only a VIR artifact takes the pilot flow below; a commit with neither file is skipped.

When such a run has unproven obligations, the Sprite queues an investigation of them by forma's private agent, `$FORMALLABS_FORMA_ROOT/bin/formallabs-investigate`, holds itself awake through the Sprites Tasks API while it runs, and posts the report to the dashboard at `FORMALLABS_URL` with the worker key. The run page shows the report as plain text; a report not back within 45 minutes is marked timed out. Without that command the report is the engine's unproven list, labelled as such.

## Forma proof pilot

The Sprite can read a checked-in VIR JSON artifact at `.formallabs/vir.json` from the exact pushed commit. The artifact limit is 256 KiB and the solver deadline is 25 seconds. Forma checks the obligations represented by the supplied artifact. Review the artifact's provenance before relying on a proof.

Mount the private, revision-pinned proof runtime on the Sprite and set `FORMALLABS_FORMA_ROOT` and `FORMALLABS_FORMA_REVISION`. Set `FORMALLABS_FORMA_REPO_ID` to a single repository for the pilot. Remove the root setting to disable the Forma phase. The public checkout does not contain the engine. Set `FORMALLABS_PREVIOUS_WORKFLOW_SHA` on the Fly Machine during a reusable workflow pin transition.

Set `fail_on_flagged: true` under the reusable workflow job’s `with` to make an unproven or flagged Forma result fail CI. With `RESEND_API_KEY` set, a flagged run sends a link-only email through Resend: to the commit's author or committer email, else that GitHub user's public email, else the repository's signed-in contact, else `RESEND_TO`. An unproven run sends none. Setting `FORMALLABS_ALERT_REPO_ID` stops alerts for runs submitted with a CI key.
