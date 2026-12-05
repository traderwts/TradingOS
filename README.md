# TradingOS

面向实盘交易者的 **一体化工作台**（Windows · PyQt5）：把琐碎工具收成一个壳。

整合：

| 模块 | 做什么 |
|------|--------|
| **MARKET** | 行情：TradingView / 可选嵌入东财等终端 |
| **ACCOUNTS** | 交易账本：账户、策略、流水（本地 JSON） |
| **JOURNAL** | 交易日记 / 心态记录（与账本备注分离） |
| **FUNDAMENTALS** | 基本面资料区（可接本地目录 + 可选 AI） |
| **INDICATORS** | 量化/指标看板（注册本地 HTML，可点更新脚本） |
| **AGENTS** | 外部助手窗口嵌入（如桌面 Bot，可选） |

原则：**不绑架你的原有数据**。路径全走 `config/apps.yaml`；单模块失败不拖垮外壳。

> 本仓库是从个人环境剥离的 **完整可运行公开版**。不含真实账本、API Key、私有研究数据。

## 适合谁

- 做 A 股/主观+量化混合交易，讨厌十几个窗口来回切
- 想把「账本 + 日记 + 心态 + 行情 + 基本面 + 看板」放在同一套导航里
- 愿意本机配置路径，而不是 SaaS 一键云端

## 环境

- Windows 10/11
- Python 3.11+（需能装 PyQt5 / PyQtWebEngine）
- 可选：Node（若你接外部账本服务）、本地看板 HTML、东财等客户端

```bash
pip install -r requirements.txt
```

## 5 分钟启动

```bat
cd TradingOS
copy config\apps.example.yaml config\apps.yaml
copy config\settings.example.json config\settings.json
# 按需编辑 config\apps.yaml
python -m trading_os
```

或双击 `run.bat`（会自动生成缺失的配置文件）。

首次可用内置 `data/ledger_demo/hengji.json` 看账本结构；正式使用请改成你自己的 `ledger_root` / `ledger_json`。

## 配置说明（`config/apps.yaml`）

| 键 | 含义 |
|----|------|
| `eastmoney` / `grokbot` | 本机 EXE，留空则跳过嵌入 |
| `ledger_*` | 账本数据与本地 UI 端口 |
| `tradingview_url` | 网页行情 |
| `openstock_*` | 可选本地 OpenStock 终端 |
| `indicator_projects` | 指标 HTML 列表；可配 `update_script` |
| `fundamentals_root` | 基本面文件夹 |
| `deepseek_api_key` | **可选**；只放本地 `apps.yaml`，勿提交 |

私密覆盖也可另存 `config/apps.local.yaml`（已被 gitignore）。

## 目录结构

```
TradingOS/
  README.md
  requirements.txt
  run.bat
  config/
    apps.example.yaml      # 复制为 apps.yaml
    settings.example.json
  data/
    ledger_demo/           # 演示账本
    journal/               # 运行时生成
  assets/                  # 图标 / 背景
  trading_os/              # 主程序
    shell/                 # 顶栏、导航、主窗
    modules/               # 账本、日记、行情、指标、基本面…
    embed/                 # Windows 窗口嵌入
    web/                   # Qt WebEngine
```

## 模块怎么用（建议工作流）

1. **开盘前**：MARKET 看盘；JOURNAL 写一句今日计划/心态约束  
2. **交易中**：ACCOUNTS 记流水；需要时切指标看板  
3. **收盘后**：JOURNAL 复盘；FUNDAMENTALS 补标的笔记  
4. **研究时**：INDICATORS 挂你自己的因子/状态 HTML（或后续接量化脚本）

统一导出见壳内导出中心（不改你的原始文件，只复制/汇总）。

## 和「琐碎脚本堆」的区别

公开版目标是 **一个可安装的产品壳**：

- 导航固定、配置外置、演示数据可跑  
- 研究脚本、个人看板、实盘 JSON **不进仓库**，通过配置挂载  

你原来的 `量化交易路` 仍可本地保留；本目录是干净发布件。

## 安全

- 不要提交 `config/apps.yaml`（可能含路径与 Key）  
- 不要提交 `data/journal`、真实 `hengji.json`  
- 若 Key 曾写进旧配置，请在 DeepSeek 控制台轮换  

## License

自用/研究向完整版。发布到 GitHub 前请自行补充许可证与作者信息。
