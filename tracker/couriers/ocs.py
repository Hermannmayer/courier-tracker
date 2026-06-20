"""OCS 快递查询"""
import re
import time
import json
from pathlib import Path

from ..cdp import CDPPage
from ..config import env, get_config, data_dir


class CookieExpiredError(Exception):
    pass


def _cookie_path():
    cfg = get_config()
    p = cfg.get("cookie", {}).get("path", "data/ocs_cookies.json")
    if not Path(p).is_absolute():
        p = data_dir() / p
    return Path(p)


def _load_cookie():
    """读取 OCS session cookie"""
    try:
        with open(_cookie_path()) as f:
            data = json.load(f)
        return data.get("selfservice.ocschina.com", {}).get("ASP.NET_SessionId", "")
    except Exception:
        return ""


def _save_cookie(session_id):
    """保存 OCS session cookie"""
    path = _cookie_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception:
        pass
    if "selfservice.ocschina.com" not in data:
        data["selfservice.ocschina.com"] = {}
    data["selfservice.ocschina.com"]["ASP.NET_SessionId"] = session_id
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def detect(tracking_number):
    """OCS 单号格式: XX-XXX-XXX-XXX（11位数字，带连字符）"""
    cleaned = tracking_number.replace("-", "")
    if len(cleaned) == 11 and cleaned.isdigit():
        if "-" in tracking_number:
            return True
        # 无连字符但 11 位也可能是 OCS
        return True
    return False


def _is_logged_in(page):
    """检查是否已登录"""
    page_text = page.text()
    # 登录成功标志：出现"欢迎"+ 用户名（从 .env 读取 OCS_USERNAME）
    username = env("OCS_USERNAME", "")
    if "欢迎" in page_text and (username in page_text or "登出" in page_text or "注销" in page_text):
        return True
    if "用户登录" in page_text or "注册登录" in page_text[:300]:
        return False
    # 不确定，等一下再看
    time.sleep(3)
    page_text = page.text()
    if "欢迎" in page_text and (username in page_text or "登出" in page_text or "注销" in page_text):
        return True
    # 兜底：如果页面有导航菜单，说明已登录
    if "运单查询" in page_text or "快件跟踪" in page_text:
        return True
    return False


def login():
    """自动登录 OCS（需要验证码，返回验证码截图路径供外部处理）"""
    cfg = get_config()
    username = env("OCS_USERNAME")
    password = env("OCS_PASSWORD")
    if not username or not password:
        raise CookieExpiredError("OCS 账号密码未配置")

    with CDPPage() as page:
        page.clear_cookies()
        page.set_viewport()
        page.navigate(cfg["ocs"]["login_url"])
        time.sleep(3)

        page.type_text("#account", username)
        time.sleep(0.3)
        page.type_text("#Password", password)
        time.sleep(0.3)

        # 等验证码加载
        time.sleep(2)

        # 截验证码特写
        captcha_path = str(data_dir() / "ocs_captcha.png")
        captcha_bbox = page.js("""
        (function() {
            var img = document.querySelector('#Captcha_IMg img');
            if (!img) {
                var imgs = document.querySelectorAll('img');
                for (var i = 0; i < imgs.length; i++) {
                    var src = imgs[i].getAttribute('src') || '';
                    if (src.indexOf('data:image') >= 0 || src.indexOf('captcha') >= 0 || src.indexOf('verify') >= 0) {
                        img = imgs[i]; break;
                    }
                }
            }
            if (!img) return JSON.stringify({found:false});
            var r = img.getBoundingClientRect();
            return JSON.stringify({found:true, x:r.x, y:r.y, w:r.width, h:r.height});
        })()
        """)

        bbox = json.loads(captcha_bbox) if captcha_bbox else {"found": False}

        if bbox.get("found"):
            clip = {
                "x": max(0, bbox["x"] - 15),
                "y": max(0, bbox["y"] - 15),
                "width": bbox["w"] + 30,
                "height": bbox["h"] + 30,
                "scale": 2
            }
            page.screenshot(captcha_path, clip=clip)
        else:
            page.screenshot(captcha_path)

        raise CookieExpiredError(f"CAPTCHA_NEEDED:{captcha_path}")


def login_with_captcha(captcha_code):
    """给定验证码完成登录"""
    cfg = get_config()
    username = env("OCS_USERNAME")
    password = env("OCS_PASSWORD")

    with CDPPage() as page:
        page.clear_cookies()
        page.set_viewport()
        page.navigate(cfg["ocs"]["login_url"])
        time.sleep(3)

        page.type_text("#account", username)
        time.sleep(0.3)
        page.type_text("#Password", password)
        time.sleep(0.3)
        page.type_text("#Vcode", captcha_code)
        time.sleep(0.3)

        page.js("$('#login').click();")
        time.sleep(3)

        page_text = page.text()
        if "欢迎" in page_text and ("登出" in page_text or "注销" in page_text or username in page_text):
            cookies = page.send("Network.getAllCookies", {}, timeout_sec=5)
            if cookies:
                for c in cookies.get("cookies", []):
                    if c["name"] == "ASP.NET_SessionId":
                        _save_cookie(c["value"])
                        return True
            # 登录成功但没拿到 cookie，也算成功
            return True
        return False


def check(tracking_number):
    """查询 OCS 物流"""
    cookie = _load_cookie()
    if not cookie:
        raise CookieExpiredError("OCS cookie 为空，需要登录")

    cfg = get_config()
    with CDPPage() as page:
        page.clear_cookies()
        page.set_cookie("selfservice.ocschina.com", "ASP.NET_SessionId", cookie)
        page.navigate(cfg["ocs"]["login_url"])
        time.sleep(2)

        if not _is_logged_in(page):
            raise CookieExpiredError("OCS session 已过期")

        # 输入单号查询
        page.type_text("#CWB_NOLText", tracking_number)
        time.sleep(0.5)
        page.js("document.getElementById('btn_query').click();")
        time.sleep(3)

        text = page.text()
        result = {"status": "", "event_time": "", "detail": "", "location": "", "carrier_name": "OCS"}

        lines = [l.strip() for l in text.split("\n") if l.strip()]
        found_number = False
        detail_lines = []

        for line in lines:
            if f"运单号：{tracking_number}" in line or f"运单号:{tracking_number}" in line:
                found_number = True
                detail_lines.append(line)
                continue
            if found_number:
                if line.startswith("运单号：") or line.startswith("运单号:"):
                    break
                if line in ("自动反馈区", "快件跟踪查询"):
                    break
                detail_lines.append(line)

        if found_number:
            result["detail"] = "\n".join(detail_lines)
            for line in detail_lines:
                if "最新状态：" in line:
                    result["status"] = line.replace("最新状态：", "").replace("最新状态:", "").strip()
                elif "始发站点：" in line or "始发站点:" in line:
                    result["location"] = line.replace("始发站点：", "").replace("始发站点:", "").strip()
                m = re.search(r"(\d{4}/\d{1,2}/\d{1,2}\s+\d{1,2}:\d{2})", line)
                if m and not result["event_time"]:
                    result["event_time"] = m.group(1)
            return result

        if "0条" in text or "0件" in text:
            result["status"] = "未查到物流信息"
            return result

        result["status"] = "未查到物流信息"
        return result
