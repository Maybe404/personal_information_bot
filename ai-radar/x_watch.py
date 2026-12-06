#!/usr/bin/env python3
"""x_watch.py - state + dedupe helper for the X (Twitter) watch routine.

The routine itself calls the X MCP tool (search_posts_all); this script never
touches the network except to resolve a few leftover t.co links (HEAD, no body).
It uses the standard library only and never calls a model.

Subcommands
  plan                 print JSON list of query groups {group, query, since_id, ...}
  ingest <file|->      read raw search results (all groups), update state, print
                       compact JSON array of NEW candidate tweets (or [] / nothing)
  status               print state summary (since_id per group, counts)

State : /home/box/monitor-state/x-watch.json   (lock: x-watch.json.lock)
Dedupe: tweet-id seen set (30 days) + global seen_urls in ai-radar.json
        (read/written under ai-radar.json.lock, same normalize_url as ai_radar.py)
Exit code is always 0; problems are reported on stderr.
"""
import argparse
import fcntl
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.environ.get("X_WATCH_STATE") or os.path.join(HERE, "x-watch.json")
RADAR_STATE_PATH = os.environ.get("X_WATCH_RADAR_STATE") or os.path.join(HERE, "ai-radar.json")

SEEN_TWEET_TTL_DAYS = 30
SEEN_URL_TTL_DAYS = 180     # same as ai_radar.py (its own prune runs every hour anyway)
SEEN_URL_MAX = 20000
MAX_RESOLVE = 40            # t.co links resolved over the network per run (parallel HEAD, ~0.2s each)
RESOLVE_TIMEOUT = 4
LOCK_WAIT = 120             # seconds to wait for ai-radar.json.lock (a radar run takes ~16s)
BASELINE_LOOKBACK_SEC = 120
PLAN_START_LOOKBACK_HOURS = 2   # start_time given for a group that has no since_id yet
MAX_RESULTS = 25
MAX_PAGES = 3

# Queries use -is:retweet (pure reposts are somebody else's content) and -is:reply
# (these accounts' replies are conversation, not announcements; a self-reply thread
# keeps its first post, which carries the headline).
GROUPS = [
    {"group": "deals", "category": "薅羊毛",
     "accounts": ["yedabinbinah"]},
    {"group": "bigtech", "category": "大厂技术博主",
     "accounts": ["_mohansolo", "skirano", "_philschmid", "addyosmani", "bcherny", "trq212",
                  "thsottiaux", "hwchase17", "steipete"]},
    {"group": "official", "category": "官方账号",
     "accounts": ["ClaudeDevs", "pidotdev", "AnthropicAI", "linear", "grok", "build",
                  "OpenAIDevs", "bot", "GeminiApp", "huggingface", "GoogleAIStudio"]},
    {"group": "design", "category": "UI 设计",
     "accounts": ["Kubai087", "ianneo_ai", "raunofreiberg", "emilkowalski"]},
    {"group": "cnshare", "category": "个人技术开发 / 分享博主",
     "accounts": ["yetone", "dotey", "op7418", "yupi996", "ruanyf", "geekbb",
                  "vista8", "oran_ge", "Gorden_Sun", "lxfater"]},
]
ACCOUNT_CATEGORY = {
    "yedabinbinah": "薅羊毛",
    "_mohansolo": "大厂技术博主", "skirano": "大厂技术博主", "_philschmid": "大厂技术博主",
    "addyosmani": "大厂技术博主", "bcherny": "大厂技术博主", "trq212": "大厂技术博主",
    "thsottiaux": "大厂技术博主", "hwchase17": "大厂技术博主", "steipete": "大厂技术博主",
    "kubai087": "UI 设计", "ianneo_ai": "UI 设计", "raunofreiberg": "UI 设计", "emilkowalski": "UI 设计",
    "claudedevs": "官方账号", "pidotdev": "官方账号", "anthropicai": "官方账号", "linear": "官方账号",
    "grok": "官方账号", "build": "官方账号", "openaidevs": "官方账号", "bot": "官方账号",
    "geminiapp": "官方账号", "huggingface": "官方账号", "googleaistudio": "官方账号",
    "yetone": "个人技术开发", "dotey": "个人技术开发",
    "op7418": "分享博主", "yupi996": "分享博主", "ruanyf": "分享博主", "geekbb": "分享博主",
    "vista8": "分享博主", "oran_ge": "分享博主", "gorden_sun": "分享博主", "lxfater": "分享博主",
}
ACCOUNT_GROUP = {}
for _g in GROUPS:
    _g["query"] = "(" + " OR ".join("from:" + a for a in _g["accounts"]) + ") -is:retweet -is:reply"
    assert len(_g["query"]) < 1024
    for _a in _g["accounts"]:
        ACCOUNT_GROUP[_a.lower()] = _g["group"]

