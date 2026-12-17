# VisitlyDesk × Resend 邮件接口

适用于写代码的 Codex 和使用单人版的同事。2026-12-17 核对。外部接口由 Resend 提供，本包提供本地 Python 命令。此前通过 curl 实测过单封 POST 和 GET，收到 delivered。示例收件地址和 ID 为模拟或占位数据，发件与回信地址为真实品牌地址。

## 1. 五分钟上手

V3 的 network 命令发送无凭据 HEAD 请求探测 HTTPS。macOS 加载系统 CA 文件并保留系统默认信任及主机名校验。若仍报证书错误，检查 Python 证书安装和网络代理。不要关闭证书校验。明确未接受的任务在原故障解决、冷却结束和用户授权后，可用未改动的原始内容及原 job 再次调用。不会自动重试。

首次对 Codex 说“安装并初始化 https://github.com/zsc2010520/personal-skills/tree/main/skills/visitly/visitly-marketing ”。已安装则说 `$visitly-marketing 初始化`。初始化以中文 HTML 预览结束，后续可直接说：

- `$visitly-marketing 分析附件，按企业去重，区分业务相关性和邮件授权。只给统计和三封样稿。`
- `$visitly-marketing 用示例生成 HTML 预览，先不发送。`
- `$visitly-marketing 把刚才确认的版本试发一封到 delivered@resend.dev，返回邮件 ID。`
- `$visitly-marketing 查询这封邮件的最新状态，不重发。邮件 ID 为……`

以下命令在技能根目录运行。使用 Python 3.9 以上版本，Windows 可将 python3 换为 py -3。HTML 输出路径请选未存在的文件。

```bash
python3 scripts/mail.py preview references/example.json --html preview.html
```

必填三个非空字符串，另支持 language、template、campaign、image，见[模板](templates.md)。to 是单个地址，subject 是单行标题，text 是纯文本正文，换行用 JSON 的 \n。脚本转义 HTML 并生成双版本正文。输出 message 是最终待发请求，digest 为其 SHA-256，suggested_job 是新任务 UUID。预览不联网、不读密钥。

### 单人版配置

日常操作直接告诉 Codex “$visitly-marketing 初始化发信配置，打开本机密钥输入框”。Codex 运行 `python3 -B scripts/mail.py setup`。Windows 用 `py -3 -B scripts/mail.py setup`。仅在弹窗输入 Key。需要桌面 Python 和 tkinter，可用 python.org 的完整 Python 安装包。macOS 保存在登录钥匙串，Windows 通过当前用户 DPAPI 加密保存在 ~/.visitly-marketing/。勿把密钥放进对话、项目文件或命令。轮换时重新运行 setup，再到 Resend 撤销旧 Key。

- `doctor` 只报告配置是否存在，不联网验证。已有环境变量优先于本地保存值，send_env_override 为 true 时先处理旧变量。
- `setup --slot read` 可选。查询优先用查询槽，未配置则尝试发信 Key。仅发送权限可能收到 403。优先用后台查看，不向同事分发 full_access。
- `test-address EMAIL` 保存一个内部测试邮箱，环境变量 VISITLY_TEST_TO 可覆盖。测试地址不能用于客户营销。
- `usage` 查看本地额度、wait_seconds、结果未知数。实际还可用量要同时参考官方 Usage。`history` 查询最近 20 个任务和邮件 ID。
- 可直接说 “$visitly-marketing 查询今天的发送量和还要等多久” 或 “$visitly-marketing 这个邮箱已要求退订，加入禁发名单”。

下列环境变量仅供开发者兼容旧版或直接使用 curl。密码框不会导出密钥给 shell。仅在确认试发后执行以下命令，将变量替换为实际值。预览摘要用于发现内容变动，不能替代人员审批。

```bash
python3 scripts/mail.py test references/example.json --digest "${DIGEST:?填入预览摘要}" --job "${JOB:?填入任务 UUID}"
python3 scripts/mail.py status "${EMAIL_ID:?填入发送返回的 id}"
```

