#!/usr/bin/env python3
"""任务分类与耗时预估回归。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from duration_history import DurationHistoryStore, classify_task_kind
from progress_message import (
    remaining_after_estimate,
    resolve_task_estimate_seconds,
)
from task_chain_estimate import analyze_task_chain


def test_classify_finer_kinds() -> None:
    assert classify_task_kind("MOA检查") == "agent:general"
    assert classify_task_kind("查询用户 100465989") == "agent:query"
    assert classify_task_kind("解除陈墨设备的登录风控") == "agent:risk"
    assert classify_task_kind("切换到决赛阶段") == "agent:mse"
    assert classify_task_kind("修改MSE配置主题房每月创建次数100次") == "agent:mse"
    assert classify_task_kind("提问后没有显示思考中状态，是什么原因") == "agent:debug"
    assert classify_task_kind("能解决这个问题吗") == "agent:debug"
    assert classify_task_kind("帮我改一下，让时间算得更准") == "agent:code_modify"
    assert classify_task_kind("帮我改一下，让时间算得更准，可以把分类也做的细化一点") == "agent:code_modify"
    assert classify_task_kind("抓包看看送礼") == "agent:tunnel"
    assert classify_task_kind("给 13311111111 发 100 钻石") == "agent:moa_mutate"
    assert classify_task_kind("13311111113升级贵族5") == "agent:moa_mutate"
    assert classify_task_kind("房间100465989麦上添加5个机器人") == "agent:room"
    assert classify_task_kind("清除房间的机器人") == "agent:room"
    assert classify_task_kind("把101889家族升到10级") == "agent:family"
    assert classify_task_kind("100142559添加15313680001为好友关系") == "agent:relation"
    assert classify_task_kind("给账号100157448设置主播身份") == "agent:guild"
    assert classify_task_kind("删除100150062真人认证信息") == "agent:verify"
    assert classify_task_kind("把id输入框变成下拉框，不是输入框") == "agent:ui"
    assert classify_task_kind("手机号展示完整的就可以，不需要用****代替，手机号放到（）里") == "agent:ui"
    assert classify_task_kind("123") == "agent:followup"
    assert classify_task_kind("ios审核版本号设置为2.7.0") == "agent:admin_cfg"
    assert classify_task_kind("现在的VIP体验卡下发是通过MOA实现的还是admin后台请求实现的") == "agent:debug"
    assert classify_task_kind("分类可以做到多细化，才能保证每一个任务都更准确") == "agent:debug"
    assert classify_task_kind("能持续优化预估耗时，让时间越来越精准吗") == "agent:debug"


def test_history_ignores_dirty_short_agent_ok() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        store.record("agent:query", 0.4, status="ok")
        store.record("agent:query", 80.0, status="ok")
        store.record("agent:query", 120.0, status="ok")
        assert store.estimate_seconds("agent:query") == 100.0


def test_history_primary_not_pulled_down_by_short_chain() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        store.record("agent:query", 80.0, status="ok")
        store.record("agent:query", 120.0, status="ok")
        prompt = "查询用户 100465989"
        chain = analyze_task_chain(prompt, task_kind="agent:query")
        assert chain.total_seconds < 40
        with patch("progress_message.get_duration_store", return_value=store):
            est = resolve_task_estimate_seconds("agent:query", prompt=prompt)
        assert est == 100.0


def test_new_kind_uses_chain_when_no_own_samples() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        store.record("agent:code_modify", 60.0, status="ok")
        store.record("agent:code_modify", 80.0, status="ok")
        prompt = "能解决这个问题吗"
        kind = classify_task_kind(prompt)
        assert kind == "agent:debug"
        chain = analyze_task_chain(prompt, task_kind=kind)
        with patch("progress_message.get_duration_store", return_value=store):
            est = resolve_task_estimate_seconds(kind, prompt=prompt)
        assert est == chain.total_seconds
        assert est is not None and est >= 180


def test_reload_sees_other_writer() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "duration_history.json"
        writer = DurationHistoryStore(path=path)
        reader = DurationHistoryStore(path=path)
        writer.record("agent:general", 90.0, status="ok")
        writer.record("agent:general", 110.0, status="ok")
        assert reader.estimate_seconds("agent:general") == 100.0


def test_overdue_remaining_rolls_forward() -> None:
    remain = remaining_after_estimate(120.0, 60.0)
    assert remain is not None and remain >= 30.0
    line_remain = remaining_after_estimate(40.0, 100.0)
    assert line_remain == 60.0


def test_calibration_moves_toward_actual() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        prompt = "能解决这个问题吗"
        kind = classify_task_kind(prompt)
        with patch("progress_message.get_duration_store", return_value=store):
            before = resolve_task_estimate_seconds(kind, prompt=prompt)
        assert before is not None
        store.record(kind, before + 120.0, status="ok", estimate_s=before)
        with patch("progress_message.get_duration_store", return_value=store):
            after = resolve_task_estimate_seconds(kind, prompt=prompt)
        assert after is not None
        assert after > before
        # 冷启动：尚无自身样本时，残差校准也会把预估往实际耗时拉
        cold = DurationHistoryStore(path=Path(tmp) / "cold.json")
        cold.record(kind, before + 120.0, status="ok", estimate_s=before)
        cold._records.pop(kind, None)
        cold._save()
        with patch("progress_message.get_duration_store", return_value=cold):
            cold_after = resolve_task_estimate_seconds(kind, prompt=prompt)
        assert cold_after is not None
        assert cold_after > before


def test_empty_kind_backfill_from_messages() -> None:
    from backfill_duration_kinds import backfill_empty_kinds_from_web_messages

    with tempfile.TemporaryDirectory() as tmp:
        messages = Path(tmp) / "messages"
        messages.mkdir()
        (messages / "s1.json").write_text(
            """[
              {"role":"user","content":"房间100465989麦上添加5个机器人","timestamp":"2026-12-22T06:26:39+00:00"},
              {"role":"assistant","content":"已加上机器人","timestamp":"2026-12-22T06:32:55+00:00"},
              {"role":"user","content":"修改MSE配置主题房每月创建次数100次","timestamp":"2026-12-25T03:22:39+00:00"},
              {"role":"assistant","content":"已发布","timestamp":"2026-12-25T03:23:49+00:00"}
            ]""",
            encoding="utf-8",
        )
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        filled = backfill_empty_kinds_from_web_messages(store, messages_dir=messages)
        assert filled.get("agent:room") == 1
        assert filled.get("agent:mse") == 1
        assert store.kind_sample_count("agent:room") == 1
        assert store.kind_sample_count("agent:mse") == 1
        store.record("agent:room", 80.0, status="ok")
        store.record("agent:room", 90.0, status="ok")
        store.record("agent:mse", 40.0, status="ok")
        store.record("agent:mse", 50.0, status="ok")
        again = backfill_empty_kinds_from_web_messages(store, messages_dir=messages)
        assert again == {}


def test_recent_samples_weigh_more() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = DurationHistoryStore(path=Path(tmp) / "duration_history.json")
        for duration in (40.0, 42.0, 38.0, 41.0, 120.0, 130.0, 125.0, 128.0):
            store.record("agent:query", duration, status="ok")
        est = store.estimate_seconds("agent:query")
        assert est is not None
        assert est > 70.0


def main() -> int:
    tests = [
        test_classify_finer_kinds,
        test_history_ignores_dirty_short_agent_ok,
        test_history_primary_not_pulled_down_by_short_chain,
        test_new_kind_uses_chain_when_no_own_samples,
        test_reload_sees_other_writer,
        test_overdue_remaining_rolls_forward,
        test_calibration_moves_toward_actual,
        test_empty_kind_backfill_from_messages,
        test_recent_samples_weigh_more,
    ]
    for fn in tests:
        fn()
        print(f"[OK] {fn.__name__}")
    print("[PASS] duration_estimate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
