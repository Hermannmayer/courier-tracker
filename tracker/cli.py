#!/usr/bin/env python3
"""
快递追踪系统 CLI

用法:
  tracker add <单号> [备注]       — 添加追踪（自动识别快递公司）
  tracker list                   — 查看所有追踪
  tracker check                  — 手动检查所有包裹
  tracker check-one <单号>       — 查询单个单号
  tracker remove <id>            — 移除追踪
  tracker login                  — OCS 登录（获取验证码）
  tracker login-vision <验证码>  — OCS 验证码登录
  tracker daemon                 — 启动守护进程（定时自动检查）
  tracker detect <单号>          — 测试单号识别
"""
import sys
import logging
from pathlib import Path

# 确保项目根目录在 path 中
_project_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_project_dir))


def setup_logging(level="INFO"):
    logging.basicConfig(
        level=getattr(logging, level),
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main():
    setup_logging()

    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "add":
        if len(sys.argv) < 3:
            print("❌ 需要单号，用法: tracker add <单号> [备注]")
            sys.exit(1)
        from tracker.checker import add_package
        number = sys.argv[2]
        note = sys.argv[3] if len(sys.argv) > 3 else ""
        pkg, msg = add_package(number, note)
        print(msg)

    elif cmd == "list":
        from tracker.checker import list_packages
        pkgs = list_packages()
        if not pkgs:
            print("📭 暂无追踪中的包裹")
        else:
            from tracker.notify import STATUS_ICONS
            print(f"📋 共 {len(pkgs)} 个追踪包裹:\n")
            for p in pkgs:
                icon = STATUS_ICONS.get(p["status_category"], "📦")
                st = p["latest_status_text"] or "未查询"
                nt = f" | {p['note']}" if p["note"] else ""
                print(f"  [{p['id']}] {icon} {p['courier']} | {p['tracking_number']} | {st}{nt}")

    elif cmd == "check":
        from tracker.checker import run_check
        run_check()
        print("✅ 检查完成")

    elif cmd == "check-one":
        if len(sys.argv) < 3:
            print("❌ 需要单号")
            sys.exit(1)
        from tracker.couriers import detect, get_courier
        from tracker.notify import classify_status, STATUS_ICONS, STATUS_NAMES
        number = sys.argv[2]
        courier_name = detect(number)
        if not courier_name:
            print(f"❌ 无法识别单号 `{number}` 的快递公司")
            sys.exit(1)
        courier = get_courier(courier_name)
        print(f"🔍 正在查询 [{courier_name}] {number}...")
        try:
            result = courier["check"](number)
            if result and result.get("status"):
                cat = classify_status(result["status"])
                icon = STATUS_ICONS.get(cat, "📦")
                print(f"{icon} **{courier_name}** `{number}`")
                print(f"状态: **{STATUS_NAMES.get(cat, cat)}**")
                print(f"详情: {result['status']}")
                if result.get("event_time"):
                    print(f"时间: {result['event_time']}")
            else:
                print("❌ 未查询到状态信息")
        except Exception as e:
            print(f"❌ 查询失败: {e}")

    elif cmd == "remove":
        if len(sys.argv) < 3:
            print("❌ 需要包裹 ID")
            sys.exit(1)
        try:
            pkg_id = int(sys.argv[2])
        except ValueError:
            print(f"❌ 无效的 ID: {sys.argv[2]}")
            sys.exit(1)
        from tracker.checker import remove_package
        print(remove_package(pkg_id))

    elif cmd == "login":
        from tracker.couriers.ocs import login
        try:
            login()
        except Exception as e:
            print(str(e))

    elif cmd == "login-vision":
        if len(sys.argv) < 3:
            print("❌ 需要验证码，用法: tracker login-vision <验证码>")
            sys.exit(1)
        from tracker.couriers.ocs import login_with_captcha
        ok = login_with_captcha(sys.argv[2])
        if ok:
            print("✅ OCS 登录成功！")
        else:
            print("❌ OCS 登录失败，验证码可能错误")

    elif cmd == "daemon":
        from tracker.scheduler import start_scheduler
        start_scheduler()

    elif cmd == "detect":
        if len(sys.argv) < 3:
            print("❌ 需要单号")
            sys.exit(1)
        from tracker.couriers import detect
        result = detect(sys.argv[2])
        if result:
            print(f"✅ 识别为: {result}")
        else:
            print("❌ 无法识别")

    else:
        print(f"❌ 未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
