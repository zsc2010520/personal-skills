"""Render fixed, escaped email layouts. Only the official product site is linked."""

import html
import re
from marketing import BRAND, WEBSITE


def options(data):
    lang = data.get(
        "language", "en" if not re.search(r"[\u3400-\u9fff]", data["text"]) else "zh"
    )
    template = data.get("template", "personal")
    campaign = data.get("campaign")
    if lang not in ("zh", "en") or template not in (
        "personal",
        "product",
        "scenario",
        "followup",
    ):
        raise ValueError(
            "language 仅 zh/en，template 仅 personal/product/scenario/followup"
        )
    if "image" in data and (
        template not in ("product", "scenario")
        or data["image"] not in ("overview", "factory", "office", "showroom")
    ):
        raise ValueError("图片仅支持 product/scenario 和官网预设图片")
    if campaign is not None and (
        not isinstance(campaign, str)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", campaign)
    ):
        raise ValueError("活动编号只能用英文、数字、横线或下划线，最多 64 字符")
    return lang, template, campaign


def render(data, lang, template):
    zh = lang == "zh"
    text = html.escape(data["text"]).replace("\n", "<br>\n")
    style = "font:16px/1.7 Arial,sans-serif;color:#16253a;overflow-wrap:anywhere"
    if template == "personal":
        return f'<div lang="{lang}" style="{style}">{text}</div>'
    if template == "followup":
        return f'<div lang="{lang}" style="{style};border-left:3px solid #138475;padding-left:16px">{text}</div>'
    title = html.escape(data["subject"])
    if template == "scenario":
        label = "接待场景" if zh else "Reception workflow"
        banner = f'<div style="background:#e5f6ef;color:#07554d;padding:18px">{BRAND} · {label}<br><strong>{title}</strong></div>'
    else:
        url = WEBSITE + ("zh.html" if zh else "")
        banner = f'<div style="background:#13293a;padding:20px"><a style="color:#99eed2;text-decoration:none" href="{url}">{BRAND}</a><br><strong style="color:#ffffff;font-size:20px">{title}</strong></div>'
    if data.get("image"):
        url = WEBSITE + ("zh.html" if zh else "")
        if data["image"] == "overview":
            url = WEBSITE + "assets/ads.mp4?v=3"
        banner += f'<a href="{url}"><img alt="Visitly Desk" width="600" style="display:block;width:100%;max-width:600px;height:auto;border:0" src="{WEBSITE}assets/{data["image"]}.jpg"></a>'
    return f'<table role="presentation" lang="{lang}" width="100%" style="max-width:600px;border-collapse:collapse;{style}"><tr><td>{banner}</td></tr><tr><td style="padding:18px 0">{text}</td></tr></table>'
