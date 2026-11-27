# CHANGELOG V1.1（迭代包）—— 六条纰漏，逐条可复算

本文件是 v1.1 标准件（`ganglion_v11.py`）的迭代变更记录。每条问题给出**可直接复算的验证方式**：
仓根跑 `python demo.py` 会按同样顺序打印修前/修后对比数字；单条测试名附在后面。

| # | 问题（修前行为） | 复算方式 | 修后行为 |
|---|---|---|---|
| 1 | 噪声字符集含无效转义 `\[`，Python 3.12+ 编译报 `SyntaxWarning`，将来变硬错误 | `python -W error::SyntaxWarning -c "import ganglion_v11"` → 无输出即绿；`demo.py` 第 1 段统计两版源码的 SyntaxWarning 数 | 手写字符集整条删除，改按 Unicode 类别剥标点；v1.1 源码 0 报警（`test_no_escape_warnings`） |
| 2 | processor 主动返回 `None`（判不了）被当结论入库，一整个保鲜期内不再重判 | 同一条待判内容连查 3 轮，processor 第 3 轮才给结论：v0 实际只重判 1 次（后两轮借出 None），v1.1 重判 3 次 | `None` = pending：落待判标记（含时间），下轮必重判，不占保鲜窗（`TestPendingNotFrozen` 4 条） |
| 3 | 哈希键只取剥噪后**前 64 字符**且不做 Unicode 归一：仅第 64 字后不同的两段内容撞同一个 key（假命中）；全角/半角、弯/直引号分裂成不同 key（漏命中） | `demo.py` 第 3 段：`"x"*100` vs `"x"*64+"截然不同的尾巴"` —— v0 同 key，v1.1 不同 key；`京Ａ１２３４５` vs `京A12345` —— v0 分裂，v1.1 同址 | 地址算法 v2（`addr_version="v2"`）：NFKC 归一 + 按 Unicode 类别(P\*/Z\*)剥标点空白 + 整串哈希不截断（`TestAddressV2` 4 条） |
| 4 | processor 返回非法判决值（`'对'` / `2.5` / 列表）原样入库，下一轮被当结论直接复用 | `demo.py` 第 4 段：v0 收下 `'对'`；v1.1 返回 `None` + 原因「判决值非法」，缓存 0 写入 | 判决值校验：只收 `True/False/0/1/None`，其余降级为 pending 并留痕（`TestVerdictValidation` 2 条） |
| 5 | 记忆只能是内存 dict，进程一停全部归零（重启丢数据） | `demo.py` 第 5 段：`Ganglion(path=...)` 写一笔后新建实例（模拟重启）读旧账直接命中；自定义容器注入并计到写入次数 | 存储可注入：`mem` 只需 `__contains__/__getitem__/__setitem__`；内置文件缓存（跨进程、写带锁）（`TestStorageInjection` 2 条 + `TestConcurrentWrite` 3 条） |
| 6 | 异常语义没写死：把 processor 抛错 catch 成 `0` 的实现，一次网络抖动变成一次误杀拦截 | `demo.py` 第 6 段：抛错的 processor —— v1.1 返回 `None`（未决），绝不落 `0`，且同 key 旧账一字不动 | 异常 = 判不了 = pending：返回 `None`、不写缓存、留痕进 `ganglion_v11.error.log`（`TestExceptionSemantics` 2 条 + `TestFailOpen` 3 条） |

## 兼容性说明

- 原件 `ganglion.py`（v0）依旧一字未动（tag `v0-original`，`tests/test_frozen_original.py` 钉住指纹）。
- **#3 是行为变更**：v1.1 的地址算法与 v0 不同尺，v0 时期已存的记忆 key 在 v1.1 下会失配（等价于清库重判，判决本身无损）。账本层（`ledger.py` 的 `addr()`）仍走 v0 尺，不受影响。
- #2/#4/#6 只收紧了 v1.1 自身的记账语义，v0 行为保持冻结原样。

## 版本状态

- `ganglion_v11.py` 148 行（≤150 上限钉住），纯标准库单文件。
- 测试：`tests/test_ganglion_v11.py` **45 passed**；公开面全量 **271 passed**；conformance **45/45**。
- `python demo.py` 一键复算六条对比，末行输出「全部对比项符合预期: 是」。
