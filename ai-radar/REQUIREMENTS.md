# AI 动态雷达：需求说明

本文整理用户（One Short）对 AI 动态雷达的明确要求，以及据此落地的筛选、推送和脚本行为。检测脚本见 `ai_radar.py`，X 博主辅助脚本见 `x_watch.py`，数据源见 `SOURCES.md`，每小时 routine `ai` 与每 2 小时 routine `x` 的完整提示词见 `ROUTINE_PROMPT.md`（X 的单独原文见 `X_ROUTINE_PROMPT.md`）。免打扰窗口和 HN 高分兜底的思路参考了 `muse.sh`，但按北京时间与现有雷达规则做了修正。

## 目标

在不打扰、不刷屏的前提下，持续跟踪与用户方向相关的 AI / Agent 动态，有真正值得看的内容时再推送。

用户关心的方向包括：Agent、Harness、MCP、LangGraph、Pydantic AI、Qwen 等模型、Claude Code / Codex 等编码 Agent、Go 后端、私有化部署。除此之外，新奇、好玩、有启发性或非常有意义的事情也应该推；琐碎、离他很远的热点不要推。行业发展和大部分热点事件仍需关注。

## 检测与推送原则

- 全天 24 小时、每小时检查一次。检测阶段只跑脚本，不调用模型。
- 没有新内容时：不读网页、不花模型 token、不发消息。
- 首次运行（以及某个源第一次出现）只建基线，不把历史内容一次性推出来。
- 永远不发「无更新」。
- 脚本报错也静默结束，不为此发消息。

当前 routine 计划是 `CRON_TZ=Asia/Shanghai 0 * * * *`，flexible ±15 分钟，实际大约在每小时 :04 触发。因此早上那批夜间内容大约在 07:04 推出，而不是整点 06:30。若以后需要准点 06:30 推，需要再给 routine 加一条北京时间 06:34 左右的 cron。

## 推送格式

用户曾明确抱怨第一份推送把全部内容摞在一条长消息里、没有层级，读着累；原话是「不写长报告的意义就是要方便阅读和理解」。因此：

- 先归纳、分层，按类别分条发送，不要一条长消息堆完。
- 只用出现了的类别，按对用户的重要性排序。固定六个类别，不另开一套：
  1. 关注仓库与工具更新
  2. Agent 与 Harness
  3. 新模型
  4. 厂商产品与 API
  5. 安全
  6. 其他值得一看
- AIHOT、HN 等新信源的条目并入上述六类，不单独开类。行业大事、教程一般放「其他值得一看」或与之对应的类别。
- 每个类别单独一条短消息：开头一行加粗的类别名；下面每件事一个短条目，格式为加粗标题 + 一句话说明 + 原文链接。
- 重大事件（破坏性变更、新核心能力、架构或 API 调整、安全修复、大版本、重要新模型）在条目下另起一小段「对你们的影响」，2 到 4 句，结合背景：公司智能体小组，Agent 用 Python + Pydantic AI Harness 开发，后端用 Go，客户是纯内网部署。说清要不要跟进、改什么、风险在哪。小改动一句话即可，不写影响。
- 文风（用户 2026-12-07 明确要求）：英文内容不要直译，要意译，写成通俗易懂、读起来顺的中文，像中文母语者写的。专有名词和产品名可以保留原文。每条先讲清楚「这是什么、对他有什么用」，避免翻译腔和逐句对照。
- 单条消息大约超过 8 个条目再拆。不编造版本号、数字或链接；数字来自厂商自称或二手汇总时需注明。
- 原文有能帮助理解的图时，可以附一张在对应类别消息里；没有合适的就不附。

## 筛选标准

脚本负责抓取和去重；有新精选或兜底条目时，由模型按下面的标准判断，而不是只靠关键词白名单（关键词粗筛会漏掉「新奇好玩」一类内容）。

- **方向相关**：与 Agent、Harness、MCP、LangGraph、Pydantic AI、Qwen、Claude Code / Codex、Go 后端、私有化部署等方向息息相关的，优先推。
- **新奇 / 有启发 / 意义重大**：即便不完全落在上述关键词里，只要新奇、好玩、有启发性或非常有意义，也应推。
- **教程（tip）**：用户明确表示有的教程也感兴趣，因此精选里的 tip 要纳入筛选，相关或有启发的才推。
- **不要推**：琐碎的、离用户很遥远的热点。
- **热点**：绝大部分热点事情还是要推，行业发展也要关注。只过滤掉琐碎、远离用户的条目。
- **论文、观点、额度重置**：`paper`、`opinion` 以及额度重置类信息不接入（噪音大，且与当前关注点无关）。

