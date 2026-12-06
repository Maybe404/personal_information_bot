# AI 动态雷达 · 数据源清单

检测脚本：`/home/box/monitor-state/ai_radar.py`（纯标准库 Python，不调用模型）。状态：`/home/box/monitor-state/ai-radar.json`。
每小时整点（北京时间，约 :04 触发）运行；推送窗口北京时间 06:30–22:30，窗口外新条目进 `pending` 队列，早上第一次运行一起推。
全部源按规范化原文链接做跨源去重（`seen_urls`，保留 180 天，上限 20000）。

| 名称 | 类型 | URL | 用途 |
|---|---|---|---|
| telegram:SurgeTestFlightFeed | Telegram 网页预览 | https://t.me/s/SurgeTestFlightFeed | Surge TestFlight 更新 |
| github:langchain-ai/langgraph | GitHub releases.atom | https://github.com/langchain-ai/langgraph/releases.atom | 关注仓库发布 |
| github:langgenius/dify | GitHub releases.atom | https://github.com/langgenius/dify/releases.atom | 关注仓库发布 |
| github:pydantic/pydantic-ai | GitHub releases.atom | https://github.com/pydantic/pydantic-ai/releases.atom | 关注仓库发布（主力框架） |
| github:pydantic/pydantic-ai-harness | GitHub releases.atom | https://github.com/pydantic/pydantic-ai-harness/releases.atom | 关注仓库发布（主力框架） |
| github:langfuse/langfuse | GitHub releases.atom | https://github.com/langfuse/langfuse/releases.atom | 关注仓库发布 |
| github:bytedance/deer-flow | GitHub releases.atom | https://github.com/bytedance/deer-flow/releases.atom | 关注仓库发布 |
| github:earendil-works/pi | GitHub releases.atom | https://github.com/earendil-works/pi/releases.atom | 关注仓库发布 |
| github:ApodexAI/FrontierAgent:releases | GitHub releases.atom | https://github.com/ApodexAI/FrontierAgent/releases.atom | 关注仓库发布（目前为空，允许为空） |
| github:ApodexAI/FrontierAgent:tags | GitHub tags.atom | https://github.com/ApodexAI/FrontierAgent/tags.atom | 关注仓库打 tag（目前为空） |
| github:ApodexAI/FrontierAgent:commits | GitHub commits.atom | https://github.com/ApodexAI/FrontierAgent/commits/main.atom | FrontierAgent 实质提交 |
| github:anthropics/claude-code | GitHub releases.atom | https://github.com/anthropics/claude-code/releases.atom | Claude Code 更新 |
| github:openai/codex | GitHub REST API（仅稳定版，可选 GITHUB_TOKEN） | https://api.github.com/repos/openai/codex/releases | Codex 更新 |
| github:anomalyco/opencode | GitHub releases.atom（只取 vX.Y.Z） | https://github.com/anomalyco/opencode/releases.atom | OpenCode 更新（sst/opencode 已迁到这里） |
| blog:claude.dev | RSS | https://claude.dev/rss.xml | claude.dev 新文章 |
| models:anthropic-news | sitemap | https://www.anthropic.com/sitemap.xml | Claude 新模型、Anthropic 新闻/研究 |
| models:openai-news | RSS | https://openai.com/news/rss.xml | GPT 新模型、OpenAI 产品/API |
| models:google-deepmind | RSS | https://deepmind.google/blog/rss.xml | Gemini 新模型 |
| models:google-gemini-blog | RSS | https://blog.google/products/gemini/rss/ | Gemini 产品/API |
| models:google-ai-blog | RSS | https://blog.google/technology/ai/rss/ | Google AI 动态 |
| models:xai-news | 页面链接抓取 | https://x.ai/news | Grok 新模型 |
| models:meta-research-blog(Muse) | sitemap | https://research.meta.ai/sitemap.xml | Meta Muse 等模型 |
| models:meta-ai-blog(Muse) | 页面链接抓取 | https://ai.meta.com/blog/ | Meta Muse 等模型 |
| models:hf-facebook(Muse) | Hugging Face API（过滤 muse/llama） | https://huggingface.co/api/models?author=facebook | Meta 开源权重（允许为空） |
| models:hf-meta-llama | Hugging Face API | https://huggingface.co/api/models?author=meta-llama | Llama 开源权重 |
| models:hf-Qwen | Hugging Face API | https://huggingface.co/api/models?author=Qwen | Qwen 新模型（官方博客为 JS 渲染，只走 HF） |
| models:hf-deepseek-ai | Hugging Face API | https://huggingface.co/api/models?author=deepseek-ai | DeepSeek 新模型 |
| models:hf-zai-org(GLM) | Hugging Face API | https://huggingface.co/api/models?author=zai-org | GLM 新模型 |
| models:hf-moonshotai(Kimi) | Hugging Face API | https://huggingface.co/api/models?author=moonshotai | Kimi 新模型 |
| models:deepseek-api-news | sitemap | https://api-docs.deepseek.com/sitemap.xml | DeepSeek 发布新闻 |
| models:deepseek-api-changelog | 页面解析 | https://api-docs.deepseek.com/updates/ | DeepSeek API 变更 |
| models:zai-glm-release-notes | Markdown 解析 | https://docs.z.ai/release-notes/new-released.md | GLM 发布说明 |
| models:kimi-blog | 页面链接抓取 | https://www.kimi.com/blog | Kimi 新模型（2026-12 起读不到，疑似改版） |
| innovation:anthropic-engineering | RSS（第三方镜像 Olshansk/rss-feeds） | https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml | Agent/Harness 工程实践（镜像停更不会报错） |
| innovation:openai-engineering | RSS | https://openai.com/news/engineering/rss.xml | 工程实践 |
| innovation:langchain-blog | RSS | https://www.langchain.com/blog/rss.xml | Agent 工程 |
| innovation:pydantic-blog | RSS | https://pydantic.dev/feed.xml | Pydantic AI 生态 |
| innovation:huggingface-blog | RSS | https://huggingface.co/blog/feed.xml | 开源模型与工具 |
| innovation:simonwillison | Atom | https://simonwillison.net/atom/everything/ | LLM 应用开发 |
| innovation:latent-space | RSS | https://www.latent.space/feed | AINews 汇总、访谈 |
| innovation:philschmid | RSS | https://www.philschmid.de/rss | Agent/LLM 工程 |
| innovation:eugeneyan | RSS | https://eugeneyan.com/rss/ | LLM 应用设计 |
| innovation:lilianweng | RSS | https://lilianweng.github.io/index.xml | Agent/模型研究综述 |
| aihot:selected | AIHOT REST（snapshot + changes 游标增量） | https://aihot.news/api/v1/selected/changes | AIHOT 精选：ai-models / ai-products / industry / tip |
| aihot:hot | AIHOT REST | https://aihot.news/api/v1/hot-topics | AIHOT 热榜 Top10 新事件 |
| aihot:daily | AIHOT REST（北京时间 09:00 后每天一次） | https://aihot.news/api/v1/dailies/latest | 每日摘要（只列未推过的 5–8 条） |
| hn:top | HN Algolia API | https://hn.algolia.com/api/v1/search_by_date（6 小时内 points>300） | 突发大事兜底（无关键词） |
| hn:keywords | HN Algolia API + 本地关键词过滤 | https://hn.algolia.com/api/v1/search_by_date（6 小时内 points>150） | agent/LLM/Qwen/DeepSeek 等相关讨论 |

