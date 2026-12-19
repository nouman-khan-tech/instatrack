"""Public-only Instagram observations and optional, explicitly selected API adapters."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any

import requests

from src.collectors.base import SnapshotPayload
from src.utils.validators import parse_instagram_input


class LiveUnavailable(RuntimeError):
    """The public source is unavailable, blocked, or incomplete."""


@dataclass
class Profile:
    username: str
    source_type: str
    followers: int | None = None
    following: int | None = None
    posts: int | None = None
    full_name: str = ""
    bio: str = ""
    is_verified: bool | None = None
    profile_pic: str = ""
    category: str = ""
    external_url: str = ""
    recent_posts: list[dict[str, Any]] = field(default_factory=list)
    exact_counts: bool = False
    provider: str = ""

    def analytics(self) -> dict[str, float | None]:
        from datetime import datetime

        interactions = [
            p["likes"] + p["comments"] for p in self.recent_posts
            if isinstance(p.get("likes"), int) and isinstance(p.get("comments"), int)
        ]
        rate = (sum(interactions) / len(interactions) / self.followers * 100
                if interactions and self.followers else None)
        dates = []
        for post in self.recent_posts:
            try:
                dates.append(datetime.fromisoformat(str(post["date"]).replace("Z", "+00:00")))
            except (KeyError, ValueError, TypeError):
                continue
        frequency = None
        if len(dates) > 1:
            try:
                days = (max(dates) - min(dates)).total_seconds() / 86400
                if days > 0:
                    frequency = (len(dates) - 1) * 7 / days
            except TypeError:
                pass
        return {"engagement_pct": rate, "posts_per_week": frequency}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = int(str(value).replace(",", ""))
        return n if n >= 0 else None
    except (ValueError, TypeError):
        return None


def _post(p: dict[str, Any]) -> dict[str, Any]:
    from datetime import datetime, timezone

    caption = p.get("caption", "")
    if isinstance(caption, dict):
        caption = caption.get("text", "")
    stamp = p.get("timestamp") or p.get("taken_at") or p.get("taken_at_timestamp") or p.get("date")
    if isinstance(stamp, (int, float)):
        try:
            stamp = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError):
            stamp = None
    return {"likes": _count(p.get("likesCount", p.get("like_count", p.get("likes")))),
            "comments": _count(p.get("commentsCount", p.get("comments_count", p.get("comment_count", p.get("comments"))))),
            "caption": caption,
            "date": stamp}


def parse_profile(data: dict[str, Any], username: str, source: str) -> Profile:
    """Parse supported public JSON shapes; reject unknown/private profiles."""
    user = data.get("user") or data.get("data") or data
    if isinstance(user, dict) and isinstance(user.get("user"), dict):
        user = user["user"]
    if not isinstance(user, dict) or str(user.get("username", "")).lower() != username:
        raise LiveUnavailable("Profile unavailable or response does not match the username.")
    private = user.get("is_private", user.get("private", user.get("isPrivate")))
    if private is not False or user.get("restricted") or user.get("status", "ok") != "ok":
        raise LiveUnavailable("Profile is private or its public status could not be verified.")
    followers = _count(user.get("followersCount", user.get("follower_count")))
    following = _count(user.get("followsCount", user.get("following_count")))
    posts = _count(user.get("postsCount", user.get("media_count")))
    for key, field_name in (("edge_followed_by", "followers"), ("edge_follow", "following"),
                            ("edge_owner_to_timeline_media", "posts")):
        edge = user.get(key)
        if isinstance(edge, dict):
            value = _count(edge.get("count"))
            if field_name == "followers": followers = value
            elif field_name == "following": following = value
            else: posts = value
    raw_posts = user.get("latestPosts") or user.get("recentPosts") or []
    if not raw_posts:
        edge = user.get("edge_owner_to_timeline_media") or {}
        raw_posts = [e["node"] for e in edge.get("edges", [])
                     if isinstance(e, dict) and isinstance(e.get("node"), dict)]
        raw_posts = [{**p, "like_count": (p.get("edge_liked_by") or {}).get("count"),
                      "comment_count": (p.get("edge_media_to_comment") or {}).get("count"),
                      "caption": (((p.get("edge_media_to_caption") or {}).get("edges") or
                                   [{}])[0].get("node") or {}).get("text", "")}
                     for p in raw_posts]
    return Profile(username, source, followers, following, posts,
                   str(user.get("fullName") or user.get("full_name") or ""),
                   str(user.get("biography") or ""), user.get("verified", user.get("is_verified", user.get("isVerified"))),
                   str(user.get("profilePicUrlHD") or user.get("profilePicUrl") or
                       user.get("profile_pic_url_hd") or user.get("profile_pic_url") or ""),
                   str(user.get("businessCategoryName") or user.get("category_name") or ""),
                   str(user.get("externalUrl") or user.get("external_url") or ""),
                   [_post(p) for p in raw_posts if isinstance(p, dict)],
                   followers is not None and following is not None)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[str] = []
        self.meta: dict[str, str] = {}
        self.in_json = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "script" and a.get("type") in {"application/json", "application/ld+json"}:
            self.in_json = True
        if tag == "meta":
            key = a.get("property") or a.get("name")
            if key:
                self.meta[key] = a.get("content") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self.in_json = False

    def handle_data(self, data: str) -> None:
        if self.in_json:
            self.scripts.append(data)


def _objects(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _objects(child)


def parse_public_html(html: str, username: str) -> Profile:
    page = _PageParser()
    page.feed(html)
    for script in page.scripts:
        try:
            data = json.loads(script)
        except (ValueError, RecursionError):
            continue
        for obj in _objects(data):
            if str(obj.get("username", "")).lower() == username and (
                "is_private" in obj or "private" in obj or "isPrivate" in obj
            ):
                profile = parse_profile(obj, username, "live_public")
                # OG counts can be rounded. Use them only for display, never list validation.
                description = page.meta.get("og:description", "")
                for field_name, label in (("followers", "Followers"), ("following", "Following"),
                                          ("posts", "Posts")):
                    if getattr(profile, field_name) is None:
                        match = re.search(r"([0-9][0-9,.]*[KMB]?)\s+" + label, description, re.I)
                        if match:
                            text = match.group(1).replace(",", "").upper()
                            try:
                                factor = {"K": 1000, "M": 1000000, "B": 1000000000}.get(text[-1], 1)
                                setattr(profile, field_name, int(float(text[:-1] if text[-1].isalpha() else text) * factor))
                            except ValueError:
                                pass
                return profile
    # OpenGraph alone cannot establish public status or exact counts.
    raise LiveUnavailable("Public profile data is unavailable or login is required. Use an API or import.")


def _request(method: str, url: str, **kwargs: Any) -> requests.Response:
    try:
        response = requests.request(method, url, timeout=45, allow_redirects=False, **kwargs)
    except requests.RequestException:
        raise LiveUnavailable("Network request failed.") from None
    if response.status_code == 429:
        raise LiveUnavailable("Rate limited. Try again later.")
    if 300 <= response.status_code < 400:
        raise LiveUnavailable("Instagram or the provider redirected this request. Public pages may require login; select a configured API source.")
    if response.status_code in (401, 403):
        raise LiveUnavailable("Access denied. Check the API credentials, permissions and subscription.")
    if response.status_code == 404:
        raise LiveUnavailable("Profile or API endpoint not found.")
    if response.status_code == 400:
        raise LiveUnavailable("The provider rejected the request. Check the profile, API permissions and configuration.")
    if response.status_code != 200 and response.status_code != 201:
        raise LiveUnavailable(f"Source unavailable (HTTP {response.status_code}).")
    return response


def _setting(key: str) -> str:
    if os.getenv(key):
        return os.environ[key]
    try:
        import streamlit as st
        return str(st.secrets.get(key, ""))
    except Exception:
        return ""


def configured_providers() -> list[str]:
    """Return configured sources without exposing credentials."""
    providers = []
    if _setting("META_ACCESS_TOKEN") and _setting("META_IG_USER_ID"):
        providers.append("meta")
    if _setting("APIFY_TOKEN"):
        providers.append("apify")
    if _setting("RAPIDAPI_KEY") and _setting("RAPIDAPI_HOST") == "ig-user-api.p.rapidapi.com":
        providers.append("rapidapi")
    return providers


def _fetch_meta(username: str) -> Profile:
    """Business Discovery via an authorized Facebook Login professional account."""
    token, account_id = _setting("META_ACCESS_TOKEN"), _setting("META_IG_USER_ID")
    version = _setting("META_GRAPH_VERSION") or "v27.0"
    if not token or not re.fullmatch(r"[0-9]+", account_id) or not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
        raise LiveUnavailable("Configure META_ACCESS_TOKEN, numeric META_IG_USER_ID and a valid META_GRAPH_VERSION.")
    fields = (f"business_discovery.username({username})"
              "{username,name,biography,followers_count,follows_count,media_count,"
              "profile_picture_url,website,media.limit(12){caption,like_count,comments_count,timestamp}}")
    response = _request("GET", f"https://graph.facebook.com/{version}/{account_id}",
                        headers={"Authorization": f"Bearer {token}"}, params={"fields": fields})
    try:
        result = response.json()
        data = result.get("business_discovery") if isinstance(result, dict) else None
        if not isinstance(data, dict) or str(data.get("username", "")).lower() != username:
            raise LiveUnavailable("Meta could not find this public Business or Creator account.")
        media = data.get("media") or {}
        posts = media.get("data", []) if isinstance(media, dict) else []
        followers, following = _count(data.get("followers_count")), _count(data.get("follows_count"))
        return Profile(username, "third_party_api", followers, following, _count(data.get("media_count")),
                       str(data.get("name") or ""), str(data.get("biography") or ""),
                       profile_pic=str(data.get("profile_picture_url") or ""),
                       external_url=str(data.get("website") or ""),
                       recent_posts=[_post(p) for p in posts if isinstance(p, dict)],
                       exact_counts=followers is not None and following is not None)
    except (ValueError, TypeError):
        raise LiveUnavailable("Invalid Meta response.") from None


def fetch_public_profile(raw: str) -> Profile:
    username = parse_instagram_input(raw).username
    response = _request("GET", f"https://www.instagram.com/{username}/", headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9",
    })
    return parse_public_html(response.text, username)


def fetch_api(raw: str, provider: str, lists: bool = False) -> tuple[Profile, SnapshotPayload | None]:
    """Fetch through a selected provider. Never compare partial relationship lists."""
    from datetime import date

    username = parse_instagram_input(raw).username
    if provider == "meta":
        return _fetch_meta(username), None  # Business Discovery does not expose username lists.
    if provider == "apify":
        token = _setting("APIFY_TOKEN")
        if not token:
            raise LiveUnavailable("APIFY_TOKEN is not configured.")
        response = _request("POST",
            "https://api.apify.com/v2/acts/pomlabs~instagram-profile-scraper/run-sync-get-dataset-items",
            headers={"Authorization": f"Bearer {token}"},
            json={"usernames": [username], "includeLatestPosts": True,
                  "includeFollowers": lists, "includeFollowing": lists, "maxFollowPages": 2})
        try:
            rows = response.json()
            data = rows[0] if isinstance(rows, list) and rows else {}
        except (ValueError, TypeError):
            raise LiveUnavailable("Invalid provider response.") from None
        profile = parse_profile(data, username, "third_party_api")
        followers = data.get("followersList")
        following = data.get("followingList")
        complete = (data.get("followersHasMore") is False and data.get("followingHasMore") is False)
    elif provider == "rapidapi":
        key, host = _setting("RAPIDAPI_KEY"), _setting("RAPIDAPI_HOST")
        if not key or host != "ig-user-api.p.rapidapi.com":
            raise LiveUnavailable("Configure RAPIDAPI_KEY and RAPIDAPI_HOST=ig-user-api.p.rapidapi.com.")
        headers = {"x-rapidapi-key": key, "x-rapidapi-host": host}
        def get(path: str, params: dict[str, Any]) -> dict[str, Any]:
            r = _request("GET", f"https://{host}{path}", headers=headers, params=params)
            try:
                data = r.json()
            except ValueError:
                raise LiveUnavailable("Invalid provider response.") from None
            if not isinstance(data, dict):
                raise LiveUnavailable("Invalid provider response.")
            return data
        data = get("/v2/user/by/username", {"username": username})
        profile = parse_profile(data, username, "third_party_api")
        user = data.get("user") or data.get("data") or data
        if not isinstance(user, dict):
            raise LiveUnavailable("Missing user ID.")
        uid = user.get("pk") or user.get("id")
        if uid:
            try:
                media = get("/v2/user/medias", {"id": uid})
                profile.recent_posts = [_post(p.get("media", p)) for p in media.get("items", [])
                                        if isinstance(p, dict)]
            except LiveUnavailable:
                pass
        followers, following, complete = [], [], False
        if lists and uid:
            def pages(kind: str) -> list[str]:
                result: list[str] = []
                cursor = None
                seen = set()
                for _ in range(20):
                    page = get(f"/v2/user/{kind}", {"id": uid, **({"max_id": cursor} if cursor else {})})
                    users = page.get("users")
                    if not isinstance(users, list) or page.get("status") != "ok":
                        raise LiveUnavailable("Relationship list unavailable.")
                    result.extend(str(u["username"]) for u in users if isinstance(u, dict) and u.get("username"))
                    cursor = page.get("next_max_id")
                    if not cursor:
                        return result
                    if cursor in seen:
                        break
                    seen.add(cursor)
                raise LiveUnavailable("Relationship pagination limit reached.")
            try:
                followers, following = pages("followers"), pages("following")
                complete = True
            except LiveUnavailable:
                return profile, None
    else:
        raise ValueError("Choose meta, apify or rapidapi.")
    if not lists:
        return profile, None
    def names(items: Any) -> list[str]:
        if not isinstance(items, list):
            return []
        return [str(x.get("username", "")) if isinstance(x, dict) else str(x) for x in items]
    f, g = names(followers), names(following)
    # Exact count agreement is required to avoid spurious unfollows from partial results.
    from src.utils.validators import normalize_username_list
    nf = normalize_username_list(f)
    ng = normalize_username_list(g)
    if (not complete or not isinstance(followers, list) or not isinstance(following, list)
            or not profile.exact_counts or nf.rejected or ng.rejected
            or len(nf.usernames) != profile.followers or len(ng.usernames) != profile.following):
        return profile, None
    return profile, SnapshotPayload(username, date.today().isoformat(), "third_party_api",
                                    nf.usernames, ng.usernames)
