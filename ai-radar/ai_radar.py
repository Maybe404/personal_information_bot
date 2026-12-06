#!/usr/bin/env python3
"""AI radar: deterministic change detector (NO LLM calls).

Fetches every configured source, diffs against ai-radar.json, prints ONLY new
items as a JSON array on stdout (nothing at all when nothing is new), then
updates the state file.

Usage:  python3 /home/box/monitor-state/ai_radar.py [--state PATH] [--dry-run] [--verbose]

Item fields: source, type, title, url, published, id  (+ model_hint for vendor-news items)
types: release | commit | telegram | blog | news | model | innovation | source_failing
       | aihot | aihot_hot | aihot_daily | hn | pending_overflow
Baseline: a source seen for the first time (or whole first run) only records ids, emits nothing.
Failures: per-source consecutive-failure counter; at exactly 3 emits one
{type:'source_failing'} item (once, re-armed after the source recovers).
Push window: 06:30–22:30 Asia/Shanghai; outside it, new items go to state.pending
and stdout stays empty.
"""
import argparse, gzip, concurrent.futures as cf, fcntl, html, json, os, re, sys, tempfile, time, traceback
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (compatible; ai-radar/1.0; +deterministic-monitor)"
AIHOT_UA = "aihot-api/2.0.0 ai-radar/1.0"
TIMEOUT = 15
DEADLINE = 70           # seconds for the whole fetch phase (snapshot runs need a little more)
MAX_PER_SOURCE = 20     # cap on emitted items per source per run (all are still marked seen)
FAIL_THRESHOLD = 3
SEEN_TTL_DAYS = 180
SEEN_MAX = 20000
PENDING_CAP = 50
PUSH_TZ = ZoneInfo("Asia/Shanghai")
PUSH_WINDOW_START = (6, 30)    # inclusive, Asia/Shanghai
PUSH_WINDOW_END = (22, 30)     # inclusive, Asia/Shanghai
DAILY_AFTER = (9, 0)           # first eligible run at/after 09:00 Asia/Shanghai
AIHOT_BASE = "https://aihot.news"
AIHOT_SELECTED_CATS = frozenset({"ai-models", "ai-products", "industry", "tip"})
AIHOT_CHANGE_PAGE_CAP = 5
AIHOT_SNAPSHOT_PAGE_CAP = 20
HN_WINDOW_HOURS = 6
HN_TOP_POINTS = 300
HN_KEYWORD_POINTS = 150
HN_KEYWORDS = (
    "agent", "LLM", "Claude", "GPT", "Gemini", "Qwen", "DeepSeek",
    "GLM", "Kimi", "MCP", "Pydantic", "LangGraph", "Codex", "Grok",
)
HN_KW_RE = re.compile(
    r"(?i)(\bagent\b|llm|claude|gpt|gemini|qwen|deepseek|glm|\bkimi\b|\bmcp\b|pydantic|langgraph|codex|grok)"
)

MODEL_HINT = re.compile(
    r"\b(gpt[-\w.]*|o[1-9]|gemini|gemma|grok|claude|opus|sonnet|haiku|mythos|fable|muse|qwen\d*[\w.-]*|"
    r"deepseek|glm[-\w.]*|kimi|llama|model|models|introducing|launch|release[sd]?)\b", re.I)
HF_NOISE = re.compile(r"(gguf|awq|gptq|fp8|fp4|nvfp4|int4|int8|bf16|mlx|bnb|4bit|8bit|onnx|quant|eagle|sae-|bench)", re.I)

# Prefer these types when pending overflows the cap, then newest.
PENDING_TIER = {
    "source_failing": 0, "release": 0, "model": 0, "news": 0, "aihot_hot": 0, "aihot": 0, "aihot_daily": 0,
    "telegram": 1, "blog": 1,
    "innovation": 2, "hn": 2, "commit": 2,
}

# ----------------------------------------------------------------------------- sources
def gh(name, repo, kind="releases", typ="release", exclude=None, expect=True, branch=None):
    return dict(name=name, fetch="ghfeed", repo=repo, kind=kind, type=typ, exclude=exclude, expect=expect, branch=branch)

