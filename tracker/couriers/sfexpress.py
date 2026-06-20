"""顺丰快递查询"""
import re
import time
import json

from ..cdp import CDPPage
from ..config import get_config


def detect(tracking_number):
    """顺丰单号：纯数字，12-15位（常见13位）"""
    cleaned = tracking_number.replace("-", "").replace(" ", "")
    if cleaned.isdigit() and 12 <= len(cleaned) <= 15:
        return True
    # SF 开头的单号
    if cleaned.upper().startswith("SF") and len(cleaned) >= 12:
        return True
    return False


def check(tracking_number):
    """查询顺丰物流 — 使用顺丰官方快递查询页面"""
    url = "https://www.sf-express.com/cn/sc/dynamic_function/waybill/"
    number = tracking_number.replace("-", "").replace(" ", "")

    with CDPPage() as page:
        page.set_viewport()
        page.navigate(url)
        time.sleep(3)

        # 顺丰查询页可能有弹窗，先关掉
        page.js("""
        var closeBtn = document.querySelector('.close-btn, .modal-close, [class*="close"]');
        if (closeBtn) closeBtn.click();
        """)
        time.sleep(0.5)

        # 尝试多种输入框选择器（顺丰页面结构可能变化）
        input_selectors = [
            "input[name='billNo']",
            "input[placeholder*='运单号']",
            "input[placeholder*='单号']",
            "input[placeholder*='waybill']",
            "#waybillNo",
            ".waybill-input input",
            "input[type='text']",
        ]

        input_found = False
        for sel in input_selectors:
            result = page.js(f"""
            (function() {{
                var el = document.querySelector('{sel}');
                if (el) {{ el.value = ''; el.value = '{number}'; el.dispatchEvent(new Event('input', {{bubbles:true}})); return 'ok'; }}
                return 'not_found';
            }})()
            """)
            if result == "ok":
                input_found = True
                break

        if not input_found:
            # 用 vision 辅助找输入框
            return {"status": "⚠️ 无法定位查询输入框", "event_time": "", "detail": "",
                    "location": "", "carrier_name": "顺丰"}

        time.sleep(0.5)

        # 点击查询按钮（用纯 JS 遍历，避免 jQuery :contains 不兼容）
        clicked = False
        for sel in ["button[type='submit']", ".search-btn", "#searchBtn", ".query-btn"]:
            clicked = page.click(sel)
            if clicked:
                break
        if not clicked:
            # 用 JS 遍历所有按钮找"查询"
            page.js("""
            var btns = document.querySelectorAll('button, input[type="submit"], a.btn');
            for (var i = 0; i < btns.length; i++) {
                var txt = btns[i].textContent || btns[i].value || '';
                if (txt.indexOf('查询') >= 0 || txt.indexOf('搜索') >= 0 || txt.indexOf('Search') >= 0) {
                    btns[i].click(); break;
                }
            }
            """)

        time.sleep(4)

        text = page.text()
        result = {"status": "", "event_time": "", "detail": "",
                  "location": "", "carrier_name": "顺丰"}

        # 解析顺丰查询结果
        lines = [l.strip() for l in text.split("\n") if l.strip()]

        # 顺丰常见的状态关键词
        sf_status_keywords = [
            "已收件", "已取件", "运输中", "派件中", "已签收", "已签章",
            "正在派件", "准备派件", "到达", "发出", "中转",
            "已揽收", "已发出", "派送中", "已妥投",
            "exception", "异常", "退回",
        ]

        # 找到包含单号的区域
        found_area = False
        detail_lines = []
        for line in lines:
            if number in line:
                found_area = True
            if found_area:
                detail_lines.append(line)
                if len(detail_lines) > 20:
                    break

        if detail_lines:
            result["detail"] = "\n".join(detail_lines)
            for line in detail_lines:
                for kw in sf_status_keywords:
                    if kw in line:
                        result["status"] = line
                        break
                # 时间匹配
                m = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})", line)
                if m and not result["event_time"]:
                    result["event_time"] = m.group(1)

        if not result["status"]:
            # 尝试从页面 JSON 数据提取
            json_data = page.js("""
            (function() {
                var scripts = document.querySelectorAll('script');
                for (var i = 0; i < scripts.length; i++) {
                    var text = scripts[i].textContent;
                    if (text.indexOf('waybill') >= 0 || text.indexOf('tracking') >= 0 || text.indexOf(' logistics') >= 0) {
                        return text.substring(0, 2000);
                    }
                }
                return '';
            })()
            """)

            if json_data and ("签收" in json_data or "运输" in json_data or "派送" in json_data):
                result["detail"] = json_data[:500]
                for kw in ["已签收", "签收", "运输中", "派送中", "已揽收"]:
                    if kw in json_data:
                        result["status"] = kw
                        break

        if not result["status"]:
            if "没有找到" in text or "无结果" in text or "未查到" in text:
                result["status"] = "未查到物流信息"
            elif number not in text:
                result["status"] = "未查到物流信息"
            else:
                result["status"] = "页面解析异常，请手动查看"

        return result
