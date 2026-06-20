"""内置调度器"""
import logging
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import get_config
from .checker import run_check

log = logging.getLogger("tracker")


def create_scheduler():
    """创建调度器"""
    cfg = get_config()
    sched_cfg = cfg.get("scheduler", {})

    times = sched_cfg.get("run_times", ["09:00", "13:00", "14:00"])
    days = sched_cfg.get("run_days", [1, 2, 3, 4, 5])  # 周一到周五
    tz = sched_cfg.get("timezone", "Asia/Shanghai")

    scheduler = BlockingScheduler(timezone=tz)

    for t in times:
        hour, minute = t.split(":")
        trigger = CronTrigger(
            hour=int(hour), minute=int(minute),
            day_of_week=",".join(str(d) for d in days),
            timezone=tz
        )
        scheduler.add_job(run_check, trigger, id=f"check_{t}",
                          name=f"快递检查 {t}", replace_existing=True,
                          max_instances=1, misfire_grace_time=300)

    log.info(f"调度器已配置: 每天 {', '.join(times)} (工作日)")
    return scheduler


def start_scheduler():
    """启动调度器"""
    scheduler = create_scheduler()
    log.info("快递追踪服务已启动")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("快递追踪服务已停止")
