"""数据库操作"""
import sqlite3
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

BJT = timezone(timedelta(hours=8))


def _db_path():
    """数据库路径"""
    from .config import data_dir, get_config
    cfg = get_config()
    p = cfg.get("db", {}).get("path", "data/tracker.db")
    if not os.path.isabs(p):
        p = data_dir() / p
    return Path(p)


def get_db():
    """获取数据库连接"""
    db_path = _db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    _init_tables(conn)
    return conn


def _init_tables(conn):
    """初始化表结构"""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS packages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            courier TEXT NOT NULL,
            tracking_number TEXT NOT NULL,
            note TEXT DEFAULT '',
            carrier_name TEXT DEFAULT '',
            latest_status_text TEXT DEFAULT '',
            latest_detail TEXT DEFAULT '',
            latest_location TEXT DEFAULT '',
            latest_event_time TEXT DEFAULT '',
            delivered_at TEXT DEFAULT '',
            status_category TEXT DEFAULT 'pending',
            added_at TEXT DEFAULT (datetime('now', '+8 hours')),
            last_check_at TEXT,
            is_active INTEGER DEFAULT 1,
            UNIQUE(courier, tracking_number)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS check_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_id INTEGER,
            status_text TEXT,
            status_category TEXT,
            detail TEXT,
            location TEXT,
            event_time TEXT,
            checked_at TEXT DEFAULT (datetime('now', '+8 hours'))
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_packages_active ON packages(is_active)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_check_log_pkg ON check_log(package_id)")
    conn.commit()


def add_package(courier, number, note=""):
    """添加追踪包裹"""
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO packages (courier, tracking_number, note) VALUES (?,?,?)",
            (courier, number, note)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM packages WHERE courier=? AND tracking_number=?",
            (courier, number)
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def list_packages(active=True):
    """列出包裹"""
    conn = get_db()
    try:
        q = "SELECT * FROM packages"
        if active:
            q += " WHERE is_active=1 AND (delivered_at IS NULL OR delivered_at='')"
        q += " ORDER BY added_at DESC"
        rows = conn.execute(q).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_all_packages():
    """列出所有包裹（包括已签收）"""
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM packages ORDER BY added_at DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def remove_package(pkg_id):
    """移除包裹（软删除）"""
    conn = get_db()
    try:
        conn.execute("UPDATE packages SET is_active=0 WHERE id=?", (pkg_id,))
        conn.commit()
    finally:
        conn.close()


def save_check_result(pkg_id, result, status_category):
    """保存查询结果"""
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO check_log
               (package_id, status_text, status_category, detail, location, event_time)
               VALUES (?,?,?,?,?,?)""",
            (pkg_id, result.get("status", ""), status_category,
             result.get("detail", ""), result.get("location", ""),
             result.get("event_time", ""))
        )
        conn.execute(
            """UPDATE packages SET
               latest_status_text=?, latest_detail=?, latest_location=?,
               latest_event_time=?, status_category=?,
               last_check_at=datetime('now','+8 hours'),
               carrier_name=COALESCE(NULLIF(carrier_name,''),?)
               WHERE id=?""",
            (result.get("status", ""), result.get("detail", ""),
             result.get("location", ""), result.get("event_time", ""),
             status_category, result.get("carrier_name", ""), pkg_id)
        )
        conn.commit()
    finally:
        conn.close()


def archive_delivered(pkg_id):
    """标记已签收包裹（保留记录，记录签收时间）"""
    conn = get_db()
    try:
        conn.execute(
            "UPDATE packages SET delivered_at=datetime('now','+8 hours') WHERE id=?",
            (pkg_id,))
        conn.commit()
    finally:
        conn.close()


def get_delivered_today():
    """获取今天已签收的包裹（用于当天提醒）"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM packages WHERE delivered_at >= date('now','+8 hours')"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def cleanup_old_logs(max_per_package=100):
    """清理旧日志"""
    conn = get_db()
    try:
        rows = conn.execute("SELECT DISTINCT package_id FROM check_log").fetchall()
        for row in rows:
            pid = row["package_id"]
            conn.execute(
                """DELETE FROM check_log WHERE id IN (
                   SELECT id FROM check_log WHERE package_id=?
                   ORDER BY id ASC
                   LIMIT MAX(0, (SELECT COUNT(*) FROM check_log WHERE package_id=?) - ?)
                )""",
                (pid, pid, max_per_package)
            )
        conn.execute("PRAGMA optimize")
        conn.commit()
    finally:
        conn.close()
