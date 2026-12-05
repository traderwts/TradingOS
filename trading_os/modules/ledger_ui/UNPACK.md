# 原账本（hengji）解包说明

数据文件（唯一权威）：`D:\衡纪\hengji\data\hengji.json`  
原服务：`server.mjs` → GET/PUT `/api/ledger`，写入时同步 `data/backup/hengji-YYYY-MM-DD.json`

## JSON 结构

```
{
  accounts: [{ id, name }],
  strategies: [{
    id, type: "swing"|"free", accountId, title,
    status: "pending"|"open"|"closed",
    direction: "long"|"short",
    overview, entry, takeProfit, stopLoss,
    reasons: [{ id, text, mark: "yes"|"no" }],
    notes: [{ id, title, body }],
    fills: [{ id, side: "buy"|"sell", qty, price }],
    closePrice, closeKind: "tp"|"sl"|null,
    judgment: "rational"|"irrational"|null
  }],
  records: [{
    id: accountId+":"+date, accountId, date, balance,
    flows: [{ id, kind, amount, note }],
    benchmark: number|null   // 小数，如 -0.0134 = -1.34%
  }],
  view, id   // UI 导航状态
}
```

flows.kind: `deposit|withdraw|interest|otherIn|otherOut`

## 视图

| view | 页面 |
|---|---|
| home | 全景：总资产、账户列表、进行中策略 |
| accounts | 账户列表 |
| account | 账户详情：日历日/月/年、收益曲线、统计、策略、每日记录、删除 |
| strategies | 策略列表 |
| strategy | 策略详情：波段价位/凯利、成交、止盈止损、理由勾叉、多页笔记 |

## 核心算法（须保持一致）

- `netFlow`：出金/otherOut 为负
- `seriesOf`：按日余额差分得 pnl/ret，扣资金流
- `stats`：累计收益、最大回撤、夏普×√252、波动×√252
- `bookOf`：成交持仓/成本/已实现
- `moneyPnl` / `unitPnl` / `tradeStats`：平仓盈亏与胜率盈亏比
- `kelly` / `plannedRR` / `directionOf`：波段仓位建议

## 重做原则

- UI 可全新（Trading OS 黑白终端风）
- 读写同一 JSON，字段不增不删不改名
- 业务交互与计算与源码一致
