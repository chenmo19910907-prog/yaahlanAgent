"""Web Agent 任务执行：默认子进程 worker（与 HTTP 解耦，服务重启不中断）；可选进程内线程调试。"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from batch_progress import clear_batch_progress
from batch_result import clear_batch_result
from service_agent_run_log import clear_service_agent_run_log
from cursor_runner import resolve_agent_timeout_s
from web_admin_permission import is_web_admin
from duration_history import classify_task_kind, get_duration_store
from progress_message import resolve_task_estimate_seconds
from external_agent_progress import USER_KEY_ENV, clear_external_agent_progress
from task_session import TaskInterrupted, TaskSession

from chat_runner import run_web_chat
from run_progress_reply import (
    INTERRUPT_HEADLINE,
    RETRY_HINT,
    build_run_stop_reply,
    is_agent_timeout_message,
    is_run_failure_reply,
    timeout_headline_from_message,
)
from web_file_store import consume_pending_outputs
from web_prompt import finalize_web_reply_text
from web_run_store import (
    RUN_STATUS_DONE,
    RUN_STATUS_ERROR,
    RUN_STATUS_INTERRUPTED,
    RUN_STATUS_RUNNING,
    get_run_store,
)
from web_session_store import get_session_store
from web_run_phases import PHASE_WORKER_READY

from analytics_store import estimate_tokens_from_text, get_analytics_store

logger = logging.getLogger("web-agent")

WEB_AGENT_DIR = Path(__file__).resolve().parent
PLATFORM_DIR = WEB_AGENT_DIR.parent
REPO_ROOT = PLATFORM_DIR.parent
GATEWAY_DIR = PLATFORM_DIR / "dingtalk_gateway"

if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))


def _subprocess_env() -> dict[str, str]:
    if str(PLATFORM_DIR) not in sys.path:
        sys.path.insert(0, str(PLATFORM_DIR))
    from project.runtime_env import merge_worker_env

    return merge_worker_env()


INTERRUPT_REPLY = INTERRUPT_HEADLINE

_RUN_THREADS: dict[str, threading.Thread] = {}
_RUN_PROCS: dict[str, subprocess.Popen[bytes]] = {}
_RUN_LOCK = threading.Lock()
_SPAWN_LOCKS: dict[str, threading.Lock] = {}
_SPAWN_LOCK_GUARD = threading.Lock()
_DAEMON_PROC: subprocess.Popen[bytes] | None = None
_DAEMON_LOCK = threading.Lock()
_PYTHON_EXECUTABLE: str | None = None
_ACTIVE_SESSION: TaskSession | None = None
_WORKER_SIGNALS_INSTALLED = False


def _emit_phase(store: Any, run_id: str, phase_line: str) -> None:
    line = (phase_line or "").strip()
    if not line:
        return
    _emit(store, run_id, {"type": "status", "phase_line": line})


def _notify_open_api_terminal(run_id: str) -> None:
    try:
        from web_agent_open_api import schedule_open_api_callback  # noqa: WPS433

        schedule_open_api_callback(run_id)
    except Exception:  # noqa: BLE001
        pass


def _terminate_worker_process(worker_pid: int, *, wait_s: float = 3.0) -> None:
    """终止 worker 及其子进程（Agent Shell / python 脚本）。"""
    from run_child_processes import terminate_process_tree

    pid = int(worker_pid)
    if pid <= 0 or pid == os.getpid():
        return
    try:
        terminate_process_tree(pid, wait_s=wait_s)
    except OSError as exc:
        logger.debug("终止 worker 进程树 pid=%s 失败: %s", pid, exc)


def _install_worker_signal_handlers(session: TaskSession) -> None:
    global _ACTIVE_SESSION, _WORKER_SIGNALS_INSTALLED
    _ACTIVE_SESSION = session
    if _WORKER_SIGNALS_INSTALLED:
        return

    def _on_stop(signum: int, _frame: object | None) -> None:
        sess = _ACTIVE_SESSION
        if sess is not None:
            sess.request_cancel()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)
    _WORKER_SIGNALS_INSTALLED = True


class FileBackedTaskSession(TaskSession):
    """从落盘 cancel 标记感知用户中断。"""

    def __init__(self, run_id: str) -> None:
        super().__init__()
        self._run_id = run_id
        self._store = get_run_store()

    def check_cancelled(self) -> None:
        if self._store.is_cancel_requested(self._run_id):
            self.arm_cancel()
        super().check_cancelled()


def reap_finished_run_procs() -> int:
    """wait 已结束的 one-shot worker，避免僵尸并释放 _RUN_PROCS 条目。"""
    reaped = 0
    with _RUN_LOCK:
        for rid, proc in list(_RUN_PROCS.items()):
            if proc.poll() is None:
                continue
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass
            _RUN_PROCS.pop(rid, None)
            reaped += 1
    return reaped


def _spawn_deferred_web_agent_restart(session_id: str) -> None:
    """回复落盘后再杀 HTTP 服务，避免 Web 端 SSE 断开且 activeRuns 未清理。"""
    restart_py = WEB_AGENT_DIR / "restart.py"
    if not restart_py.is_file():
        logger.error("延迟重启失败：未找到 %s", restart_py)
        return
    env = _subprocess_env()
    sid = (session_id or "").strip()
    if sid:
        from web_agent_restart import DEFERRED_RESTART_SESSION_ENV  # noqa: WPS433

        env[DEFERRED_RESTART_SESSION_ENV] = sid
    try:
        subprocess.Popen(
            [sys.executable, str(restart_py)],
            cwd=str(REPO_ROOT),
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        logger.error("延迟重启 subprocess 启动失败: %s", exc)


def is_run_thread_alive(run_id: str) -> bool:
    rid = (run_id or "").strip()
    if not rid:
        return False
    with _RUN_LOCK:
        thread = _RUN_THREADS.get(rid)
        proc = _RUN_PROCS.get(rid)
    if proc is not None:
        return proc.poll() is None
    return thread is not None and thread.is_alive()


def _resolve_python_executable() -> str:
    global _PYTHON_EXECUTABLE
    if _PYTHON_EXECUTABLE:
        return _PYTHON_EXECUTABLE
    from web_agent_worker_python import resolve_worker_python_executable

    _PYTHON_EXECUTABLE = resolve_worker_python_executable()
    return _PYTHON_EXECUTABLE


def worker_daemon_pid() -> int:
    proc = _DAEMON_PROC
    if proc is None or proc.poll() is not None:
        return 0
    return int(proc.pid)


def is_shared_worker_daemon_pid(pid: int) -> bool:
    """是否为常驻 worker daemon（中断时不可杀，否则全员任务中断）。"""
    root = int(pid)
    if root <= 0:
        return False
    tracked = worker_daemon_pid()
    if tracked > 0 and root == tracked:
        return True
    needle = "run_worker.py --daemon"
    try:
        proc = subprocess.run(
            ["pgrep", "-f", needle],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if proc.returncode != 0:
        return False
    for line in proc.stdout.splitlines():
        text = line.strip()
        if text.isdigit() and int(text) == root:
            return True
    return False


def _use_daemon_worker() -> bool:
    """常驻 daemon 为可选；默认每 run 独立子进程以支持多会话并行。"""
    return os.environ.get("WEB_AGENT_DAEMON_WORKER") == "1"


def _ensure_worker_daemon() -> subprocess.Popen[bytes]:
    global _DAEMON_PROC
    with _DAEMON_LOCK:
        if _DAEMON_PROC is not None and _DAEMON_PROC.poll() is None:
            return _DAEMON_PROC
        log_path = WEB_AGENT_DIR / "data" / "worker_daemon.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_fp = open(log_path, "a", encoding="utf-8")
        env = _subprocess_env()
        proc = subprocess.Popen(
            [
                _resolve_python_executable(),
                str(WEB_AGENT_DIR / "run_worker.py"),
                "--daemon",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            text=True,
            bufsize=1,
        )
        _DAEMON_PROC = proc
        logger.info("worker daemon 已启动 pid=%s", proc.pid)
        return proc


def _emit(store: Any, run_id: str, event: dict[str, Any]) -> None:
    store.append_event(run_id, event)


def _maybe_push_result_to_dingtalk(meta: Any, text: str, *, success: bool) -> dict[str, Any] | None:
    if not success or not meta.push_result_to_dingtalk:
        return None
    staff_id = (meta.push_dingtalk_staff_id or meta.author_id or "").strip()
    if not staff_id:
        return {"ok": False, "error": "缺少钉钉用户标识"}
    try:
        from web_dingtalk_push import push_web_result_to_dingtalk  # noqa: WPS433

        push_web_result_to_dingtalk(staff_id, text)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "钉钉推送失败 run=%s staff=%s: %s",
            meta.run_id,
            staff_id[:12],
            exc,
        )
        return {"ok": False, "error": str(exc)}


def _record_thinking_usage(meta: Any, *, session_id: str, run_id: str, reply_text: str) -> None:
    try:
        from user_thinking_usage_store import record_thinking_usage_from_reply

        record_thinking_usage_from_reply(
            reply_text,
            staff_id=str(getattr(meta, "author_id", "") or ""),
            display_name=str(getattr(meta, "author_label", "") or ""),
            run_id=run_id,
            session_id=session_id,
            source="web",
            question_preview=str(getattr(meta, "display_message", "") or getattr(meta, "message", "") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("记录思考消耗跳过 run=%s: %s", run_id, exc)


def _record_chat_complete(meta: Any, *, session_id: str, run_id: str, reply_text: str) -> None:
    prompt = str(meta.message or meta.display_message or "")
    reply = str(reply_text or "")
    total_tokens = 800 + estimate_tokens_from_text(prompt) + estimate_tokens_from_text(reply)
    get_analytics_store().record_event(
        event="chat_complete",
        page="/chat.html",
        staff_id=str(meta.author_id or ""),
        display_name=str(meta.author_label or ""),
        source="server",
        props={
            "session_id": session_id,
            "run_id": run_id,
            "model": str(meta.model or ""),
            "total_tokens": total_tokens,
            "estimated": True,
        },
    )


def execute_web_run(run_id: str) -> int:
    """执行单次 Web chat run（可在子进程或 HTTP 服务线程内调用）。"""
    from run_child_processes import kill_run_child_processes, run_child_guard

    store = get_run_store()
    meta = store.get_run(run_id)
    if meta is None:
        logger.error("run %s 不存在", run_id)
        return 1
    if meta.status != RUN_STATUS_RUNNING:
        logger.info("run %s 状态=%s，跳过", run_id, meta.status)
        return 0

    _emit_phase(store, run_id, PHASE_WORKER_READY)

    session_store = get_session_store()
    session_id = meta.session_id
    user_key = session_store.user_key(session_id)
    with run_child_guard(user_key):
        return _execute_web_run_body(
            run_id,
            meta,
            store,
            session_store,
            session_id,
            user_key,
            kill_run_child_processes=kill_run_child_processes,
        )


def _execute_web_run_body(
    run_id: str,
    meta: Any,
    store: Any,
    session_store: Any,
    session_id: str,
    user_key: str,
    *,
    kill_run_child_processes: Any,
) -> int:
    if user_key:
        os.environ[USER_KEY_ENV] = user_key
        try:
            from task_chain_estimate import save_batch_task_context  # noqa: WPS433

            save_batch_task_context(user_key, meta.message or meta.display_message)
        except (ImportError, OSError, ValueError):
            pass
    os.environ["WEB_AGENT_RUN_ID"] = run_id
    try:
        from cursor_usage_run_delta import capture_run_usage_before_async

        capture_run_usage_before_async(run_id)
    except Exception:  # noqa: BLE001
        pass
    author_id = (getattr(meta, "author_id", None) or "").strip()
    author_label = (getattr(meta, "author_label", None) or "").strip()
    if author_id:
        os.environ["WEB_AGENT_CALLER_STAFF_ID"] = author_id
    else:
        os.environ.pop("WEB_AGENT_CALLER_STAFF_ID", None)
    if author_label:
        os.environ["WEB_AGENT_CALLER_NAME"] = author_label
    else:
        os.environ.pop("WEB_AGENT_CALLER_NAME", None)
    try:
        from web_agent_audit_context import publish_audit_context

        publish_audit_context(
            batch_key=user_key,
            run_id=run_id,
            operator_staff_id=author_id,
            operator_name=author_label,
            source="web",
        )
    except Exception:  # noqa: BLE001
        pass
    task_kind = classify_task_kind(meta.message)
    task_estimate_s = resolve_task_estimate_seconds(task_kind, prompt=meta.message)
    run_timeout_s = resolve_agent_timeout_s(
        is_admin=is_web_admin(staff_id=meta.author_id or None),
    )
    session_ctrl = FileBackedTaskSession(run_id)
    _install_worker_signal_handlers(session_ctrl)
    session_ctrl.begin(
        meta.message or meta.display_message,
        conversation_id=user_key,
        budget_s=float(run_timeout_s),
    )

    def on_phase(phase_line: str) -> None:
        _emit_phase(store, run_id, phase_line)

    started_at = time.monotonic()
    last_markdown = ""
    status = "error"

    def on_render(markdown: str, process: dict[str, Any] | None = None) -> None:
        nonlocal last_markdown
        last_markdown = markdown
        event: dict[str, Any] = {"type": "delta", "markdown": markdown}
        if isinstance(process, dict):
            event["process"] = process
        _emit(store, run_id, event)

    terminal_seq = 0

    def on_terminal(chunk: str) -> None:
        nonlocal terminal_seq
        piece = str(chunk or "")
        if not piece:
            return
        terminal_seq += 1
        _emit(store, run_id, {"type": "terminal", "chunk": piece, "seq": terminal_seq})

    def _terminal_fields_for_event() -> dict[str, Any]:
        snap = store.get_snapshot(run_id)
        if snap is None:
            return {}
        text = str(getattr(snap, "last_terminal_text", "") or "").strip()
        if not text:
            return {}
        return {
            "terminal_text": text,
            "terminal_seq": int(getattr(snap, "last_terminal_seq", 0) or 0),
        }

    def _append_assistant(text: str) -> list[dict[str, object]]:
        output_files = consume_pending_outputs(session_id)
        file_payload = [item.to_message_dict() for item in output_files]
        if is_run_failure_reply(text) and session_store.replace_last_assistant_if_failure(
            session_id,
            text,
            files=file_payload,
            run_id=run_id,
        ):
            return file_payload
        session_store.append_message(
            session_id,
            "assistant",
            text,
            files=file_payload,
            run_id=run_id,
        )
        return file_payload

    def _finalize_run_reply(body: str, elapsed: float, *, run_status: str) -> str:
        return finalize_web_reply_text(
            body,
            elapsed,
            task_kind=task_kind,
            prompt=meta.message,
            reply_mode=meta.reply_mode,
            user_key=user_key,
        )

    try:
        from command_router import try_route  # noqa: WPS433

        routed = try_route(meta.message or meta.display_message, session=session_ctrl)
        if routed.handled:
            if routed.task_kind:
                task_kind = classify_task_kind(
                    meta.message,
                    route_kind=routed.task_kind,
                )
                task_estimate_s = resolve_task_estimate_seconds(
                    task_kind,
                    prompt=meta.message,
                )
            elapsed = time.monotonic() - started_at
            defer_restart = bool(getattr(routed, "defer_web_agent_restart", False))
            if defer_restart:
                body = ""
                final_text = ""
                reply_files: list[dict[str, object]] = []
            else:
                body = routed.output or "任务已完成。"
                final_text = _finalize_run_reply(body, elapsed, run_status=RUN_STATUS_DONE)
                reply_files = _append_assistant(final_text)
            fresh_meta = store.get_run(run_id) or meta
            dingtalk_push = (
                None
                if defer_restart
                else _maybe_push_result_to_dingtalk(fresh_meta, final_text, success=True)
            )
            done_event: dict[str, Any] = {
                "type": "done",
                "text": final_text,
                "run_id": run_id,
                **_terminal_fields_for_event(),
            }
            if defer_restart:
                done_event["deferred_web_agent_restart"] = True
            if reply_files:
                done_event["files"] = reply_files
            if dingtalk_push is not None:
                done_event["dingtalk_push"] = dingtalk_push
            _emit(store, run_id, done_event)
            store.mark_status(run_id, RUN_STATUS_DONE)
            _notify_open_api_terminal(run_id)
            _record_thinking_usage(
                meta,
                session_id=session_id,
                run_id=run_id,
                reply_text=final_text,
            )
            _record_chat_complete(
                meta,
                session_id=session_id,
                run_id=run_id,
                reply_text=final_text,
            )
            get_duration_store().record(
                task_kind,
                elapsed,
                status="ok",
                estimate_s=task_estimate_s,
            )
            if defer_restart:
                _spawn_deferred_web_agent_restart(session_id)
            return 0

        final = run_web_chat(
            session_id,
            meta.message,
            staff_id=meta.author_id or None,
            requester_name=meta.author_label or None,
            image_paths=meta.image_paths,
            file_paths=meta.file_paths,
            attachment_names=meta.attachment_names,
            on_render=on_render,
            session_ctrl=session_ctrl,
            timeout_s=run_timeout_s,
            model=meta.model or None,
            enabled_external_agents=meta.enabled_external_agents or None,
            reply_mode=meta.reply_mode or None,
            on_phase=on_phase,
            on_terminal=on_terminal,
        )
        elapsed = time.monotonic() - started_at
        body = final or last_markdown
        final_text = _finalize_run_reply(body, elapsed, run_status=RUN_STATUS_DONE)
        reply_files = _append_assistant(final_text)
        fresh_meta = store.get_run(run_id) or meta
        dingtalk_push = _maybe_push_result_to_dingtalk(fresh_meta, final_text, success=True)
        done_event = {
            "type": "done",
            "text": final_text,
            "run_id": run_id,
            **_terminal_fields_for_event(),
        }
        if reply_files:
            done_event["files"] = reply_files
        if dingtalk_push is not None:
            done_event["dingtalk_push"] = dingtalk_push
        _emit(store, run_id, done_event)
        store.mark_status(run_id, RUN_STATUS_DONE)
        _notify_open_api_terminal(run_id)
        _record_thinking_usage(meta, session_id=session_id, run_id=run_id, reply_text=final_text)
        _record_chat_complete(meta, session_id=session_id, run_id=run_id, reply_text=final_text)
        status = "ok"
        return 0
    except TaskInterrupted as interrupt_exc:
        if user_key:
            kill_run_child_processes(user_key)
        elapsed = time.monotonic() - started_at
        snap = store.get_snapshot(run_id)
        terminal_text = str(getattr(snap, "last_terminal_text", "") or "") if snap else ""
        body = build_run_stop_reply(
            INTERRUPT_REPLY,
            user_key=user_key,
            stream_markdown=last_markdown,
            batch_line=str(getattr(snap, "last_batch_line", "") or "") if snap else "",
            external_line=str(getattr(snap, "last_external_line", "") or "") if snap else "",
            terminal_text=terminal_text,
        )
        try:
            from cursor_usage_run_delta import append_usage_footer

            # 中断热路径不拉 Dashboard（单次请求最长 20s）；用量由 HTTP 后台补。
            footer = str(getattr(interrupt_exc, "usage_footer", "") or "").strip()
            if footer:
                body = append_usage_footer(body, footer)
        except Exception:  # noqa: BLE001
            pass
        final_text = _finalize_run_reply(body, elapsed, run_status=RUN_STATUS_INTERRUPTED)
        _append_assistant(final_text)
        _emit(
            store,
            run_id,
            {
                "type": "done",
                "text": final_text,
                "run_id": run_id,
                **_terminal_fields_for_event(),
            },
        )
        store.mark_status(run_id, RUN_STATUS_INTERRUPTED)
        _notify_open_api_terminal(run_id)
        _record_thinking_usage(meta, session_id=session_id, run_id=run_id, reply_text=final_text)
        status = "interrupted"
        return 0
    except Exception as exc:  # noqa: BLE001
        elapsed = time.monotonic() - started_at
        err_msg = str(exc)
        logger.exception("Web chat run failed run=%s session=%s", run_id, session_id)
        if is_agent_timeout_message(err_msg):
            snap = store.get_snapshot(run_id)
            body = build_run_stop_reply(
                timeout_headline_from_message(err_msg),
                user_key=user_key,
                stream_markdown=last_markdown,
                batch_line=str(getattr(snap, "last_batch_line", "") or "") if snap else "",
                external_line=str(getattr(snap, "last_external_line", "") or "") if snap else "",
                terminal_text=str(getattr(snap, "last_terminal_text", "") or "") if snap else "",
            )
        else:
            body = f"⚠️ {err_msg}\n\n{RETRY_HINT}"
        final_text = _finalize_run_reply(body, elapsed, run_status=RUN_STATUS_ERROR)
        _append_assistant(final_text)
        _emit(
            store,
            run_id,
            {
                "type": "error",
                "message": err_msg,
                "text": final_text,
                "run_id": run_id,
                **_terminal_fields_for_event(),
            },
        )
        store.mark_status(run_id, RUN_STATUS_ERROR)
        _notify_open_api_terminal(run_id)
        _record_thinking_usage(meta, session_id=session_id, run_id=run_id, reply_text=final_text)
        return 1
    finally:
        global _ACTIVE_SESSION
        if _ACTIVE_SESSION is session_ctrl:
            _ACTIVE_SESSION = None
        clear_batch_progress(user_key)
        clear_batch_result(user_key)
        clear_service_agent_run_log(user_key)
        clear_external_agent_progress(user_key)
        os.environ.pop(USER_KEY_ENV, None)
        os.environ.pop("WEB_AGENT_RUN_ID", None)
        os.environ.pop("WEB_AGENT_CALLER_STAFF_ID", None)
        os.environ.pop("WEB_AGENT_CALLER_NAME", None)
        session_ctrl.end()
        if status != "interrupted":
            get_duration_store().record(
                task_kind,
                time.monotonic() - started_at,
                status=status,
                estimate_s=task_estimate_s,
            )


def _start_run_in_thread(run_id: str) -> int:
    """进程内线程（调试用 WEB_AGENT_INPROCESS_RUN=1）。"""
    rid = (run_id or "").strip()
    if not rid:
        raise ValueError("run_id 不能为空")
    if is_run_thread_alive(rid):
        logger.info("run %s 已在执行中，跳过重复启动", rid)
        return os.getpid()

    store = get_run_store()

    def _target() -> None:
        try:
            execute_web_run(rid)
        finally:
            with _RUN_LOCK:
                _RUN_THREADS.pop(rid, None)

    thread = threading.Thread(
        target=_target,
        daemon=True,
        name=f"web-run-{rid}",
    )
    with _RUN_LOCK:
        _RUN_THREADS[rid] = thread
    store.set_worker_pid(rid, os.getpid())
    thread.start()
    logger.info("start in-process run=%s pid=%s", rid, os.getpid())
    return os.getpid()


def _spawn_lock_for(run_id: str) -> threading.Lock:
    with _SPAWN_LOCK_GUARD:
        lock = _SPAWN_LOCKS.get(run_id)
        if lock is None:
            lock = threading.Lock()
            _SPAWN_LOCKS[run_id] = lock
        return lock


def _dispatch_run_to_daemon(rid: str) -> int:
    store = get_run_store()
    proc = _ensure_worker_daemon()
    if proc.stdin is None:
        raise RuntimeError("worker daemon stdin 不可用")
    proc.stdin.write(f"{rid}\n")
    proc.stdin.flush()
    discovered = store.discover_worker_pid(rid)
    if discovered > 0:
        store.set_worker_pid(rid, discovered)
        logger.info("dispatch run=%s -> worker pid=%s (via daemon)", rid, discovered)
        return discovered
    logger.info("dispatch run=%s -> daemon pid=%s (worker spawning)", rid, proc.pid)
    return int(proc.pid)


def _spawn_one_shot_worker(rid: str) -> int:
    store = get_run_store()
    log_path = WEB_AGENT_DIR / "data" / "runs" / rid / "worker.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fp = open(log_path, "a", encoding="utf-8")
    env = _subprocess_env()
    proc = subprocess.Popen(
        [
            _resolve_python_executable(),
            str(WEB_AGENT_DIR / "run_worker.py"),
            "--run-id",
            rid,
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=log_fp,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    with _RUN_LOCK:
        _RUN_PROCS[rid] = proc
    store.set_worker_pid(rid, proc.pid)
    run_meta = store.get_run(rid)
    if run_meta is not None:
        spawn_user_key = get_session_store().user_key(run_meta.session_id)
        if spawn_user_key:
            from run_child_processes import register_run_child

            register_run_child(spawn_user_key, proc.pid)
    reap_finished_run_procs()
    logger.info("spawn one-shot worker run=%s pid=%s", rid, proc.pid)
    return int(proc.pid)


def start_run_in_subprocess(run_id: str) -> int:
    """派发 run 到独立 worker 子进程（默认并行）；可选 WEB_AGENT_DAEMON_WORKER=1 经 daemon 转发。"""
    rid = (run_id or "").strip()
    if not rid:
        raise ValueError("run_id 不能为空")

    store = get_run_store()
    lock = _spawn_lock_for(rid)
    with lock:
        if store.is_worker_alive(rid):
            meta = store.get_run(rid)
            worker_pid = int(meta.worker_pid) if meta is not None else 0
            logger.info("run %s worker pid=%s 仍在运行", rid, worker_pid)
            return worker_pid

        if _use_daemon_worker():
            return _dispatch_run_to_daemon(rid)

        with _RUN_LOCK:
            proc = _RUN_PROCS.get(rid)
            if proc is not None and proc.poll() is None:
                store.set_worker_pid(rid, proc.pid)
                logger.info("run %s 复用内存中 worker pid=%s", rid, proc.pid)
                return int(proc.pid)

        return _spawn_one_shot_worker(rid)


def start_run_in_background(run_id: str) -> int:
    if os.environ.get("WEB_AGENT_INPROCESS_RUN") == "1":
        return _start_run_in_thread(run_id)
    return start_run_in_subprocess(run_id)


def warm_worker_subprocess() -> None:
    """预 import worker 依赖，降低首任务子进程冷启动。"""
    env = _subprocess_env()
    try:
        proc = subprocess.run(
            [
                _resolve_python_executable(),
                str(WEB_AGENT_DIR / "run_worker.py"),
                "--warm",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            timeout=180,
            check=False,
        )
        if proc.returncode == 0:
            logger.info("worker 子进程依赖预热完成")
        else:
            stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
            logger.warning("worker 子进程预热 exit=%s: %s", proc.returncode, stderr[:240])
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("worker 子进程预热失败: %s", exc)


def init_agent_runtime() -> None:
    """HTTP 服务启动时预热 Bridge、Agent 池；可选启动 worker daemon。"""
    import threading

    from chat_runner import ensure_bridge

    ensure_bridge()
    if _use_daemon_worker():
        _ensure_worker_daemon()
        logger.info("Web Agent 运行时已预热（Bridge + Agent 池 + worker daemon）")
    else:
        logger.info("Web Agent 运行时已预热（Bridge + Agent 池 + 并行 one-shot worker）")

    def _warm_background() -> None:
        try:
            from credential_health import warm_credential_probes  # noqa: WPS433

            warm_credential_probes()
        except (ImportError, OSError, ValueError) as exc:
            logger.debug("凭证探活预热跳过: %s", exc)
        warm_worker_subprocess()

    threading.Thread(target=_warm_background, daemon=True, name="worker-warm").start()
