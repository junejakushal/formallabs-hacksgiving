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

## Sprite setup

1. Push this checkout to a new public GitHub repository named `formallabs-hacksgiving`. Create a Sprite and authorize its GitHub connector. Use the GitHub gateway root shown in the Fly dashboard for `GITHUB_CONNECTOR_URL` if it differs from `https://api.sprites.dev/v1/gateway/github`. The worker needs read access to the repository contents endpoint.
2. On the Sprite, put the checkout in a persistent directory and configure a private service startup environment with `FORMALLABS_REPO=OWNER/formallabs-hacksgiving`, `FORMALLABS_URL=https://YOUR-SPRITE.sprites.app`, `FORMALLABS_BIND=0.0.0.0`, and a strong `FORMALLABS_ADMIN_PASSWORD`. Set `FORMALLABS_DB` to an absolute path under a persistent directory outside the checkout. Set the startup script's working directory to the checkout and run `exec python3 app.py`. Register the executable startup script with `sprite-env services create formallabs --cmd /absolute/path/to/start-script`. Enable public URL access so GitHub runners can reach the authenticated app on port 8080.
3. Create a CI key in the dashboard. Set the Actions repository variable `FORMALLABS_URL` and secret `FORMALLABS_CI_KEY`. Push a commit, then a second commit changing the fixture policy to descending.
4. Optionally configure `ANTHROPIC_API_KEY` for Claude summaries. Set `ANTHROPIC_MODEL` to override the default `claude-haiku-4-5`. If the API key is not scoped to a workspace, also set `ANTHROPIC_WORKSPACE_ID`. To enable notifications, set `RESEND_API_KEY`, `RESEND_FROM` to a verified sender, and `RESEND_TO` to the agreed demo recipient.

## Demo

Show a push, the advisory GitHub result, and the linked dashboard run. Switch the fixture to descending for a second push and show the ordering evidence and Resend delivery status. Describe the project as a Sprite-hosted CI verification agent that checks an explicit invariant over a finite domain and leaves an auditable run record.