POST_FIELDS = ["created_at", "public_metrics", "entities", "note_post", "article_title", "lang", "conversation_id"]
EXPANSIONS = ["author_id"]
USER_FIELDS = ["username", "name"]

X_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com", "pic.x.com", "pic.twitter.com"}
TCO_RE = re.compile(r"https?://t\.co/[A-Za-z0-9]+")


# ----------------------------------------------------------------------------- helpers
def now_dt():
    return datetime.now(timezone.utc)


def now_iso():
    return now_dt().strftime("%Y-%m-%dT%H:%M:%SZ")


def log(*a):
    print(*a, file=sys.stderr)


def normalize_url(url):
    """Identical to ai_radar.normalize_url (kept in sync; see selftest)."""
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
    return urllib.parse.urlunsplit((scheme, host, path, query, ""))


def snowflake_from_time(dt):
    ms = int(dt.timestamp() * 1000)
    return str((ms - 1288834974657) << 22)


def id_int(v):
    try:
        return int(str(v))
    except Exception:
        return 0


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except Exception as e:
        log("warn: cannot read %s: %s" % (path, e))
        return None


def write_json_atomic(path, obj, mode=0o600, indent=None):
    tmp = "%s.tmp-%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent)
        if indent:
            fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, path)


def acquire_lock(path, wait):
    fh = open(path, "a")
    deadline = time.time() + wait
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError:
            if time.time() >= deadline:
                fh.close()
                return None
            time.sleep(0.5)


