"""配置管理"""
import os
import yaml
from pathlib import Path
from dotenv import load_dotenv

_BASE_DIR = Path(__file__).resolve().parent.parent
_config = None
_env_loaded = False


def _ensure_env():
    """加载 .env 文件"""
    global _env_loaded
    if _env_loaded:
        return
    env_path = _BASE_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    # 也检查 Hermes 的 .env（作为 fallback）
    hermes_env = Path.home() / ".hermes" / ".env"
    if hermes_env.exists():
        load_dotenv(hermes_env, override=False)
    _env_loaded = True


def get_config():
    """加载配置文件，优先 local 覆盖"""
    global _config
    if _config is not None:
        return _config

    base_cfg = _BASE_DIR / "config.yaml"
    local_cfg = _BASE_DIR / "config.local.yaml"

    with open(base_cfg) as f:
        _config = yaml.safe_load(f)

    if local_cfg.exists():
        with open(local_cfg) as f:
            local = yaml.safe_load(f) or {}
        _deep_merge(_config, local)

    return _config


def _deep_merge(base, override):
    """递归合并配置"""
    for k, v in override.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def env(key, default=""):
    """读取环境变量"""
    _ensure_env()
    return os.environ.get(key, default)


def env_int(key, default=0):
    """读取整数环境变量"""
    v = env(key, str(default))
    try:
        return int(v)
    except ValueError:
        return default


def env_bool(key, default=False):
    """读取布尔环境变量"""
    v = env(key, "").lower()
    if v in ("true", "1", "yes"):
        return True
    if v in ("false", "0", "no"):
        return False
    return default


def env_list(key, default=None):
    """读取逗号分隔的列表"""
    v = env(key, "")
    if not v:
        return default or []
    return [x.strip() for x in v.split(",") if x.strip()]


def project_dir():
    """项目根目录"""
    return _BASE_DIR


def data_dir():
    """数据目录"""
    d = _BASE_DIR / "data"
    d.mkdir(exist_ok=True)
    return d
