"""Social accounts for the personal control room: X, Instagram and LinkedIn.

X and Instagram are read through their official APIs with keys from .env. LinkedIn has no API for
personal profile stats, so its numbers are typed in on the control room page (and kept as history),
and Gmail counts LinkedIn's unread invitation and message emails.
"""

import httpx

X_API = "https://api.x.com/2"
GRAPH = "https://graph.facebook.com/v21.0"


async def x(bearer: str, username: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    if not bearer or not username:
        return {"status": "setup", "setup": "X's API is paid: personal stats need the Basic tier at developer.x.com. Create a project and app, "
                                            "copy its Bearer Token, then add HEARTH_X_BEARER and HEARTH_X_USERNAME to .env and restart Hearth."}
    async with httpx.AsyncClient(base_url=X_API, headers={"Authorization": f"Bearer {bearer}"}, transport=transport, timeout=15) as api:
        res = await api.get(f"/users/by/username/{username.lstrip('@')}", params={"user.fields": "public_metrics,profile_image_url"})
        if res.status_code in (401, 403):
            return {"status": "error", "error": "X refused the token. Check HEARTH_X_BEARER and that the app's plan allows user lookups."}
        if res.status_code == 429:
            return {"status": "error", "error": "X's rate limit is reached. It tries again within the hour."}
        res.raise_for_status()
        user = res.json()["data"]
        posts = await api.get(f"/users/{user['id']}/tweets", params={"max_results": 5, "tweet.fields": "public_metrics,created_at", "exclude": "replies,retweets"})
        recent = posts.json().get("data", []) if posts.status_code == 200 else []
    m = user["public_metrics"]
    return {"status": "ok", "handle": user["username"], "url": f"https://x.com/{user['username']}",
            "followers": m["followers_count"], "following": m["following_count"], "posts": m["tweet_count"],
            "recent": [{"text": p["text"][:140], "at": p["created_at"], "url": f"https://x.com/{user['username']}/status/{p['id']}",
                        "likes": p["public_metrics"]["like_count"], "reposts": p["public_metrics"]["retweet_count"],
                        "replies": p["public_metrics"]["reply_count"]} for p in recent]}


async def instagram(token: str, user_id: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    if not token or not user_id:
        return {"status": "setup", "setup": "Instagram only shares stats for a Business or Creator account linked to a Facebook Page. "
                                            "Make a Meta app at developers.facebook.com, get a long-lived token with instagram_basic, "
                                            "then add HEARTH_INSTAGRAM_TOKEN and HEARTH_INSTAGRAM_ID to .env and restart Hearth."}
    async with httpx.AsyncClient(base_url=GRAPH, transport=transport, timeout=15) as api:
        res = await api.get(f"/{user_id}", params={"fields": "username,followers_count,follows_count,media_count", "access_token": token})
        if res.status_code in (400, 401, 403):
            return {"status": "error", "error": "Instagram refused the token. Long-lived tokens last 60 days; make a new one."}
        res.raise_for_status()
        me = res.json()
        media = await api.get(f"/{user_id}/media", params={"fields": "caption,like_count,comments_count,timestamp,permalink", "limit": 5, "access_token": token})
        recent = media.json().get("data", []) if media.status_code == 200 else []
    return {"status": "ok", "handle": me["username"], "url": f"https://instagram.com/{me['username']}",
            "followers": me["followers_count"], "following": me["follows_count"], "posts": me["media_count"],
            "recent": [{"text": (p.get("caption") or "")[:140], "at": p["timestamp"], "url": p["permalink"],
                        "likes": p.get("like_count", 0), "replies": p.get("comments_count", 0)} for p in recent]}


def linkedin(manual: dict | None, mail: dict | None) -> dict:
    """Numbers typed in on the page, plus unread LinkedIn email counted through Gmail."""
    out = {"status": "ok" if manual else "setup", "manual": manual or {},
           "setup": "LinkedIn has no API for personal stats. Type your follower and connection counts in here now and then; "
                    "Hearth keeps the history. Connect Gmail to also count LinkedIn invitations and messages."}
    if mail and mail.get("status") == "ok":
        out["mail"] = mail.get("linkedin")
    return out