def release_lock(fh):
    if fh is None:
        return
    try:
        fcntl.flock(fh, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        fh.close()
    except OSError:
        pass


def empty_state():
    return {"version": 1, "groups": {}, "seen_tweets": {}, "last_ingest": None}


def load_state():
    st = read_json(STATE_PATH, None)
    if st is None:  # unreadable -> keep a copy, start over (re-baseline)
        try:
            os.replace(STATE_PATH, STATE_PATH + ".corrupt-" + str(int(time.time())))
        except OSError:
            pass
        st = empty_state()
    if not isinstance(st, dict):
        st = empty_state()
    st.setdefault("groups", {})
    st.setdefault("seen_tweets", {})
    known = {g["group"] for g in GROUPS}
    st["groups"] = {k: v for k, v in st["groups"].items() if k in known}
    for g in GROUPS:
        st["groups"].setdefault(g["group"], {"since_id": None, "baselined_at": None})
    return st


# ----------------------------------------------------------------------------- parsing raw tool output
def iter_json_values(text):
    """Yield every top-level JSON object/array embedded in arbitrary text."""
    dec = json.JSONDecoder()
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "{[":
            try:
                val, end = dec.raw_decode(text, i)
                yield val
                i = end
                continue
            except ValueError:
                pass
        i += 1


def collect(val, results):
    """Find search-result objects ({"data":[tweets], "includes":..., "meta":...}) anywhere."""
    if isinstance(val, dict):
        d = val.get("data")
        if isinstance(d, list) and (not d or (isinstance(d[0], dict) and "id" in d[0])):
            results.append(val)
            return
        if "id" in val and ("text" in val or "note_tweet" in val) and "author_id" in val:
            results.append({"data": [val], "includes": {}})
            return
        for v in val.values():
            collect(v, results)
    elif isinstance(val, list):
        for v in val:
            collect(v, results)


def parse_results(text):
    results = []
    for val in iter_json_values(text):
        collect(val, results)
    return results


def username_of(tweet, users):
    u = users.get(str(tweet.get("author_id")))
    if u:
        return u
    m = re.match(r"https?://(?:www\.)?(?:x|twitter)\.com/([^/]+)/status/", str(tweet.get("url") or ""))
    return m.group(1) if m else ""


def tweet_urls(tweet):
    """(entity url list) from both the plain and the long-form (note_tweet) body."""
    out = []
    ents = []
    e = tweet.get("entities")
    if isinstance(e, dict):
        ents += e.get("urls") or []
    nt = tweet.get("note_tweet")
    if isinstance(nt, dict) and isinstance(nt.get("entities"), dict):
        ents += nt["entities"].get("urls") or []
    for u in ents:
        if not isinstance(u, dict):
            continue
        exp = u.get("unwound_url") or u.get("expanded_url") or ""
        out.append((u.get("url") or "", exp))
    return out


def full_text(tweet):
    nt = tweet.get("note_tweet")
    if isinstance(nt, dict) and isinstance(nt.get("text"), str) and nt["text"]:
        return nt["text"]
    t = tweet.get("text")
    return t if isinstance(t, str) else ""


def is_x_host(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower() in X_HOSTS
    except Exception:
        return False


def is_media_link(url, own_id):
    return bool(re.search(r"/status/\d+/(photo|video)/\d+", url)) and (not own_id or own_id in url)


def resolve_tco(url):
    """HEAD a t.co link without following redirects; return Location or ''."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0 (x_watch)"})
    try:
        opener.open(req, timeout=RESOLVE_TIMEOUT)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return e.headers.get("Location") or ""
    except Exception:
        pass
    return ""


def analyse_tweet(tweet, users, cache):
    """Return dict with text (t.co expanded), links (non-media), ext_links (non-x hosts)."""
    tid = str(tweet.get("id") or "")
    text = full_text(tweet)
    mapping = {}
    for short, exp in tweet_urls(tweet):
        if short and exp:
            mapping[short] = exp
    for short in TCO_RE.findall(text):
        if short not in mapping and cache.get(short):
            mapping[short] = cache[short]
    links, ext = [], []

    def repl(m):
        short = m.group(0)
        exp = mapping.get(short)
        if not exp:
            return short
        if is_media_link(exp, tid):
            return ""  # attached media: nothing to read
        return exp

    new_text = TCO_RE.sub(repl, text)
    new_text = re.sub(r"[ \t]+\n", "\n", new_text).strip()
    for exp in mapping.values():
        if is_media_link(exp, tid) or exp in links:
            continue
        links.append(exp)
        if not is_x_host(exp):
            ext.append(exp)
    return {"text": new_text, "links": links, "ext_links": ext}


def prefetch_tco(tweet_list):
    """Resolve t.co links that the entities did not expand (the search tool often omits entities)."""
    todo = []
    for t in tweet_list:
        mapped = {short for short, exp in tweet_urls(t) if exp}
        for short in TCO_RE.findall(full_text(t)):
            if short not in mapped and short not in todo:
                todo.append(short)
    todo = todo[:MAX_RESOLVE]
    cache = {}
    if todo:
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(max_workers=8) as ex:
            for short, loc in zip(todo, ex.map(resolve_tco, todo)):
                if loc:
                    cache[short] = loc
    return cache


# ----------------------------------------------------------------------------- subcommands
def cmd_plan(args):
    st = load_state()
    out = []
    for g in GROUPS:
        gs = st["groups"].get(g["group"], {})
        item = {
            "group": g["group"],
            "category": g["category"],
            "query": g["query"],
            "since_id": gs.get("since_id"),
            "max_results": MAX_RESULTS,
            "max_pages": MAX_PAGES,
        }
        if not gs.get("since_id"):
            item["baseline"] = True
            item["start_time"] = (now_dt() - timedelta(hours=PLAN_START_LOOKBACK_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(item)
    out_obj = {"groups": out,
               "post.fields": POST_FIELDS, "expansions": EXPANSIONS, "user.fields": USER_FIELDS,
               "note": "Pass exactly one of since_id / start_time. Page with next_token only while a page returns "
                       "%d posts; stop after %d pages per group." % (MAX_RESULTS, MAX_PAGES)}
    if args.groups_only:
        out_obj = out
    print(json.dumps(out_obj, ensure_ascii=False, indent=1))


def prune_map(m, ttl_days, cap=None):
    cutoff = (now_dt() - timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {k: v for k, v in m.items() if not (isinstance(v, str) and v < cutoff)}
    if cap and len(out) > cap:
        out = dict(sorted(out.items(), key=lambda kv: kv[1] or "")[-cap:])
    return out


def cmd_ingest(args):
    raw = sys.stdin.read() if args.file == "-" else None
    if raw is None:
        try:
            with open(args.file, encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
        except Exception as e:
            log("ingest: cannot read input: %s" % e)
            return
    results = parse_results(raw)
    if not results:
        log("ingest: no search results found in input; nothing changed")
        return

    xlock = acquire_lock(STATE_PATH + ".lock", 30)
    if xlock is None:
        log("ingest: x-watch.json.lock busy; nothing changed")
        return
    rlock = None
    try:
        st = load_state()
        stamp = now_iso()

        # radar seen_urls (under its lock)
        radar = None
        if not args.no_radar and os.path.exists(RADAR_STATE_PATH):
            rlock = acquire_lock(RADAR_STATE_PATH + ".lock", LOCK_WAIT)
            if rlock is None:
                log("ingest: ai-radar.json.lock busy for %ss; nothing changed, retry next run" % LOCK_WAIT)
                return
            radar = read_json(RADAR_STATE_PATH, None)
            if not isinstance(radar, dict):
                log("warn: ai-radar.json unreadable; cross-source dedupe skipped")
                radar = None
        seen_urls = {}
        if radar is not None:
            raw_seen = radar.get("seen_urls")
            if isinstance(raw_seen, dict):
                seen_urls = {str(k): v for k, v in raw_seen.items()}
            elif isinstance(raw_seen, list):
                seen_urls = {str(k): stamp for k in raw_seen}

        # collect tweets, newest first, de-duplicated by id
        tweets = {}
        for res in results:
            users = {}
            inc = res.get("includes") if isinstance(res.get("includes"), dict) else {}
            for u in inc.get("users") or []:
                if isinstance(u, dict) and u.get("id") and u.get("username"):
                    users[str(u["id"])] = u["username"]
            for t in res.get("data") or []:
                if not isinstance(t, dict) or not t.get("id"):
                    continue
                tid = str(t["id"])
                uname = username_of(t, users)
                if tid not in tweets:
                    tweets[tid] = (t, uname)

        by_group = {g["group"]: [] for g in GROUPS}
        unknown = 0
        for tid, (t, uname) in tweets.items():
            grp = ACCOUNT_GROUP.get((uname or "").lower())
            if not grp:
                unknown += 1
                continue
            by_group[grp].append((t, uname))

        seen_tweets = st["seen_tweets"]
        cache = prefetch_tco([t for grp_items in by_group.values() for t, _u in grp_items
                              if str(t.get("id")) not in seen_tweets])
        candidates = []
        stats = {"tweets": len(tweets), "unknown_author": unknown, "seen_dup": 0, "link_dup": 0,
                 "baseline_groups": [], "new": 0}

        for g in GROUPS:
            name = g["group"]
            gs = st["groups"][name]
            items = sorted(by_group[name], key=lambda p: id_int(p[0].get("id")), reverse=True)
            newest = str(items[0][0]["id"]) if items else None
            baseline = not gs.get("since_id")
            for t, uname in items:
                tid = str(t["id"])
                turl = "https://x.com/%s/status/%s" % (uname, tid)
                already = tid in seen_tweets
                info = analyse_tweet(t, {}, cache)
                own_n = normalize_url(turl)
                if baseline:
                    seen_tweets[tid] = stamp
                    for l in info["ext_links"]:
                        seen_urls.setdefault(normalize_url(l), stamp)
                    seen_urls.setdefault(own_n, stamp)
                    continue
                if already:
                    stats["seen_dup"] += 1
                    continue
                seen_tweets[tid] = stamp
                dup = [l for l in info["ext_links"] if normalize_url(l) in seen_urls]
                for l in info["ext_links"]:
                    seen_urls.setdefault(normalize_url(l), stamp)
                seen_urls.setdefault(own_n, stamp)
                if dup:
                    stats["link_dup"] += 1
                    if args.verbose:
                        log("drop (link already seen) %s -> %s" % (turl, dup[0]))
                    continue
                m = t.get("public_metrics") if isinstance(t.get("public_metrics"), dict) else {}
                candidates.append({
                    "id": tid,
                    "url": turl,
                    "author": uname,
                    "category": ACCOUNT_CATEGORY.get(uname.lower(), g["category"]),
                    "group": name,
                    "created_at": t.get("created_at"),
                    "text": info["text"],
                    "links": info["links"],
                    "lang": t.get("lang"),
                    "metrics": {"likes": m.get("like_count"), "reposts": m.get("retweet_count"),
                                "replies": m.get("reply_count"), "quotes": m.get("quote_count"),
                                "bookmarks": m.get("bookmark_count"), "views": m.get("impression_count")},
                })
            # since_id never moves backwards
            old = gs.get("since_id")
            if baseline:
                snow = snowflake_from_time(now_dt() - timedelta(seconds=BASELINE_LOOKBACK_SEC))
                gs["since_id"] = newest if newest else snow
                gs["baselined_at"] = stamp
                stats["baseline_groups"].append(name)
            elif newest and id_int(newest) > id_int(old):
                gs["since_id"] = newest
            gs["last_ingest"] = stamp

        candidates.sort(key=lambda c: id_int(c["id"]))
        stats["new"] = len(candidates)

        st["seen_tweets"] = prune_map(seen_tweets, SEEN_TWEET_TTL_DAYS)
        st["last_ingest"] = stamp
        if args.dry_run:
            log("dry-run: state not written")
        else:
            write_json_atomic(STATE_PATH, st)  # x-watch first: a crash in between only risks a radar re-push
            if radar is not None:
                radar["seen_urls"] = prune_map(seen_urls, SEEN_URL_TTL_DAYS, SEEN_URL_MAX)
                write_json_atomic(RADAR_STATE_PATH, radar, indent=1)  # same layout as ai_radar.py
        log("ingest: " + json.dumps(stats, ensure_ascii=False))
        if candidates:
            print(json.dumps(candidates, ensure_ascii=False, indent=1 if args.pretty else None,
                             separators=None if args.pretty else (",", ":")))
    finally:
        release_lock(rlock)
        release_lock(xlock)


def cmd_status(args):
    st = load_state()
    print(json.dumps({"groups": st["groups"], "seen_tweets": len(st["seen_tweets"]),
                      "last_ingest": st.get("last_ingest")}, ensure_ascii=False, indent=1))


def cmd_selftest(args):
    sys.path.insert(0, HERE)
    ok = True
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("ai_radar_mod", os.path.join(HERE, "ai_radar.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for u in ["http://Example.com/a/?utm_source=x&ref=y&b=1#frag", "https://x.com/a/status/1/", "", "https://a.b/"]:
            if mod.normalize_url(u) != normalize_url(u):
                ok = False
                print("MISMATCH", u)
    except Exception as e:
        print("could not import ai_radar:", e)
        ok = False
    print("selftest", "ok" if ok else "FAILED")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan")
    p.add_argument("--groups-only", action="store_true", help="print just the group list")
    p = sub.add_parser("ingest")
    p.add_argument("file", help="raw tool results (any text containing the JSON results), or - for stdin")
    p.add_argument("--dry-run", action="store_true", help="do not write any state")
    p.add_argument("--no-radar", action="store_true", help="skip ai-radar.json seen_urls integration")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--pretty", action="store_true")
    sub.add_parser("status")
    sub.add_parser("selftest")
    args = ap.parse_args()
    try:
        if args.cmd == "plan":
            cmd_plan(args)
        elif args.cmd == "ingest":
            cmd_ingest(args)
        elif args.cmd == "status":
            cmd_status(args)
        elif args.cmd == "selftest":
            cmd_selftest(args)
        else:
            ap.print_help()
    except Exception as e:  # never crash the routine
        import traceback
        traceback.print_exc()
        log("x_watch error: %s" % e)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
