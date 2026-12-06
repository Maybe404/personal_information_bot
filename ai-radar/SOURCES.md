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
