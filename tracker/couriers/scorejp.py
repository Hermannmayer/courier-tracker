"""流通王(ScoreJP)快递查询"""
import re
import time

from ..cdp import CDPPage
from ..config import get_config

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None


def detect(tracking_number):
    """流通王单号：纯数字，16位以上或特定前缀"""
    cleaned = tracking_number.replace("-", "").replace(" ", "")
    # 流通王单号通常较长，16位以上
    if cleaned.isdigit() and len(cleaned) >= 16:
        return True
    return False


def check(tracking_number):
    """查询流通王物流"""
    cfg = get_config()
    url = cfg.get("scorejp", {}).get("trace_url", "http://www.shuka.scorejp.com/SCJTrace/")

    with CDPPage() as page:
        page.navigate(url)
        time.sleep(1)

        # 填入单号
        page.type_text("#txtInvoiceNo", tracking_number)
        time.sleep(0.5)

        # 点击查询
        clicked = page.click("#ibtnSeach")
        if not clicked:
            page.js("document.getElementById('ibtnSeach').click();")
        time.sleep(3)

        text = page.text()
        result = {"status": "", "event_time": "", "detail": "",
                  "location": "", "carrier_name": "流通王(ScoreJP)"}

        # BeautifulSoup 解析
        if BeautifulSoup:
            html = page.js("document.documentElement.outerHTML")
            soup = BeautifulSoup(html, "lxml")
            tables = soup.find_all("table")
            for tbl in tables:
                rows = tbl.find_all("tr")
                for row in rows:
                    cells = row.find_all("td")
                    if len(cells) >= 3 and tracking_number in cells[0].get_text():
                        result["status"] = cells[2].get_text(strip=True) if len(cells) > 2 else ""
                        result["event_time"] = cells[1].get_text(strip=True) if len(cells) > 1 else ""
                        result["detail"] = result["status"]
                        return result

        # 正则后备
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            if tracking_number in line:
                m = re.search(r"\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}", line)
                if m:
                    result["event_time"] = m.group()
                if i + 1 < len(lines):
                    result["status"] = result["detail"] = lines[i + 1]
                break

        return result
