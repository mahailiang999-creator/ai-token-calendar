from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

MONTH_NAMES = [f"{i}月" for i in range(1, 13)]
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def parse_reset_timestamp(
    resets_at: Optional[object],
    now_ts: Optional[float] = None,
) -> Optional[float]:
    """将 Unix 时间戳、ISO 时间字符串或英文倒计时文本统一解析为 UTC Unix 秒级时间戳。"""
    if resets_at is None or resets_at == "":
        return None

    now = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()

    if isinstance(resets_at, (int, float)):
        ts = float(resets_at)
        if ts > 1e12:
            ts /= 1000.0
        return ts

    text = str(resets_at).strip()
    if not text:
        return None

    if re.fullmatch(r"\d+(\.\d+)?", text):
        ts = float(text)
        if ts > 1e12:
            ts /= 1000.0
        return ts

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        pass

    m_d = re.search(r"(\d+)\s*d", text, re.IGNORECASE)
    m_h = re.search(r"(\d+)\s*h", text, re.IGNORECASE)
    m_m = re.search(r"(\d+)\s*m", text, re.IGNORECASE)
    if m_d or m_h or m_m:
        total_sec = (
            (int(m_d.group(1)) * 86400 if m_d else 0)
            + (int(m_h.group(1)) * 3600 if m_h else 0)
            + (int(m_m.group(1)) * 60 if m_m else 0)
        )
        return now + total_sec

    return None


def format_reset_time_cn(
    resets_at: Optional[object],
    now_dt: Optional[datetime] = None,
) -> str:
    """将重置时间格式化为直观中文时间点：
    - 当天：14:22 重置
    - 本周（周一~周日）：周日 17:34 重置
    - 下周：下周三 16:22 重置
    - 更远：01/05 10:00 重置
    """
    local_now = now_dt if now_dt is not None else datetime.now().astimezone()
    if local_now.tzinfo is None:
        local_now = local_now.astimezone()
    now_ts = local_now.timestamp()

    target_ts = parse_reset_timestamp(resets_at, now_ts=now_ts)
    if target_ts is None:
        return str(resets_at).strip() if resets_at else "未知"

    if target_ts <= now_ts + 30:
        return "即将重置"

    target_dt = datetime.fromtimestamp(target_ts, tz=local_now.tzinfo)
    hm = target_dt.strftime("%H:%M")

    now_day = local_now.date()
    target_day = target_dt.date()

    # 同一天
    if target_day == now_day:
        return f"{hm} 重置"

    # 计算所在自然周的周一（中国习惯：周一为每周第 1 天）
    now_monday = now_day - timedelta(days=now_day.weekday())
    target_monday = target_day - timedelta(days=target_day.weekday())
    week_diff = (target_monday - now_monday).days // 7
    wd = WEEKDAY_CN[target_day.weekday()]

    if week_diff == 0:
        return f"{wd} {hm} 重置"
    if week_diff == 1:
        return f"下{wd} {hm} 重置"
    return f"{target_dt.strftime('%m/%d')} {hm} 重置"


def format_tokens_cn(count: int, prefer_yi: bool = False) -> str:
    """将 Token 数量格式化为中文单位（亿 / 万）。"""
    if count <= 0:
        return "0"
    if count >= 100_000_000 or (prefer_yi and count >= 10_000_000):
        return f"{count / 100_000_000:.2f} 亿"
    if count >= 10_000:
        return f"{count / 10_000:.1f} 万"
    return f"{count:,}"


