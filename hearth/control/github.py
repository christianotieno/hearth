"""GitHub for the personal control room: profile, contribution calendar, open pull requests, reviews
waiting, notifications and the most-starred repositories with their traffic.

Read-only. The token comes from HEARTH_GITHUB_TOKEN, or else from the `gh` command-line login on this Mac.
"""

import shutil
import subprocess

import httpx

API = "https://api.github.com"

QUERY = """
query($cursor: String) {
  viewer {
    login name avatarUrl url
    followers { totalCount }
    following { totalCount }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100, after: $cursor,
                 orderBy: {field: STARGAZERS, direction: DESC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { name url stargazerCount forkCount pushedAt primaryLanguage { name color } }
    }
    contributionsCollection {
      totalCommitContributions totalPullRequestContributions totalIssueContributions totalPullRequestReviewContributions
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
    pullRequests(states: OPEN, first: 8, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes { title url updatedAt isDraft reviewDecision repository { nameWithOwner } }
    }
  }
}
"""

REVIEWS = """
query($q: String!) {
  search(query: $q, type: ISSUE, first: 8) {
    issueCount
    nodes { ... on PullRequest { title url updatedAt repository { nameWithOwner } author { login } } }
  }
}
"""


def token(configured: str) -> str | None:
    if configured:
        return configured
    gh = shutil.which("gh") or "/opt/homebrew/bin/gh"
    try:
        out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None


def streaks(days: list[dict]) -> dict:
    """Current streak (ending today, or yesterday if today has nothing yet) and the longest in the year."""
    longest = run = 0
    for d in days:
        run = run + 1 if d["count"] else 0
        longest = max(longest, run)
    current = 0
    for i, d in enumerate(reversed(days)):
        if d["count"]:
            current += 1
        elif i > 0:  # an empty today doesn't break the streak yet
            break
    return {"current": current, "longest": longest}


async def fetch(configured_token: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    tok = token(configured_token)
    if not tok:
        return {"status": "setup", "setup": "Sign in with `gh auth login` on the Mac mini, or set HEARTH_GITHUB_TOKEN in .env."}
    headers = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    async with httpx.AsyncClient(base_url=API, headers=headers, transport=transport, timeout=20) as gh:
        async def graphql(query: str, **variables) -> dict:
            res = await gh.post("/graphql", json={"query": query, "variables": variables})
            res.raise_for_status()
            body = res.json()
            if body.get("errors"):
                raise RuntimeError(body["errors"][0].get("message", "GraphQL error"))
            return body["data"]

        v = (await graphql(QUERY))["viewer"]
        repos = list(v["repositories"]["nodes"])
        page = v["repositories"]["pageInfo"]
        while page["hasNextPage"] and len(repos) < 500:
            more = (await graphql(QUERY, cursor=page["endCursor"]))["viewer"]["repositories"]
            repos += more["nodes"]
            page = more["pageInfo"]

        reviews = (await graphql(REVIEWS, q=f"is:open is:pr archived:false review-requested:{v['login']}"))["search"]
        notes = await gh.get("/notifications", params={"per_page": 50})
        unread = len(notes.json()) if notes.status_code == 200 else None

        top = repos[:5]
        for r in top:  # views over the last 14 days; only owners can see these
            t = await gh.get(f"/repos/{v['login']}/{r['name']}/traffic/views")
            r["views"] = t.json().get("count") if t.status_code == 200 else None

    c = v["contributionsCollection"]
    days = [{"date": d["date"], "count": d["contributionCount"]}
            for w in c["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    langs: dict[str, dict] = {}
    for r in repos:
        if r["primaryLanguage"]:
            lang = langs.setdefault(r["primaryLanguage"]["name"], {"name": r["primaryLanguage"]["name"], "color": r["primaryLanguage"]["color"], "repos": 0})
            lang["repos"] += 1
    return {
        "status": "ok",
        "login": v["login"], "name": v["name"], "url": v["url"], "avatar": v["avatarUrl"],
        "followers": v["followers"]["totalCount"], "following": v["following"]["totalCount"],
        "repos": v["repositories"]["totalCount"], "stars": sum(r["stargazerCount"] for r in repos),
        "contributions": {"total": c["contributionCalendar"]["totalContributions"], "commits": c["totalCommitContributions"],
                          "prs": c["totalPullRequestContributions"], "issues": c["totalIssueContributions"],
                          "reviews": c["totalPullRequestReviewContributions"], "days": days, **streaks(days)},
        "pulls": {"open": v["pullRequests"]["totalCount"], "items": [
            {"title": p["title"], "url": p["url"], "repo": p["repository"]["nameWithOwner"], "updated": p["updatedAt"],
             "draft": p["isDraft"], "review": p["reviewDecision"]} for p in v["pullRequests"]["nodes"]]},
        "reviews": {"count": reviews["issueCount"], "items": [
            {"title": p["title"], "url": p["url"], "repo": p["repository"]["nameWithOwner"], "updated": p["updatedAt"],
             "author": (p.get("author") or {}).get("login")} for p in reviews["nodes"] if p]},
        "notifications": unread,
        "top": [{"name": r["name"], "url": r["url"], "stars": r["stargazerCount"], "forks": r["forkCount"], "pushed": r["pushedAt"],
                 "language": (r["primaryLanguage"] or {}).get("name"), "color": (r["primaryLanguage"] or {}).get("color"),
                 "views": r.get("views")} for r in top],
        "languages": sorted(langs.values(), key=lambda x: -x["repos"])[:6],
    }
