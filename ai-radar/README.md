# AI 动态雷达

本目录存放 AI 动态雷达的检测脚本、提示词、需求说明和数据源清单。运行时的状态文件、锁和备份不入库。

生产目录：`/home/box/monitor-state/`

## 本目录文件

| 文件 | 说明 |
| --- | --- |
| `ai_radar.py` | 每小时检测脚本（订阅源 / 页面 / AIHOT / HN），不调用模型 |
| `x_watch.py` | X 博主监控的状态与去重辅助脚本（`plan` / `ingest`），不调用模型 |
| `SOURCES.md` | 全部数据源清单，含 35 个 X 账号与 5 组查询 |
| `REQUIREMENTS.md` | 用户需求与筛选、推送规则 |
| `ROUTINE_PROMPT.md` | 两个 routine 的完整提示词（每小时 `ai`，每 2 小时 `x`） |
| `X_ROUTINE_PROMPT.md` | 第二个 routine（X 博主）的提示词原文，便于单独查阅 |
| `README.md` | 本说明 |
| `.gitignore` | 忽略 `*.json` 状态文件、锁和 `*.bak*` 备份 |

## 检测脚本 `ai_radar.py`

确定性改动检测脚本（**不调用任何 LLM**）。拉取配置中的全部关注源，与状态文件 `ai-radar.json` 比对，**只把新增条目以 JSON 数组打印到 stdout**；没有新增时 stdout 为空。随后更新状态文件。

生产路径：`/home/box/monitor-state/ai_radar.py`  
默认状态文件：`/home/box/monitor-state/ai-radar.json`（本仓库不收录，含已见 id，勿提交）

## 如何运行

需要 Python 3 标准库即可，无第三方依赖。

```bash
python3 ai_radar.py
python3 ai_radar.py --state /path/to/ai-radar.json
python3 ai_radar.py --dry-run          # 比对但不写状态
python3 ai_radar.py --verbose          # 每个源的诊断信息打到 stderr
```

退出码恒为 `0`（包括某源失败时；获取锁失败时也是 0）。stdout 有内容才表示有新条目要推送。脚本在写完状态并 flush stdout 后以 `os._exit` 结束，避免挂起的抓取线程拖住进程。

## 参数

| 参数 | 说明 |
| --- | --- |
| `--state PATH` | 状态文件路径，默认脚本同目录下的 `ai-radar.json`。锁文件为 `PATH.lock` |
| `--dry-run` | 不写状态文件 |
| `--verbose` | 每个源的耗时、条目数、是否基线、是否在推送窗口等信息输出到 stderr |

其它行为：整次抓取阶段限时约 70 秒；单源超时 15 秒；每源每次最多输出 20 条（超出部分仍会记入已见）；连续失败恰好 3 次时输出一条 `type: source_failing`（源恢复后重新计数）。`github:openai/codex` 若环境变量里有 `GITHUB_TOKEN`，会带 `Authorization: Bearer` 访问 GitHub API，否则保持匿名。

## 推送窗口与 pending 队列

检测每小时 24 小时都跑。真正往 stdout 输出（交给模型推送）只在 **06:30–22:30 Asia/Shanghai**（含两端）。时区用 `zoneinfo.ZoneInfo("Asia/Shanghai")` 显式计算，不依赖机器本地时区。

- 窗口外：照常检测、去重，把新条目追加到状态里的 `pending`（按 `id` 和规范化 URL 去重），**stdout 为空**。
- 窗口内：输出 = `pending` + 本轮新条目（去重后），然后清空 `pending`。
- `pending` 最多保留 50 条完整条目。超出时留下看起来更重要的 50 条（优先 `release` / `model` / `news` / `aihot` / `aihot_hot` / `source_failing`，再是 `telegram` / `blog`，最后才是 `innovation` / `hn` / `commit`；同档看发布时间新的优先），其余收成一条 `type: pending_overflow`，里面是精简的 `{title, url, source, type}` 列表，方便模型写一句摘要。
- `source_failing` 也会进入队列。AIHOT 日报只在 09:00 之后、且已在推送窗口内才生成。
- 条目在进入 `pending` 时就把规范化 URL 记入 `seen_urls`，所以 09:00 的日报不会再列入已经排队或已经推送过的原文。