同一事件若在官方原文、AIHOT、HN、汇总里同时出现，合并成一条，优先用官方原文链接；近期已经推过的同一事件不再重复推。

## AIHOT 信源

使用 REST API，不用 Skill / MCP 做定时增量（Skill / MCP 适合临时按需提问，以后需要可以再加）。

- 先拉 `/selected/snapshot` 拿到游标，之后每小时用 `/selected/changes` 只取新增。请求必须开启压缩，否则可能返回 406。
- 只看精选里的 `ai-models`、`ai-products`、`industry`、`tip`。忽略「修改」和「撤选」（已推出的消息收不回）。
- 热榜：当前 Top 10 中未见过的条目交给模型判断；默认应推，只丢掉琐碎、离用户很远的。
- **每日摘要**：日报每天约 08:00 出刊。在北京时间 09:00 之后的第一次运行读取 `/dailies/latest`，从中挑出此前没推过（含早上那批夜间汇总里已推过的）的 5 到 8 条，每条一句话加原文链接，单独发一条消息，开头加粗「今日 AIHOT 日报精选」，最后附日报链接。不和其他类别混在一起，也不写影响分析。若当天日报尚未出刊，本轮不标记完成，稍后重试。
- 个人和组织内部使用免费。当前给用户及组员看属于内部使用；若以后对外做成商业产品或收费服务，需要先取得书面授权。
- 同一 IP 每小时访问接口、RSS 和文章文本版合计最多 150 次。常规每小时 1 到 2 次调用，日报那次再加 1 次，远低于限额。注意运行环境的出口 IP 是多 bot 共用的，若其他 bot 也调用 AIHOT，额度合算。

## 免打扰与 pending 队列

推送窗口为 **北京时间 06:30–22:30**（`Asia/Shanghai`，含两端）。用户一般 22:30 睡觉，所以 22:30 之后不再推送。

- 检测仍然 24 小时整点跑。窗口外的新内容写入 `pending` 队列，stdout 为空，不花 token。
- 进入窗口后第一次运行，把队列里攒下的条目和本轮新条目合并后一起输出，再按类别整理推送，不按时间罗列。
- 完整条目最多保留 50 条；超出部分收成一条 `pending_overflow` 清单，由模型挑出真正重要的一两件按正常方式推，其余最多用一句话概括或直接略过。
- 条目入队时就把规范化 URL 记入 `seen_urls`，避免 09:00 的日报再列已经排队或已经推送过的原文。

时区必须按 `Asia/Shanghai` 显式计算，不能依赖机器本地时区（`muse.sh` 原文按洛杉矶时间算窗口，在北京会错）。

## Hacker News 兜底

用于兜住白名单之外的行业突发大新闻（例如突然爆火的新框架或新模型）。

- 使用 Algolia，查询约 6 小时内的故事。
- 不限关键词、分数超过 300 的故事要看。
- 标题或 URL 命中相关关键词、分数超过 150 的也要看。
- 命中后先按全局已见 URL 去重，再按上面的筛选标准判断。
- Algolia 对 OR 查询不可靠，关键词在本地过滤；每轮 HN 请求不超过 2 次。
- 推送时链接用原文，可以附一句 HN 讨论链接。

## 去重与脚本缺陷修复

- 跨源去重：全局 `seen_urls`，URL 先规范化（主机名小写、统一 https、去掉 `utm_*` / `ref` / fragment / 末尾斜杠）。AIHOT 条目优先用原文链接（`links.original`）比对。
- 推送阶段再按「实体名 + 版本号」做一次语义合并，避免同一事件换了链接后重复推。
- 已见记录按「id → 首次见到时间」保存，保留 180 天，上限 20000；本轮抓到的 id 一定保留，避免超大 sitemap 被截断后把早期文章当成新内容重报。
- 状态文件写完并 fsync、flush 之后用 `os._exit` 退出，避免超时后工作线程在进程退出时仍被等待、总耗时超过限制。
- `ghapi_stable` 支持可选的 `GITHUB_TOKEN` 环境变量；目前不预置 token。没有 token 时保持匿名访问。
- 锁文件与状态文件放在一起（`ai-radar.json.lock`），不再写死在脚本目录；读状态使用 `with` 上下文管理器。

状态文件（`ai-radar.json`、`x-watch.json`）、锁文件、备份和 `__pycache__` 不入库。


## X 博主监控

用户指定了 35 个 X 账号（按他给的类别：薅羊毛 1、大厂技术 / AI 工程 9、UI 设计 4、官方账号 11、个人技术开发 2、中文分享 / 分享博主 8）。因为博主多、推文也多，**每 2 小时查一次**即可，不要每条都推。

