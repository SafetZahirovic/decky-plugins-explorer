#!/usr/bin/env python3
"""Add release-download totals and latest-release date to data/plugins.json."""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed


def get_token():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


TOKEN = None
API = "https://api.github.com"


def api_get(path):
    req = urllib.request.Request(
        API + path,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "decky-registry-build",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, None


def fetch_all_releases(full):
    releases = []
    page = 1
    while True:
        status, batch = api_get(f"/repos/{full}/releases?per_page=100&page={page}")
        if status in (404, 451) and page == 1:
            return []  # removed, private or unavailable since discovery
        if status != 200:
            # A partial run must not replace yesterday's complete catalog.
            raise RuntimeError(f"Could not read releases for {full} (HTTP {status})")
        if not batch:
            break
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return releases


def summarize(releases):
    """Keep the newest publication for sorting, even when it is a preview."""
    total_downloads = 0
    latest = stable = None
    for r in releases:
        if r.get("draft"):
            continue
        for a in r.get("assets", []):
            total_downloads += a.get("download_count", 0)
        published = r.get("published_at")
        if not published or not r.get("tag_name"):
            continue
        info = {"tag": r["tag_name"], "published_at": published,
                "prerelease": bool(r.get("prerelease"))}
        if not latest or published > latest["published_at"]:
            latest = info
        if not info["prerelease"] and (not stable or published > stable["published_at"]):
            stable = info
    return {"downloads": total_downloads, "latest_release": latest, "stable_release": stable}


def process(entry):
    entry.update(summarize(fetch_all_releases(entry["repo"])))
    return entry


def main():
    global TOKEN
    TOKEN = get_token()
    path = sys.argv[1]
    with open(path) as f:
        data = json.load(f)

    print(f"Fetching releases for {len(data)} repos...", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(process, e): e for e in data}
        done = 0
        for fut in as_completed(futs):
            fut.result()
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(data)}", file=sys.stderr)

    with open(path, "w") as f:
        json.dump(data, f, indent=None)

    with_downloads = sum(1 for e in data if e.get("downloads"))
    with_releases = sum(1 for e in data if e.get("latest_release"))
    print(f"{with_downloads} repos have asset downloads; {with_releases} have at least one release", file=sys.stderr)


if __name__ == "__main__":
    main()