| 环境变量 | 用途 |
|---|---|
| RESEND_API_KEY | 试发。建议独立 sending_access，限制域名 marketing.visitlydesk.com |
| VISITLY_TEST_TO | 可选，操作者指定的一个内部测试邮箱。未设置时仅允许 delivered@resend.dev |
| RESEND_READ_API_KEY | 查询。需有读取能力，sending_access 无法查询。此变量名为项目约定，Resend 的 full_access 权限很大，留在受信后端，普通同事可用后台查回执 |

每个任务记录 job、digest、操作时间、结果、email_id。任务 UUID 由本地生成，email_id 由 Resend 返回，两者不可混用。脚本成功输出 JSON，失败以非零退出，写本地 SQLite 任务记录，不自动重试。本机环境变量可修改，不能用作团队权限系统。

### 正式营销邮件

Visitly Desk 是个人开发的产品。无需配置公司名称或邮寄地址。固定品牌 Visitly Desk 与官网 https://www.visitlydesk.com/ 。仅在适用规则允许时执行已授权的单封联系。按 [Resend 批量政策](https://resend.com/legal/acceptable-use)，批量发送须提供有效地址与公司名称。当前品牌页脚不满足该条件，批量仅做预览。

以下均为 mail.py 子命令，实际由 Codex 执行，参数值须使用真实业务资料。没有单独的营销服务器。邮件正文与标题格式同测试草稿。

| 步骤 | 命令 |
|---|---|
| 记录明确的邮件订阅 | `consent EMAIL --source RECORD_ID --at 2026-12-01T10:00:00+08:00 --confirmed-opt-in`，时间仅示意 |
| 核对授权 | `check EMAIL` |
| 禁止联系 | `block EMAIL --reason unsubscribe`，另支持 complaint、bounce、other |
| 预览完整页脚 | `preview DRAFT.json --marketing --html NEW.html` |
| 确认内容并核对退订后发出 | `marketing DRAFT.json --digest DIGEST --job UUID --approved --opt-outs-checked` |

单封使用 mailto 退订和回复退订，必须有人收件并执行 block。若适用规则要求一键退订，预览和发送都需追加 `--unsubscribe-url URL`，使用真实的收件人专属 HTTPS 链接。脚本只检查格式并生成头部，不托管端点，不能证明链接有效。授权来源、收件人意愿、人工审批和外部退订状态由操作员负责核实。授权与禁发的匹配键是邮箱摘要，禁发优先，重复导入授权无法解除禁发。

本地 ~/.visitly-marketing/ 下的 jobs.db 保存任务、邮件原文、导入的邮箱与企业、反馈摘要、授权来源和禁发状态，serial.db 用于串行锁，test-address 保存内部测试地址。旧 sender.json 不再读取。请使用固定系统账号，保护本机文件，换电脑时先迁移并核对发送及退订历史。不要把数据目录提交到仓库。使用 `python3 -B scripts/test_offline.py` 可运行隔离测试，不发送邮件。

## 2. HTTP 接口

基址 https://api.resend.com ，HTTPS，UTF-8 JSON，Authorization 为 Bearer 加空格和 API Key。示例用 Bash 或 zsh，关闭命令跟踪，不用 curl -v。HTTP 示例与 Python 命令二选一，避免重复发信。以下 POST 会真实调用模拟收件服务。

### POST /emails

```bash
set +x
: "${RESEND_API_KEY:?请先配置发送密钥}"
: "${JOB:?为本次 curl 请求分配独立 UUID 并保留}"
curl -sS --max-time 20 -i 'https://api.resend.com/emails' \
  -H @- -H 'Content-Type: application/json' \
  -H "Idempotency-Key: visitly-curl/$JOB" \
  --data-raw '{"from":"Visitly Desk <hello@marketing.visitlydesk.com>","reply_to":"hello@marketing.visitlydesk.com","to":["delivered@resend.dev"],"subject":"VisitlyDesk 收件测试","text":"中文显示测试。无需回复。","html":"<p>中文显示测试。无需回复。</p>","tags":[{"name":"campaign_id","value":"internal_test"}]}' <<END_HEADERS
Authorization: Bearer $RESEND_API_KEY
END_HEADERS
```

