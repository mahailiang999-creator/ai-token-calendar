from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from formatters import format_countdown_cn, format_reset_time_cn, parse_reset_timestamp


@dataclass
class DayUsage:
    gem: int = 0
    cla: int = 0
    gpt: int = 0
    input_tokens: int = 0
    cache_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    archived_threads: int = 0

    @property
    def total(self) -> int:
        return self.gem + self.cla + self.gpt

    def value_for_tab(self, tab: str) -> int:
        if tab == "gem":
            return self.gem
        if tab == "cla":
            return self.cla
        if tab == "gpt":
            return self.gpt
        return self.total


@dataclass
class QuotaItem:
    key: str
    label: str
    percent: Optional[int] = None  # 剩余百分比 0~100，None 表示暂无数据
    reset_text: str = "--"
    source: str = ""
    detail: str = ""


@dataclass
class DashboardSnapshot:
    daily: Dict[str, DayUsage] = field(default_factory=dict)
    quotas: Dict[str, QuotaItem] = field(default_factory=dict)
    has_antigravity: bool = True
    has_codex: bool = True
    agy_status: str = "unknown"  # ok | missing_cli | not_logged_in | error
    agy_message: str = ""
    codex_status: str = "unknown"
    updated_at: str = ""
    ag_activity_changed: bool = False
    agy_needs_retry: bool = False


def _iso_to_local_day(ts: Optional[str]) -> Optional[str]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d")
    except Exception:
        return ts[:10] if len(ts) >= 10 else None


