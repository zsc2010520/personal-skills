# 双语模板与预览

JSON 必填 to、subject、text，文本中用换行分段，HTML 自动转义。可选 language、template、campaign、image。建议明确写 zh 或 en；缺省根据正文是否含汉字推断，中英文混排请明确指定。语言控制邮件页脚与模板文案，正文由 Codex 撰写，不会机器翻译。英文正式邮件的说明和退订文字也必须是英文。

| template | 适合场景 | 设计 |
|---|---|---|
| personal（默认） | 简短的一对一沟通 | 不带横幅和远程图片 |
| product | 产品介绍 | 深色标题区与官网入口 |
| scenario | 行业接待案例 | 浅色场景标题和一段真实流程 |
| followup | 已有对话的跟进草稿 | 简洁强调线，避免重复推销 |

product 和 scenario 可选官网图片 overview、factory、office、showroom。overview 链至官网演示视频。预览和投递时远程图片可能被客户端屏蔽，正文必须独立可读；要求离线时省略 image。不允许自定义跟踪 URL。正式发送前重新核实图片和链接，不把演示人物当作真实客户。

```json
{
  "to": "delivered@resend.dev",
  "subject": "How do walk-in visitors check in?",
  "text": "Hello,\n\nVisitors without a booking can enter their name and company on an iPad. Your front desk can then print a visitor badge if needed.\n\nWould you like to see a short walkthrough?\n\nVisitly Desk",
  "language": "en",
  "template": "scenario",
  "image": "office"
}
```

邮件正文 HTML 与预览使用同一渲染结果。预览外层的主题、收发地址和“未发送”仅供核对。活动归因可在 JSON 添加 `"campaign": "VD_001"`，须先用 crm.py campaign 登记。该编号会作为 campaign_id 标签传给 Resend，随正文一起计算摘要。模板、语言、链接与版本变化后重新预览，不能用旧摘要直接发送。