| 字段 | 类型和约束 |
|---|---|
| from | 必填 string，固定 Visitly Desk &lt;hello@marketing.visitlydesk.com&gt;。发信验证不等于开通收件箱 |
| to | 必填 string 或 string[]，API 最多 50 个，试发脚本固定一个 |
| subject | 普通邮件必填 string，禁止换行 |
| text、html | 普通邮件至少提供一种，建议同时提供。使用模板时另按官方 template 规范 |
| reply_to | 测试和正式邮件固定为 hello@marketing.visitlydesk.com，邮件退订也使用该地址。忽略旧配置中的 reply，不再接受 --reply 参数 |
| cc、bcc | string 或 string[]，按地址计费，营销邮件逐人投递 |
| tags | 可选对象数组，每项 name 和 value 各限 256 个 ASCII 字母、数字、下划线或连字符。用内部编号，勿传邮箱 |
| headers | 自定义邮件头，见第 5 节。与 HTTP 请求头分开 |
| scheduled_at | 可选，建议带时区的 ISO 8601。当前脚本不定时发送 |
| attachments | 可选数组，filename 配合 Base64 content 或可信 path，编码后整封上限 40 MB |

成功 HTTP 200 示例 `{"id":"00000000-0000-4000-8000-000000000001"}`。保存 id。请求被接受后仍可能退信。

### GET /emails/{email_id}

```bash
set +x
: "${RESEND_READ_API_KEY:?需有查询权限}"
: "${EMAIL_ID:?填入 Resend 返回的 UUID}"
curl -sS --max-time 20 -i "https://api.resend.com/emails/$EMAIL_ID" -H @- <<END_HEADERS
Authorization: Bearer $RESEND_READ_API_KEY
END_HEADERS
```

成功响应节选 `{"object":"email","id":"00000000-0000-4000-8000-000000000001","last_event":"delivered"}`。API 也可能返回收件人和正文，勿复制完整响应到共享日志。脚本只输出 id、created_at、last_event。查询单次快照不能还原整个历史。

### 扩展接口

POST /emails/batch 接受最多 100 个独立邮件对象组成的数组，不支持附件。默认严格校验成功时按输入顺序关联 data 中的 id。批量请求不豁免邮件配额。正式订阅营销可评估 Broadcasts 和 Contacts，它们与 /emails 计量不同。此 Skill 没有调用这些扩展接口。

## 3. 配额与频率

