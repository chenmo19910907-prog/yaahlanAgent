"""任务耗时历史：落盘记录并在排队/结果中提供预计参考。"""

from __future__ import annotations

import fcntl
import json
import logging
import re
import statistics
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from env_loader import GATEWAY_DIR
from export_delivery import is_view_all_follow_up
from route_patterns import WEB_AGENT_RESTART_RE, is_likely_fast_route

logger = logging.getLogger("dingtalk-gateway")

DATA_DIR = GATEWAY_DIR / "data"
HISTORY_PATH = DATA_DIR / "duration_history.json"
CALIBRATION_PATH = DATA_DIR / "duration_calibration.json"
MAX_RECORDS_PER_KIND = 50
DEFAULT_AGENT_KIND = "agent:general"
# Agent 成功样本低于该秒数视为脏数据（误记/秒回），不参与预估
MIN_AGENT_OK_DURATION_S = 5.0
MIN_AGENT_OK_RECORD_S = 3.0
# 残差校准：近期误差指数滑动，限制单次修正幅度
CALIBRATION_ALPHA = 0.35
CALIBRATION_MIN_RATIO = 0.55
CALIBRATION_MAX_RATIO = 1.80

# 新分类尚无样本时，回退到相近旧分类，避免掉进过宽的 general
KIND_FALLBACKS: dict[str, tuple[str, ...]] = {
    "agent:debug": ("agent:code_modify", DEFAULT_AGENT_KIND),
    "agent:mse": ("agent:code_modify", DEFAULT_AGENT_KIND),
    "agent:risk": ("agent:moa_mutate", "agent:query", DEFAULT_AGENT_KIND),
    "agent:moa_query": ("agent:query", DEFAULT_AGENT_KIND),
    "agent:moa_mutate": (DEFAULT_AGENT_KIND,),
    "agent:query": (DEFAULT_AGENT_KIND,),
    "agent:code_modify": (DEFAULT_AGENT_KIND,),
    "agent:ui": ("agent:code_modify", DEFAULT_AGENT_KIND),
    "agent:gift": (DEFAULT_AGENT_KIND,),
    "agent:tunnel": (DEFAULT_AGENT_KIND,),
    "agent:workflow": (DEFAULT_AGENT_KIND,),
    "agent:pk_atm": (DEFAULT_AGENT_KIND,),
    "agent:testcase": (DEFAULT_AGENT_KIND,),
    "agent:moa_registry": (DEFAULT_AGENT_KIND,),
    "agent:room": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:family": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:relation": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:guild": ("agent:moa_mutate", "agent:query", DEFAULT_AGENT_KIND),
    "agent:verify": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:message": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:mock": ("agent:query", DEFAULT_AGENT_KIND),
    "agent:kb_batch": (DEFAULT_AGENT_KIND,),
    "agent:followup": ("agent:query", DEFAULT_AGENT_KIND),
    "agent:admin_cfg": ("agent:moa_mutate", DEFAULT_AGENT_KIND),
    "agent:online": ("agent:query", DEFAULT_AGENT_KIND),
    "agent:export": (DEFAULT_AGENT_KIND,),
}