## 输出格式

有新增时，stdout 为一组 JSON 对象数组，公共字段如下：

- `source`：源名称
- `type`：`release` \| `commit` \| `telegram` \| `blog` \| `news` \| `model` \| `innovation` \| `source_failing` \| `aihot` \| `aihot_hot` \| `aihot_daily` \| `hn` \| `pending_overflow`
- `title`、`url`、`published`、`id`
- 厂商新闻类条目可能带 `model_hint`（标题/URL 是否像新模型发布）

各类额外字段：

- `aihot`：`source=aihot:selected`，另有 `aihot_url`、`category`，以及 API 提供时的 `summary`
- `aihot_hot`：`source=aihot:hot`，另有 `rank`、`aihot_url`
- `aihot_daily`：`source=aihot:daily`，另有 `date`、`aihot_url`、`entries`（每项 `title`、`url`（原文）、`category`、可选 `summary`；已见原文会被去掉）
- `hn`：`source` 为 `hn:top` 或 `hn:keywords`，另有 `hn_url`、`points`、`num_comments`；`id` 是 Algolia `objectID`
- `pending_overflow`：`items` 为精简条目列表

没有新增时（或在推送窗口外）：**不打印任何内容**（包括空数组也不打印）。

## 跨源去重与已见记录

全局 `seen_urls` 保存规范化后的原文 URL：主机名小写、统一为 https、去掉 `utm_*` / `ref` / fragment / 末尾斜杠。任一目的源发出或进入 pending 的条目都会写入；AIHOT / HN 条目若原文 URL 已见则丢弃（例如 HN 指向已经报过的 Release 页）。

每个源的 `seen` 以及 `seen_urls` 都带首次见到的时间，180 天后过期；但**本轮抓到的 id 一定保留**，不会因为截断而把 sitemap 里还在的旧条目再推一次。上限 20000。旧状态文件里的列表形式会在运行时迁移；若 id 本身就是 URL，会回填进 `seen_urls`。

## 状态文件格式（`ai-radar.json`）

```json
{
  "version": 1,
  "sources": {
    "<source name>": {
      "seen": {"id": "2026-12-06T08:06:05Z"},
      "baselined": true,
      "fail": 0,
      "failing_reported": false,
      "last_ok": "2026-12-06T08:06:05Z"
    }
  },
  "seen_urls": {"https://example.com/post": "2026-12-06T08:06:05Z"},
  "pending": [],
  "aihot": {
    "cursor": "<opaque>",
    "selected_ids": ["…"],
    "seen_hot_ids": ["…"],
    "last_daily_date": "2026-12-06",
    "snapshot_at": "2026-12-06T12:53:41Z"
  },
  "last_run": "2026-12-06T08:06:05Z",
  "last_run_seconds": 11.5
}
```

某个源第一次出现（或整次脚本的首次运行）只记录 id、不输出，作为基线，避免把历史一次性推给用户。AIHOT 精选第一次会拉完整 snapshot 保存 cursor，只记已见、不推送；cursor 失效（HTTP 409 `snapshot_required`）时重新 snapshot，同样只记已见。

## 每小时 routine 如何使用

全天 24 小时、每小时触发一次。每次**先只跑本脚本**（不调用模型）：

1. 脚本对比订阅源 / 页面列表 / AIHOT / HN 与 `ai-radar.json`。
2. **stdout 为空 → 立刻结束**：不读网页、不花模型 token、不发消息。（窗口外即使有新条目也是空的，新条目已写入 `pending`。）
3. 只有出现新增条目时，才由模型阅读这些条目的原文，按分类分层写成简短中文简讯并推送给用户。

## 辅助脚本 `x_watch.py`