def find_agy_executable() -> Optional[str]:
    """在官方默认路径与 PATH 中查找 agy CLI 可执行文件（兼容 Windows / macOS / Linux）。"""
    found = shutil.which("agy")
    if found:
        return found
    home = Path.home()
    if os.name == "nt":
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData/Local")))
        candidates = [
            local_app / "agy" / "bin" / "agy.exe",
            home / ".local" / "bin" / "agy.exe",
            home / ".gemini" / "bin" / "agy.exe",
        ]
    else:
        candidates = [
            Path("/opt/homebrew/bin/agy"),
            Path("/usr/local/bin/agy"),
            home / ".local" / "bin" / "agy",
            home / ".gemini" / "bin" / "agy",
            home / ".agy" / "bin" / "agy",
            home / "Library" / "Application Support" / "agy" / "bin" / "agy",
        ]
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _parse_percent(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        if 0.0 < num <= 1.0:
            num *= 100.0
        return max(0, min(100, int(round(num))))
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", str(val))
    if m:
        return max(0, min(100, int(round(float(m.group(1))))))
    try:
        num = float(str(val).strip())
        if 0.0 < num <= 1.0:
            num *= 100.0
        return max(0, min(100, int(round(num))))
    except ValueError:
        return None


def _extract_agy_quotas_from_json(payload: Any) -> Dict[str, Tuple[Optional[int], str, Optional[float]]]:
    """兼容不同版本的 `agy usage --json` 输出格式，提取 Gemini 与 Claude 的 5时/周剩余额度与重置时间戳。"""
    results: Dict[str, Tuple[Optional[int], str, Optional[float]]] = {}

    def walk(node: Any, path_hint: str = "") -> None:
        if isinstance(node, list):
            for idx, item in enumerate(node):
                walk(item, path_hint)
            return
        if not isinstance(node, dict):
            return

        # 收集当前节点的文本上下文判断模型分组和窗口类型
        label_parts = [
            path_hint,
            str(node.get("modelGroup", "")),
            str(node.get("model_group", "")),
            str(node.get("group", "")),
            str(node.get("model", "")),
            str(node.get("name", "")),
            str(node.get("label", "")),
            str(node.get("limit", "")),
            str(node.get("limitType", "")),
            str(node.get("limit_type", "")),
            str(node.get("window", "")),
            str(node.get("period", "")),
            str(node.get("id", "")),
        ]
        ctx = " ".join(label_parts).lower()

        is_claude = any(k in ctx for k in ("claude", "anthropic", "third_party", "third-party", "partner"))
        is_gemini = "gemini" in ctx and not is_claude

        is_5h = any(k in ctx for k in ("5h", "5-hour", "5_hour", "five_hour", "five-hour", "five hour", "300"))
        is_wk = any(k in ctx for k in ("week", "7d", "7-day", "10080"))

        rem_pct: Optional[int] = None
        for k in (
            "remainingPercent",
            "remaining_percent",
            "remainingFraction",
            "remaining_fraction",
            "remainingPct",
            "remaining_pct",
            "leftPercent",
            "left_percent",
            "remaining",
            "percentRemaining",
        ):
            if k in node and node[k] is not None:
                rem_pct = _parse_percent(node[k])
                if rem_pct is not None:
                    break

        if rem_pct is None:
            for k in ("usedPercent", "used_percent", "usedFraction", "used_fraction", "usagePercent"):
                if k in node and node[k] is not None:
                    used = _parse_percent(node[k])
                    if used is not None:
                        rem_pct = max(0, min(100, 100 - used))
                        break

        reset_raw = None
        for k in (
            "resetTime",
            "reset_time",
            "resetsAt",
            "resets_at",
            "resetAt",
            "reset_at",
            "resetIn",
            "reset_in",
            "nextReset",
        ):
            if k in node and node[k] not in (None, ""):
                reset_raw = node[k]
                break

        if rem_pct is not None and (is_gemini or is_claude) and (is_5h or is_wk):
            prefix = "cla" if is_claude else "gem"
            suffix = "5h" if is_5h else "wk"
            slot = f"{prefix}_{suffix}"
            reset_ts = parse_reset_timestamp(reset_raw)
            reset_str = format_reset_time_cn(reset_ts if reset_ts is not None else reset_raw) if reset_raw is not None else "正常"
            if slot not in results or (
                results[slot][0] is not None and rem_pct < results[slot][0]
            ):
                results[slot] = (rem_pct, reset_str, reset_ts)

        # 继续向下递归，携带当前分组信息
        next_hint = ctx if (is_gemini or is_claude) else path_hint
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                walk(v, f"{next_hint} {k}")

    walk(payload)
    return results


def _extract_agy_quotas_from_text(text: str) -> Dict[str, Tuple[Optional[int], str, Optional[float]]]:
    """兜底解析 `agy usage` 纯文本输出。"""
    results: Dict[str, Tuple[Optional[int], str, Optional[float]]] = {}
    current_group = ""
    for line in text.splitlines():
        low = line.lower()
        if "claude" in low or "partner" in low:
            current_group = "cla"
        elif "gemini" in low:
            current_group = "gem"

        is_5h = any(k in low for k in ("5-hour", "5 hour", "5h", "five-hour"))
        is_wk = "week" in low
        m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
        if current_group and (is_5h or is_wk) and m_pct:
            pct = max(0, min(100, int(round(float(m_pct.group(1))))))
            m_rst = re.search(r"(?:reset[s]?\s*(?:in|at)?\s*[: ]+)([^\n,|]+)", line, re.IGNORECASE)
            raw_rst = m_rst.group(1).strip() if m_rst else None
            rst_ts = parse_reset_timestamp(raw_rst)
            rst = format_reset_time_cn(rst_ts if rst_ts is not None else raw_rst) if raw_rst else "正常"
            slot = f"{current_group}_{'5h' if is_5h else 'wk'}"
            results[slot] = (pct, rst, rst_ts)
    return results


class DataCollector:
    """带文件 mtime/size 增量缓存的双端数据采集器。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ag_cache: Dict[str, Tuple[float, int, Dict[str, DayUsage]]] = {}
        self._ag_total_tokens_last: Optional[int] = None
        self._codex_cache: Dict[
            str,
            Tuple[float, int, Dict[str, DayUsage], Optional[Tuple[str, Dict[str, Any]]], Set[str]],
        ] = {}
        # Codex SQLite 历史归档缓存：(mtime_sig, last_check_ts, list[(thread_id, day, tokens)])
        self._codex_db_sig: Optional[Tuple[str, float, int]] = None
        self._codex_db_last_check: float = 0.0
        self._codex_db_rows: List[Tuple[str, str, int]] = []
        self._cached_agy_quotas: Dict[str, Tuple[Optional[int], str, Optional[float]]] = {}
        self._agy_status: str = "unknown"
        self._agy_message: str = ""
        self._agy_last_ok_at: str = ""
        self._agy_needs_retry: bool = False

    def _scan_antigravity_file(self, filepath: str) -> Dict[str, DayUsage]:
        daily: Dict[str, DayUsage] = {}
        with open(filepath, "r", encoding="utf-8", errors="ignore") as fp:
            for line in fp:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                in_t = int(obj.get("input_tokens") or 0)
                ca_t = int(obj.get("cache_read_tokens") or 0)
                out_t = int(obj.get("output_tokens") or 0)
                tot = in_t + ca_t + out_t
                if tot <= 0:
                    continue
                day = _iso_to_local_day(obj.get("created_at"))
                if not day:
                    continue
                bucket = daily.setdefault(day, DayUsage())
                bucket.input_tokens += in_t
                bucket.cache_tokens += ca_t
                bucket.output_tokens += out_t
                bucket.calls += 1
                model = str(obj.get("model") or "").lower()
                if "claude" in model:
                    bucket.cla += tot
                elif "gpt" in model or "openai" in model:
                    bucket.gpt += tot
                else:
                    bucket.gem += tot
        return daily

    def _scan_codex_file(
        self, filepath: str
    ) -> Tuple[Dict[str, DayUsage], Optional[Tuple[str, Dict[str, Any]]], Set[str]]:
        daily: Dict[str, DayUsage] = {}
        seen_resp: Set[str] = set()
        thread_ids: Set[str] = set()
        latest_rl: Optional[Tuple[str, Dict[str, Any]]] = None

        # 从文件名末尾提取 UUID 作为 thread_id 兜底（如 rollout-2026-12-25T09-06-43-<uuid>.jsonl）
        m_uuid = re.search(
            r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$",
            filepath,
            re.IGNORECASE,
        )
        if m_uuid:
            thread_ids.add(m_uuid.group(1).lower())

        with open(filepath, "r", encoding="utf-8", errors="ignore") as fp:
            for line in fp:
                if not line.strip():
                    continue
                if '"token_usage_record"' not in line and '"rate_limits"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ev_type = obj.get("type")
                payload = obj.get("payload")
                if not isinstance(payload, dict):
                    continue

                if ev_type == "token_usage_record":
                    tid = payload.get("thread_id")
                    if isinstance(tid, str) and tid:
                        thread_ids.add(tid.lower())
                    rid = payload.get("response_id")
                    if rid:
                        if rid in seen_resp:
                            continue
                        seen_resp.add(rid)
                    usage = payload.get("usage") or {}
                    inp = int(usage.get("input_tokens") or 0)
                    cached = int(usage.get("cached_input_tokens") or 0)
                    outp = int(usage.get("output_tokens") or 0)
                    tot = int(usage.get("total_tokens") or (inp + outp))
                    if tot <= 0:
                        continue
                    day = _iso_to_local_day(obj.get("timestamp"))
                    if not day:
                        continue
                    bucket = daily.setdefault(day, DayUsage())
                    bucket.gpt += tot
                    bucket.input_tokens += max(0, inp - cached)
                    bucket.cache_tokens += cached
                    bucket.output_tokens += outp
                    bucket.calls += 1

                elif ev_type == "event_msg" and payload.get("rate_limits"):
                    ts = str(obj.get("timestamp") or "")
                    rl = payload.get("rate_limits")
                    if isinstance(rl, dict) and (latest_rl is None or ts > latest_rl[0]):
                        latest_rl = (ts, rl)

        return daily, latest_rl, thread_ids

    def _find_codex_state_db(self) -> Optional[str]:
        candidates = glob.glob(os.path.expanduser("~/.codex/state_*.sqlite"))
        if not candidates:
            return None
        # 优先选择最新修改的 state_*.sqlite（例如 state_5.sqlite）
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        return candidates[0]

    def _load_codex_sqlite_history(self, force: bool = False) -> List[Tuple[str, str, int]]:
        """只读临时拷贝读取 Codex state_*.sqlite 中已清理 jsonl 的早期历史线程，零锁竞争。"""
        now_m = time.monotonic()
        if not force and self._codex_db_rows and (now_m - self._codex_db_last_check) < 300.0:
            return self._codex_db_rows

        db_path = self._find_codex_state_db()
        if not db_path or not os.path.isfile(db_path):
            return []

        try:
            st_db = os.stat(db_path)
            wal_path = db_path + "-wal"
            wal_mtime = os.path.getmtime(wal_path) if os.path.exists(wal_path) else 0.0
            sig = (db_path, max(st_db.st_mtime, wal_mtime), st_db.st_size)
        except OSError:
            return self._codex_db_rows

        self._codex_db_last_check = now_m
        if not force and self._codex_db_sig == sig and self._codex_db_rows:
            return self._codex_db_rows

        rows_out: List[Tuple[str, str, int]] = []
        try:
            with tempfile.TemporaryDirectory(prefix="codex_ro_") as td:
                dst = os.path.join(td, "state.sqlite")
                shutil.copy2(db_path, dst)
                for ext in ("-wal", "-shm"):
                    src_ext = db_path + ext
                    if os.path.exists(src_ext):
                        try:
                            shutil.copy2(src_ext, dst + ext)
                        except OSError:
                            pass
                con = sqlite3.connect(dst)
                try:
                    cur = con.cursor()
                    cols = {r[1] for r in cur.execute("PRAGMA table_info(threads)").fetchall()}
                    if {"id", "created_at", "tokens_used"}.issubset(cols):
                        for tid, created_at, tokens_used in cur.execute(
                            "SELECT id, created_at, tokens_used FROM threads WHERE tokens_used > 0"
                        ):
                            if not tid or not created_at or not tokens_used:
                                continue
                            ts = float(created_at)
                            if ts > 1e12:
                                ts /= 1000.0
                            day = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().strftime("%Y-%m-%d")
                            rows_out.append((str(tid).lower(), day, int(tokens_used)))
                finally:
                    con.close()
            self._codex_db_sig = sig
            self._codex_db_rows = rows_out
        except Exception:
            # 读取异常时保留上次成功缓存，绝不影响主流程
            pass
        return self._codex_db_rows

    def refresh_agy_quotas(self) -> bool:
        """通过官方 `agy usage --json` 静默获取 Gemini 与 Claude 的实时额度（带自动重试与失败保底）。"""
        agy_exe = find_agy_executable()
        if not agy_exe:
            with self._lock:
                self._agy_status = "missing_cli"
                self._agy_message = "未安装 agy CLI（右键托盘可一键安装并登录以显示实时额度）"
                self._cached_agy_quotas = {}
                self._agy_needs_retry = False
            return False

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        last_err_msg = ""

        # 遇偶发代理 EOF / 超时自动重试一次
        for attempt in range(2):
            try:
                proc = subprocess.run(
                    [agy_exe, "usage", "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=18,
                    creationflags=creation_flags,
                )
                stdout = (proc.stdout or "").strip()
                stderr = (proc.stderr or "").strip()
                combined = f"{stdout}\n{stderr}".lower()

                if proc.returncode != 0 and any(
                    k in combined for k in ("login", "sign in", "authenticate", "unauthorized")
                ):
                    with self._lock:
                        self._agy_status = "not_logged_in"
                        self._agy_message = "agy CLI 尚未登录（右键托盘运行 agy login 即可同步额度）"
                        self._cached_agy_quotas = {}
                        self._agy_needs_retry = False
                    return False

                parsed: Dict[str, Tuple[Optional[int], str, Optional[float]]] = {}
                if stdout:
                    try:
                        data = json.loads(stdout)
                        parsed = _extract_agy_quotas_from_json(data)
                    except json.JSONDecodeError:
                        parsed = _extract_agy_quotas_from_text(stdout)

                if parsed:
                    now_str = datetime.now().strftime("%H:%M:%S")
                    with self._lock:
                        self._cached_agy_quotas = parsed
                        self._agy_status = "ok"
                        self._agy_last_ok_at = now_str
                        self._agy_message = f"已同步实时额度（{now_str}）"
                        self._agy_needs_retry = False
                    return True

                last_err_msg = (
                    stderr[:140]
                    if stderr
                    else "当前账号未返回个人额度条（可能为网络波动或未登录）"
                )
            except subprocess.TimeoutExpired:
                last_err_msg = "agy usage 查询超时，正在自动重试"
            except Exception as exc:
                last_err_msg = f"读取 agy 额度失败: {exc}"

            if attempt == 0:
                time.sleep(1.2)

        # 两次均失败：保留上次成功的缓存数值，不闪回 "--"，并标记需要 15 秒后快退重试
        with self._lock:
            self._agy_status = "error" if not self._cached_agy_quotas else "ok"
            if self._cached_agy_quotas and self._agy_last_ok_at:
                self._agy_message = f"上次同步 {self._agy_last_ok_at}（网络波动，稍后自动重试）"
            else:
                self._agy_message = last_err_msg
            self._agy_needs_retry = True
        return False

    def collect(self, include_agy_cli: bool = False) -> DashboardSnapshot:
        if include_agy_cli:
            self.refresh_agy_quotas()

        merged: Dict[str, DayUsage] = {}

        # 1. 增量扫描 Antigravity 日志
        ag_pattern = os.path.expanduser(
            "~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl"
        )
        ag_files = set(glob.glob(ag_pattern))
        for stale in list(self._ag_cache.keys()):
            if stale not in ag_files:
                del self._ag_cache[stale]

        for f in ag_files:
            try:
                st = os.stat(f)
            except OSError:
                continue
            cached = self._ag_cache.get(f)
            if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
                file_daily = cached[2]
            else:
                file_daily = self._scan_antigravity_file(f)
                self._ag_cache[f] = (st.st_mtime, st.st_size, file_daily)

            for day, du in file_daily.items():
                m = merged.setdefault(day, DayUsage())
                m.gem += du.gem
                m.cla += du.cla
                m.gpt += du.gpt
                m.input_tokens += du.input_tokens
                m.cache_tokens += du.cache_tokens
                m.output_tokens += du.output_tokens
                m.calls += du.calls

        # 2. 增量扫描 Codex (ChatGPT) 日志
        codex_files = set(
            glob.glob(os.path.expanduser("~/.codex/sessions/**/*.jsonl"), recursive=True)
            + glob.glob(
                os.path.expanduser("~/.codex/archived_sessions/**/*.jsonl"), recursive=True
            )
        )
        for stale in list(self._codex_cache.keys()):
            if stale not in codex_files:
                del self._codex_cache[stale]

        latest_codex_rl: Optional[Tuple[str, Dict[str, Any]]] = None
        covered_codex_threads: Set[str] = set()
        for f in codex_files:
            try:
                st = os.stat(f)
            except OSError:
                continue
            cached_c = self._codex_cache.get(f)
            if cached_c and cached_c[0] == st.st_mtime and cached_c[1] == st.st_size:
                file_daily, file_rl, file_tids = cached_c[2], cached_c[3], cached_c[4]
            else:
                file_daily, file_rl, file_tids = self._scan_codex_file(f)
                self._codex_cache[f] = (st.st_mtime, st.st_size, file_daily, file_rl, file_tids)

            covered_codex_threads.update(file_tids)
            if file_rl and (latest_codex_rl is None or file_rl[0] > latest_codex_rl[0]):
                latest_codex_rl = file_rl

            for day, du in file_daily.items():
                m = merged.setdefault(day, DayUsage())
                m.gpt += du.gpt
                m.input_tokens += du.input_tokens
                m.cache_tokens += du.cache_tokens
                m.output_tokens += du.output_tokens
                m.calls += du.calls

        # 2.5 补齐 Codex state_*.sqlite 中 .jsonl 已被清理的早期历史线程（按 thread_id 严格去重）
        for tid, day, tokens_used in self._load_codex_sqlite_history(force=include_agy_cli):
            if tid in covered_codex_threads:
                continue
            m = merged.setdefault(day, DayUsage())
            m.gpt += tokens_used
            m.archived_threads += 1

        # 检测 Antigravity 本地总 Token 是否发生新变化（用于事件驱动立即刷新 agy 额度）
        ag_total_now = sum(d.gem + d.cla for d in merged.values())
        ag_activity_changed = (
            self._ag_total_tokens_last is not None
            and ag_total_now != self._ag_total_tokens_last
        )
        self._ag_total_tokens_last = ag_total_now

        # 3. 组装 6 个圆环额度（线程安全读取 agy 缓存）
        quotas: Dict[str, QuotaItem] = {}
        with self._lock:
            agy_cache_copy = dict(self._cached_agy_quotas)
            agy_status = self._agy_status
            agy_message = self._agy_message
            agy_last_ok = self._agy_last_ok_at
            agy_needs_retry = self._agy_needs_retry

        agy_hint = agy_message or "等待刷新"
        now_utc_ts = datetime.now(timezone.utc).timestamp()
        for key, label in [
            ("gem_5h", "Gemini 5时"),
            ("gem_wk", "Gemini 周"),
            ("cla_5h", "Claude 5时"),
            ("cla_wk", "Claude 周"),
        ]:
            if key in agy_cache_copy:
                pct, cached_rst, rst_ts = agy_cache_copy[key]
                # 若已经跨过上次记录的重置时间点，也主动触发一次 agy 刷新
                if rst_ts is not None and rst_ts <= now_utc_ts:
                    ag_activity_changed = True
                rst_point = format_reset_time_cn(rst_ts) if rst_ts is not None else cached_rst
                cd_part = f"（剩余 {format_countdown_cn(rst_ts)}）" if rst_ts is not None else ""
                sync_note = f" · 同步于 {agy_last_ok}" if agy_last_ok else ""
                quotas[key] = QuotaItem(
                    key=key,
                    label=label,
                    percent=pct,
                    reset_text=rst_point,
                    source="Antigravity CLI",
                    detail=(
                        f"剩余 {pct}% · {rst_point}{cd_part}{sync_note}"
                        if pct is not None
                        else agy_hint
                    ),
                )
            else:
                short_sub = "需装CLI" if agy_status == "missing_cli" else (
                    "需登录" if agy_status == "not_logged_in" else "同步中"
                )
                quotas[key] = QuotaItem(
                    key=key,
                    label=label,
                    percent=None,
                    reset_text=short_sub,
                    source="Antigravity CLI",
                    detail=agy_hint,
                )

        # Codex (ChatGPT) 5时 / 周额度
        codex_status = "no_data"
        gpt_5h = QuotaItem(key="gpt_5h", label="GPT 5时", percent=None, reset_text="无记录", source="Codex")
        gpt_wk = QuotaItem(key="gpt_wk", label="GPT 周", percent=None, reset_text="无记录", source="Codex")

        if latest_codex_rl:
            codex_status = "ok"
            rl_ts, rl = latest_codex_rl
            now_ts = datetime.now(timezone.utc).timestamp()
            for slot_name, item_ref in [("primary", gpt_5h), ("secondary", gpt_wk)]:
                part = rl.get(slot_name)
                if not isinstance(part, dict):
                    continue
                used_pct = part.get("used_percent")
                resets_at = part.get("resets_at")
                if resets_at is not None and isinstance(resets_at, (int, float)) and resets_at <= now_ts:
                    # 窗口已过重置时间，按已重置展示
                    item_ref.percent = 100
                    item_ref.reset_text = "已重置"
                    item_ref.detail = "上次记录窗口已重置（下次对话后更新）"
                elif used_pct is not None:
                    rem = max(0, min(100, int(round(100.0 - float(used_pct)))))
                    rst_point = format_reset_time_cn(resets_at)
                    cd_txt = format_countdown_cn(resets_at, now_ts=now_ts)
                    item_ref.percent = rem
                    item_ref.reset_text = rst_point
                    item_ref.detail = f"剩余 {rem}% · {rst_point}（剩余 {cd_txt}）"

        quotas["gpt_5h"] = gpt_5h
        quotas["gpt_wk"] = gpt_wk

        # 自动探测本机是否安装了 Antigravity / Codex，供界面自动省略未安装平台
        has_antigravity = bool(
            Path(os.path.expanduser("~/.gemini/antigravity")).is_dir()
            or ag_files
            or ag_total_now > 0
            or agy_cache_copy
            or find_agy_executable() is not None
        )
        gpt_total_now = sum(d.gpt for d in merged.values())
        has_codex = bool(
            Path(os.path.expanduser("~/.codex")).is_dir()
            or codex_files
            or gpt_total_now > 0
            or latest_codex_rl is not None
            or shutil.which("codex") is not None
        )

        return DashboardSnapshot(
            daily=merged,
            quotas=quotas,
            has_antigravity=has_antigravity,
            has_codex=has_codex,
            agy_status=agy_status,
            agy_message=agy_message,
            codex_status=codex_status,
            updated_at=datetime.now().strftime("%H:%M:%S"),
            ag_activity_changed=ag_activity_changed,
            agy_needs_retry=agy_needs_retry,
        )