def classify_task_kind(
    prompt: str,
    *,
    route_kind: str | None = None,
) -> str:
    """将任务归类，便于统计同类耗时。"""
    if route_kind:
        return f"fast:{route_kind}"
    text = (prompt or "").strip()
    if not text:
        return DEFAULT_AGENT_KIND
    if is_view_all_follow_up(text):
        return "fast:view_all"
    if WEB_AGENT_RESTART_RE.match(text):
        return "fast:web_agent_restart"
    if re.search(r"测试用例|生成用例|写用例|重写.{0,6}用例|重新生成.{0,6}用例|增加用例|补充用例", text):
        return "agent:testcase"
    if re.search(r"入库|sync_registry|登记.{0,12}(MOA|模板)|MOA.{0,20}入库", text, re.I):
        return "agent:moa_registry"
    if re.search(r"PK提款机|pk[\s-]?atm|跨房\s*PK|pk-atm-test|来一场.{0,8}PK", text, re.I):
        return "agent:pk_atm"
    if re.search(r"workflow\s+run|工作流", text, re.I):
        return "agent:workflow"
    if re.search(r"抓包|tunnel", text, re.I):
        return "agent:tunnel"
    if re.search(r"送礼|gift", text, re.I):
        return "agent:gift"
    if re.search(
        r"风控|登录限制|解除.{0,12}(登录|设备)|设备.{0,8}(风控|白名单)",
        text,
        re.I,
    ):
        return "agent:risk"
    if re.search(
        r"MSE|mse\.wemomo|歌唱大赛|赛段|决赛|80\s*进\s*40|"
        r"shiftTime|activityConfig|SingContest|切(换|到).{0,8}赛",
        text,
        re.I,
    ):
        return "agent:mse"
    # 业务操作按域拆开：同类样本才够估准，再细到单个账号会没有历史
    if re.search(r"真人认证|实名认证|人脸认证|人脸冲突", text):
        return "agent:verify"
    if re.search(
        r"房间|麦上|机器人|roomId|进房|主题房|解禁.{0,10}房|房间.{0,10}(封禁|满级|升级)",
        text,
        re.I,
    ):
        return "agent:room"
    if re.search(r"家族|怪兽", text):
        return "agent:family"
    if re.search(r"(?<![A-Za-z])CP(?![A-Za-z])|好友关系|互关|爱意|情侣|组成.{0,6}关系", text, re.I):
        return "agent:relation"
    if re.search(r"公会|主播身份|设置主播", text):
        return "agent:guild"
    if re.search(r"mock", text, re.I):
        return "agent:mock"
    if re.search(r"发消息|私信", text):
        return "agent:message"
    if re.search(r"知识库|捞取.{0,8}(用户|账号)", text):
        return "agent:kb_batch"
    if re.search(r"白名单", text):
        return "agent:risk"
    if re.search(
        r"发钻|加钻|改等级|背包|incr_|modify_rank|发.{0,6}钻石|钻石|"
        r"贵族|升级\s*VIP|VIP\s*\d|下发.{0,8}VIP|发放.{0,8}VIP|"
        r"VIP.{0,8}(成长值|加满|加到)|超管|成长值|注销|封禁|解封|头像框",
        text,
        re.I,
    ):
        return "agent:moa_mutate"
    if re.search(r"MOA|mse\.wemomo|模板", text, re.I) and re.search(
        r"查询|查\s*user|查一下|查下|手机号|userId|\d{6,}",
        text,
        re.I,
    ):
        return "agent:moa_query"
    if re.search(
        r"下拉|输入框|按钮|文案|侧栏|侧边栏|会话|快捷|界面|动画|"
        r"搜索框|下拉框|选择框|默认文案|展示完整|加入名单|名单|"
        r"标题|页面|加载中|历史会话|刷新|中断",
        text,
    ):
        return "agent:ui"
    if re.search(
        r"帮我改|改一下|修改代码|改代码|代码|网关|修复|修一下|"
        r"登记|挪到|去掉|换成|加上|放到|直达能力|"
        r"账号切换|消耗次数|curl |POST /|GET /|摘要",
        text,
    ):
        return "agent:code_modify"
    if re.search(r"修改|移除|删掉|删除", text):
        return "agent:code_modify"
    if re.search(
        r"为什么|什么原因|是什么原因|怎么回事|如何能|怎么(样)?才能|"
        r"能解决|没有显示|出现这么多|排查|定位原因|帮我看看|"
        r"有办法|是通过.{0,16}还是|多细化|更准确|更准|持续优化|越来越精准|"
        r"能不能|是什么|有没有|哪期|那期|什么意思|如何|可以吗|吗？",
        text,
    ):
        return "agent:debug"
    if re.search(r"审核版本|versionCode|直达", text, re.I):
        return "agent:admin_cfg"
    if re.search(r"导出|周报|xlsx|excel|Excel", text, re.I):
        return "agent:export"
    if re.fullmatch(r"\d{6,12}(?:[、,\s]+\d{6,12})*", text):
        return "agent:query"
    if re.search(
        r"查询|查\s*user|查一下|查下|用户\s*\d{5,}|手机号|"
        r"有哪些|多少个|分别是多少|是多少",
        text,
        re.I,
    ):
        return "agent:query"
    if re.search(
        r"^(继续|接着|然后|再来|同上|好的|嗯+|123|\[附带|在发|再发|要补|没解除|请简单回复|通俗一点)",
        text,
    ):
        return "agent:followup"
    if re.search(r"线上环境", text):
        return "agent:online"
    if is_likely_fast_route(text):
        return "fast:other"
    return DEFAULT_AGENT_KIND


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        raise ValueError("empty percentile")
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * q))))
    return float(sorted_vals[idx])


def robust_duration_estimate(durations: list[float]) -> float | None:
    """样本少用中位数；样本足够时中位数与 p75 混合，减轻系统性低估。"""
    if not durations:
        return None
    ordered = sorted(float(x) for x in durations)
    median = float(statistics.median(ordered))
    if len(ordered) < 4:
        return median
    p75 = _percentile(ordered, 0.75)
    return 0.65 * median + 0.35 * p75


