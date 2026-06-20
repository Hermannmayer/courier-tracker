"""核心检查逻辑"""
import logging
import time
from . import db
from .couriers import detect as detect_courier, get_courier, list_couriers
from .couriers.ocs import CookieExpiredError
from .notify import classify_status, notify, format_update, STATUS_ICONS, STATUS_NAMES, STATUS_WEIGHT

log = logging.getLogger("tracker")

# 重试配置
MAX_RETRIES = 3
RETRY_DELAY_BASE = 2  # 秒，指数退避基数


def add_package(tracking_number, note=""):
    """添加包裹（自动识别快递公司）"""
    courier = detect_courier(tracking_number)
    if not courier:
        return None, f"❌ 无法识别单号 `{tracking_number}` 的快递公司"

    pkg = db.add_package(courier, tracking_number, note)
    msg = f"✅ 已添加: [{courier}] `{tracking_number}`"
    if note:
        msg += f" ({note})"
    return pkg, msg


def list_packages():
    """列出所有活跃包裹"""
    return db.list_packages(active=True)


def remove_package(pkg_id):
    """移除包裹"""
    db.remove_package(pkg_id)
    return f"✅ 已移除追踪 #{pkg_id}"


def check_with_retry(check_fn, tracking_number, max_retries=MAX_RETRIES):
    """带重试的查询（指数退避）"""
    last_error = None
    for attempt in range(max_retries):
        try:
            result = check_fn(tracking_number)
            return result
        except CookieExpiredError as e:
            # Cookie 错误不重试
            raise
        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                delay = RETRY_DELAY_BASE ** attempt
                log.warning(f"查询失败 [{tracking_number}] (尝试 {attempt+1}/{max_retries}): {e}, {delay}秒后重试")
                time.sleep(delay)
            else:
                log.error(f"查询失败 [{tracking_number}] (已重试 {max_retries} 次): {e}")
    raise last_error


def check_all():
    """检查所有包裹，返回更新列表"""
    pkgs = list_packages()
    if not pkgs:
        log.info("无活跃包裹，跳过检查")
        return []

    db.cleanup_old_logs()

    # 按快递公司分组
    courier_groups = {}
    for p in pkgs:
        courier_groups.setdefault(p["courier"], []).append(p)

    updates = []

    for courier_name, group in courier_groups.items():
        courier_info = get_courier(courier_name)
        if not courier_info:
            log.warning(f"未知快递公司: {courier_name}")
            continue

        check_fn = courier_info["check"]

        for pkg in group:
            try:
                result = check_with_retry(check_fn, pkg["tracking_number"])
            except CookieExpiredError as e:
                if "CAPTCHA_NEEDED" in str(e):
                    updates.append({
                        "cookie_expired": True, "courier": "OCS",
                        "tracking": pkg["tracking_number"],
                        "msg": "OCS 需要验证码登录"
                    })
                else:
                    updates.append({
                        "cookie_expired": True, "courier": "OCS",
                        "tracking": pkg["tracking_number"],
                        "msg": str(e)
                    })
                continue
            except Exception as e:
                log.error(f"查询异常 [{courier_name}] {pkg['tracking_number']}: {e}")
                continue

            if not result or not result.get("status"):
                continue

            st = result["status"]
            cat = classify_status(st)
            prev = pkg["status_category"]

            # 保存结果
            db.save_check_result(pkg["id"], result, cat)

            # 已签收标记（保留记录，不删除）
            if cat == "delivered":
                db.archive_delivered(pkg["id"])
                if prev != "delivered":
                    updates.append({
                        "id": pkg["id"], "courier": courier_name,
                        "tracking": pkg["tracking_number"],
                        "note": pkg.get("note", ""),
                        "old_cat": prev, "new_cat": cat,
                        "status_text": st,
                        "detail": result.get("detail", ""),
                        "event_time": result.get("event_time", ""),
                        "tracking_url": result.get("tracking_url", ""),
                    })
            else:
                # 状态有变化才通知
                pw = STATUS_WEIGHT.get(prev, 0)
                nw = STATUS_WEIGHT.get(cat, 0)
                if cat != prev and (nw > pw or cat == "exception"):
                    updates.append({
                        "id": pkg["id"], "courier": courier_name,
                        "tracking": pkg["tracking_number"],
                        "note": pkg.get("note", ""),
                        "old_cat": prev, "new_cat": cat,
                        "status_text": st,
                        "detail": result.get("detail", ""),
                        "event_time": result.get("event_time", ""),
                        "tracking_url": result.get("tracking_url", ""),
                    })

    # 对今天签收的包裹也发提醒
    delivered_today = db.get_delivered_today()
    for pkg in delivered_today:
        # 跳过刚在本次查询中已通知过的
        if any(u.get("id") == pkg["id"] for u in updates):
            continue
        # 已经通知过一次的跳过
        conn = db.get_db()
        try:
            has_notified = conn.execute(
                "SELECT 1 FROM check_log WHERE package_id=? AND status_category='delivered' "
                "AND date(checked_at)=date('now','+8 hours') LIMIT 1",
                (pkg["id"],)
            ).fetchone()
        finally:
            conn.close()
        if has_notified:
            continue
        updates.append({
            "id": pkg["id"], "courier": pkg["courier"],
            "tracking": pkg["tracking_number"], "note": pkg.get("note", ""),
            "old_cat": "delivered", "new_cat": "delivered",
            "status_text": pkg.get("latest_status_text", "已签收"),
            "detail": "", "event_time": pkg.get("delivered_at", ""),
            "is_today_delivered": True,
            "tracking_url": "",
        })

    return updates


def run_check():
    """执行检查并发送通知"""
    log.info("开始检查快递状态...")
    updates = check_all()

    if not updates:
        log.info("所有包裹状态无变化")
        return

    for u in updates:
        msg = format_update(u)
        log.info(f"发现更新: {msg}")
        notify(msg, subject=f"{u.get('courier', '')} {u.get('tracking', '')}")

    log.info(f"共 {len(updates)} 条更新已通知")