X 博主监控的状态与去重辅助脚本（**不调用任何 LLM**）。X 的读取只能由 routine 通过内置 x 工具（`search_posts_all`）完成，本脚本调不了 X 接口。它只负责给出查询计划、更新 `since_id`、按推文 ID 和外链去重，并把新候选以 JSON 数组打印到 stdout；没有新候选、第一次建基线、或出错时 stdout 为空。随后更新状态文件。

生产路径：`/home/box/monitor-state/x_watch.py`  
默认状态文件：`/home/box/monitor-state/x-watch.json`（本仓库不收录，含各组 `since_id` 和已见推文 id，勿提交）  
跨源去重还会在持有 `ai-radar.json.lock` 的情况下读写 `ai-radar.json` 的 `seen_urls`（规范化规则与 `ai_radar.py` 保持一致）。除了对尚未展开的 `t.co` 链接做不跟随重定向的 HEAD 以外，不访问网络。纯 Python 标准库，无第三方依赖。

```bash
python3 x_watch.py plan
python3 x_watch.py ingest /tmp/x-watch-raw.txt
python3 x_watch.py ingest -            # 从 stdin 读原始结果
python3 x_watch.py ingest FILE --dry-run
python3 x_watch.py status
python3 x_watch.py selftest            # 核对与 ai_radar.py 的 URL 规范化是否一致
```

退出码恒为 `0`（包括出错时；问题打到 stderr）。脚本在 flush 之后以 `os._exit` 结束。可用环境变量 `X_WATCH_STATE`、`X_WATCH_RADAR_STATE` 覆盖默认状态路径。

### 子命令

| 命令 | 说明 |
| --- | --- |
| `plan` | 向 stdout 打印 4 个查询组的 JSON 列表。每组含 `group`、`query`、`since_id`（尚未建基线时为 `null`，改给 `start_time`）、`max_results`（25）、`max_pages`（3），以及应传入的 `post.fields`、`expansions`、`user.fields`。`since_id` 与 `start_time` 二选一。 |
| `ingest <file|->` | 读取 routine 把各组、各页原始返回原样追加保存的临时文件（或 stdin），更新每组 `since_id`，按推文 ID 去重（保留 30 天），再按外链与 `ai-radar.json` 的 `seen_urls` 跨源去重，并把新推文及外链记入全局去重表。stdout 为新候选推文的 JSON 数组（`id`、`url`、`author`、`category`、`created_at`、完整 `text`、`links`、`metrics`）；没有新候选时不打印（或为空）。`--dry-run` 不写状态；`--no-radar` 跳过与 `ai-radar.json` 的集成。 |
| `status` | 打印各组 `since_id`、已见推文数量和上次 ingest 时间。 |
| `selftest` | 抽查 `normalize_url` 是否与 `ai_radar.py` 一致。 |

查询按类别合成 4 组（`deals`、`bigtech`、`official`、`community`），形如 `(from:a OR from:b …) -is:retweet -is:reply`。排除转推和回复（对话噪音大；自己串推的首条不是回复，会保留）。一页正好 25 条才翻页，每组最多 3 页。长推文全文取 `note_tweet.text`。

## 每 2 小时的 X routine 如何使用

新建 routine「AI 动态雷达 · X 博主每 2 小时检查」，北京时间 **07:05、09:05、…、21:05**，每天 8 次，允许前后浮动 15 分钟。只在推送窗口内检查；夜里的推文靠 `since_id` 在早上 07:05 那次补上，因此 X 这条线不需要待推队列。代价是 21:05 到 22:30 之间发出的羊毛，要等到第二天早上才推。

每次运行：

1. 先跑 `python3 x_watch.py plan`，拿到 5 组查询。
2. 依次（不要并发）对每组调用 `search_posts_all`；满 25 条再翻页，每组最多 3 页。
3. 把原始返回追加到临时文件，再跑 `python3 x_watch.py ingest <临时文件>`，用完删除临时文件。
4. **stdout 为空 → 立刻结束**：不读网页、不花模型 token、不发消息。
5. 只有出现候选时，才由模型按需求筛选：不推日常、牢骚、无关推文和广告，只推高质量、对用户有用或他可能感兴趣的内容。薅羊毛单独标出并单独成一条消息。

