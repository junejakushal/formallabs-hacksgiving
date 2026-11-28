"""GitHub App authorization and GitHub Actions token verification."""
import json
import os
import re
import time
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://api.github.com"
ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "formallabs-ci"
PUBLISHER = "junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml"
CLIENT = os.getenv("GITHUB_APP_CLIENT_ID", "")
SLUG = os.getenv("GITHUB_APP_SLUG", "")
RELEASE = os.getenv("FORMALLABS_WORKFLOW_SHA", "")
PREVIOUS_RELEASES = os.getenv("FORMALLABS_PREVIOUS_WORKFLOW_SHA", "").split(",")
ENABLED = bool(CLIENT)


def call(url, token=None, data=None, method=None):
    headers = {"Accept": "application/json", "User-Agent": "FormalLabs/1.0"}
    if url.startswith(API + "/"):
        headers.update({"Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2026-03-10"})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=json.dumps(data).encode() if data is not None else None,
                  headers=headers, method=method)
    with urlopen(req, timeout=8) as response:
        return json.load(response)


def authorize_url(base, state):
    return "https://github.com/login/oauth/authorize?" + urlencode(
        {"client_id": CLIENT, "redirect_uri": base + "/github/callback", "state": state})


def user_token(**fields):
    return call("https://github.com/login/oauth/access_token", data={
        "client_id": CLIENT, "client_secret": os.environ["GITHUB_APP_CLIENT_SECRET"], **fields})


def cipher():
    from cryptography.fernet import Fernet
    return Fernet(os.environ["FORMALLABS_SESSION_KEY"].encode())


def app_token():
    import jwt
    now = int(time.time())
    return jwt.encode({"iat": now - 30, "exp": now + 540, "iss": CLIENT},
                      os.environ["GITHUB_APP_PRIVATE_KEY"], algorithm="RS256")


def pages(path, field, token):
    page = 1
    while True:
        separator = "&" if "?" in path else "?"
        rows = call(f"{API}{path}{separator}per_page=100&page={page}", token)[field]
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def repositories(token):
    return {repo["id"]: repo["full_name"]
            for installation in pages("/user/installations", "installations", token)
            for repo in pages(f"/user/installations/{installation['id']}/repositories",
                              "repositories", token)}


def user_email(token):
    try:
        profile = call(f"{API}/user", token)
        if email := profile.get("email"):
            return email
    except Exception:
        pass
    try:
        emails = call(f"{API}/user/emails", token)
        if isinstance(emails, list):
            for entry in emails:
                if entry.get("primary") and entry.get("verified") and entry.get("email"):
                    return entry["email"]
            for entry in emails:
                if entry.get("verified") and entry.get("email"):
                    return entry["email"]
            for entry in emails:
                if entry.get("email"):
                    return entry["email"]
    except Exception:
        pass
    return ""


def commit_email(repo, sha, token=None):
    try:
        data = call(f"{API}/repos/{repo}/git/commits/{sha}", token)
        for role in ("author", "committer"):
            email = (data.get(role) or {}).get("email", "")
            if email and not email.endswith("@users.noreply.github.com") and "@" in email:
                return email
    except Exception:
        pass
    try:
        data = call(f"{API}/repos/{repo}/commits/{sha}", token)
        for role in ("author", "committer"):
            login = (data.get(role) or {}).get("login")
            if login:
                user_profile = call(f"{API}/users/{login}", token)
                if email := user_profile.get("email"):
                    return email
    except Exception:
        pass
    return ""


def installation(repo, repo_id):
    token = app_token()
    installation = call(f"{API}/repos/{repo}/installation", token)
    if installation.get("suspended_at"):
        raise ValueError("GitHub App installation suspended")
    if call(f"{API}/repositories/{repo_id}", mint(installation["id"], repo_id, token))["full_name"].lower() != repo:
        raise ValueError("Repository ID mismatch")
    return installation["id"]


def mint(installation_id, repo_id, token=None):
    return call(f"{API}/app/installations/{installation_id}/access_tokens",
                token or app_token(), {"repository_ids": [repo_id], "permissions": {"contents": "read"}})["token"]


def claims(token):
    import jwt

    key = jwks().get_signing_key_from_jwt(token).key
    identity = jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER,
                          options={"require": ["exp", "iat", "nbf"]})
    ref = identity["job_workflow_ref"]
    workflow_sha = identity["job_workflow_sha"]
    if (not re.fullmatch(r"[a-f0-9]{40}", workflow_sha)
            or workflow_sha not in (RELEASE, *PREVIOUS_RELEASES) or ref != f"{PUBLISHER}@{workflow_sha}"
            or identity["event_name"] != "push"):
        raise ValueError("Unapproved workflow")
    return identity


@lru_cache(maxsize=1)
def jwks():
    import jwt
    return jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=8)
