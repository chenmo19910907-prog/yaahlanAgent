#!/usr/bin/env python3
"""Web 会话存储性能相关回归测试。"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
import unittest.mock
from contextlib import contextmanager
from pathlib import Path

from web_session_store import (
    ChatMessage,
    SessionMeta,
    WebSessionStore,
    _now_iso,
    compute_messages_page_etag,
    compute_sessions_list_etag,
    estimate_messages_page_meta,
    filter_sessions_by_search,
    paginate_sessions_list,
)


class WebSessionPerfTest(unittest.TestCase):
    def _make_store_with_sessions(self, count: int) -> tuple[WebSessionStore, Path, Path, list[str]]:
        root = Path(tempfile.mkdtemp())
        index = root / "sessions.json"
        messages_dir = root / "messages"
        messages_dir.mkdir()
        session_ids: list[str] = []
        index_payload: dict[str, object] = {}
        for i in range(count):
            sid = f"sess{i:04d}"
            session_ids.append(sid)
            ts = f"2026-08-03T10:{i:02d}:00+00:00"
            (messages_dir / f"{sid}.json").write_text(
                json.dumps(
                    [
                        {"role": "user", "content": f"question {i}", "timestamp": ts},
                        {"role": "assistant", "content": f"answer {i}", "timestamp": ts},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            file_mtime = (messages_dir / f"{sid}.json").stat().st_mtime
            index_payload[sid] = {
                "title": f"question {i}",
                "created_at": ts,
                "updated_at": ts,
                "message_count": 2,
                "source": "web",
                "latest_preview": f"answer {i}",
                "messages_mtime": file_mtime,
                "open_api_origin_probed": 1,
            }
        index.write_text(json.dumps(index_payload, ensure_ascii=False), encoding="utf-8")
        store = WebSessionStore(index_path=index, messages_dir=messages_dir)
        return store, index, messages_dir, session_ids

    def test_list_sessions_skips_message_reload_when_mtime_synced(self) -> None:
        store, _, _, _ = self._make_store_with_sessions(40)
        original_load = store._load_messages
        load_calls = 0

        def counting_load(session_id: str) -> list[ChatMessage]:
            nonlocal load_calls
            load_calls += 1
            return original_load(session_id)

        store._load_messages = counting_load  # type: ignore[method-assign]
        t0 = time.perf_counter()
        items = store.list_sessions(enrich_names=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(len(items), 40)
        self.assertEqual(load_calls, 0)
        self.assertLess(elapsed_ms, 120.0)

    def test_get_messages_tail_and_before(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            sid = "paginate000001"
            rows = []
            for i in range(10):
                rows.append(
                    {
                        "role": "user" if i % 2 == 0 else "assistant",
                        "content": f"msg-{i}",
                        "timestamp": f"2026-08-03T10:{i:02d}:00+00:00",
                    }
                )
            (messages_dir / f"{sid}.json").write_text(
                json.dumps(rows, ensure_ascii=False),
                encoding="utf-8",
            )
            index.write_text(
                json.dumps(
                    {
                        sid: {
                            "title": "分页测试",
                            "created_at": _now_iso(),
                            "updated_at": _now_iso(),
                            "message_count": 10,
                            "source": "web",
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            tail_msgs, tail_meta = store.get_messages(sid, tail=4)
            self.assertEqual(len(tail_msgs), 4)
            self.assertEqual(tail_msgs[0].content, "msg-6")
            self.assertTrue(tail_meta["has_older"])
            self.assertEqual(tail_meta["total"], 10)

            before_ts = tail_msgs[0].timestamp
            older_msgs, older_meta = store.get_messages(sid, before=before_ts, limit=3)
            self.assertEqual(len(older_msgs), 3)
            self.assertEqual(older_msgs[-1].content, "msg-5")
            self.assertTrue(older_meta["has_older"])


    def test_search_skips_message_load_when_title_matches(self) -> None:
        meta = SessionMeta(
            id="search001",
            title="性能优化专项",
            created_at=_now_iso(),
            updated_at=_now_iso(),
            message_count=99,
            latest_preview="最后一条预览",
        )
        load_calls = 0

        def counting_load(session_id: str) -> list[ChatMessage]:
            nonlocal load_calls
            load_calls += 1
            return [ChatMessage(role="user", content="hidden keyword only in body")]

        hits = filter_sessions_by_search(
            [meta],
            "性能优化",
            load_messages=counting_load,
        )
        self.assertEqual(len(hits), 1)
        self.assertEqual(load_calls, 0)

    def test_search_uses_sidecar_without_full_message_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            sid = "searchsidecar01"
            rows = []
            for i in range(140):
                rows.append(
                    {
                        "role": "user" if i % 2 == 0 else "assistant",
                        "content": f"payload-{i}-" + ("x" * 900),
                        "timestamp": f"2026-08-03T10:{i % 60:02d}:00+00:00",
                    }
                )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            store._save_messages(sid, [  # type: ignore[attr-defined]
                ChatMessage(role=row["role"], content=row["content"], timestamp=row["timestamp"])
                for row in rows
            ])
            index.write_text(
                json.dumps(
                    {
                        sid: {
                            "title": "unrelated title",
                            "created_at": _now_iso(),
                            "updated_at": _now_iso(),
                            "message_count": len(rows),
                            "source": "web",
                            "messages_mtime": store._messages_file_mtime(sid),  # type: ignore[attr-defined]
                            "open_api_origin_probed": 1,
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            original_load = store._load_messages
            load_calls = 0

            def counting_load(session_id: str) -> list[ChatMessage]:
                nonlocal load_calls
                load_calls += 1
                return original_load(session_id)

            store._load_messages = counting_load  # type: ignore[method-assign]
            hits = filter_sessions_by_search(
                store.list_sessions(enrich_names=False),
                "payload-137",
                load_messages=counting_load,
                load_search_entries=store.get_search_entries,
            )
            self.assertEqual(len(hits), 1)
            self.assertTrue(hits[0][1].snippet.startswith("答 ·"))
            self.assertEqual(load_calls, 0)
            self.assertTrue(store._search_sidecar_path(sid).is_file())  # type: ignore[attr-defined]

    def test_resolve_user_message_author_page_skips_api_lookup(self) -> None:
        from web_session_store import resolve_user_message_author

        meta = SessionMeta(
            id="authpage01",
            title="分页作者",
            created_at=_now_iso(),
            updated_at=_now_iso(),
            message_count=80,
            source="web",
        )
        known = {"32274159141215328": "陈墨"}
        with unittest.mock.patch(
            "dingtalk_user_lookup.collect_all_staff_labels"
        ) as collect_mock, unittest.mock.patch(
            "dingtalk_user_lookup.resolve_dingtalk_name"
        ) as api_mock:
            t0 = time.perf_counter()
            labels = []
            for _ in range(40):
                _aid, label = resolve_user_message_author(
                    ChatMessage(
                        role="user",
                        content="q",
                        timestamp=_now_iso(),
                        author_id="32274159141215328",
                        author_label="陈墨",
                    ),
                    meta,
                    known_labels=known,
                    try_api=False,
                )
                labels.append(label)
            elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertEqual(labels, ["陈墨"] * 40)
        collect_mock.assert_not_called()
        api_mock.assert_not_called()
        self.assertLess(elapsed_ms, 80.0)

    def test_tail_reads_sidecar_without_full_message_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            sid = "tailsidecar01"
            rows = []
            for i in range(140):
                rows.append(
                    {
                        "role": "user" if i % 2 == 0 else "assistant",
                        "content": f"payload-{i}-" + ("x" * 900),
                        "timestamp": f"2026-08-03T10:{i % 60:02d}:00+00:00",
                    }
                )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            store._save_messages(sid, [  # type: ignore[attr-defined]
                ChatMessage(role=row["role"], content=row["content"], timestamp=row["timestamp"])
                for row in rows
            ])
            index.write_text(
                json.dumps(
                    {
                        sid: {
                            "title": "tail sidecar",
                            "created_at": _now_iso(),
                            "updated_at": _now_iso(),
                            "message_count": len(rows),
                            "source": "web",
                            "messages_mtime": store._messages_file_mtime(sid),  # type: ignore[attr-defined]
                            "has_assistant": True,
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            original_load = store._load_messages
            load_calls = 0

            def counting_load(session_id: str) -> list[ChatMessage]:
                nonlocal load_calls
                load_calls += 1
                return original_load(session_id)

            store._load_messages = counting_load  # type: ignore[method-assign]
            tail_msgs, tail_meta = store.get_messages(sid, tail=80)
            self.assertEqual(len(tail_msgs), 80)
            self.assertEqual(tail_msgs[-1].content, rows[-1]["content"])
            self.assertTrue(tail_meta["has_older"])
            self.assertEqual(load_calls, 0)

    def test_paginate_sessions_list(self) -> None:
        rows = [{"id": f"s{i}", "updated_at": f"2026-08-03T10:{i:02d}:00+00:00"} for i in range(5)]
        page, meta = paginate_sessions_list(rows, offset=0, limit=2)
        self.assertEqual([item["id"] for item in page], ["s0", "s1"])
        self.assertEqual(meta["total"], 5)
        self.assertTrue(meta["has_more"])
        page2, meta2 = paginate_sessions_list(rows, offset=2, limit=2)
        self.assertEqual([item["id"] for item in page2], ["s2", "s3"])
        self.assertTrue(meta2["has_more"])
        page3, meta3 = paginate_sessions_list(rows, offset=4, limit=2)
        self.assertEqual([item["id"] for item in page3], ["s4"])
        self.assertFalse(meta3["has_more"])

    def test_compute_sessions_list_etag_changes_with_running_flag(self) -> None:
        base = {
            "id": "sess001",
            "title": "demo",
            "updated_at": "2026-08-13T10:00:00+00:00",
            "message_count": 3,
            "messages_mtime": 123.0,
            "pinned": False,
            "latest_preview": "preview",
        }
        idle_tag = compute_sessions_list_etag([{**base, "running": False}])
        running_tag = compute_sessions_list_etag([{**base, "running": True}])
        self.assertNotEqual(idle_tag, running_tag)

    def test_list_sessions_lite_skips_derived_meta_sync(self) -> None:
        store, _, messages_dir, _ = self._make_store_with_sessions(40)
        stat_calls = 0
        original_stat = Path.stat

        def counting_stat(self, *args, **kwargs):
            nonlocal stat_calls
            if (
                self.parent == messages_dir
                and self.suffix == ".json"
                and not self.name.endswith(".json.tail")
            ):
                stat_calls += 1
            return original_stat(self, *args, **kwargs)

        Path.stat = counting_stat  # type: ignore[method-assign]
        try:
            store.list_sessions(enrich_names=False, sync_derived_meta=False)
        finally:
            Path.stat = original_stat  # type: ignore[method-assign]
        self.assertEqual(stat_calls, 0)

    def test_list_sessions_readonly_skips_exclusive_lock(self) -> None:
        store, _, _, _ = self._make_store_with_sessions(10)

        @contextmanager
        def forbidden_exclusive():
            raise AssertionError("readonly list must not acquire exclusive index lock")

        store._exclusive_index = forbidden_exclusive  # type: ignore[method-assign]
        items = store.list_sessions(readonly=True)
        self.assertEqual(len(items), 10)

    def test_compute_active_run_etag_changes_with_markdown(self) -> None:
        from web_run_store import compute_active_run_etag

        base = {
            "active": True,
            "run_id": "run001",
            "ack_line": "收到",
            "elapsed_line": "1s",
            "batch_line": "",
            "external_line": "",
            "phase_line": "思考中",
            "markdown": "hello",
            "process": None,
        }
        tag_a = compute_active_run_etag("sess001", base)
        tag_b = compute_active_run_etag(
            "sess001",
            {**base, "markdown": "hello world"},
        )
        self.assertNotEqual(tag_a, tag_b)
        inactive = compute_active_run_etag("sess001", {"active": False})
        self.assertNotEqual(tag_a, inactive)

    def test_compute_messages_page_etag_changes_with_tail(self) -> None:
        base_msg = {"role": "user", "content": "hello", "timestamp": "2026-08-13T10:00:00+00:00"}
        tail80 = compute_messages_page_etag(
            "sess001",
            messages_mtime=100.0,
            message_count=120,
            tail=80,
            total=120,
            has_older=True,
            offset=40,
        )
        tail40 = compute_messages_page_etag(
            "sess001",
            messages_mtime=100.0,
            message_count=120,
            tail=40,
            total=120,
            has_older=True,
            offset=80,
        )
        self.assertNotEqual(tail80, tail40)

    def test_messages_meta_etag_skips_message_body(self) -> None:
        page_meta = estimate_messages_page_meta(50, tail=80)
        self.assertIsNotNone(page_meta)
        meta_tag = compute_messages_page_etag(
            "sess001",
            messages_mtime=100.0,
            message_count=50,
            tail=80,
            total=int(page_meta["total"]),  # type: ignore[index]
            has_older=bool(page_meta["has_older"]),  # type: ignore[index]
            offset=int(page_meta["offset"]),  # type: ignore[index]
        )
        self.assertTrue(meta_tag.startswith('W/"'))

    def test_save_index_uses_atomic_write_and_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            meta = store.create_session(title="原子写测试", owner_id="u1", owner_label="测试")
            self.assertTrue(index.is_file())
            store.append_message(meta.id, "user", "hello")
            backup_dir = root / "sessions_backups"
            self.assertTrue(backup_dir.is_dir())
            backups = list(backup_dir.glob("sessions_*.json"))
            self.assertGreaterEqual(len(backups), 1)
            raw = json.loads(index.read_text(encoding="utf-8"))
            self.assertIn(meta.id, raw)
            self.assertNotIn("\n  ", index.read_text(encoding="utf-8"))

    def test_estimate_messages_page_meta_returns_none_for_before(self) -> None:
        self.assertIsNone(estimate_messages_page_meta(50, before="2026-08-13T10:00:00+00:00", limit=80))

    def test_append_message_persists_source_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            meta = store.create_session(title="api tag", owner_id="u1", owner_label="测试")
            store.append_message(
                meta.id,
                "user",
                "hello from api",
                source_tag="API",
            )
            loaded = store.get_all_messages(meta.id)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].source_tag, "API")
            raw = json.loads((messages_dir / f"{meta.id}.json").read_text(encoding="utf-8"))
            self.assertEqual(raw[0].get("source_tag"), "API")

    def test_list_sessions_backfills_open_api_session_from_source_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            sid = "abc123def4567890"
            now = "2026-10-20T12:00:00+00:00"
            index.write_text(
                json.dumps(
                    {
                        sid: {
                            "title": "api question",
                            "created_at": now,
                            "updated_at": now,
                            "message_count": 2,
                            "source": "web",
                            "web_owner_id": "u1",
                            "messages_mtime": 1.0,
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (messages_dir / f"{sid}.json").write_text(
                json.dumps(
                    [
                        {
                            "role": "user",
                            "content": "hello",
                            "timestamp": now,
                            "source_tag": "API",
                        },
                        {"role": "assistant", "content": "ok", "timestamp": now},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            store.list_sessions(enrich_names=False, sync_derived_meta=True)
            reloaded = store.get_session(sid)
            assert reloaded is not None
            self.assertTrue(reloaded.open_api_session)
            raw = json.loads(index.read_text(encoding="utf-8"))[sid]
            self.assertTrue(raw.get("open_api_session"))

    def test_list_sessions_readonly_backfills_open_api_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            sid = "abc123def4567890"
            now = "2026-10-20T12:00:00+00:00"
            index.write_text(
                json.dumps(
                    {
                        sid: {
                            "title": "api question",
                            "created_at": now,
                            "updated_at": now,
                            "message_count": 2,
                            "source": "web",
                            "web_owner_id": "u1",
                            "messages_mtime": 1.0,
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (messages_dir / f"{sid}.json").write_text(
                json.dumps(
                    [
                        {
                            "role": "user",
                            "content": "hello",
                            "timestamp": now,
                            "source_tag": "API",
                        },
                        {"role": "assistant", "content": "ok", "timestamp": now},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            items = store.list_sessions(
                enrich_names=False, sync_derived_meta=False, readonly=True
            )
            self.assertEqual(len(items), 1)
            payload = items[0].to_dict(viewer_staff_id="u1")
            self.assertTrue(payload.get("open_api_session"))
            reloaded = store.get_session(sid)
            assert reloaded is not None
            self.assertTrue(reloaded.open_api_session)

    def test_open_api_session_reuses_canonical_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            client_key = "openapi:staff:u1"
            first = store.get_or_create_open_api_session(
                client_key=client_key,
                owner_id="u1",
                owner_label="测试",
                title_hint="第一条",
            )
            second = store.get_or_create_open_api_session(
                client_key=client_key,
                owner_id="u1",
                owner_label="测试",
                title_hint="第二条",
            )
            self.assertEqual(first.id, second.id)
            from web_session_store import open_api_session_id

            self.assertEqual(first.id, open_api_session_id(client_key))
            self.assertTrue(first.open_api_session)

    def test_open_api_session_reuses_latest_legacy_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            legacy = store.create_session(
                title="旧 API 会话",
                owner_id="u1",
                owner_label="测试",
                open_api_session=True,
            )
            client_key = "openapi:staff:u1"
            resolved = store.get_or_create_open_api_session(
                client_key=client_key,
                owner_id="u1",
                owner_label="测试",
                title_hint="续聊",
            )
            self.assertEqual(resolved.id, legacy.id)

    def test_append_api_message_marks_open_api_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            meta = store.create_session(title="api session", owner_id="u1", owner_label="测试")
            store.append_message(meta.id, "user", "hello from api", source_tag="API")
            reloaded = store.get_session(meta.id)
            assert reloaded is not None
            self.assertTrue(reloaded.open_api_session)
            payload = reloaded.to_dict(viewer_staff_id="u1")
            self.assertTrue(payload.get("open_api_session"))
            self.assertTrue(reloaded.is_read_only_for_viewer("u1"))

    def test_delete_session_removes_message_and_sidecar_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "sessions.json"
            messages_dir = root / "messages"
            messages_dir.mkdir()
            store = WebSessionStore(index_path=index, messages_dir=messages_dir)
            meta = store.create_session(title="delete me", owner_id="u1", owner_label="测试")
            store.append_message(meta.id, "user", "hello")
            msg_path = messages_dir / f"{meta.id}.json"
            tail_path = messages_dir / f"{meta.id}.json.tail"
            search_path = messages_dir / f"{meta.id}.json.search"
            self.assertTrue(msg_path.is_file())
            self.assertTrue(tail_path.is_file())
            self.assertTrue(search_path.is_file())
            self.assertTrue(store.delete_session(meta.id))
            self.assertFalse(msg_path.is_file())
            self.assertFalse(tail_path.is_file())
            self.assertFalse(search_path.is_file())
            self.assertIsNone(store.get_session(meta.id))


if __name__ == "__main__":
    unittest.main()