SOURCES = [
    dict(name="telegram:SurgeTestFlightFeed", fetch="telegram", channel="SurgeTestFlightFeed", type="telegram"),
    # --- GitHub repos
    gh("github:langchain-ai/langgraph", "langchain-ai/langgraph"),
    gh("github:langgenius/dify", "langgenius/dify"),
    gh("github:pydantic/pydantic-ai", "pydantic/pydantic-ai"),
    gh("github:pydantic/pydantic-ai-harness", "pydantic/pydantic-ai-harness"),
    gh("github:langfuse/langfuse", "langfuse/langfuse"),
    gh("github:bytedance/deer-flow", "bytedance/deer-flow"),
    gh("github:earendil-works/pi", "earendil-works/pi"),
    gh("github:ApodexAI/FrontierAgent:releases", "ApodexAI/FrontierAgent", expect=False),   # repo has no releases/tags yet
    gh("github:ApodexAI/FrontierAgent:tags", "ApodexAI/FrontierAgent", kind="tags", typ="release", expect=False),
    gh("github:ApodexAI/FrontierAgent:commits", "ApodexAI/FrontierAgent", kind="commits", typ="commit", branch="main"),
    # --- coding agents
    gh("github:anthropics/claude-code", "anthropics/claude-code"),
    dict(name="github:openai/codex", fetch="ghapi_stable", repo="openai/codex", type="release"),  # stable only; codex ships an alpha every ~2h (atom feed top-10 is all alphas)
    gh("github:anomalyco/opencode", "anomalyco/opencode", exclude=r"/tag/(?!v\d+\.\d+\.\d+$)"),  # sst/opencode redirects here; skip vscode-v*/sdk tags
    # --- claude.dev blog
    dict(name="blog:claude.dev", fetch="feed", url="https://claude.dev/rss.xml", type="blog"),
    # --- model releases / vendor news (model_hint flags likely model launches)
    dict(name="models:anthropic-news", fetch="sitemap", url="https://www.anthropic.com/sitemap.xml", type="news", hint=True,
         include=r"^https://www\.anthropic\.com/((news|research)/[^/]+|claude-[^/]+)$"),
    dict(name="models:openai-news", fetch="feed", url="https://openai.com/news/rss.xml", type="news", hint=True, limit=40),
    dict(name="models:google-deepmind", fetch="feed", url="https://deepmind.google/blog/rss.xml", type="news", hint=True),
    dict(name="models:google-gemini-blog", fetch="feed", url="https://blog.google/products/gemini/rss/", type="news", hint=True),
    dict(name="models:google-ai-blog", fetch="feed", url="https://blog.google/technology/ai/rss/", type="news", hint=True),
    dict(name="models:xai-news", fetch="links", url="https://x.ai/news", type="news", hint=True,
         pattern=r'href="(/news/[a-z0-9][a-z0-9._-]*)"', base="https://x.ai"),
    dict(name="models:meta-research-blog(Muse)", fetch="sitemap", url="https://research.meta.ai/sitemap.xml", type="news", hint=True,
         include=r"^https://research\.meta\.ai/blog/[^/]+$"),
    dict(name="models:meta-ai-blog(Muse)", fetch="links", url="https://ai.meta.com/blog/", type="news", hint=True,
         pattern=r'href="(https://ai\.meta\.com/blog/[a-z0-9][a-z0-9-]*/)"', base=""),
    dict(name="models:hf-facebook(Muse)", fetch="hf", author="facebook", include=r"muse|llama", type="model", expect=False),
    dict(name="models:hf-meta-llama", fetch="hf", author="meta-llama", type="model"),
    dict(name="models:hf-Qwen", fetch="hf", author="Qwen", type="model"),
    dict(name="models:hf-deepseek-ai", fetch="hf", author="deepseek-ai", type="model"),
    dict(name="models:hf-zai-org(GLM)", fetch="hf", author="zai-org", type="model"),
    dict(name="models:hf-moonshotai(Kimi)", fetch="hf", author="moonshotai", type="model"),
    dict(name="models:deepseek-api-news", fetch="sitemap", url="https://api-docs.deepseek.com/sitemap.xml", type="news", hint=True,
         include=r"^https://api-docs\.deepseek\.com/news/[^/]+/?$"),
    dict(name="models:deepseek-api-changelog", fetch="deepseek_updates", url="https://api-docs.deepseek.com/updates/", type="news", hint=True),
    dict(name="models:zai-glm-release-notes", fetch="zai_notes", url="https://docs.z.ai/release-notes/new-released.md", type="news", hint=True),
    dict(name="models:kimi-blog", fetch="links", url="https://www.kimi.com/blog", type="news", hint=True,
         pattern=r'href="(/blog/[a-z0-9][a-z0-9._-]*)"', base="https://www.kimi.com"),
    # --- technical innovation: engineering-blog feeds
    dict(name="innovation:anthropic-engineering", fetch="feed", type="innovation",
         url="https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml"),  # unofficial mirror; anthropic has no feed
    dict(name="innovation:openai-engineering", fetch="feed", type="innovation", url="https://openai.com/news/engineering/rss.xml"),
    dict(name="innovation:langchain-blog", fetch="feed", type="innovation", url="https://www.langchain.com/blog/rss.xml"),
    dict(name="innovation:pydantic-blog", fetch="feed", type="innovation", url="https://pydantic.dev/feed.xml"),
    dict(name="innovation:huggingface-blog", fetch="feed", type="innovation", url="https://huggingface.co/blog/feed.xml"),
    dict(name="innovation:simonwillison", fetch="feed", type="innovation", url="https://simonwillison.net/atom/everything/"),
    dict(name="innovation:latent-space", fetch="feed", type="innovation", url="https://www.latent.space/feed"),
    dict(name="innovation:philschmid", fetch="feed", type="innovation", url="https://www.philschmid.de/rss"),
    dict(name="innovation:eugeneyan", fetch="feed", type="innovation", url="https://eugeneyan.com/rss/"),
    dict(name="innovation:lilianweng", fetch="feed", type="innovation", url="https://lilianweng.github.io/index.xml"),
]

# ----------------------------------------------------------------------------- time / urls / seen
def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def shanghai_now():
    return datetime.now(PUSH_TZ)

def in_push_window(now=None):
    now = now or shanghai_now()
    t = (now.hour, now.minute)
    return PUSH_WINDOW_START <= t <= PUSH_WINDOW_END

def normalize_url(url):
    if not url or not isinstance(url, str):
        return ""
    url = url.strip()
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url)
    except Exception:
        return url.rstrip("/").lower()
    scheme = p.scheme.lower() if p.scheme else "https"
    if scheme in ("http", "https"):
        scheme = "https"
    host = (p.hostname or "").lower()
    path = p.path or ""
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    qparts = []
    for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True):
        kl = k.lower()
        if kl.startswith("utm_") or kl in ("ref", "fbclid", "gclid"):
            continue
        qparts.append((k, v))
    query = urllib.parse.urlencode(qparts, doseq=True)
    return urllib.parse.urlunsplit((scheme, host, path, query, ""))  # drop fragment

def published_ts(val):
    if not val:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return 0.0

def importance_key(item):
    tier = PENDING_TIER.get(item.get("type"), 2)
    return (tier, -published_ts(item.get("published")))

def load_seen_map(raw, fallback_ts):
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, list):
        return {str(i): fallback_ts for i in raw}
    return {}

