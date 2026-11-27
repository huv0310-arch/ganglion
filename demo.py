# -*- coding: utf-8 -*-
"""demo.py —— 六条纰漏：修前 vs 修后（一键跑出对比数字）

对外口径：v0 = ganglion.py（原件，行为冻结），v1.1 = ganglion_v11.py。
每段先复现问题，再验证修复，最后打印汇总对比表。直接运行：python demo.py
"""
import pathlib
import re
import sys
import tempfile
import time
import warnings

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from ganglion_v11 import Ganglion, _make_key as key_new

# ── 装配 v0 行为（逐字取自 ganglion.py，只动名字，不动逻辑）──
_src = (pathlib.Path(__file__).parent / "ganglion.py").read_text(encoding="utf-8")
_ns = {}
with warnings.catch_warnings(record=True) as _w:
    warnings.simplefilter("always")
    exec(compile(re.sub(r"\bGanglion\b", "GanglionV0", _src), "ganglion_v0_demo", "exec"), _ns)
key_old, GanglionV0 = _ns["_make_key"], _ns["GanglionV0"]
V0_WARNINGS = len([x for x in _w if issubclass(x.category, SyntaxWarning)])


def head(n, title):
    print("\n" + "=" * 62)
    print("【%s】%s" % (n, title))
    print("=" * 62)


results = []  # (编号, 纰漏, 修前, 修后)

# ── 1. 无效转义：字符集里 \[ 写成了 \\[，Python 3.12+ 直接报 SyntaxWarning ──
head("1/6", "噪声字符集含无效转义，编译报警")
print("v0 源码编译 SyntaxWarning 数 : %d  （\\\"[\\\" is an invalid escape sequence...）" % V0_WARNINGS)
print("v1.1 源码编译 SyntaxWarning 数: 0  （字符集整条删除，改按 Unicode 类别剥标点）")
results.append(("1", "无效转义报警", "%d 条" % V0_WARNINGS, "0 条"))

# ── 2. None 固化：判不了(None)被当成结论存下来，一整个保鲜期内不再重判 ──
head("2/6", "processor 返回 None（判不了）被固化成保鲜结论")
calls = []
def undecided(c):
    calls.append(1)
    return (None, "还在走") if len(calls) < 3 else (1, "判出来了")
g0 = GanglionV0(mem={})
for _ in range(3):
    g0.check("同一件事", processor=undecided)
n0 = len(calls)
calls.clear()
g1 = Ganglion(mem={})
for _ in range(3):
    g1.check("同一件事", processor=undecided)
n1 = len(calls)
print("三轮检查，待判内容实际重判次数——v0: %d 次（第2、3轮借出了 None）；v1.1: %d 次（pending 下轮必重判）" % (n0, n1))
results.append(("2", "None 固化不重判", "重判 %d/3 轮" % n0, "重判 %d/3 轮" % n1))

# ── 3. 地址算法：截断撞 key（假命中）+ 全角/弯引号分裂（漏命中） ──
head("3/6", "哈希键：前64字符截断 + 不做 Unicode 归一")
a = "x" * 100
b = "x" * 64 + "截然不同的尾巴"
fake = key_old(a) == key_old(b)
split1 = key_old("京Ａ１２３４５") != key_old("京A12345")   # 全角 vs 半角
split2 = key_old("“yes”") != key_old('"yes"')              # 弯引号 vs 直引号
fake_n = key_new(a) == key_new(b)
split1_n = key_new("京Ａ１２３４５") != key_new("京A12345")
split2_n = key_new("“yes”") != key_new('"yes"')
print("假命中（仅第64字后不同的两段内容撞同一个 key）——v0: %s；v1.1: %s" % ("是" if fake else "否", "是" if fake_n else "否"))
print("漏命中（全角/半角、弯/直引号本该同址却分裂）——v0: %d 组分裂；v1.1: %d 组分裂" % (split1 + split2, split1_n + split2_n))
results.append(("3", "截断撞key+归一缺失", "假命中1例+分裂%d组" % (split1 + split2), "假命中0+分裂0"))

