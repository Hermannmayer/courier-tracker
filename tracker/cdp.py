"""CDP 浏览器自动化基础"""
import json
import time
import urllib.request
from websocket import create_connection


class CDPPage:
    """CDP 页面管理器"""

    def __init__(self, host="localhost", port=9222):
        self.host = host
        self.port = port
        self.ws = None
        self.target_id = None

    def open(self):
        """创建新标签页"""
        for attempt in range(2):
            try:
                url = f"http://{self.host}:{self.port}/json/new"
                req = urllib.request.Request(url, method="PUT")
                resp = urllib.request.urlopen(req, timeout=5)
                page = json.loads(resp.read().decode())
                self.ws = create_connection(page["webSocketDebuggerUrl"], timeout=15)
                self.target_id = page["id"]
                return self
            except Exception as e:
                if attempt == 1:
                    raise ConnectionError(f"CDP 页面创建失败 (2次重试): {e}")
                time.sleep(2)

    def send(self, method, params=None, timeout_sec=10):
        """发送 CDP 命令"""
        if params is None:
            params = {}
        msg_id = int(time.time() * 1000) % 100000
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            self.ws.settimeout(max(0.001, min(5.0, deadline - time.time())))
            try:
                r = json.loads(self.ws.recv())
            except Exception:
                break
            if r.get("id") == msg_id:
                if "error" in r:
                    raise Exception(f"CDP error: {r['error']}")
                return r.get("result")
        raise TimeoutError(f"CDP command timed out: {method}")

    def js(self, expression, timeout_sec=10):
        """执行 JS 并返回结果"""
        result = self.send("Runtime.evaluate", {
            "expression": expression,
            "returnByValue": True
        }, timeout_sec=timeout_sec)
        return (result or {}).get("result", {}).get("value", "")

    def text(self):
        """获取页面纯文本"""
        return self.js("document.body.innerText")

    def navigate(self, url):
        """导航到 URL"""
        self.send("Page.enable")
        self.send("Page.navigate", {"url": url})
        time.sleep(2)

    def click(self, selector):
        """通过 CSS 选择器点击元素"""
        info = self.js(f"""
        (function() {{
            var el = document.querySelector('{selector}');
            if (!el) return JSON.stringify({{found: false}});
            var r = el.getBoundingClientRect();
            return JSON.stringify({{found:true, x:r.x+r.width/2, y:r.y+r.height/2}});
        }})()
        """)
        info_d = json.loads(info)
        if not info_d.get("found"):
            return False
        x, y = info_d["x"], info_d["y"]
        self.send("Input.dispatchMouseEvent",
                   {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        self.send("Input.dispatchMouseEvent",
                   {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})
        return True

    def type_text(self, selector, text):
        """填写表单"""
        safe_text = json.dumps(text)
        safe_sel = json.dumps(selector)
        self.js(f"""
        var el = document.querySelector({safe_sel});
        if (el) {{ el.value = ''; el.value = {safe_text}; el.dispatchEvent(new Event('input', {{bubbles:true}})); }}
        """)

    def set_cookie(self, domain, name, value):
        """设置 Cookie"""
        self.send("Network.setCookie", {
            "domain": domain,
            "name": name,
            "value": value,
            "path": "/",
            "httpOnly": True,
            "secure": False,
            "session": True
        })

    def clear_cookies(self):
        """清除所有 Cookie"""
        self.send("Network.enable")
        self.send("Network.clearBrowserCookies")

    def screenshot(self, path, clip=None):
        """截图保存"""
        params = {"format": "png", "fromSurface": True}
        if clip:
            params["clip"] = clip
        data = self.send("Page.captureScreenshot", params, timeout_sec=10)
        if data and data.get("data"):
            import base64
            with open(path, "wb") as f:
                f.write(base64.b64decode(data["data"]))
            return True
        return False

    def set_viewport(self, width=1200, height=800):
        """设置视口大小"""
        self.send("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height,
            "deviceScaleFactor": 1, "mobile": False
        })

    def close(self):
        """关闭页面"""
        try:
            if self.target_id:
                self.send("Target.closeTarget", {"targetId": self.target_id}, timeout_sec=3)
        except Exception:
            pass
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass

    def __enter__(self):
        return self.open()

    def __exit__(self, *args):
        self.close()