def prune_seen_map(seen_map, current_ids, now_ts_iso, ttl_days=SEEN_TTL_DAYS, cap=SEEN_MAX):
    """Keep every id fetched this run, plus unexpired history, cap the rest."""
    now_dt = datetime.now(timezone.utc)
    try:
        cutoff = (now_dt - timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        cutoff = ""
    current = [str(i) for i in current_ids]
    current_set = set(current)
    out = {}
    for i in current:
        out[i] = seen_map.get(i) or now_ts_iso
    dated = []
    for i, ts in seen_map.items():
        if i in current_set:
            continue
        ts_s = ts or now_ts_iso
        if cutoff and isinstance(ts_s, str) and ts_s < cutoff:
            continue
        dated.append((ts_s, i))
    dated.sort(reverse=True)  # newest history first
    room = max(0, cap - len(out))
    for ts_s, i in dated[:room]:
        out[i] = ts_s
    if len(out) > cap:
        # hard cap: drop oldest even if they were in the current fetch
        ranked = sorted(out.items(), key=lambda kv: kv[1] or "")
        out = dict(ranked[-cap:])
    return out

def is_http_url(s):
    return isinstance(s, str) and s.startswith(("http://", "https://"))

# ----------------------------------------------------------------------------- http
class HttpError(RuntimeError):
    def __init__(self, code, body, url, msg=None):
        self.code = code
        self.body = body or ""
        self.url = url
        super().__init__(msg or f"HTTP {code} for {url}")

def http_get(url, timeout=TIMEOUT, retries=1, headers=None, user_agent=None):
    last = None
    hdrs = {"User-Agent": user_agent or UA, "Accept": "*/*", "Accept-Language": "en", "Accept-Encoding": "gzip"}
    if headers:
        hdrs.update(headers)
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            if raw[:2] == b"\x1f\x8b":      # some CDNs (e.g. deepmind.google) gzip even without being asked
                raw = gzip.decompress(raw)
            return raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raw = e.read() or b""
            if raw[:2] == b"\x1f\x8b":
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            body = raw.decode("utf-8", "replace") if raw else ""
            last = HttpError(e.code, body, url, f"HTTP {e.code} for {url}")
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:
            last = e
        time.sleep(1.5)
    raise last if isinstance(last, Exception) else RuntimeError(f"{type(last).__name__}: {last}")

def http_json(url, timeout=TIMEOUT, retries=1, headers=None, user_agent=None):
    text = http_get(url, timeout=timeout, retries=retries, headers=headers, user_agent=user_agent)
    return json.loads(text) if text else {}

# ----------------------------------------------------------------------------- fetchers
def clean(s, n=200):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1] + "…"

def lname(tag):
    return tag.rsplit("}", 1)[-1]

def parse_feed(text, limit=30):
    root = ET.fromstring(text.encode("utf-8"))
    items = []
    for e in root.iter():
        if lname(e.tag) not in ("item", "entry"):
            continue
        d = {}
        for c in e:
            n = lname(c.tag)
            if n == "title":
                d["title"] = clean("".join(c.itertext()))
            elif n == "link":
                if c.get("href"):
                    if c.get("rel", "alternate") == "alternate" or "link" not in d:
                        d["link"] = c.get("href")
                elif c.text and c.text.strip():
                    d.setdefault("link", c.text.strip())
            elif n in ("id", "guid"):
                d["id"] = (c.text or "").strip()
            elif n in ("pubDate", "published", "updated", "date"):
                d.setdefault("pub", (c.text or "").strip())
        link = d.get("link") or d.get("id")
        if not link:
            continue
        items.append(dict(id=link, title=d.get("title") or link, url=link, published=d.get("pub")))
        if len(items) >= limit:
            break
    return items

def f_feed(s):
    return parse_feed(http_get(s["url"]).lstrip("\ufeff \r\n\t"), s.get("limit", 30))

def f_ghfeed(s):
    repo, kind = s["repo"], s["kind"]
    if kind == "commits":
        url = f"https://github.com/{repo}/commits/{s['branch']}.atom"
    else:
        url = f"https://github.com/{repo}/{kind}.atom"
    items = parse_feed(http_get(url), 15)
    if s.get("exclude"):
        rx = re.compile(s["exclude"], re.I)
        items = [i for i in items if not rx.search(i["url"])]
    for i in items:
        if kind == "commits":
            sha = i["url"].rsplit("/", 1)[-1]
            i["id"] = sha
            i["title"] = f"{sha[:7]} {i['title']}"
        else:
            i["id"] = i["url"].rsplit("/tag/", 1)[-1]
    return items

def f_ghapi_stable(s):
    """Stable (non-prerelease, non-draft) releases via the REST API: 1 request per run (60/h unauth limit)."""
    headers = {}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    d = json.loads(http_get(f"https://api.github.com/repos/{s['repo']}/releases?per_page=100", headers=headers))
    items = []
    for r in d:
        if r.get("prerelease") or r.get("draft"):
            continue
        items.append(dict(id=r["tag_name"], title=r.get("name") or r["tag_name"], url=r["html_url"], published=r.get("published_at")))
    return items

def f_telegram(s):
    t = http_get(f"https://t.me/s/{s['channel']}")
    items = []
    for blk in re.split(r'<div class="tgme_widget_message_wrap', t)[1:]:
        m = re.search(r'data-post="([^"]+)/(\d+)"', blk)
        if not m:
            continue
        mid = m.group(2)
        tm = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
        text = clean(re.sub(r"<br\s*/?>", " ", tm.group(1)) if tm else "(no text)", 240)
        dt = re.search(r'<time[^>]*datetime="([^"]+)"', blk)
        items.append(dict(id=mid, title=text, url=f"https://t.me/{s['channel']}/{mid}", published=dt.group(1) if dt else None))
    if not items:
        raise RuntimeError("no messages parsed")
    return items

def f_sitemap(s):
    t = http_get(s["url"])
    rx = re.compile(s["include"])
    items = []
    for m in re.finditer(r"<url>\s*<loc>(.*?)</loc>(?:\s*<lastmod>(.*?)</lastmod>)?", t, re.S):
        u = html.unescape(m.group(1).strip())
        if rx.search(u):
            items.append(dict(id=u, title=None, url=u, published=(m.group(2) or "").strip() or None))
    return items

