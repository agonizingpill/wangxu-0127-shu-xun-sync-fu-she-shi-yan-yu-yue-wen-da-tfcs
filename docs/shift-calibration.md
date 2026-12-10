# 交班校准单（三座光束站）

值班员交班时核对甲、乙、丙三座光束站的能量登记，为下一班开具唯一一张校准单。
本模块在既有“束询”命令/持久化架构上新增 `domain/shift.py` 与迁移
`domain/migrations/060_shift_calibration.sql`，所有能力同时经 CLI（`python3 -m app call ...`）
与 HTTP（`POST /commands/<命令>`）暴露。

## 业务口径

- 标称读数 **840** 记 **84 分**：`分 = 读数 / 10`。
- 读数以整数“格”为刻度，**1 格 = 1 个读数单位**；合格带为
  `|读数 - 840| <= 5` 格，即读数区间 `[835, 845]`。“五格以内”含恰好 5 格的边界。
- 班分 = 该站当班全部 64 笔登记读数的算术平均 ÷ 10。单次低值（835 → 83.5 分）
  不是班分。

种子班次 `S1`（三站各 64 笔，共 192 笔）严格按叙述落数：

| 站 | 登记分布 | 均值读数 | 班分 | 最大偏离 | 判定 |
|---|---|---|---|---|---|
| 甲站 `beam-jia` | 835×32、845×32 | 840 | **84** | 5（边界，合格） | 合格，不占名额 |
| 乙站 `beam-yi` | 830×64 | 830 | 83 | 10（每笔越限） | 系统性低十格 → **选中校准** |
| 丙站 `beam-bing` | 840×63、860×1（`bing-exp-037`） | 840.3125 | 84.03125 | 20（仅一笔） | 单次实验异常 → 重做该实验，列为残留风险 |

下一班 `S2` 种子为三站各 64 笔全部 840（乙已校准、丙异常实验已重做），
用于验证“全在五格以内 → 空单交班”。

## 选站与单据规则

1. 全部登记都在带内 → 签发 `kind=empty` 空单，不暂停任何站。
2. 存在越限站时，优先选择“每笔同向越限”的系统性站级偏移站（覆盖面/最大偏离排序兜底），
   唯一校准名额授予 **乙站 `CO-S1`**。
3. 其余越限站写入单据 `decision.risks`：丙站 `bing-exp-037` 的风险是
   +20 格异常记录在重做/更正入账前残留，可能污染班分汇总与质控引用；
   若重做后偏差复现，再升级为站级校准。
4. 签发即向 `station_booking_holds` 写入乙站 `suspended` 记录；
   `domain.proposals.apply` 在保存提案前检查该闸门，乙站新提案返回
   `409 booking_suspended`，甲、丙照常。校准完成可用 `resume-booking` 恢复。
5. 校准单按 `shift_id` 唯一：重复签发返回同一 `order_ref`（视图带 `replayed=true`），
   不新增单据、不新增暂停记录；配合 `Idempotency-Key` 时 dispatch 还会原样返回首发结果。
6. 签单后到达的更正经 `record-energy-correction` 入 `energy_corrections` 队列，
   状态 `deferred`、`deferred_to_shift=S2`，不回改原始登记与已签发单据。

## 命令

| 命令 | 角色 | 主要入参 | 说明 |
|---|---|---|---|
| `shift-result`（别名 `calibration-result`） | 全部 | `shift_id`（默认 `S1`） | 当班校准结果热查询：聚合、判定、已签单、预约状态 |
| `list-energy-registrations`（别名 `list-registrations`） | 全部 | `shift_id`, `station_ref?`, `limit?` | 逐笔登记 |
| `issue-calibration-order`（别名 `calibration-order`、`issue-shift-order`） | operator/admin | `shift_id`, `order_ref?`, `next_shift_id?` | 核验并签发/查回校准单 |
| `inspect-calibration-order`（别名 `inspect-shift-order`） | 全部 | `order_ref` 或 `shift_id` | 读取原单（含 Markdown 正文与暂停/更正） |
| `list-calibration-orders`（别名 `list-shift-orders`） | 全部 | `limit?` | 单据清单 |
| `record-energy-correction`（别名 `record-correction`） | operator/admin | `correction_ref`, `shift_id`, `station_ref`, `experiment_ref`, `corrected_reading`, `reason` | 晚到更正入下一班队列 |
| `list-energy-corrections`（别名 `list-corrections`） | 全部 | `shift_id?`, `status?` | 更正队列 |
| `resume-booking`（别名 `resume-station-booking`） | operator/admin | `station_ref`, `reason?` | 校准完成后恢复该站提案受理 |
| `proposal`（既有命令） | operator/admin | 同原字段，`beams` 指向被暂停站 | 命中暂停闸门时 409 |

快速体验：

```sh
python3 -m app seed                      # 装 desk 夹具 + 三站交班场景到 data/service.sqlite3
python3 -m app call shift-result --body '{"shift_id":"S1"}'
python3 -m app call issue-calibration-order --body '{"shift_id":"S1"}' --role operator --request-key CO-S1
python3 -m app call issue-calibration-order --body '{"shift_id":"S1"}' --role operator   # 查回原单
python3 -m app call proposal --body '{"ref":"p1","team_key":"beam-yi","beam_key":"beam-yi","hours":6,"teams":"team-yi","beams":"beam-yi"}' --role operator
python3 -m app call record-energy-correction --body '{"correction_ref":"corr-1","shift_id":"S1","station_ref":"beam-bing","experiment_ref":"bing-exp-037","corrected_reading":840,"reason":"重做更正"}' --role operator
python3 -m app call issue-calibration-order --body '{"shift_id":"S2"}' --role operator    # 空单
```

## 性能验收

任务要求：三站各 64 笔登记时，在光束站记录里连查 100 次当班校准结果，
至少 95 次耗时不超过 8 毫秒。热路径 `domain.shift.shift_result` 使用
`(shift_id, station_ref, seq)` 索引上的 SQL 聚合，基准见
`domain.shift.benchmark_queries` 与 `tests/test_shift_performance.py`。

```sh
python3 -m app bench-shift                 # 对默认库连查 100 次，输出分位数与 pass
python3 scripts/shift_benchmark.py         # 独立脚本（默认临时库自动播种）
python3 -m pytest tests/test_shift_performance.py -q
```

本机实测（容器内、192 行）100 次全部低于 1 ms（p95 ≈ 0.2–0.4 ms，max < 1 ms），
远超 95/100 ≤ 8 ms 的线。

## 完整交班回放与校准单产物

```sh
python3 scripts/run_handover.py --out-dir /workspace
python3 -m app handover --out-dir artifacts
```

回放依次执行：签 `CO-S1` → 同键/自然重试查回原单 → 三站提案闸门（乙 409、甲丙成功）
→ 丙站晚到更正入队 → 更正后重试仍查回原单且正文冻结 → 恢复乙站 →
`S2` 空单 → 100 次性能基准，并写出 `校准单.md` 与 `calibration-order.json`。
对应断言见 `tests/test_shift_handover.py`。

## 持久化

新表随 `domain/migrations/060_shift_calibration.sql` 在 `runtime.storage.initialize`
中按迁移顺序自动应用（WAL、外键开启）。每次成功命令仍在同一事务内写
`service_events`；带 `Idempotency-Key` 的变更由 `service_replies` 缓存原结果。
