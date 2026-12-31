"""
Minimal GitHub Profile README SVG stats updater for @Pokemonarmy360.
Fetches live public profile, repo, star, follower, contributed repo, and commit
stats, then updates dark_mode.svg and light_mode.svg cleanly with dynamic
dot-leader alignment.
"""

import os
import time
import requests
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

USER_NAME = os.environ.get("USER_NAME", "Pokemonarmy360")
_TOKEN = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": f"{USER_NAME}-readme-stats",
}
if _TOKEN:
    HEADERS["Authorization"] = f"Bearer {_TOKEN}"

TIMEOUT = 30
SVGS = ("dark_mode.svg", "light_mode.svg")


def rest_get(url, params=None):
    resp = requests.get(url, headers=HEADERS, params=params, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def fetch_profile(username):
    return rest_get(f"https://api.github.com/users/{username}")


def fetch_owned_repos(username):
    repos = []
    page = 1
    while True:
        batch = rest_get(
            f"https://api.github.com/users/{username}/repos",
            params={"per_page": 100, "type": "owner", "page": page},
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def fetch_contributed_repo_count(username):
    if not _TOKEN:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
          totalCount
        }
      }
    }
    """
    resp = requests.post(
        "https://api.github.com/graphql",
        json={"query": query, "variables": {"login": username}},
        headers=HEADERS,
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(data["errors"])
    return int(data["data"]["user"]["repositories"]["totalCount"])


def fetch_repo_commits(full_name, username):
    """Query GitHub contributor stats for username with 202 warm-up retries."""
    url = f"https://api.github.com/repos/{full_name}/stats/contributors"
    payload = None
    for _ in range(6):
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code == 202:
            time.sleep(3)
            continue
        if resp.status_code != 200:
            return None
        payload = resp.json()
        break
    if not isinstance(payload, list):
        return None
    target = username.lower()
    for entry in payload:
        author = entry.get("author") or {}
        if (author.get("login") or "").lower() == target:
            return sum(int(w.get("c") or 0) for w in (entry.get("weeks") or []))
    return 0


def collect_commits(repos, username):
    # Kick off GitHub's async stats calculation for all repos in parallel-ish order
    for repo in repos:
        try:
            requests.get(
                f"https://api.github.com/repos/{repo['full_name']}/stats/contributors",
                headers=HEADERS,
                timeout=TIMEOUT,
            )
        except requests.RequestException:
            pass
    time.sleep(5)

    total = 0
    ready = 0
    for repo in repos:
        full_name = repo["full_name"]
        count = fetch_repo_commits(full_name, username)
        if count is None:
            print(f"  {full_name}: stats not ready")
        else:
            print(f"  {full_name}: {count:,} commits")
            total += count
            ready += 1
    return total, ready == len(repos) and len(repos) > 0


def set_stat(root, stat_id, value, target_width):
    text = f"{value:,}" if isinstance(value, int) else str(value)
    val_el = root.find(f".//*[@id='{stat_id}']")
    if val_el is not None:
        val_el.text = text
    dots_el = root.find(f".//*[@id='{stat_id}_dots']")
    if dots_el is not None:
        pad = target_width - len(text)
        if pad <= 1:
            dots_el.text = " "
        elif pad == 2:
            dots_el.text = ". "
        else:
            dots_el.text = f" {'.' * (pad - 2)} "


def update_svg(filename, repos_n, contrib_n, stars_n, commits_n, followers_n, update_commits):
    tree = ET.parse(filename)
    root = tree.getroot()
    set_stat(root, "repo_data", repos_n, 7)
    set_stat(root, "contrib_data", contrib_n, 0)
    set_stat(root, "star_data", stars_n, 15)
    set_stat(root, "follower_data", followers_n, 12)
    if update_commits:
        set_stat(root, "commit_data", commits_n, 21)
    tree.write(filename, encoding="utf-8", xml_declaration=True)


def main():
    profile = fetch_profile(USER_NAME)
    repos = fetch_owned_repos(USER_NAME)

    repo_count = len(repos)
    star_count = sum(int(r.get("stargazers_count") or 0) for r in repos)
    follower_count = int(profile.get("followers") or 0)

    try:
        contrib_count = fetch_contributed_repo_count(USER_NAME)
        if contrib_count is None:
            contrib_count = repo_count
    except Exception as exc:
        print(f"GraphQL contrib lookup skipped: {exc}")
        contrib_count = repo_count

    print("Collecting contributor commit stats:")
    commit_count, all_ready = collect_commits(repos, USER_NAME)
    update_commits = commit_count > 0 and all_ready
    if not update_commits:
        print(
            f"Note: keeping previous commit_data in SVG "
            f"(partial/empty result: {commit_count:,}, all_ready={all_ready})."
        )

    for svg_path in SVGS:
        update_svg(
            svg_path,
            repo_count,
            contrib_count,
            star_count,
            commit_count,
            follower_count,
            update_commits,
        )

    print(
        f"Updated SVGs for @{USER_NAME}: "
        f"{repo_count} repos ({contrib_count} contrib), "
        f"{star_count:,} stars, {follower_count:,} followers"
        + (f", {commit_count:,} commits" if update_commits else "")
    )


if __name__ == "__main__":
    main()