def f_links(s):
    t = http_get(s["url"])
    seen, items = set(), []
    for m in re.finditer(s["pattern"], t):
        u = s.get("base", "") + m.group(1)
        if u not in seen:
            seen.add(u)
            items.append(dict(id=u, title=None, url=u, published=None))
    return items

def f_hf(s):
    d = json.loads(http_get(f"https://huggingface.co/api/models?author={s['author']}&sort=createdAt&direction=-1&limit=40"))
    inc = re.compile(s["include"], re.I) if s.get("include") else None
    items = []
    for m in d:
        mid = m["id"]
        if HF_NOISE.search(mid.split("/", 1)[-1]):
            continue
        if inc and not inc.search(mid):
            continue
        items.append(dict(id=mid, title=mid, url=f"https://huggingface.co/{mid}", published=m.get("createdAt")))
    return items

def f_deepseek_updates(s):
    t = http_get(s["url"])
    items = []
    for d in dict.fromkeys(re.findall(r'id="date-(\d{4}-\d{2}-\d{2})"', t)):
        items.append(dict(id=f"update-{d}", title=f"DeepSeek API change log {d}", url=f"{s['url']}#date-{d}", published=d))
    return items

def f_zai_notes(s):
    t = http_get(s["url"])
    items = []
    for m in re.finditer(r"\*\*(\d{4}-\d{2}-\d{2})\*\*\s*\n+\s*([^\n]+)", t):
        d, name = m.group(1), clean(m.group(2), 120)
        items.append(dict(id=f"{d}|{name}", title=f"Z.ai release notes {d}: {name}", url="https://docs.z.ai/release-notes/new-released", published=d))
    return items

# ----------------------------------------------------------------------------- AIHOT
def aihot_url(path, params=None):
    u = AIHOT_BASE + path
    if params:
        u += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    return u

def aihot_json(path, params=None):
    url = aihot_url(path, params)
    try:
        return http_json(url, user_agent=AIHOT_UA)
    except HttpError as e:
        code = None
        try:
            body = json.loads(e.body) if e.body else {}
            code = body.get("code")
        except Exception:
            body = {}
        e.problem_code = code
        if e.code == 409 and code == "snapshot_required":
            e.snapshot_required = True
        raise

def aihot_item_urls(item):
    links = (item or {}).get("links") or {}
    original = links.get("original") or links.get("aihot") or ""
    aihot = links.get("aihot") or ""
    return original, aihot

def selected_rec(item):
    original, aihot = aihot_item_urls(item)
    rec = dict(
        source="aihot:selected",
        type="aihot",
        title=item.get("title") or original or aihot or item.get("id"),
        url=original or aihot,
        aihot_url=aihot or None,
        category=item.get("category"),
        published=item.get("publishedAt") or item.get("discoveredAt"),
        id=item.get("id"),
    )
    if item.get("summary"):
        rec["summary"] = item["summary"]
    return rec

def aihot_snapshot_all():
    """Full selected snapshot. Returns (items, cursor). Raises if pagination is incomplete."""
    items, cursor = [], None
    page = None
    for n in range(AIHOT_SNAPSHOT_PAGE_CAP):
        params = {"fields": "default", "limit": 1000}
        if page:
            params["page"] = page
        data = aihot_json("/api/v1/selected/snapshot", params)
        if cursor is None:
            cursor = data.get("cursor")
        items.extend(data.get("items") or [])
        if not data.get("hasMore"):
            if not cursor:
                raise RuntimeError("AIHOT snapshot missing cursor")
            return items, cursor
        page = data.get("nextPage")
        if not page:
            raise RuntimeError("AIHOT snapshot hasMore but no nextPage")
    raise RuntimeError(f"AIHOT snapshot exceeded {AIHOT_SNAPSHOT_PAGE_CAP} pages; cursor not saved")

def aihot_changes_all(cursor):
    """Drain changes pages (capped). Returns (changes, new_cursor)."""
    all_ch, new_cursor = [], cursor
    for n in range(AIHOT_CHANGE_PAGE_CAP):
        data = aihot_json("/api/v1/selected/changes", {"cursor": new_cursor, "limit": 100})
        all_ch.extend(data.get("changes") or [])
        new_cursor = data.get("cursor") or new_cursor
        if not data.get("hasMore"):
            return all_ch, new_cursor
        if not data.get("cursor"):
            break
    return all_ch, new_cursor

def f_aihot_selected(s):
    cursor = s.get("_cursor")
    try:
        if not cursor:
            items, cursor = aihot_snapshot_all()
            return dict(mode="snapshot", items=items, cursor=cursor)
        try:
            changes, cursor = aihot_changes_all(cursor)
            return dict(mode="changes", changes=changes, cursor=cursor)
        except HttpError as e:
            if e.code == 409 and getattr(e, "snapshot_required", False) or (
                e.code == 409 and getattr(e, "problem_code", None) == "snapshot_required"
            ):
                items, cursor = aihot_snapshot_all()
                return dict(mode="snapshot", items=items, cursor=cursor, recovered=True)
            raise
    except HttpError as e:
        raise RuntimeError(str(e)) from e

def f_aihot_hot(s):
    try:
        data = aihot_json("/api/v1/hot-topics")
    except HttpError as e:
        raise RuntimeError(str(e)) from e
    items = []
    for h in data.get("items") or []:
        links = h.get("links") or {}
        original = links.get("original") or links.get("aihot") or links.get("story") or ""
        aihot = links.get("aihot") or links.get("story") or ""
        hid = h.get("id") or h.get("storyPublicId")
        if not hid:
            continue
        rec = dict(
            id=str(hid),
            title=h.get("title") or original,
            url=original or aihot,
            published=h.get("latestAt"),
            rank=h.get("rank"),
            aihot_url=aihot or None,
            storyPublicId=h.get("storyPublicId"),
        )
        items.append(rec)
    return items

