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
