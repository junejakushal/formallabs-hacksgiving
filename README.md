# FormalLabs on Fly Sprites

A GitHub push starts an advisory verification run. The Sprite fetches the exact commit's synthetic scheduling fixture through the GitHub connector and evaluates its ordering policy over nine input pairs. The dashboard shows the run timeline, evidence, and mail status. Forma can replace the `Verifier` implementation once its interface is available.

## Local demo

Use Python 3.10 or newer. From the checkout, run:

```sh
FORMALLABS_ADMIN_PASSWORD=local-demo FORMALLABS_LOCAL_FIXTURE=1 python3 app.py
```

Open http://localhost:8080 and sign in as `admin` using the local demo password. In **API Keys**, create a key for the default repository `demo/formallabs-hacksgiving`. Send a request with the key in your local environment:

```sh
curl -fsS http://localhost:8080/api/runs \
  -H "Authorization: Bearer $FORMALLABS_CI_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"repo":"demo/formallabs-hacksgiving","ref":"refs/heads/main","sha":"1111111111111111111111111111111111111111","job":1,"attempt":1}'
```

For the flagged demo, change the fixture to `{"order":"descending"}` and submit with a new job ID. Local mode reads the current fixture from disk. The live service fetches the fixture at the supplied GitHub SHA.

## Fly deployment

1. Create a Fly app and a volume in the app's primary region. Update `fly.toml` with your app URL, repository, and Sprite URL. Deploy one Machine with `fly deploy --ha=false`. SQLite on the volume stores the queue, run history, and hashed CI keys.
2. On the Sprite, authorize the GitHub connector for the demo repository. Set `GITHUB_CONNECTOR_URL` to the gateway base URL from the connector panel, including its connection ID. Run `app.py` as a Sprite service on port 8080 with `FORMALLABS_WORKER_ONLY=1`, `FORMALLABS_BIND=0.0.0.0`, and the same `FORMALLABS_REPO` as the Machine. The Sprite URL must be reachable from the Machine over HTTPS.
3. Set the same randomly generated `FORMALLABS_WORKER_KEY` in both service environments. Configure `FORMALLABS_ADMIN_PASSWORD` as a Fly secret on the Machine. Only the worker endpoint accepts the worker key. The Machine persists run events returned by the Sprite.
4. Configure `ANTHROPIC_API_KEY` on the Sprite for optional Claude summaries. The default model is `claude-haiku-4-5`. Use `ANTHROPIC_WORKSPACE_ID` for a key that requires workspace selection. Configure `RESEND_API_KEY`, `RESEND_FROM`, and `RESEND_TO` as Fly secrets on the Machine for email notifications.
5. Open the Machine's dashboard and create a repository-scoped CI key. Set the GitHub Actions repository variable `FORMALLABS_URL` to the Machine URL and the secret `FORMALLABS_CI_KEY` to the new key. Push the passing fixture and then a commit changing the fixture policy to descending.

## Demo

Show a push, the advisory GitHub result, and the linked dashboard run. Switch the fixture to descending for a second push and show the ordering evidence and Resend delivery status. Describe the project as a Sprite-hosted CI verification agent that checks an explicit invariant over a finite domain and leaves an auditable run record.

## Enable self-serve GitHub onboarding

1. In GitHub Developer Settings, register a GitHub App named FormalLabs. Use the dashboard as the homepage and set the callback URL to `https://formallabs-juneja.fly.dev/github/callback`. Enable expiring user tokens. Disable webhooks, grant repository Contents read-only access (Metadata read-only is automatic), and allow installation by any account. Generate a client secret and private key.
2. On the Fly Machine, set `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, `GITHUB_APP_SLUG`, and `GITHUB_APP_PRIVATE_KEY` using Fly Secrets. Also set `FORMALLABS_SESSION_KEY` to a Fernet key generated with `Fernet.generate_key()` and `FORMALLABS_WORKFLOW_SHA` to the full commit SHA containing the published `.github/workflows/verify.yml`. Set `FORMALLABS_LEGACY_REPO_ID=1475403690` to migrate the existing demo history. Back up the volume before enabling the migration. Install the app on the legacy demo repository before turning onboarding on.
3. Sign in, connect selected repositories and copy the pinned snippet from the dashboard. New repositories require no CI key. Keep the legacy demo key until an OIDC push passes, then replace its old caller workflow and revoke the key.
4. Pilot with a second GitHub account and both a public and a private repository. Verify direct run URLs are inaccessible to accounts without repository access. A missing scheduling fixture produces a skipped run. Customer repositories do not send email.

The GitHub App credentials and encrypted browser sessions live on the Fly Machine. The Sprite receives a fresh token for the individual repository when it executes a run. Keep the previously configured GitHub connector for legacy demo traffic during cutover.

## Forma proof pilot

The Sprite can read a checked-in VIR JSON artifact at `.formallabs/vir.json` from the exact pushed commit. The artifact limit is 256 KiB and the solver deadline is 25 seconds. Forma checks the obligations represented by the supplied artifact. Review the artifact's provenance before relying on a proof. The scheduling fixture remains available as a fallback.

Mount the private, revision-pinned proof runtime on the Sprite and set `FORMALLABS_FORMA_ROOT` and `FORMALLABS_FORMA_REVISION`. Set `FORMALLABS_FORMA_REPO` to a single repository for the pilot. Remove the root setting to disable the Forma phase. The public checkout does not contain the engine. Set `FORMALLABS_PREVIOUS_WORKFLOW_SHA` on the Fly Machine during a reusable workflow pin transition.