def f_aihot_daily(s):
    try:
        data = aihot_json("/api/v1/dailies/latest")
    except HttpError as e:
        raise RuntimeError(str(e)) from e
    report = (data or {}).get("report") or {}
    if not report.get("date"):
        raise RuntimeError("AIHOT daily missing date")
    return report

# ----------------------------------------------------------------------------- Hacker News
def hn_item_url(hit):
    oid = str(hit.get("objectID") or "")
    return f"https://news.ycombinator.com/item?id={oid}" if oid else ""

def hn_to_item(hit):
    oid = str(hit.get("objectID") or "")
    hn_url = hn_item_url(hit)
    url = hit.get("url") or hn_url
    return dict(
        id=oid,
        title=hit.get("title") or url,
        url=url,
        published=hit.get("created_at"),
        hn_url=hn_url,
        points=hit.get("points"),
        num_comments=hit.get("num_comments"),
    )

def hn_search(since_i, points_gt, query=None, hits_per_page=100):
    params = {
        "tags": "story",
        "numericFilters": f"created_at_i>{since_i},points>{points_gt}",
        "hitsPerPage": hits_per_page,
    }
    if query:
        params["query"] = query
    url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(params)
    data = http_json(url)
    return data.get("hits") or []

def f_hn_top(s):
    since = int(time.time()) - HN_WINDOW_HOURS * 3600
    return [hn_to_item(h) for h in hn_search(since, HN_TOP_POINTS) if h.get("objectID")]

def f_hn_keywords(s):
    # The Algolia query string does not reliably honour OR on this endpoint, so
    # we fetch the points window and filter titles/urls against HN_KEYWORDS.
    since = int(time.time()) - HN_WINDOW_HOURS * 3600
    items = []
    for h in hn_search(since, HN_KEYWORD_POINTS):
        if not h.get("objectID"):
            continue
        blob = f"{h.get('title') or ''} {h.get('url') or ''}"
        if HN_KW_RE.search(blob):
            items.append(hn_to_item(h))
    return items

FETCHERS = dict(
    ghapi_stable=f_ghapi_stable, feed=f_feed, ghfeed=f_ghfeed, telegram=f_telegram,
    sitemap=f_sitemap, links=f_links, hf=f_hf, deepseek_updates=f_deepseek_updates,
    zai_notes=f_zai_notes, aihot_selected=f_aihot_selected, aihot_hot=f_aihot_hot,
    aihot_daily=f_aihot_daily, hn_top=f_hn_top, hn_keywords=f_hn_keywords,
)

def title_from_page(url):
    try:
        t = http_get(url, timeout=8, retries=0)
        m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', t) or re.search(r"<title[^>]*>(.*?)</title>", t, re.S)
        if m:
            return clean(m.group(1), 160)
    except Exception:
        pass
    return None

def slug_title(url):
    return url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")

# ----------------------------------------------------------------------------- main
def run_source(s):
    t = time.time()
    try:
        items = FETCHERS[s["fetch"]](s)
    except ET.ParseError:           # occasional truncated/odd response: one retry
        time.sleep(2)
        items = FETCHERS[s["fetch"]](s)
    s["_secs"] = round(time.time() - t, 1)
    if s["fetch"] in ("aihot_selected", "aihot_daily"):
        return items  # structured payload; emptiness is handled by the caller
    if not items and s.get("expect", True):
        raise RuntimeError("source returned zero items (layout change?)")
    return items

def extra_sources(state, sh_now):
    """AIHOT + HN sources for this run. Daily is included only when due."""
    aihot = state.setdefault("aihot", {})
    srcs = [
        dict(name="hn:top", fetch="hn_top", type="hn", expect=False),
        dict(name="hn:keywords", fetch="hn_keywords", type="hn", expect=False),
        dict(name="aihot:selected", fetch="aihot_selected", type="aihot", expect=False,
             url=AIHOT_BASE, _cursor=aihot.get("cursor")),
        dict(name="aihot:hot", fetch="aihot_hot", type="aihot_hot", expect=False, url=AIHOT_BASE + "/"),
    ]
    today = sh_now.date().isoformat()
    due = (sh_now.hour, sh_now.minute) >= DAILY_AFTER and aihot.get("last_daily_date") != today
    if due:
        srcs.append(dict(name="aihot:daily", fetch="aihot_daily", type="aihot_daily", expect=False,
                         url=AIHOT_BASE + "/dailies/latest"))
    return srcs

def write_state(path, state):
    d = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".ai-radar.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        try:
            dirfd = os.open(d, os.O_DIRECTORY)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

def backfill_seen_urls(state, now_ts_iso):
    urls = load_seen_map(state.get("seen_urls"), now_ts_iso)
    if state.get("seen_urls_backfilled"):
        return urls
    for st in (state.get("sources") or {}).values():
        raw = st.get("seen") or []
        ids = raw.keys() if isinstance(raw, dict) else raw
        for sid in ids:
            if is_http_url(sid):
                n = normalize_url(sid)
                if n and n not in urls:
                    urls[n] = now_ts_iso
    state["seen_urls_backfilled"] = True
    return urls

def add_seen_url(urls, url, now_ts_iso):
    n = normalize_url(url)
    if n and n not in urls:
        urls[n] = now_ts_iso
    return n

def url_is_seen(urls, url):
    n = normalize_url(url)
    return bool(n) and n in urls

def compact_item(item):
    return {k: item.get(k) for k in ("title", "url", "source", "type") if item.get(k) is not None}

def make_overflow(entries, now_ts_iso):
    return dict(
        source="pending",
        type="pending_overflow",
        title=f"{len(entries)} lower-priority items held back from the pending cap",
        url=None,
        published=now_ts_iso,
        id=f"pending_overflow:{now_ts_iso}",
        items=entries,
    )

