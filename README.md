# Courier Tracker

独立运行的快递追踪服务，自动识别快递公司，定时查询物流状态，变化时通知。

**设计参考 [Paqq](https://github.com/doprdele/paqq) 项目，经过审计和优化。**

## 特性

- **自动识别快递公司** — 输入单号自动判断是 OCS、顺丰还是流通王
- **定时自动查询** — 工作日 9:00/13:00/14:00 自动检查
- **状态变化通知** — 有更新时推送到飞书或邮件
- **签收后保留记录** — 已签收包裹保留历史，可随时查看
- **重试机制** — 查询失败自动重试（指数退避）
- **零外部依赖** — 所有查询通过爬虫完成，无需付费 API

## 支持的快递公司

| 快递公司 | 单号格式 | 查询方式 | 费用 |
|---------|---------|---------|------|
| OCS | 11位数字（可带连字符） | 浏览器爬虫（CDP） | 免费 |
| 顺丰(SF Express) | 12-15位纯数字 | 浏览器爬虫（CDP） | 免费 |
| 流通王(ScoreJP) | 10位以上纯数字 | WebSocket 爬虫 | 免费 |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填写 OCS 账号密码

# 3. 添加追踪（自动识别快递公司）
python3 run.py add 37-871-066-450 "发给PAL的文件"

# 4. 查看所有追踪
python3 run.py list

# 5. 手动检查一次
python3 run.py check

# 6. 启动守护进程（定时自动检查）
python3 run.py daemon
```

## CLI 命令

| 命令 | 说明 |
|-----|------|
| `add <单号> [备注]` | 添加追踪（自动识别快递公司） |
| `list` | 查看所有追踪中的包裹 |
| `check` | 手动检查所有包裹状态 |
| `check-one <单号>` | 查询单个单号 |
| `remove <id>` | 移除追踪 |
| `detect <单号>` | 测试单号识别 |
| `login` | OCS 登录（获取验证码截图） |
| `login-vision <验证码>` | OCS 验证码登录 |
| `daemon` | 启动守护进程 |

## 配置

### 调度时间

编辑 `config.yaml`：

```yaml
scheduler:
  run_times: ["09:00", "13:00", "14:00"]
  run_days: [1, 2, 3, 4, 5]  # 周一到周五
```

### 通知方式

**飞书通知（通过 Hermes API）：**
```yaml
notify:
  hermes:
    enabled: true
```

**邮件通知：**
```yaml
notify:
  email:
    enabled: true
    to:
      - "your@email.com"
```

### 环境变量

```bash
# OCS 账号（必填）
OCS_PHONE=your_phone_number
OCS_PASSWORD=your_password

# Hermes API（飞书通知用）
HERMES_API_URL=http://localhost:8642
HERMES_API_KEY=your_api_key
HERMES_NOTIFY_TARGET=feishu:oc_xxxxx

# 邮件通知（可选）
SMTP_HOST=smtp.qq.com
SMTP_PORT=465
SMTP_USER=your@email.com
SMTP_PASSWORD=your_smtp_password
SMTP_USE_SSL=true
```

## 部署为系统服务

```bash
# 安装服务
sudo cp courier-tracker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable courier-tracker
sudo systemctl start courier-tracker

# 查看状态
sudo systemctl status courier-tracker

# 查看日志
journalctl -u courier-tracker -f
```

## 核心逻辑

```
启动
  │
  ├─ 检查数据库是否有活跃包裹（未签收）
  │   └─ 无包裹 → 静默退出，零资源消耗
  │
  ├─ 有包裹 → 按调度时间执行查询
  │   ├─ 加载 Cookie（如需）
  │   ├─ 查询物流状态（带重试）
  │   ├─ 状态变化 → 发送通知
  │   └─ 已签收 → 标记 delivered_at，保留记录
  │
  └─ 完成，等待下次调度
```

## 项目结构

```
courier-tracker/
├── run.py              # CLI 入口
├── config.yaml         # 配置文件
├── .env                # 环境变量（敏感信息）
├── requirements.txt    # Python 依赖
├── courier-tracker.service  # systemd 服务文件
├── data/
│   └── tracker.db      # SQLite 数据库
├── logs/
│   └── tracker.log     # 运行日志
└── tracker/
    ├── __init__.py
    ├── cli.py          # CLI 命令解析
    ├── config.py       # 配置管理
    ├── db.py           # 数据库操作
    ├── cdp.py          # 浏览器自动化（CDP）
    ├── notify.py       # 通知模块（飞书+邮件）
    ├── scheduler.py    # 调度器
    ├── checker.py      # 核心检查逻辑
    └── couriers/
        ├── __init__.py     # 快递公司注册
        ├── ocs.py          # OCS（需登录）
        ├── scorejp.py      # 流通王
        └── sfexpress.py    # 顺丰
```

## 数据库表

**packages** — 追踪中的包裹
| 字段 | 说明 |
|------|------|
| id | 主键 |
| courier | 快递公司（ocs/scorejp/sfexpress） |
| tracking_number | 单号 |
| note | 备注 |
| status_category | 状态分类（pending/in_transit/delivered） |
| latest_status_text | 最新状态文本 |
| delivered_at | 签收时间（已签收才有） |
| is_active | 是否活跃（1=活跃，0=已删除） |
| added_at | 添加时间 |
| last_check_at | 上次检查时间 |

**check_log** — 查询历史
| 字段 | 说明 |
|------|------|
| id | 主键 |
| package_id | 关联包裹 ID |
| status_text | 状态文本 |
| status_category | 状态分类 |
| checked_at | 查询时间 |

## 设计参考

本项目参考了 [Paqq](https://github.com/doprdele/paqq) 项目的设计：

- **签收后保留记录** — 不删除已签收包裹，保留完整历史
- **重试机制** — 查询失败时指数退避重试
- **结构化通知** — 状态对比 + 追踪链接

## License

[GNU General Public License v2.0](LICENSE)