不接入：AIHOT 的 paper、opinion、额度重置。


## X（Twitter）博主监控

由第二个 routine `x`（北京时间 07:05、09:05 … 21:05，每 2 小时，每天 8 次）驱动：routine 自己用内置 x 工具（`search_posts_all`）查询，辅助脚本 `/home/box/monitor-state/x_watch.py`（纯标准库，状态 `x-watch.json`，锁 `x-watch.json.lock`）负责 `plan`（给出查询组和 since_id）和 `ingest`（更新 since_id、推文 ID 去重 30 天、按外链与 `ai-radar.json` 的 `seen_urls` 跨源去重并把新推文及外链记进去）。夜间推文靠 since_id 在 07:05 补上，不需要待推队列。
额度：30 次/分钟、1000 次/天（所有 bot 共用，北京时间 08:00 重置）；预计每天约 40–56 次，上限约 120 次。

查询方法：按类别合并成 5 组（deals、bigtech、official、design、cnshare），每组形如 `(from:a OR from:b …) -is:retweet -is:reply`，`max_results=25`，带 `since_id`，满 25 条翻页（每组最多 3 页）；长推文全文在 `note_tweet.text`。排除转推（别人的内容）和回复（对话而非发布；自己串推的首条仍然保留）。

| 查询组 | 成员 | 查询 |
|---|---|---|
| deals（薅羊毛） | yedabinbinah | `(from:yedabinbinah) -is:retweet -is:reply` |
| bigtech（大厂技术博主） | _mohansolo, skirano, _philschmid, addyosmani, bcherny, trq212, thsottiaux, hwchase17, steipete | `(from:_mohansolo OR from:skirano OR from:_philschmid OR from:addyosmani OR from:bcherny OR from:trq212 OR from:thsottiaux OR from:hwchase17 OR from:steipete) -is:retweet -is:reply` |
| official（官方账号） | ClaudeDevs, pidotdev, AnthropicAI, linear, grok, build, OpenAIDevs, bot, GeminiApp, huggingface, GoogleAIStudio | `(from:ClaudeDevs OR from:pidotdev OR from:AnthropicAI OR from:linear OR from:grok OR from:build OR from:OpenAIDevs OR from:bot OR from:GeminiApp OR from:huggingface OR from:GoogleAIStudio) -is:retweet -is:reply` |
| design（UI 设计） | Kubai087, ianneo_ai, raunofreiberg, emilkowalski | `(from:Kubai087 OR from:ianneo_ai OR from:raunofreiberg OR from:emilkowalski) -is:retweet -is:reply` |
| cnshare（个人技术开发 / 分享博主） | yetone, dotey, op7418, yupi996, ruanyf, geekbb, vista8, oran_ge, Gorden_Sun, lxfater | `(from:yetone OR from:dotey OR from:op7418 OR from:yupi996 OR from:ruanyf OR from:geekbb OR from:vista8 OR from:oran_ge OR from:Gorden_Sun OR from:lxfater) -is:retweet -is:reply` |