def apply_pending_cap(items, now_ts_iso):
    overflow_entries, full = [], []
    for i in items:
        if i.get("type") == "pending_overflow":
            overflow_entries.extend(i.get("items") or [])
        else:
            full.append(i)
    if len(full) <= PENDING_CAP:
        if overflow_entries:
            full.append(make_overflow(overflow_entries, now_ts_iso))
        return full
    full.sort(key=importance_key)
    keep, drop = full[:PENDING_CAP], full[PENDING_CAP:]
    compact = overflow_entries + [compact_item(d) for d in drop]
    keep.append(make_overflow(compact, now_ts_iso))
    return keep

def merge_items(old, new):
    seen_ids, seen_nurls, out = set(), set(), []
    for i in list(old or []) + list(new or []):
        nid, nurl = i.get("id"), normalize_url(i.get("url") or "")
        if nid and nid in seen_ids:
            continue
        if nurl and nurl in seen_nurls:
            continue
        if nid:
            seen_ids.add(nid)
        if nurl:
            seen_nurls.add(nurl)
        out.append(i)
    return out

def record_fail(st, name, s, data, verbose, now_ts_iso, out):
    st["fail"] = st.get("fail", 0) + 1
    st["last_error"] = data
    st["last_error_at"] = now_ts_iso
    if verbose:
        print(f"[FAIL {st['fail']}] {name}: {data}", file=sys.stderr)
    if st["fail"] >= FAIL_THRESHOLD and not st.get("failing_reported"):
        st["failing_reported"] = True
        out.append(dict(
            source=name, type="source_failing",
            title=f"Source failing {st['fail']}x in a row: {data}",
            url=s.get("url") or (f"https://github.com/{s['repo']}" if s.get("repo") else None),
            published=None, id=f"failing:{name}:{now_ts_iso}", consecutive_failures=st["fail"],
        ))

def collect_daily_entries(report, seen_urls):
    entries, local = [], set()

    def add(title, url, category, summary):
        n = normalize_url(url)
        if not n or n in seen_urls or n in local:
            return
        local.add(n)
        e = {"title": title or url, "url": url}
        if category:
            e["category"] = category
        if summary:
            e["summary"] = summary
        entries.append(e)

    for sec in report.get("sections") or []:
        for it in sec.get("items") or []:
            links = it.get("links") or {}
            add(it.get("title"), links.get("original") or links.get("aihot"), sec.get("label"), it.get("summary"))
    for it in report.get("flashes") or []:
        links = it.get("links") or {}
        add(it.get("title"), links.get("original") or links.get("aihot"), "flash", it.get("summary"))
    for it in report.get("highlights") or []:
        links = it.get("links") or {}
        add(it.get("title"), links.get("original") or links.get("aihot"), "highlight", it.get("summary"))
    return entries

def emit_new_items(s, items, st, first_run, seen_urls, now_ts_iso, verbose, out, pending_titles):
    name = s["name"]
    seen = load_seen_map(st.get("seen"), now_ts_iso)
    seen_set = set(seen)
    current_ids = [i["id"] for i in items]
    new = [i for i in items if i["id"] not in seen_set]
    # Record URLs of items already known, so a "new" item that points at an
    # already-listed/already-emitted URL (this run or earlier) is dropped.
    for i in items:
        if i["id"] in seen_set:
            add_seen_url(seen_urls, i.get("url"), now_ts_iso)
            if i.get("hn_url"):
                add_seen_url(seen_urls, i.get("hn_url"), now_ts_iso)
    if verbose:
        print(f"[ok {s.get('_secs')}s] {name}: {len(items)} items, {len(new)} new{' (baseline)' if not st.get('baselined') else ''}", file=sys.stderr)
    if st.get("baselined") and not first_run:
        for i in new[:MAX_PER_SOURCE]:
            if url_is_seen(seen_urls, i.get("url")):
                add_seen_url(seen_urls, i.get("url"), now_ts_iso)
                continue
            rec = dict(source=name, type=s["type"], title=i["title"], url=i["url"], published=i.get("published"), id=i["id"])
            if s.get("hint"):
                rec["model_hint"] = bool(MODEL_HINT.search(((i["title"] or "") + " " + (i["url"] or "").rsplit("/", 1)[-1].replace("-", " "))))
            if s["type"] == "hn":
                rec["hn_url"] = i.get("hn_url")
                rec["points"] = i.get("points")
                rec["num_comments"] = i.get("num_comments")
            if s["type"] == "aihot_hot":
                rec["rank"] = i.get("rank")
                rec["aihot_url"] = i.get("aihot_url")
            out.append(rec)
            add_seen_url(seen_urls, rec.get("url"), now_ts_iso)
            if rec.get("hn_url"):
                add_seen_url(seen_urls, rec["hn_url"], now_ts_iso)
            if not i.get("title"):
                pending_titles.append(rec)
        if len(new) > MAX_PER_SOURCE:
            out.append(dict(source=name, type=s["type"], title=f"(+{len(new)-MAX_PER_SOURCE} more new items not listed)",
                            url=s.get("url"), published=None, id=f"overflow:{name}:{now_ts_iso}"))
        # New items not emitted (over cap or url-deduped) still mark their URLs seen.
        for i in new:
            add_seen_url(seen_urls, i.get("url"), now_ts_iso)
            if i.get("hn_url"):
                add_seen_url(seen_urls, i.get("hn_url"), now_ts_iso)
    else:
        # Baseline: record every URL, emit nothing.
        for i in items:
            add_seen_url(seen_urls, i.get("url"), now_ts_iso)
            if i.get("hn_url"):
                add_seen_url(seen_urls, i.get("hn_url"), now_ts_iso)
            if i.get("aihot_url"):
                add_seen_url(seen_urls, i.get("aihot_url"), now_ts_iso)
    st["seen"] = prune_seen_map(seen, current_ids, now_ts_iso)
    # Also remember extra ids (e.g. hot storyPublicId) so either form dedupes.
    extra = []
    if s["type"] == "aihot_hot":
        for i in items:
            if i.get("storyPublicId"):
                extra.append(str(i["storyPublicId"]))
    if extra:
        st["seen"] = prune_seen_map(st["seen"], current_ids + extra, now_ts_iso)
    st["baselined"] = True