def recency_weighted_estimate(durations: list[float]) -> float | None:
    """按时间顺序提高近期样本权重，让预估跟着最近实际耗时走。"""
    base = robust_duration_estimate(durations)
    if base is None or len(durations) < 4:
        return base
    ewma = float(durations[0])
    for duration in durations[1:]:
        ewma = 0.35 * float(duration) + 0.65 * ewma
    return 0.5 * ewma + 0.5 * base


class DurationHistoryStore:
    def __init__(
        self,
        path: Path = HISTORY_PATH,
        calibration_path: Path | None = None,
    ) -> None:
        self._path = path
        self._calibration_path = calibration_path or path.with_name("duration_calibration.json")
        if path == HISTORY_PATH and calibration_path is None:
            self._calibration_path = CALIBRATION_PATH
        self._lock = threading.Lock()
        self._records: dict[str, list[dict[str, object]]] = {}
        self._calibration: dict[str, dict[str, object]] = {}
        with self._file_lock():
            self._records = self._load()
            self._calibration = self._load_calibration()

    def _lock_path(self) -> Path:
        return self._path.with_suffix(self._path.suffix + ".lock")

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._lock_path()
        fp = open(lock_path, "a+", encoding="utf-8")
        try:
            fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            finally:
                fp.close()

    def _load(self) -> dict[str, list[dict[str, object]]]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取 duration_history.json 失败，将重建: %s", exc)
            return {}
        if not isinstance(raw, dict):
            return {}
        records: dict[str, list[dict[str, object]]] = {}
        for kind, items in raw.items():
            if not isinstance(kind, str) or not isinstance(items, list):
                continue
            cleaned: list[dict[str, object]] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    duration = float(item.get("durationS", 0))
                except (TypeError, ValueError):
                    continue
                if duration <= 0:
                    continue
                entry: dict[str, object] = {
                    "durationS": round(duration, 1),
                    "status": str(item.get("status") or "ok"),
                    "recordedAt": item.get("recordedAt"),
                }
                try:
                    estimate = float(item.get("estimateS"))
                except (TypeError, ValueError):
                    estimate = 0.0
                if estimate > 0:
                    entry["estimateS"] = round(estimate, 1)
                cleaned.append(entry)
            if cleaned:
                records[kind] = cleaned[-MAX_RECORDS_PER_KIND:]
        return records

    def _reload_locked(self) -> None:
        self._records = self._load()
        self._calibration = self._load_calibration()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(self._records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self._path)

    def _load_calibration(self) -> dict[str, dict[str, object]]:
        if not self._calibration_path.is_file():
            return {}
        try:
            raw = json.loads(self._calibration_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取 duration_calibration.json 失败，将重建: %s", exc)
            return {}
        if not isinstance(raw, dict):
            return {}
        cleaned: dict[str, dict[str, object]] = {}
        for kind, item in raw.items():
            if not isinstance(kind, str) or not isinstance(item, dict):
                continue
            try:
                residual = float(item.get("residualS") or 0)
                n = int(item.get("n") or 0)
                mape = float(item.get("mape") or 0)
            except (TypeError, ValueError):
                continue
            cleaned[kind] = {
                "residualS": round(residual, 2),
                "n": max(0, n),
                "mape": round(max(0.0, mape), 4),
                "updatedAt": item.get("updatedAt"),
            }
        return cleaned

    def _save_calibration(self) -> None:
        self._calibration_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._calibration_path.with_suffix(self._calibration_path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(self._calibration, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self._calibration_path)

    def record(
        self,
        task_kind: str,
        duration_s: float,
        *,
        status: str,
        estimate_s: float | None = None,
    ) -> None:
        if (status or "").strip() == "interrupted":
            return
        kind = (task_kind or DEFAULT_AGENT_KIND).strip() or DEFAULT_AGENT_KIND
        duration = max(0.0, float(duration_s))
        if duration <= 0:
            return
        status_norm = (status or "ok").strip() or "ok"
        if (
            kind.startswith("agent:")
            and status_norm == "ok"
            and duration < MIN_AGENT_OK_RECORD_S
        ):
            return
        estimate = None
        try:
            if estimate_s is not None and float(estimate_s) > 0:
                estimate = float(estimate_s)
        except (TypeError, ValueError):
            estimate = None
        entry: dict[str, object] = {
            "durationS": round(duration, 1),
            "status": status_norm,
            "recordedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if estimate is not None:
            entry["estimateS"] = round(estimate, 1)
        with self._lock:
            with self._file_lock():
                self._reload_locked()
                bucket = self._records.setdefault(kind, [])
                bucket.append(entry)
                if len(bucket) > MAX_RECORDS_PER_KIND:
                    del bucket[:-MAX_RECORDS_PER_KIND]
                self._save()
                if status_norm == "ok" and estimate is not None:
                    self._update_calibration_locked(kind, estimate, duration)

    def _update_calibration_locked(self, kind: str, estimate_s: float, actual_s: float) -> None:
        prev = self._calibration.get(kind) or {}
        try:
            old_residual = float(prev.get("residualS") or 0)
            n = int(prev.get("n") or 0)
            old_mape = float(prev.get("mape") or 0)
        except (TypeError, ValueError):
            old_residual, n, old_mape = 0.0, 0, 0.0
        err = float(actual_s) - float(estimate_s)
        residual = (1.0 - CALIBRATION_ALPHA) * old_residual + CALIBRATION_ALPHA * err
        ape = abs(err) / max(float(actual_s), 1.0)
        mape = ape if n <= 0 else (1.0 - CALIBRATION_ALPHA) * old_mape + CALIBRATION_ALPHA * ape
        self._calibration[kind] = {
            "residualS": round(residual, 2),
            "n": n + 1,
            "mape": round(mape, 4),
            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self._save_calibration()

    def apply_calibration(self, task_kind: str | None, estimate_s: float | None) -> float | None:
        if estimate_s is None or estimate_s <= 0:
            return estimate_s
        kind = (task_kind or DEFAULT_AGENT_KIND).strip() or DEFAULT_AGENT_KIND
        with self._lock:
            with self._file_lock():
                self._reload_locked()
                item = self._calibration.get(kind) or {}
                try:
                    n = int(item.get("n") or 0)
                    residual = float(item.get("residualS") or 0)
                except (TypeError, ValueError):
                    return float(estimate_s)
        if n < 1 or abs(residual) < 1.0:
            return float(estimate_s)
        corrected = float(estimate_s) + residual
        lo = float(estimate_s) * CALIBRATION_MIN_RATIO
        hi = float(estimate_s) * CALIBRATION_MAX_RATIO
        return min(hi, max(lo, corrected))

    def kind_sample_count(self, task_kind: str | None) -> int:
        kind = (task_kind or DEFAULT_AGENT_KIND).strip() or DEFAULT_AGENT_KIND
        with self._lock:
            with self._file_lock():
                self._reload_locked()
                return len(self._successful_durations_locked(kind))

    def has_kind_samples(self, task_kind: str | None) -> bool:
        return self.kind_sample_count(task_kind) > 0

    def estimate_seconds(self, task_kind: str | None) -> float | None:
        kind = (task_kind or DEFAULT_AGENT_KIND).strip() or DEFAULT_AGENT_KIND
        with self._lock:
            with self._file_lock():
                self._reload_locked()
                durations = self._successful_durations_locked(kind)
                if not durations and kind.startswith("fast:"):
                    durations = self._successful_durations_locked("fast:other")
                if not durations:
                    for fallback in KIND_FALLBACKS.get(kind, ()):
                        durations = self._successful_durations_locked(fallback)
                        if durations:
                            break
                if not durations and kind.startswith("agent:"):
                    durations = self._successful_durations_locked(DEFAULT_AGENT_KIND)
        return recency_weighted_estimate(durations)

    def estimate_agent_seconds(self) -> float | None:
        with self._lock:
            with self._file_lock():
                self._reload_locked()
                durations: list[float] = []
                for kind in self._records:
                    if not kind.startswith("agent:"):
                        continue
                    durations.extend(self._successful_durations_locked(kind))
        return recency_weighted_estimate(durations)

    def _successful_durations_locked(self, kind: str) -> list[float]:
        items = self._records.get(kind, [])
        durations: list[float] = []
        min_ok = MIN_AGENT_OK_DURATION_S if kind.startswith("agent:") else 0.0
        for item in items:
            if str(item.get("status")) != "ok":
                continue
            try:
                duration = float(item["durationS"])
            except (KeyError, TypeError, ValueError):
                continue
            if duration < min_ok:
                continue
            durations.append(duration)
        if durations:
            return durations
        # 过滤后为空时回退未过滤成功样本，避免小样本分类突然无预估
        fallback: list[float] = []
        for item in items:
            if str(item.get("status")) != "ok":
                continue
            try:
                fallback.append(float(item["durationS"]))
            except (KeyError, TypeError, ValueError):
                continue
        return fallback


_store: DurationHistoryStore | None = None
_store_lock = threading.Lock()


def get_duration_store() -> DurationHistoryStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = DurationHistoryStore()
            try:
                from backfill_duration_kinds import backfill_empty_kinds_from_web_messages

                backfill_empty_kinds_from_web_messages(_store)
            except Exception as exc:  # noqa: BLE001
                logger.warning("耗时分类历史回填失败: %s", exc)
        return _store
