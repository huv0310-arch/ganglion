"""神经节 v1.1 —— 万能标准件（原件 ganglion.py 冻结不动）。纯标准库单文件。
用法: g = Ganglion(mem={}) 或 Ganglion(path="g.json")；verdict, reason = g.check(内容, processor=fn)
    verdict: 1=通过 0=有问题 None=未决；g.last_age = 本次复用的旧结果年龄秒（没复用=None）
六条修复: A1 删无效转义字符集，改按 Unicode 类别剥标点；A2 地址算法 v2：NFKC + 剥 P*/Z* 类
    + 整串哈希不截断（全角/半角、弯/直引号同址）；A3 None = pending：落待判标记（含时间），
    下轮必重判，不占保鲜窗；A4 判决值校验：只收 True/False/0/1/None，其余降级为 pending 并留痕；
    A5 存储可注入（mem 只需 in/[]/=）；A6 processor 抛错 = pending，绝不 catch 成 0
四条接缝: S1 并发写保护（锁内重读重写+原子替换） S2 吞错留痕（异常写 .error.log，仍不抛）
    S3 默认 ttl 1800    S4 借出带账龄（reason 带 [记忆:Ns前]，同时写 g.last_age）
不做：不加业务词/配置项/插件系统，不做异步/跨进程锁。
"""
import hashlib, json, os, time, unicodedata

try:
    import msvcrt                        # Windows 文件锁
except ImportError: msvcrt = None
try:
    import fcntl                         # POSIX 文件锁
except ImportError: fcntl = None

addr_version = "v2"                      # 地址算法版本（A2），换代须改这里
_DEFAULT_TTL = 1800                      # S3
_ERROR_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ganglion_v11.error.log")   # S2

def _make_key(content):
    """内容 → 哈希键（A2 地址算法 v2）：NFKC → 剥 P*/Z* 类标点空白 → 整串 sha256 前8字节。"""
    s = unicodedata.normalize("NFKC", str(content or ""))
    s = "".join(c for c in s if unicodedata.category(c)[0] not in ("P", "Z"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]

def _log_error(action, exc):
    """S2 留痕：时间戳|动作|异常类型。写日志本身也绝不抛。"""
    try:
        with open(_ERROR_LOG, "a", encoding="utf-8") as fh:
            fh.write("%s | %s | %s: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), action, type(exc).__name__, exc))
    except Exception: pass

def _flock(fh, lock=True):
    """文件锁：Windows msvcrt / POSIX fcntl；都没有就退化为不锁（照常读写）。"""
    if msvcrt is not None:
        fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK if lock else msvcrt.LK_UNLCK, 1)  # 阻塞约10s上限
    elif fcntl is not None:
        fcntl.flock(fh, fcntl.LOCK_EX if lock else fcntl.LOCK_UN)

def _read_json(path, lock=False):
    """读文件缓存：不存在=空；坏了=当空+留痕（fail-open）。lock=True 先拿锁再开（防 WinError 5）。"""
    fh = None
    try:
        if lock: fh = open(path + ".lock", "a+"); _flock(fh)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}                        # 不存在=空，不留痕
    except Exception as e:
        _log_error("load:%s" % os.path.basename(path), e)
        return {}
    finally:
        if fh is not None:
            try: _flock(fh, False); fh.close()
            except Exception as e: _log_error("unlock", e)

def _locked_store(path, key, value):
    """S1 并发写保护：锁内【重读→改→os.replace 原子替换】，多进程同写不丢。失败留痕不抛。"""
    fh = None
    try:
        fh = open(path + ".lock", "a+"); _flock(fh)
        data = _read_json(path)                      # 已在锁内，不用再拿锁
        data[key] = value
        tmp = "%s.tmp%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False)
        for i in range(3):                           # Windows 上偶发占用，让一下再试
            try:
                os.replace(tmp, path)                # 原子落盘，读侧永远读到整本
                break
            except PermissionError:
                if i == 2: raise
                time.sleep(0.02)
    except Exception as e:
        _log_error("store:%s" % os.path.basename(path), e)
    finally:
        if fh is not None:
            try: _flock(fh, False); fh.close()
            except Exception as e: _log_error("unlock", e)

class Ganglion:
    """万能神经节。mem=同进程记忆（可注入任意 dict 样对象）；ttl=保鲜秒（0=永不过期）；path=文件缓存。"""
    def __init__(self, mem=None, ttl=_DEFAULT_TTL, path=None):
        self.mem, self.ttl, self.path = mem, ttl, path
        self.last_age = None                       # S4 本次复用的旧结果年龄（秒）；没复用 = None

    def _load(self):
        # 拿锁读：Windows 下读侧开着文件会让写侧 os.replace 报 WinError 5
        return _read_json(self.path, lock=True) if self.path is not None else self.mem

    def _store(self, key, entry, now):
        """A5：写入只依赖 __setitem__；存储不接受则留痕不抛。"""
        if self.path is not None: _locked_store(self.path, key, list(entry))
        elif self.mem is not None:
            try: self.mem[key] = entry
            except Exception as e: _log_error("store:mem", e)

    def check(self, content, processor=None):
        """主入口。返回 (verdict, reason)；verdict: 1=通过 / 0=有问题 / None=未决。"""
        if processor is None: processor = self._default_processor
        mem = self._load()
        key = _make_key(content) if mem is not None else None
        now, self.last_age = time.time(), None
        if key is not None and key in mem:   # 翻书（A3: pending 不可借用，下轮必重判）
            verdict, reason, stored_at = mem[key]
            age = now - stored_at
            if verdict is not None and (self.ttl == 0 or age < self.ttl):
                self.last_age = age                # S4 复用带年龄
                return verdict, "[记忆:%ds前] %s" % (int(age), reason)
        try:                                  # 检测（A6: 抛错=pending，绝不 catch 成 0）
            verdict, reason = processor(content)
        except Exception as e:
            _log_error("check:%s" % repr(str(content)[:32]), e)
            return None, "神经节检测异常: %s" % e
        if not (verdict is None or verdict is True or verdict is False or type(verdict) is int):  # A4: 非法判决值降级为 pending 并留痕
            _log_error("verdict:%r" % (verdict,), ValueError("非法判决值: %r" % (verdict,)))
            return None, "判决值非法(%r)，按待判处理" % (verdict,)
        if mem is not None:   # 打标（A3: pending 落标记带时间）
            self._store(key, (verdict, "pending:" + str(reason) if verdict is None else reason, now), now)
        return verdict, reason

    @staticmethod
    def _default_processor(content):
        return None, "无处理器"          # 占位——请传你自己的 processor

    def scan(self, items, processor=None):
        """批量扫描，返回 [(key, verdict, reason), ...]"""
        return [(_make_key(item),) + self.check(item, processor) for item in items]

    @staticmethod
    def health_check(name, probe_fn):
        """健康探针型：check(content) 忽略内容，只跑 probe_fn() -> (bool, str)。"""
        g = Ganglion()
        def _probe(_content):
            try:
                ok, msg = probe_fn()
                return (1 if ok else 0), "%s: %s" % (name, msg)
            except Exception as e:
                _log_error("probe:%s" % name, e)   # S2 留痕
                return 0, "%s: 检查异常 %s" % (name, e)
        g.check = lambda content=None, processor=None: _probe(content)
        return g