核对日的团队 Free 套餐如下。正式运行前查 [Usage](https://resend.com/settings)，当前响应和后台优先。多个同事、多个 Key 共享团队额度。

| 维度 | 平台额度或要求 |
|---|---|
| /emails | 每天 100 封、每月 3,000 封。To、CC、BCC 每个收件人各计一封，入站也占额度。每天 UTC 00:00 即北京时间 08:00 重置 |
| API | 团队合计 10 请求/秒，包含查询。关注 ratelimit-limit、ratelimit-remaining、ratelimit-reset 和 retry-after，后两项单位为秒 |
| 使用量 | x-resend-daily-quota 和 x-resend-monthly-quota 是已用量，日用量头仅免费版返回 |
| Marketing | 1,000 联系人、3 个分群、Broadcasts 次数不限。仍须遵守许可和信誉要求 |
| 信誉 | 退信率低于 4%，垃圾邮件投诉率低于 0.08%。小批量出现投诉就暂停检查 |

单人版强制单并发、API 间隔至少 1 秒、发信间隔 30 秒、每天 80 封、每月 2,800 封。UTC 自然日与自然月。测试和正式共用额度。正式营销同一邮箱至少间隔 7 天，UTC 自然月最多 3 封。预留后请求。明确 HTTP 400、401、403、404、405、413、415、422、429 拒绝及本机证书校验失败可释放额度。其他未知结果仍占额，按[核对流程](daily.md)处理。只有本机通过此脚本的任务计入，其他设备、curl、后台及入站用量不会同步。信誉指标由操作员查 Metrics，脚本不自动判断全账号退信率和投诉率。

## 4. 幂等和故障

Idempotency-Key 长度 1–256，服务端保留 24 小时。同一任务重试必须沿用原 URL、方法、请求正文和键。脚本用 visitly-test/ 或 visitly-marketing/ 加 job，curl 示例是独立演示，不能用来重试脚本请求。超过窗口或结果不明时先查后台日志。生产系统使用唯一任务约束，不能依赖 24 小时缓存长期去重。

| HTTP 或错误 name | 处理 |
|---|---|
| 400、422 | 检查发件域、邮箱、正文、标签和参数，修正前停止 |
| 401、403 | 核对密钥、权限及限定域名。查询被拒不代表发送失败 |
| 404 | 检查团队和邮件 ID，不要用任务 UUID |
| 409 concurrent_idempotent_requests | 同键任务处理中，等待原任务 |
| 409 invalid_idempotent_request | 同键正文变化，查明原结果，勿换键盲发 |
| 429 rate_limit_exceeded | 按 Retry-After 等待，降低全团队请求速率 |
| 429 daily_quota_exceeded、monthly_quota_exceeded | 暂停至额度恢复，Resend 不替你排队 |
| 网络超时、5xx | 结果可能未知，先查记录。本地脚本锁定未知任务以防重复，不自动补发，先查后台 |

## 5. 回执和退订的服务端约定

以下为后续开发设计，未部署。当前仅在主动查询时同步单个最新状态，不能覆盖完整历史。Webhook 用 HTTPS 接收 POST，保留原始字节，用服务端签名密钥和官方 SDK 验证 svix-id、svix-timestamp、svix-signature。验签失败拒绝，成功后按 svix-id 去重，持久化再回 2xx。按 data.email_id 关联发送记录，保留 type 和 created_at，容忍重复、乱序和迟到事件。

| 事件（GET 的 last_event 通常省略 email.） | 动作 |
|---|---|
| email.scheduled、email.sent | 已排期或发出，等待结果 |
| email.delivered | 对方服务器已接收，不能证明进入收件箱或已读 |
| email.delivery_delayed | 等待平台投递，不自行补发 |
| email.failed、email.suppressed | 检查失败或抑制原因，暂停该地址 |
| email.bounced、email.complained | 硬退信、投诉立即禁发，其他退信暂停排查 |
| email.opened、email.clicked | 依赖追踪配置，可能由代理或扫描器触发，不能推定本人意向 |

仅向同意相应用途的联系人发营销邮件。记录授权来源、时间和用途。Resend 禁止未经请求的冷邮件。自行管理订阅时，正文放可见退订链接，另在邮件 headers 对象里设置以下字段。示例域名不可投产。

```json
{
  "List-Unsubscribe": "<https://example.com/unsubscribe/OPAQUE_TOKEN>",
  "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"
}
```

GET 展示退订页，避免扫描器误退。POST 接收 List-Unsubscribe=One-Click，核验不可猜测的令牌，幂等落库并立即停止相应触达，返回 200 或 202。未打通真实退订、回复邮箱、授权记录、共享禁发清单和发送审批前不进行正式营销群发。

## 6. 官方依据

[发送](https://resend.com/docs/api-reference/emails/send-email) · [查询](https://resend.com/docs/api-reference/emails/retrieve-email) · [测试地址](https://resend.com/docs/dashboard/emails/send-test-emails) · [权限](https://resend.com/docs/api-reference/api-keys/create-api-key) · [批量](https://resend.com/docs/api-reference/emails/send-batch-emails) · [配额](https://resend.com/docs/knowledge-base/account-quotas-and-limits) · [限速](https://resend.com/docs/api-reference/rate-limit) · [错误](https://resend.com/docs/api-reference/errors) · [幂等](https://resend.com/docs/dashboard/emails/idempotency-keys) · [事件](https://resend.com/docs/webhooks/event-types) · [验签](https://resend.com/docs/webhooks/verify-webhooks-requests) · [退订](https://resend.com/docs/dashboard/emails/add-unsubscribe-to-transactional-emails) · [使用政策](https://resend.com/legal/acceptable-use)
