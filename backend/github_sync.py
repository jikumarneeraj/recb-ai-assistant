import base64
from pathlib import Path
from typing import Optional, Tuple

import requests

from config import GITHUB_BRANCH, GITHUB_REPO, GITHUB_TOKEN


def _normalized_repo() -> str:
    repo = GITHUB_REPO.strip()
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if repo.startswith(prefix):
            repo = repo[len(prefix):]
    if repo.endswith(".git"):
        repo = repo[:-4]
    return repo.strip("/")


def is_github_configured() -> bool:
    repo = _normalized_repo()
    return bool(GITHUB_TOKEN and repo and "/" in repo)


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _get_file_sha(rel_repo_path: str) -> Optional[str]:
    url = f"https://api.github.com/repos/{_normalized_repo()}/contents/{rel_repo_path}"
    try:
        r = requests.get(url, headers=_headers(), params={"ref": GITHUB_BRANCH}, timeout=10)
        if r.status_code == 200:
            return r.json().get("sha")
    except Exception as e:
        print(f"[GitHubSync] GET sha failed for {rel_repo_path}: {e}")
    return None


def sync_file_to_github(rel_repo_path: str, content_str: str, commit_message: str) -> Tuple[bool, str]:
    """Create or update a text/markdown file directly in the configured GitHub repository."""
    if not is_github_configured():
        return False, "GITHUB_TOKEN or GITHUB_REPO is not configured in environment variables."

    url = f"https://api.github.com/repos/{_normalized_repo()}/contents/{rel_repo_path}"
    payload = {
        "message": commit_message,
        "content": base64.b64encode(content_str.encode("utf-8")).decode("ascii"),
        "branch": GITHUB_BRANCH,
    }
    sha = _get_file_sha(rel_repo_path)
    if sha:
        payload["sha"] = sha

    try:
        r = requests.put(url, headers=_headers(), json=payload, timeout=15)
        if r.status_code in (200, 201):
            return True, ""
        err = f"GitHub API {r.status_code}: {r.text[:160]}"
        print(f"[GitHubSync] PUT failed: {err}")
        return False, err
    except Exception as e:
        print(f"[GitHubSync] PUT error for {rel_repo_path}: {e}")
        return False, str(e)


def pull_uploaded_notices_from_github(local_dir: Path) -> int:
    """On server startup/wake, pull all uploaded_notices/*.md from GitHub so ephemeral disk stays persistent."""
    if not is_github_configured():
        return 0

    url = f"https://api.github.com/repos/{_normalized_repo()}/contents/recb_knowledge_base/uploaded_notices"
    try:
        r = requests.get(url, headers=_headers(), params={"ref": GITHUB_BRANCH}, timeout=12)
        if r.status_code != 200:
            print(f"[GitHubSync] Startup pull skipped ({r.status_code}): {r.text[:120]}")
            return 0
        items = r.json()
        if not isinstance(items, list):
            return 0
    except Exception as e:
        print(f"[GitHubSync] Startup pull error: {e}")
        return 0

    local_dir.mkdir(parents=True, exist_ok=True)
    pulled = 0
    for item in items:
        name = item.get("name", "")
        if not name.endswith(".md"):
            continue
        download_url = item.get("download_url")
        if not download_url:
            continue
        try:
            fr = requests.get(download_url, headers=_headers(), timeout=12)
            if fr.status_code == 200:
                target = local_dir / name
                if not target.exists() or target.read_text(encoding="utf-8", errors="ignore") != fr.text:
                    target.write_text(fr.text, encoding="utf-8")
                    pulled += 1
        except Exception as e:
            print(f"[GitHubSync] Failed to pull {name}: {e}")
    return pulled


def delete_file_from_github(rel_repo_path: str, commit_message: str) -> bool:
    """Delete a file from the configured GitHub repository."""
    if not is_github_configured():
        return False

    sha = _get_file_sha(rel_repo_path)
    if not sha:
        return False

    url = f"https://api.github.com/repos/{_normalized_repo()}/contents/{rel_repo_path}"
    payload = {
        "message": commit_message,
        "sha": sha,
        "branch": GITHUB_BRANCH,
    }
    try:
        r = requests.delete(url, headers=_headers(), json=payload, timeout=15)
        if r.status_code == 200:
            return True
        print(f"[GitHubSync] DELETE failed ({r.status_code}): {r.text[:200]}")
    except Exception as e:
        print(f"[GitHubSync] DELETE error for {rel_repo_path}: {e}")
    return False
