#!/usr/bin/env python3
"""web_run_store 单测。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB_AGENT_DIR))

from web_run_store import (  # noqa: E402
    RUN_STATUS_DONE,
    RUN_STATUS_INTERRUPTED,
    RUN_STATUS_RUNNING,
    RunMeta,
    RunSnapshot,
    WebRunStore,
)


class WebRunStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = WebRunStore(root=Path(self._tmp.name) / "runs")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _sample_meta(self, run_id: str = "abc123", session_id: str = "sess1") -> RunMeta:
        return RunMeta(
            run_id=run_id,
            session_id=session_id,
            message="hello",
            display_message="hello",
            model="composer",
            enabled_external_agents=[],
            author_id="u1",
            author_label="User",
            image_paths=[],
            file_paths=[],
            attachment_names=[],
            worker_pid=99999,
            status=RUN_STATUS_RUNNING,
            started_at=1.0,
        )

    def test_create_and_get_run(self) -> None:
        meta = self._sample_meta()
        self.store.create_run(meta)
        loaded = self.store.get_run("abc123")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.session_id, "sess1")
        self.assertEqual(loaded.status, RUN_STATUS_RUNNING)

    def test_append_event_updates_snapshot(self) -> None:
        self.store.create_run(self._sample_meta())
        self.store.append_event("abc123", {"type": "delta", "markdown": "partial"})
        snap = self.store.get_snapshot("abc123")
        self.assertEqual(snap.last_markdown, "partial")

    def test_append_delta_persists_process(self) -> None:
        self.store.create_run(self._sample_meta())
        proc = {"thinking": "先查 Admin", "tools": ["Shell"]}
        self.store.append_event(
            "abc123",
            {"type": "delta", "markdown": "### 思考中\n\n先查 Admin", "process": proc},
        )
        snap = self.store.get_snapshot("abc123")
        self.assertEqual(snap.last_process, proc)

    def test_append_delta_merges_longer_process(self) -> None:
        self.store.create_run(self._sample_meta())
        self.store.append_event(
            "abc123",
            {"type": "delta", "process": {"thinking": "正在全面排查", "tools": []}},
        )
        self.store.append_event(
            "abc123",
            {"type": "delta", "process": {"thinking": "正在", "tools": ["Shell"]}},
        )
        snap = self.store.get_snapshot("abc123")
        self.assertEqual(snap.last_process["thinking"], "正在全面排查")
        self.assertEqual(snap.last_process["tools"], ["Shell"])
        self.assertEqual(snap.last_phase_line, "")

    def test_append_delta_tools_clears_lifecycle_phase(self) -> None:
        self.store.create_run(self._sample_meta())
        self.store.append_event(
            "abc123",
            {"type": "status", "phase_line": "Agent 已启动…"},
        )
        self.store.append_event(
            "abc123",
            {"type": "delta", "process": {"thinking": "", "tools": ["Shell …"], "phase": "Agent 已启动…"}},
        )
        snap = self.store.get_snapshot("abc123")
        self.assertEqual(snap.last_phase_line, "")

    def test_read_new_events_advances_tail(self) -> None:
        self.store.create_run(self._sample_meta())
        self.store.append_event("abc123", {"type": "ack", "line": "收到"})
        first, _ = self.store.read_new_events("abc123")
        second, _ = self.store.read_new_events("abc123")
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_find_active_by_session(self) -> None:
        self.store.create_run(self._sample_meta())
        found = self.store.find_active_by_session("sess1")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.run_id, "abc123")
        self.store.mark_status("abc123", RUN_STATUS_DONE)
        self.assertIsNone(self.store.find_active_by_session("sess1"))

    def test_reconcile_active_runs_from_disk_drops_stale_memory_index(self) -> None:
        """模拟 worker 子进程落盘 done 后主进程 _active_runs 未更新的情况。"""
        self.store.create_run(self._sample_meta())
        self.assertEqual(len(self.store.list_active_runs()), 1)
        meta_path = self.store._meta_path("abc123")
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
        payload["status"] = RUN_STATUS_DONE
        meta_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        # list_active_runs 会先 reconcile；此处直接验内存索引仍滞留
        self.assertIn("abc123", self.store._active_runs)
        removed = self.store.reconcile_active_runs_from_disk()
        self.assertEqual(removed, 1)
        self.assertEqual(self.store.list_active_runs(), [])
        self.assertIsNone(self.store.find_active_by_session("sess1"))

    def test_cancel_flag(self) -> None:
        self.store.create_run(self._sample_meta())
        self.assertFalse(self.store.is_cancel_requested("abc123"))
        self.store.request_cancel("abc123")
        self.assertTrue(self.store.is_cancel_requested("abc123"))

    def test_usage_before_used_first_write_wins(self) -> None:
        self.store.create_run(self._sample_meta())
        self.assertIsNone(self.store.get_usage_before_used("abc123"))
        self.store.set_usage_before_used("abc123", 42, account_id="acc1")
        self.assertEqual(self.store.get_usage_before_used("abc123"), 42)
        self.assertEqual(self.store.get_usage_before_account_id("abc123"), "acc1")
        self.store.set_usage_before_used("abc123", 99)
        self.assertEqual(self.store.get_usage_before_used("abc123"), 42)
        reloaded = self.store._load_snapshot_from_disk("abc123")
        self.assertEqual(reloaded.usage_before_used, 42)

    def test_mark_interrupted_keeps_worker_usage_before(self) -> None:
        """HTTP 空缓存 flush 不得冲掉 worker 已落盘的思考前计数。"""
        self.store.create_run(self._sample_meta())
        worker_snap = RunSnapshot(
            last_markdown="### 思考中\n\n收到",
            usage_before_used=257,
        )
        self.store._snapshot_path("abc123").write_text(
            json.dumps(worker_snap.to_dict(), ensure_ascii=False),
            encoding="utf-8",
        )
        self.store.mark_status("abc123", RUN_STATUS_INTERRUPTED)
        self.assertEqual(self.store.get_usage_before_used("abc123"), 257)
        snap = self.store._load_snapshot_from_disk("abc123")
        self.assertEqual(snap.usage_before_used, 257)
        self.assertIn("收到", snap.last_markdown)

    def test_has_run_activity(self) -> None:
        self.store.create_run(self._sample_meta())
        self.assertFalse(self.store.has_run_activity("abc123"))
        self.store.append_event("abc123", {"type": "ack", "line": "收到"})
        self.assertTrue(self.store.has_run_activity("abc123"))

    def test_discover_worker_pid_empty(self) -> None:
        self.assertEqual(self.store.discover_worker_pid("nonexistent-run-id-xyz"), 0)

    def test_is_worker_alive_rediscovers_when_stale_pid_dead(self) -> None:
        meta = self._sample_meta()
        meta.worker_pid = 999999
        self.store.create_run(meta)
        with patch.object(self.store, "is_pid_alive", return_value=False):
            with patch.object(self.store, "discover_worker_pid", return_value=54321):
                self.assertTrue(self.store.is_worker_alive("abc123"))
        refreshed = self.store.get_run("abc123")
        assert refreshed is not None
        self.assertEqual(refreshed.worker_pid, 54321)

    def test_snapshot_throttles_delta_disk_writes(self) -> None:
        self.store.create_run(self._sample_meta())
        snap_path = self.store._snapshot_path("abc123")
        write_calls = 0
        original_write_text = Path.write_text

        def counting_write_text(self, data, *args, **kwargs):
            nonlocal write_calls
            if self == snap_path:
                write_calls += 1
            return original_write_text(self, data, *args, **kwargs)

        Path.write_text = counting_write_text  # type: ignore[method-assign]
        try:
            for i in range(25):
                self.store.append_event(
                    "abc123",
                    {"type": "delta", "markdown": f"part-{i}"},
                )
        finally:
            Path.write_text = original_write_text  # type: ignore[method-assign]
        self.assertLess(write_calls, 10)
        self.store.flush_snapshot("abc123")
        snap = self.store.get_snapshot("abc123")
        self.assertEqual(snap.last_markdown, "part-24")

    def test_terminal_event_flushes_snapshot_immediately(self) -> None:
        self.store.create_run(self._sample_meta())
        for i in range(5):
            self.store.append_event("abc123", {"type": "delta", "markdown": f"x{i}"})
        self.store.append_event("abc123", {"type": "done", "text": "ok"})
        snap = self.store._load_snapshot_from_disk("abc123")
        self.assertEqual(snap.final_text, "ok")
        self.assertEqual(snap.last_markdown, "x4")

    def test_deferred_restart_flag_persisted_in_snapshot(self) -> None:
        self.store.create_run(self._sample_meta())
        self.store.append_event(
            "abc123",
            {"type": "done", "text": "", "deferred_web_agent_restart": True},
        )
        snap = self.store.get_snapshot("abc123")
        self.assertTrue(snap.deferred_web_agent_restart)
        self.assertEqual(snap.final_text, "")

    def test_event_batching_reduces_disk_appends(self) -> None:
        self.store.create_run(self._sample_meta())
        events_path = self.store._events_path("abc123")
        write_calls = 0
        original_open = open

        def counting_open(file, mode="r", *args, **kwargs):
            nonlocal write_calls
            if file == events_path and "a" in mode:
                write_calls += 1
            return original_open(file, mode, *args, **kwargs)

        import builtins

        builtins.open = counting_open  # type: ignore[assignment]
        try:
            for i in range(20):
                self.store.append_event("abc123", {"type": "delta", "markdown": f"p{i}"})
        finally:
            builtins.open = original_open  # type: ignore[assignment]
        self.assertLess(write_calls, 10)
        self.store.flush_events("abc123")
        text = events_path.read_text(encoding="utf-8")
        self.assertEqual(len([ln for ln in text.splitlines() if ln.strip()]), 20)
        new_events, _ = self.store.read_new_events("abc123")
        self.assertEqual(len(new_events), 20)

    def test_find_active_by_session_uses_index(self) -> None:
        meta = self._sample_meta()
        self.store.create_run(meta)
        found = self.store.find_active_by_session(meta.session_id)
        self.assertIsNotNone(found)
        self.assertEqual(found.run_id, meta.run_id)  # type: ignore[union-attr]
        self.store.mark_status("abc123", RUN_STATUS_DONE)
        self.assertIsNone(self.store.find_active_by_session(meta.session_id))

    def test_is_pid_alive_rejects_zombie_stat(self) -> None:
        with patch("web_run_store.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["ps"],
                returncode=0,
                stdout="Z+   ",
                stderr="",
            )
            with patch("web_run_store.os.kill", return_value=None):
                self.assertFalse(WebRunStore.is_pid_alive(99999))

    def test_set_worker_pid_clears_alive_cache(self) -> None:
        import time

        meta = self._sample_meta()
        self.store.create_run(meta)
        self.store._worker_alive_cache["abc123"] = (time.monotonic(), False)
        with patch.object(self.store, "is_pid_alive", return_value=True):
            self.assertFalse(self.store.is_worker_alive("abc123"))
            self.store.set_worker_pid("abc123", 4242)
            self.assertTrue(self.store.is_worker_alive("abc123"))

    def test_read_new_events_includes_worker_disk_tail_with_empty_memory_stream(self) -> None:
        meta = self._sample_meta()
        self.store.create_run(meta)
        events_path = self.store._events_path("abc123")
        events_path.write_text(
            '{"type":"status","phase_line":"Agent 已启动…"}\n',
            encoding="utf-8",
        )
        self.store._tail_path("abc123").write_text("0", encoding="utf-8")
        first, _ = self.store.read_new_events("abc123")
        second, _ = self.store.read_new_events("abc123")
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].get("phase_line"), "Agent 已启动…")
        self.assertEqual(len(second), 0)


if __name__ == "__main__":
    unittest.main()