- **要推的**：高质量、对用户有用有帮助、或他可能感兴趣的内容。例如新发布、实用技巧和教程、工程实践、有启发的观点、好的设计案例、靠谱的羊毛。
- **不要推**：日常、牢骚、无关推文、广告，以及自我展示、纯预热、太碎的小技巧、只限特定国家运营商或需要特殊资格的活动等。
- **薅羊毛**：时效性强，当天窗口内有好的就推，单独标出并单独成一条消息（开头加粗「薅羊毛（有时效）」），写清是什么、领取条件、是否官方渠道，并附原推和活动链接。
- **官方账号**：重复的宣传合并成一条，优先用官方原始来源。名单包括 huggingface、GoogleAIStudio。
- **@oran_ge**：发文量大，筛选要更严，只留真正高质量、对用户有用的条目。
- 同一件事被多个博主谈到，或已经由每小时雷达推过（外链已在全局 `seen_urls` 里），合并或去重，不再重复推。

X 的读取只能由 routine 通过内置 x 工具完成，Python 脚本调不了。辅助脚本 `x_watch.py` 只做 `plan`（给出 5 组查询和 `since_id`：deals、bigtech、official、design、cnshare）和 `ingest`（更新状态、按推文 ID 与外链去重）。查询排除转推和回复。推送窗口外不检查；夜里的推文靠 `since_id` 在早上约 07:05 补上，这条线不另设待推队列。因此 21:05 到 22:30 之间发出的羊毛，要等到第二天早上才推。筛选和推送格式与每小时雷达共用现有六个类别，不为 X 另开类别，也不按博主罗列。

当前计划是北京时间 07:05、09:05、…、21:05，每天 8 次，允许前后浮动 15 分钟。额度约 40–56 次/天（最坏约 120 次），远低于每用户每天 1000 次的上限（所有 bot 共用，北京时间 08:00 重置）。

### 关注账号（35）

**薅羊毛**

- [@yedabinbinah](https://x.com/yedabinbinah)

**大厂技术 / AI 工程**

- [@_mohansolo](https://x.com/_mohansolo)
- [@skirano](https://x.com/skirano)
- [@_philschmid](https://x.com/_philschmid)
- [@addyosmani](https://x.com/addyosmani)
- [@bcherny](https://x.com/bcherny)
- [@trq212](https://x.com/trq212)
- [@thsottiaux](https://x.com/thsottiaux)
- [@hwchase17](https://x.com/hwchase17)（LangChain / LangGraph）
- [@steipete](https://x.com/steipete)（OpenClaw）

**UI 设计博主**

- [@Kubai087](https://x.com/Kubai087)
- [@ianneo_ai](https://x.com/ianneo_ai)
- [@raunofreiberg](https://x.com/raunofreiberg)
- [@emilkowalski](https://x.com/emilkowalski)

**官方账号**

- [@ClaudeDevs](https://x.com/ClaudeDevs)
- [@pidotdev](https://x.com/pidotdev)
- [@AnthropicAI](https://x.com/AnthropicAI)
- [@linear](https://x.com/linear)
- [@grok](https://x.com/grok)
- [@build](https://x.com/build)
- [@OpenAIDevs](https://x.com/OpenAIDevs)
- [@bot](https://x.com/bot)
- [@GeminiApp](https://x.com/GeminiApp)
- [@huggingface](https://x.com/huggingface)
- [@GoogleAIStudio](https://x.com/GoogleAIStudio)

**个人技术开发博主**

- [@yetone](https://x.com/yetone)
- [@dotey](https://x.com/dotey)

**分享博主 / 中文分享**

- [@op7418](https://x.com/op7418)
- [@yupi996](https://x.com/yupi996)
- [@ruanyf](https://x.com/ruanyf)
- [@geekbb](https://x.com/geekbb)
- [@vista8](https://x.com/vista8)
- [@oran_ge](https://x.com/oran_ge)（发文量大，筛选要更严）
- [@Gorden_Sun](https://x.com/Gorden_Sun)
- [@lxfater](https://x.com/lxfater)

## 不在本仓库内的内容

- 运行状态：`/home/box/monitor-state/ai-radar.json`（已见 id、游标、pending 队列等）
- 运行状态：`/home/box/monitor-state/x-watch.json`（各组 `since_id`、已见推文 id 等）
- 密钥：如后续为 GitHub API 配置 `GITHUB_TOKEN`，走密钥表单，不写入仓库或聊天