def process_aihot_selected(payload, st, state, first_run, seen_urls, now_ts_iso, verbose, out):
    aihot = state.setdefault("aihot", {})
    selected_ids = set(aihot.get("selected_ids") or [])
    mode = payload.get("mode")
    if mode == "snapshot":
        items = payload.get("items") or []
        selected_ids = {it.get("id") for it in items if it.get("id")}
        for it in items:
            orig, aihot_u = aihot_item_urls(it)
            add_seen_url(seen_urls, orig, now_ts_iso)
            add_seen_url(seen_urls, aihot_u, now_ts_iso)
        aihot["cursor"] = payload.get("cursor")
        aihot["selected_ids"] = sorted(selected_ids)
        aihot["snapshot_at"] = now_ts_iso
        st["seen"] = prune_seen_map(load_seen_map(st.get("seen"), now_ts_iso), list(selected_ids), now_ts_iso)
        st["baselined"] = True
        flag = " (re-snapshot, not emitted)" if payload.get("recovered") else " (baseline snapshot, not emitted)"
        if verbose:
            secs = payload.get("_secs") or st.get("_secs") or "?"
        print(f"[ok {secs}s] aihot:selected: snapshot {len(items)} items, cursor saved{flag}", file=sys.stderr)
        return
    # incremental changes
    changes = payload.get("changes") or []
    adds = []
    for ch in changes:
        op = ch.get("op")
        if op == "remove":
            selected_ids.discard(ch.get("id"))
            continue
        if op != "upsert":
            continue
        it = ch.get("item") or {}
        iid = it.get("id")
        if not iid:
            continue
        is_new = iid not in selected_ids
        selected_ids.add(iid)
        orig, aihot_u = aihot_item_urls(it)
        if not is_new:
            # modification: remember URL, do not emit
            add_seen_url(seen_urls, orig, now_ts_iso)
            add_seen_url(seen_urls, aihot_u, now_ts_iso)
            continue
        if it.get("category") not in AIHOT_SELECTED_CATS:
            add_seen_url(seen_urls, orig, now_ts_iso)
            add_seen_url(seen_urls, aihot_u, now_ts_iso)
            continue
        rec = selected_rec(it)
        if url_is_seen(seen_urls, rec.get("url")):
            add_seen_url(seen_urls, rec.get("url"), now_ts_iso)
            add_seen_url(seen_urls, rec.get("aihot_url"), now_ts_iso)
            continue
        adds.append(rec)
        add_seen_url(seen_urls, rec.get("url"), now_ts_iso)
        add_seen_url(seen_urls, rec.get("aihot_url"), now_ts_iso)
    aihot["cursor"] = payload.get("cursor") or aihot.get("cursor")
    aihot["selected_ids"] = sorted(i for i in selected_ids if i)
    st["baselined"] = True
    st["seen"] = prune_seen_map(load_seen_map(st.get("seen"), now_ts_iso), list(selected_ids), now_ts_iso)
    if verbose:
        print(f"[ok] aihot:selected: {len(changes)} changes, {len(adds)} new adds", file=sys.stderr)
    if st.get("baselined") and not first_run:
        for rec in adds[:MAX_PER_SOURCE]:
            out.append(rec)
        if len(adds) > MAX_PER_SOURCE:
            out.append(dict(source="aihot:selected", type="aihot",
                            title=f"(+{len(adds)-MAX_PER_SOURCE} more new items not listed)",
                            url=AIHOT_BASE, published=None, id=f"overflow:aihot:selected:{now_ts_iso}"))

def process_aihot_daily(report, st, state, first_run, seen_urls, now_ts_iso, verbose, out, sh_now):
    aihot = state.setdefault("aihot", {})
    date = report.get("date")
    today = sh_now.date().isoformat()
    if date != today:
        if verbose:
            print(f"[ok] aihot:daily: issue date {date} is not today ({today}); will retry later", file=sys.stderr)
        st["fail"], st["failing_reported"] = 0, False
        st["last_ok"] = now_ts_iso
        # do not set last_daily_date, so later runs retry
        return
    links = report.get("links") or {}
    aihot_u = links.get("aihot") or f"{AIHOT_BASE}/daily/{date}"
    lead = report.get("lead") or {}
    title = (lead.get("title") if isinstance(lead, dict) else None) or f"AIHOT 日报 {date}"
    # Mark issue URL seen; entries filtered against already queued/pushed URLs.
    add_seen_url(seen_urls, aihot_u, now_ts_iso)
    entries = collect_daily_entries(report, seen_urls)
    rec = dict(
        source="aihot:daily",
        type="aihot_daily",
        title=title,
        url=aihot_u,
        aihot_url=aihot_u,
        published=report.get("generatedAt") or date,
        id=f"aihot-daily:{date}",
        date=date,
        entries=entries,
    )
    already = aihot.get("last_daily_date") == date or (st.get("seen") and f"aihot-daily:{date}" in load_seen_map(st.get("seen"), now_ts_iso))
    if verbose:
        print(f"[ok] aihot:daily: issue {date}, {len(entries)} unseen entries{' (already issued)' if already else ''}{' (baseline)' if not st.get('baselined') else ''}", file=sys.stderr)
    if st.get("baselined") and not first_run and not already:
        if entries:
            out.append(rec)
            for e in entries:
                add_seen_url(seen_urls, e.get("url"), now_ts_iso)
        # If every entry was already seen, still mark the issue done and do not emit.
    else:
        for e in entries:
            add_seen_url(seen_urls, e.get("url"), now_ts_iso)
        # Also mark remaining section URLs seen even if filtered? already filtered against seen_urls.
    aihot["last_daily_date"] = date
    st["seen"] = prune_seen_map(load_seen_map(st.get("seen"), now_ts_iso), [f"aihot-daily:{date}"], now_ts_iso)
    st["baselined"] = True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=os.path.join(HERE, "ai-radar.json"))
    ap.add_argument("--dry-run", action="store_true", help="do not write state")
    ap.add_argument("--verbose", action="store_true", help="per-source diagnostics on stderr")
    a = ap.parse_args()

    lock_path = os.path.abspath(a.state) + ".lock"
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    code = 1
    try:
        code = _run(a)
    except Exception:
        traceback.print_exc()
        code = 1
    finally:
        try:
            fcntl.flock(lock, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            lock.close()
        except OSError:
            pass
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)