它和每小时的雷达共用 `ai-radar.json` 里的全局链接去重。一条推文的外链如果雷达已经推过，就不会再推；反过来也一样。

额度：X 读取为每用户每分钟 30 次、每天 1000 次（所有 bot 共用，北京时间 08:00 重置）。常规每天约 40–56 次（8 次 × 5 组，加上 cnshare 等组偶尔翻页），最坏约 120 次。

账号、分组和查询原文见 `SOURCES.md` 的「X（Twitter）博主监控」一节；完整提示词见 `X_ROUTINE_PROMPT.md`（也收录在 `ROUTINE_PROMPT.md` 后半部分）。

## 关注源与地址

共 43 个原有源，外加 AIHOT 3 个逻辑源（`aihot:selected`、`aihot:hot`、`aihot:daily`）和 HN 2 个逻辑源（`hn:top`、`hn:keywords`）。GitHub 仓库默认走 Atom：`https://github.com/<owner>/<repo>/releases.atom`（个别改为 `tags.atom`、`commits/<branch>.atom` 或 GitHub API）。

### Telegram

- `telegram:SurgeTestFlightFeed` — https://t.me/s/SurgeTestFlightFeed

### 关注仓库与编码 Agent

- `github:langchain-ai/langgraph` — https://github.com/langchain-ai/langgraph/releases.atom
- `github:langgenius/dify` — https://github.com/langgenius/dify/releases.atom
- `github:pydantic/pydantic-ai` — https://github.com/pydantic/pydantic-ai/releases.atom
- `github:pydantic/pydantic-ai-harness` — https://github.com/pydantic/pydantic-ai-harness/releases.atom
- `github:langfuse/langfuse` — https://github.com/langfuse/langfuse/releases.atom
- `github:bytedance/deer-flow` — https://github.com/bytedance/deer-flow/releases.atom
- `github:earendil-works/pi` — https://github.com/earendil-works/pi/releases.atom
- `github:ApodexAI/FrontierAgent:releases` — https://github.com/ApodexAI/FrontierAgent/releases.atom（仓库尚无 release 时允许空结果）
- `github:ApodexAI/FrontierAgent:tags` — https://github.com/ApodexAI/FrontierAgent/tags.atom（允许空结果）
- `github:ApodexAI/FrontierAgent:commits` — https://github.com/ApodexAI/FrontierAgent/commits/main.atom
- `github:anthropics/claude-code` — https://github.com/anthropics/claude-code/releases.atom
- `github:openai/codex` — GitHub API 稳定版 release（`https://api.github.com/repos/openai/codex/releases`）；不用 Atom，因为该仓库大约每 2 小时就有 alpha，订阅源前 10 条常全是 alpha
- `github:anomalyco/opencode` — https://github.com/anomalyco/opencode/releases.atom（跳过 `vscode-v*` / sdk 等非 `vX.Y.Z` 标签；`sst/opencode` 会跳转到此仓库）

### 博客与新模型 / 厂商新闻

- `blog:claude.dev` — https://claude.dev/rss.xml
- `models:anthropic-news` — https://www.anthropic.com/sitemap.xml（过滤 `/news/`、`/research/`、`/claude-`）
- `models:openai-news` — https://openai.com/news/rss.xml
- `models:google-deepmind` — https://deepmind.google/blog/rss.xml
- `models:google-gemini-blog` — https://blog.google/products/gemini/rss/
- `models:google-ai-blog` — https://blog.google/technology/ai/rss/
- `models:xai-news` — https://x.ai/news
- `models:meta-research-blog(Muse)` — https://research.meta.ai/sitemap.xml（`/blog/` 文章）
- `models:meta-ai-blog(Muse)` — https://ai.meta.com/blog/
- `models:hf-facebook(Muse)` — Hugging Face author `facebook`（标题匹配 muse/llama；允许空结果）
- `models:hf-meta-llama` — Hugging Face author `meta-llama`（https://huggingface.co/api/models?author=meta-llama）
- `models:hf-Qwen` — Hugging Face author `Qwen`
- `models:hf-deepseek-ai` — Hugging Face author `deepseek-ai`
- `models:hf-zai-org(GLM)` — Hugging Face author `zai-org`
- `models:hf-moonshotai(Kimi)` — Hugging Face author `moonshotai`
- `models:deepseek-api-news` — https://api-docs.deepseek.com/sitemap.xml（`/news/`）
- `models:deepseek-api-changelog` — https://api-docs.deepseek.com/updates/
- `models:zai-glm-release-notes` — https://docs.z.ai/release-notes/new-released.md
- `models:kimi-blog` — https://www.kimi.com/blog