def format_countdown_from_seconds(seconds: float) -> str:
    """将剩余秒数格式化为简洁中文时长（天时 / 时分 / 分）。"""
    if seconds <= 60:
        return "即将重置"
    total_minutes = int(seconds // 60)
    days = total_minutes // (24 * 60)
    hours = (total_minutes % (24 * 60)) // 60
    minutes = total_minutes % 60
    if days >= 1:
        return f"{days}天{hours}时" if hours > 0 else f"{days}天"
    if hours >= 1:
        return f"{hours}时{minutes:02d}分" if minutes > 0 else f"{hours}时"
    return f"{minutes}分"


def format_remaining_note_cn(
    resets_at: Optional[object],
    now_ts: Optional[float] = None,
) -> str:
    """生成括号内的剩余时长说明，避免出现“剩余 2天后”或“剩余 即将重置”等语病。"""
    cd = format_countdown_cn(resets_at, now_ts=now_ts)
    if not cd or cd == "未知":
        return ""
    if cd == "即将重置":
        return "（即将重置）"
    return f"（剩余 {cd}）"


def format_countdown_cn(
    resets_at: Optional[object],
    now_ts: Optional[float] = None,
) -> str:
    """支持 Unix 时间戳、ISO 时间字符串或英文倒计时文本，统一转为中文。"""
    if resets_at is None or resets_at == "":
        return "未知"

    now = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()

    # 1. 数字时间戳（秒或毫秒）
    if isinstance(resets_at, (int, float)):
        ts = float(resets_at)
        if ts > 1e12:
            ts /= 1000.0
        return format_countdown_from_seconds(ts - now)

    text = str(resets_at).strip()
    if not text:
        return "未知"

    # 2. 纯数字字符串
    if re.fullmatch(r"\d+(\.\d+)?", text):
        ts = float(text)
        if ts > 1e12:
            ts /= 1000.0
        return format_countdown_from_seconds(ts - now)

    # 3. ISO 8601 时间戳
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return format_countdown_from_seconds(dt.timestamp() - now)
    except ValueError:
        pass

    # 4. 英文持续时间如 "2h 15m", "3d 4h", "45m"
    m_d = re.search(r"(\d+)\s*d", text, re.IGNORECASE)
    m_h = re.search(r"(\d+)\s*h", text, re.IGNORECASE)
    m_m = re.search(r"(\d+)\s*m", text, re.IGNORECASE)
    if m_d or m_h or m_m:
        total_sec = (
            (int(m_d.group(1)) * 86400 if m_d else 0)
            + (int(m_h.group(1)) * 3600 if m_h else 0)
            + (int(m_m.group(1)) * 60 if m_m else 0)
        )
        return format_countdown_from_seconds(total_sec)

    return text


def build_calendar_weeks(
    today: Optional[date] = None,
) -> Tuple[List[List[Optional[date]]], List[Tuple[int, str]]]:
    """生成近 365 天按周排列的网格（周日到周六）及防重叠月份标签。"""
    end_day = today or date.today()
    start_day = end_day - timedelta(days=364)
    # Python weekday(): Mon=0..Sun=6 -> 回退到周日
    days_since_sunday = (start_day.weekday() + 1) % 7
    cur = start_day - timedelta(days=days_since_sunday)

    weeks: List[List[Optional[date]]] = []
    while cur <= end_day:
        week: List[Optional[date]] = []
        for _ in range(7):
            week.append(cur if cur <= end_day else None)
            cur += timedelta(days=1)
        weeks.append(week)

    raw_months: List[Tuple[int, int]] = []
    last_month = -1
    for wi, week in enumerate(weeks):
        first_valid = next((d for d in week if d is not None), None)
        if not first_valid:
            continue
        m = first_valid.month
        if m != last_month and (wi == 0 or first_valid.day <= 7):
            last_month = m
            raw_months.append((wi, m))

    # 若第一个月标签离第二个月太近（< 3 列），隐藏首月避免重叠
    clean_months: List[Tuple[int, str]] = []
    for idx, (wi, m) in enumerate(raw_months):
        if idx == 0 and len(raw_months) > 1 and (raw_months[1][0] - wi) < 3:
            continue
        clean_months.append((wi, MONTH_NAMES[m - 1]))

    return weeks, clean_months


def compute_heat_level(value: int, max_value: int) -> int:
    """将每日 Token 值映射到 0~4 级热力色阶。"""
    if value <= 0:
        return 0
    ratio = value / max(max_value, 1)
    if ratio < 0.12:
        return 1
    if ratio < 0.35:
        return 2
    if ratio < 0.68:
        return 3
    return 4
