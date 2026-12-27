import base64
from typing import Optional

import requests

from config import GITHUB_BRANCH, GITHUB_REPO, GITHUB_TOKEN


def is_github_configured() -> bool:
    return bool(GITHUB_TOKEN and GITHUB_REPO and "/" in GITHUB_REPO)


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _get_file_sha(rel_repo_path: str) -> Optional[str]:
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{rel_repo_path}"
    try:
        r = requests.get(url, headers=_headers(), params={"ref": GITHUB_BRANCH}, timeout=10)
        if r.status_code == 200:
            return r.json().get("sha")
    except Exception as e:
        print(f"[GitHubSync] GET sha failed for {rel_repo_path}: {e}")
    return None


def sync_file_to_github(rel_repo_path: str, content_str: str, commit_message: str) -> bool:
    """Create or update a text/markdown file directly in the configured GitHub repository."""
    if not is_github_configured():
        return False

    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{rel_repo_path}"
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
            return True
        print(f"[GitHubSync] PUT failed ({r.status_code}): {r.text[:200]}")
    except Exception as e:
        print(f"[GitHubSync] PUT error for {rel_repo_path}: {e}")
    return False


def delete_file_from_github(rel_repo_path: str, commit_message: str) -> bool:
    """Delete a file from the configured GitHub repository."""
    if not is_github_configured():
        return False

    sha = _get_file_sha(rel_repo_path)
    if not sha:
        return False

    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{rel_repo_path}"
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