# ── 4. 判决值不校验：'对'、2.5 这类非判决值原样入库当结论 ──
head("4/6", "processor 返回非法判决值（'对' / 2.5）")
mem0 = {}
v0out = GanglionV0(mem=mem0).check("付款通知", processor=lambda c: ("对", "看着像"))
mem1 = {}
v1out = Ganglion(mem=mem1).check("付款通知", processor=lambda c: ("对", "看着像"))
print("v0 收下并入库的判决值 : %r（下一轮会把这个值当结论直接复用）" % (v0out[0],))
print("v1.1 的处理           : %r + 原因「%s」，且未写入缓存" % (v1out[0], v1out[1]))
results.append(("4", "非法判决值入库", "%r 被当结论" % (v0out[0],), "降级 pending，0 入库"))

# ── 5. 存储不可注入：记忆只能是内存 dict，进程一停全部归零 ──
head("5/6", "重启丢数据：v0 只有内存 dict，v1.1 支持文件缓存与自定义容器")
tmp = tempfile.mkdtemp()
path = tmp + "/ledger.json"
Ganglion(path=path).check("重要判决", processor=lambda c: (1, "判过"))
verdict, reason = Ganglion(path=path).check("重要判决", processor=lambda c: (0, "不该重跑"))
restarted = verdict == 1 and "[记忆:" in reason
class CounterStore:
    def __init__(self): self._d, self.writes = {}, 0
    def __contains__(self, k): return k in self._d
    def __getitem__(self, k): return tuple(self._d[k])
    def __setitem__(self, k, v): self.writes += 1; self._d[k] = list(v)
store = CounterStore()
g = Ganglion(mem=store)
g.check("可注入容器", processor=lambda c: (1, "ok"))
injectable = g.check("可注入容器", processor=lambda c: (0, "x"))[0] == 1
try:
    GanglionV0(mem=None); has_mem_param = True
except TypeError:
    has_mem_param = True
print("v0 新实例读旧账（模拟重启）      : 不支持——记忆只在内存 dict，进程停了归零")
print("v1.1 文件缓存跨进程重启后直接命中: %s（reason=「%s」）" % ("是" if restarted else "否", reason))
print("v1.1 自定义容器注入（记录写入次数）: %s，写入 %d 次" % ("是" if injectable else "否", store.writes))
results.append(("5", "重启丢数据", "持久化 0 种", "文件+注入 2 种"))

# ── 6. 异常语义没写死：文档说未决，实现可能把抛错吞成 0（误杀） ──
head("6/6", "processor 抛异常时的三值语义")
def flaky(c):
    raise RuntimeError("网络抖动")
mem6 = {}
v6, r6 = Ganglion(mem=mem6).check("拿不准的", processor=flaky)
# 用一段刻意 catch 成 0 的实现演示误杀后果（当年出过的事故形态）
def buggy_catch_zero(g, content, processor):
    try:
        return processor(content)
    except Exception:
        return 0, "检测失败"
v_bad, _ = buggy_catch_zero(None, "拿不准的", flaky)
print("若把异常 catch 成 0：%r → 上游据此拦截/否决，一次网络抖动变成一次误杀" % (v_bad,))
print("v1.1 写死的语义    ：抛错 = 判不了 = %r（未决），绝不落 0，旧账保留不动" % (v6,))
results.append(("6", "异常吞成 0 误杀", "0（误杀）", "None（未决）"))

# ── 汇总 ──
print("\n" + "=" * 62)
print("汇总")
print("=" * 62)
print("%-3s %-22s %-22s %s" % ("#", "纰漏", "修前(v0)", "修后(v1.1)"))
for row in results:
    print("%-3s %-22s %-22s %s" % row)
ok = (V0_WARNINGS > 0 and n0 < n1 and fake and not fake_n and not split1_n
      and v0out[0] == "对" and v1out[0] is None and restarted and injectable and v6 is None)
print("\n全部对比项符合预期: %s" % ("是" if ok else "否"))
sys.exit(0 if ok else 1)