| 账号 | 类别 | URL | 用途 |
|---|---|---|---|
| @yedabinbinah | 薅羊毛 | https://x.com/yedabinbinah | 羊毛/免费额度，时效性强，当天有好的就推，单独一条消息 |
| @_mohansolo | 大厂技术博主 | https://x.com/_mohansolo | Antigravity / Google 相关动态 |
| @skirano | 大厂技术博主 | https://x.com/skirano | AI 产品与实践 |
| @_philschmid | 大厂技术博主 | https://x.com/_philschmid | Gemini / Agent 工程 |
| @addyosmani | 大厂技术博主 | https://x.com/addyosmani | AI 辅助工程实践 |
| @bcherny | 大厂技术博主 | https://x.com/bcherny | Claude Code 动态 |
| @trq212 | 大厂技术博主 | https://x.com/trq212 | Claude Code / Agent 实践 |
| @thsottiaux | 大厂技术博主 | https://x.com/thsottiaux | Codex 动态 |
| @hwchase17 | 大厂技术博主 | https://x.com/hwchase17 | LangChain / LangGraph |
| @steipete | 大厂技术博主 | https://x.com/steipete | OpenClaw |
| @Kubai087 | UI 设计 | https://x.com/Kubai087 | UI 设计与 AI 设计工具 |
| @ianneo_ai | UI 设计 | https://x.com/ianneo_ai | AI 辅助 UI 设计案例与技巧 |
| @raunofreiberg | UI 设计 | https://x.com/raunofreiberg | UI 设计 |
| @emilkowalski | UI 设计 | https://x.com/emilkowalski | UI 设计 |
| @ClaudeDevs | 官方账号 | https://x.com/ClaudeDevs | Claude 开发者平台、Claude Code 更新 |
| @pidotdev | 官方账号 | https://x.com/pidotdev | pi 项目官方（关注仓库） |
| @AnthropicAI | 官方账号 | https://x.com/AnthropicAI | Anthropic 官方发布 |
| @linear | 官方账号 | https://x.com/linear | Linear 产品更新 |
| @grok | 官方账号 | https://x.com/grok | Grok 官方 |
| @build | 官方账号 | https://x.com/build | 官方账号（开发者向） |
| @OpenAIDevs | 官方账号 | https://x.com/OpenAIDevs | OpenAI 开发者平台、API、Codex 更新 |
| @bot | 官方账号 | https://x.com/bot | 官方账号 |
| @GeminiApp | 官方账号 | https://x.com/GeminiApp | Gemini 应用更新 |
| @huggingface | 官方账号 | https://x.com/huggingface | Hugging Face 官方发布 |
| @GoogleAIStudio | 官方账号 | https://x.com/GoogleAIStudio | Google AI Studio 官方发布 |
| @yetone | 个人技术开发 | https://x.com/yetone | 个人开发者的技术与产品 |
| @dotey | 个人技术开发 | https://x.com/dotey | AI 资讯翻译与解读、工程实践 |
| @op7418 | 分享博主 | https://x.com/op7418 | AI 工具与模型分享 |
| @yupi996 | 分享博主 | https://x.com/yupi996 | 编程与 AI 分享 |
| @ruanyf | 分享博主 | https://x.com/ruanyf | 阮一峰，技术周刊 |
| @geekbb | 分享博主 | https://x.com/geekbb | 开源工具与 AI 资讯分享 |
| @vista8 | 分享博主 | https://x.com/vista8 | 中文 AI / 技术分享 |
| @oran_ge | 分享博主 | https://x.com/oran_ge | 中文分享；发文量大，筛选要更严 |
| @Gorden_Sun | 分享博主 | https://x.com/Gorden_Sun | 中文 AI / 技术分享 |
| @lxfater | 分享博主 | https://x.com/lxfater | 中文 AI / 技术分享 |

筛选：只推新模型/产品/功能发布、实用技巧和教程、工程实践、有启发的观点、好的设计案例、靠谱的羊毛；日常、牢骚、非技术、广告、互动水帖、纯预告、额度重置一律不推，官方重复宣传合并。@oran_ge 发文量大，只留真正高质量、有用的条目。