def _run(a):
    first_run = not os.path.exists(a.state)
    state = {"version": 1, "sources": {}}
    if not first_run:
        try:
            with open(a.state, encoding="utf-8") as fh:
                state = json.load(fh)
        except Exception:
            os.replace(a.state, a.state + ".corrupt-" + str(int(time.time())))
            first_run = True
            state = {"version": 1, "sources": {}}
    state.setdefault("sources", {})
    state.setdefault("aihot", {})
    state.setdefault("pending", [])
    now_ts_iso = now_iso()
    sh_now = shanghai_now()
    seen_urls = backfill_seen_urls(state, now_ts_iso)
    t0 = time.time()

    jobs = list(SOURCES) + extra_sources(state, sh_now)
    results = {}
    ex = cf.ThreadPoolExecutor(max_workers=8)
    futs = {ex.submit(run_source, s): s for s in jobs}
    try:
        for f in cf.as_completed(futs, timeout=DEADLINE):
            s = futs[f]
            try:
                results[s["name"]] = ("ok", f.result())
            except Exception as e:
                results[s["name"]] = ("err", str(e)[:300])
    except cf.TimeoutError:
        pass
    ex.shutdown(wait=False, cancel_futures=True)
    for s in jobs:
        results.setdefault(s["name"], ("err", "timeout (global deadline)"))

    out, pending_titles = [], []
    # Regular + HN + aihot:hot first, so daily/selected URL filters see them.
    # Process in job order, but handle aihot:selected and aihot:daily with special logic;
    # aihot:daily last so it excludes anything already queued/pushed this run.
    delayed_daily = None
    delayed_selected = None
    for s in jobs:
        name = s["name"]
        st = state["sources"].setdefault(name, {"seen": {}, "baselined": False, "fail": 0, "failing_reported": False})
        # migrate leftover list-shaped seen
        if isinstance(st.get("seen"), list):
            st["seen"] = load_seen_map(st["seen"], now_ts_iso)
        status, data = results[name]
        if status == "err":
            record_fail(st, name, s, data, a.verbose, now_ts_iso, out)
            continue
        st["fail"], st["failing_reported"] = 0, False
        st["last_ok"] = now_ts_iso
        if name == "aihot:selected":
            delayed_selected = (s, st, data)
            continue
        if name == "aihot:daily":
            delayed_daily = (s, st, data)
            continue
        emit_new_items(s, data, st, first_run, seen_urls, now_ts_iso, a.verbose, out, pending_titles)
        if name == "aihot:hot":
            state.setdefault("aihot", {})["seen_hot_ids"] = sorted(load_seen_map(st.get("seen"), now_ts_iso))

    if delayed_selected:
        s, st, data = delayed_selected
        if isinstance(data, dict):
            data["_secs"] = s.get("_secs")
        process_aihot_selected(data, st, state, first_run, seen_urls, now_ts_iso, a.verbose, out)

    if delayed_daily:
        s, st, report = delayed_daily
        process_aihot_daily(report, st, state, first_run, seen_urls, now_ts_iso, a.verbose, out, sh_now)

    # fill missing titles for new sitemap/link items (new items only, bounded)
    if pending_titles:
        with cf.ThreadPoolExecutor(max_workers=6) as tex:
            for rec, ttl in zip(pending_titles[:12], tex.map(lambda r: title_from_page(r["url"]), pending_titles[:12])):
                rec["title"] = ttl or slug_title(rec["url"])
        for rec in pending_titles[12:]:
            rec["title"] = slug_title(rec["url"])
        for rec in pending_titles:  # recompute hint with real title
            if "model_hint" in rec:
                rec["model_hint"] = bool(MODEL_HINT.search((rec["title"] or "") + " " + (rec.get("url") or "").rsplit("/", 1)[-1].replace("-", " ")))

    # Cross-source URLs of everything we are about to queue/emit are already in seen_urls.
    inside = in_push_window(sh_now)
    if a.verbose:
        print(f"[window] Asia/Shanghai {sh_now.strftime('%Y-%m-%d %H:%M')} "
              f"{'INSIDE' if inside else 'OUTSIDE'} {PUSH_WINDOW_START[0]:02d}:{PUSH_WINDOW_START[1]:02d}"
              f"–{PUSH_WINDOW_END[0]:02d}:{PUSH_WINDOW_END[1]:02d} "
              f"new={len(out)} pending={len(state.get('pending') or [])}", file=sys.stderr)

    if inside:
        merged = merge_items(state.get("pending") or [], out)
        merged = apply_pending_cap(merged, now_ts_iso)
        out = merged
        state["pending"] = []
    else:
        queued = merge_items(state.get("pending") or [], out)
        # URLs already recorded at emit/queue construction time.
        state["pending"] = apply_pending_cap(queued, now_ts_iso)
        out = []  # print nothing outside the window

    state["seen_urls"] = prune_seen_map(seen_urls, list(seen_urls.keys()), now_ts_iso)
    state["last_run"] = now_ts_iso
    state["last_run_seconds"] = round(time.time() - t0, 1)
    if not a.dry_run:
        write_state(a.state, state)

    if out:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    main()
