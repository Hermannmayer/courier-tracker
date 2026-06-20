"""通知模块 — 飞书 + 邮件"""
import json
import smtplib
import ssl
import urllib.request
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

from .config import get_config, env, env_list


# ── 状态映射 ──

STATUS_ICONS = {
    "pending": "📦", "in_transit": "🚚", "customs": "🛃",
    "out_for_delivery": "📮", "delivered": "✅", "exception": "⚠️",
}
STATUS_NAMES = {
    "pending": "待揽收", "in_transit": "运输中", "customs": "清关中",
    "out_for_delivery": "派送中", "delivered": "已签收", "exception": "异常",
}
STATUS_WEIGHT = {
    "pending": 0, "in_transit": 1, "customs": 2,
    "out_for_delivery": 3, "delivered": 4, "exception": -1,
}


def classify_status(text):
    """根据状态文本分类"""
    if not text:
        return "pending"
    t = text.lower()
    if any(w in t for w in ["delivered", "signed", "received", "签收", "配達完了", "届け", "お届け済み", "配送完了"]):
        return "delivered"
    if any(w in t for w in ["out for delivery", "delivering", "派送中", "配達中", "配送中", "正在派件"]):
        return "out_for_delivery"
    if any(w in t for w in ["customs", "clearance", "清关", "通関", "税関"]):
        return "customs"
    if any(w in t for w in ["exception", "return", "reject", "异常", "返送", "拒否"]):
        return "exception"
    if any(w in t for w in ["transit", "transport", "arrived", "到着", "発送", "出荷", "通過", "出発", "运输"]):
        return "in_transit"
    if any(w in t for w in ["pickup", "collected", "待揽收", "荷物受付", "受付", "已收件", "已揽收"]):
        return "pending"
    if text and text not in ("未查到物流信息",):
        return "in_transit"
    return "pending"


def format_update(update):
    """格式化更新消息（参考 Paqq 的结构化格式）"""
    if update.get("cookie_expired"):
        return f"🔄 **OCS Cookie 过期**\n单号: `{update['tracking']}`\n需重新登录续期 Cookie"

    old = STATUS_NAMES.get(update.get("old_cat", ""), update.get("old_cat", ""))
    new = STATUS_NAMES.get(update.get("new_cat", ""), update.get("new_cat", ""))
    icon = STATUS_ICONS.get(update.get("new_cat", ""), "📦")

    # 构建通知内容
    lines = []
    
    # 标题行
    if update.get("is_today_delivered"):
        lines.append(f"{icon} **{update.get('courier', '')} 已签收**")
    else:
        lines.append(f"{icon} **{update.get('courier', '')} 状态更新**")
    
    # 基本信息
    lines.append(f"单号: `{update['tracking']}`")
    if update.get("note"):
        lines.append(f"备注: {update['note']}")
    
    # 状态对比（从X到Y）
    if old and new and old != new:
        lines.append(f"状态: {old} → **{new}**")
    elif new:
        lines.append(f"状态: **{new}**")
    
    # 详情
    if update.get("status_text"):
        lines.append(f"详情: {update['status_text']}")
    
    # 时间
    if update.get("event_time"):
        lines.append(f"时间: {update['event_time']}")
    
    # 追踪链接
    if update.get("tracking_url"):
        lines.append(f"追踪: {update['tracking_url']}")
    
    return "\n".join(lines)


# ── 飞书通知（通过 Hermes API）──

def notify_hermes(message):
    """通过 Hermes API 发送飞书消息"""
    cfg = get_config()
    hermes_cfg = cfg.get("notify", {}).get("hermes", {})
    if not hermes_cfg.get("enabled", True):
        return False

    api_url = env("HERMES_API_URL", "http://localhost:8642")
    api_key = env("HERMES_API_KEY")
    target = env("HERMES_NOTIFY_TARGET", "feishu:oc_6c661753ecdaa027bd12916aaa88854f")

    if not api_key:
        print("⚠️ HERMES_API_KEY 未配置，跳过飞书通知")
        return False

    payload = json.dumps({
        "action": "send",
        "target": target,
        "message": message,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{api_url}/v1/message",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST"
    )

    try:
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read().decode())
        return result.get("success", False)
    except Exception as e:
        print(f"⚠️ 飞书通知失败: {e}")
        return False


# ── 邮件通知 ──

def notify_email(subject, body):
    """发送邮件通知"""
    cfg = get_config()
    email_cfg = cfg.get("notify", {}).get("email", {})
    if not email_cfg.get("enabled", False):
        return False

    smtp_host = env("SMTP_HOST")
    try:
        smtp_port = int(env("SMTP_PORT", "465"))
    except ValueError:
        smtp_port = 465
    smtp_user = env("SMTP_USER")
    smtp_pass = env("SMTP_PASSWORD")
    smtp_from = env("SMTP_FROM", smtp_user)
    use_ssl = env("SMTP_USE_SSL", "true").lower() == "true"
    recipients = email_cfg.get("to", []) or env_list("EMAIL_TO")

    if not all([smtp_host, smtp_user, smtp_pass, recipients]):
        print("⚠️ 邮件配置不完整，跳过邮件通知")
        return False

    prefix = email_cfg.get("subject_prefix", "[快递追踪]")
    full_subject = f"{prefix} {subject}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = full_subject
    msg["From"] = smtp_from
    msg["To"] = ", ".join(recipients)

    # 纯文本 + HTML
    msg.attach(MIMEText(body, "plain", "utf-8"))
    html_body = body.replace("\n", "<br>").replace("`", "")
    msg.attach(MIMEText(f"<html><body><p>{html_body}</p></body></html>", "html", "utf-8"))

    try:
        if use_ssl:
            context = ssl.create_default_context()
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=10)
        else:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
            server.starttls()

        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_from, recipients, msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print(f"⚠️ 邮件发送失败: {e}")
        try:
            server.quit()
        except Exception:
            pass
        return False


# ── 统一通知入口 ──

def notify(message, subject="快递更新"):
    """发送通知（飞书 + 邮件）"""
    now = datetime.now().strftime("%H:%M")
    full_msg = f"[{now}] {message}"

    # 飞书
    hermes_ok = notify_hermes(full_msg)

    # 邮件（只在有实际变化时发）
    if "→" in message or "Cookie 过期" in message:
        plain_msg = message.replace("**", "").replace("`", "")
        notify_email(subject, plain_msg)

    return hermes_ok