### 技术革新（固定工程博客）

- `innovation:anthropic-engineering` — https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml（非官方镜像；Anthropic 工程博客无官方 feed）
- `innovation:openai-engineering` — https://openai.com/news/engineering/rss.xml
- `innovation:langchain-blog` — https://www.langchain.com/blog/rss.xml
- `innovation:pydantic-blog` — https://pydantic.dev/feed.xml
- `innovation:huggingface-blog` — https://huggingface.co/blog/feed.xml
- `innovation:simonwillison` — https://simonwillison.net/atom/everything/
- `innovation:latent-space` — https://www.latent.space/feed
- `innovation:philschmid` — https://www.philschmid.de/rss
- `innovation:eugeneyan` — https://eugeneyan.com/rss/
- `innovation:lilianweng` — https://lilianweng.github.io/index.xml

### AIHOT（https://aihot.news，匿名只读 REST）

同一 IP 每小时合计最多 150 次请求，须发送 `Accept-Encoding: gzip`。正常每小时 2 次调用（`/api/v1/selected/changes` + `/api/v1/hot-topics`）；每天 09:00 Asia/Shanghai 之后的第一次运行再加 1 次 `/api/v1/dailies/latest`（若当日日报尚未出刊则后续运行重试）。首次或 cursor 失效时会分页拉取 `/api/v1/selected/snapshot`（可能多页，不属于常规小时预算）。

- `aihot:selected` — 先 snapshot 拿 cursor，之后用 `/api/v1/selected/changes` 增量。只输出分类为 `ai-models`、`ai-products`、`industry`、`tip` 的**新增**（upsert 且 id 未见过）；忽略修改和撤选；不接入 `paper`、`opinion` 和额度重置。原文链接优先 `links.original`。
- `aihot:hot` — `/api/v1/hot-topics` 当前 Top 10，按故事 id 和原文 URL 去重后输出未见过的条目。
- `aihot:daily` — 每天 09:00 后取最新日报；若期次日期不是当天则本轮不标记完成、稍后重试。同一期不重复输出。条目里已在 `seen_urls` 出现的原文会被去掉。

### Hacker News（Algolia）

时间窗约 6 小时。阈值是脚本顶部的常量：`HN_TOP_POINTS=300`，`HN_KEYWORD_POINTS=150`。

- `hn:top` — `search_by_date`，无关键词，`points > 300`
- `hn:keywords` — 同一时间窗、`points > 150`，再在标题/URL 里匹配 agent、LLM、Claude、GPT、Gemini、Qwen、DeepSeek、GLM、Kimi、MCP、Pydantic、LangGraph、Codex、Grok（该 API 的 `query` 对 OR 支持不可靠，改为拉分窗口后在本地过滤）。与 `hn:top` 以及全局 `seen_urls` 去重。每轮 HN 请求不超过 2 次。

### X（Twitter）博主

35 个账号、5 组查询（deals、bigtech、official、design、cnshare），不由 `ai_radar.py` 拉取，而由每 2 小时的 X routine 通过内置 x 工具查询，再交给 `x_watch.py` 做状态与去重。清单、查询方法和用途见 `SOURCES.md` 的「X（Twitter）博主监控」一节。
