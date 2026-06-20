"""快递公司注册与自动识别"""
import re

# 快递公司注册表
_COURIERS = {}


def register(name, detect_fn, check_fn, login_fn=None):
    """注册快递公司"""
    _COURIERS[name] = {
        "detect": detect_fn,
        "check": check_fn,
        "login": login_fn,
    }


def detect(tracking_number):
    """根据单号自动识别快递公司"""
    number = tracking_number.strip().replace(" ", "")
    for name, info in _COURIERS.items():
        if info["detect"](number):
            return name
    return None


def get_courier(name):
    """获取快递公司信息"""
    return _COURIERS.get(name)


def list_couriers():
    """列出所有已注册的快递公司"""
    return list(_COURIERS.keys())


# ── 导入并注册各快递公司 ──

def _init():
    from . import ocs, scorejp, sfexpress
    register("OCS", ocs.detect, ocs.check, ocs.login)
    register("流通王", scorejp.detect, scorejp.check)
    register("顺丰", sfexpress.detect, sfexpress.check)


_init()
