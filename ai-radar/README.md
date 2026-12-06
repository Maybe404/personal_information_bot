# AI Radar 检测脚本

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
