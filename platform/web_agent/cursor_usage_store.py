"""团队共享存储 Cursor Dashboard 会话凭据（支持多账号）。"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("web-agent")

WEB_AGENT_DIR = Path(__file__).resolve().parent
STORE_PATH = WEB_AGENT_DIR / "data" / "cursor_usage_credentials.json"
SHARED_USAGE_SCOPE = "__shared__"
DEFAULT_ACCOUNT_ID = "default"


def usage_account_scope(account_id: str) -> str:
    aid = (account_id or "").strip() or DEFAULT_ACCOUNT_ID
    return f"acct_{aid}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_cred_row() -> dict[str, str]:
    return {
        "label": "",
        "sessionToken": "",
        "cursorEmail": "",
        "cursorApiKey": "",
        "teamId": "",
        "workosId": "",
        "updatedAt": "",
    }


class CursorUsageCredentialStore:
    def __init__(self, path: Path = STORE_PATH) -> None:
        self._path = path
        self._lock = threading.RLock()

    def _read_document(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {"users": {}, "accounts": {}}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取 Cursor 用量凭据失败: %s", exc)
            return {"users": {}, "accounts": {}}
        if not isinstance(raw, dict):
            return {"users": {}, "accounts": {}}
        users = raw.get("users")
        accounts = raw.get("accounts")
        return {
            "users": users if isinstance(users, dict) else {},
            "accounts": accounts if isinstance(accounts, dict) else {},
        }

    def _write_document(
        self,
        users: dict[str, Any],
        accounts: dict[str, Any],
    ) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(
                {"users": users, "accounts": accounts},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _parse_user_row(self, item: dict[str, Any]) -> dict[str, str]:
        return {
            "label": str(item.get("label") or "").strip(),
            "sessionToken": str(item.get("sessionToken") or "").strip(),
            "cursorEmail": str(item.get("cursorEmail") or "").strip(),
            "cursorApiKey": str(item.get("cursorApiKey") or "").strip(),
            "teamId": str(item.get("teamId") or "").strip(),
            "workosId": str(item.get("workosId") or "").strip(),
            "updatedAt": str(item.get("updatedAt") or "").strip(),
        }

    def _migrate_legacy_users(
        self, users: dict[str, Any], accounts: dict[str, Any]
    ) -> bool:
        changed = False
        if accounts:
            return False
        if self._migrate_users_to_shared(users):
            changed = True
        shared = users.get(SHARED_USAGE_SCOPE)
        if isinstance(shared, dict) and (
            shared.get("sessionToken") or shared.get("cursorEmail")
        ):
            row = self._parse_user_row(shared)
            if not row.get("label"):
                row["label"] = row["cursorEmail"] or "默认账号"
            accounts[DEFAULT_ACCOUNT_ID] = row
            changed = True
        elif users:
            best_key = ""
            best_row: dict[str, str] | None = None
            best_ts = ""
            for uid, item in users.items():
                if uid == SHARED_USAGE_SCOPE or not isinstance(item, dict):
                    continue
                if not (item.get("sessionToken") or item.get("cursorEmail")):
                    continue
                ts = str(item.get("updatedAt") or "")
                if best_row is None or ts >= best_ts:
                    best_ts = ts
                    best_key = str(uid)
                    best_row = self._parse_user_row(item)
            if best_row:
                if not best_row.get("label"):
                    best_row["label"] = best_row["cursorEmail"] or best_key[:12] or "默认账号"
                accounts[DEFAULT_ACCOUNT_ID] = best_row
                changed = True
        return changed

    def _migrate_users_to_shared(self, users: dict[str, dict[str, str]]) -> bool:
        shared = users.get(SHARED_USAGE_SCOPE, {})
        if isinstance(shared, dict) and (
            shared.get("sessionToken") or shared.get("cursorEmail")
        ):
            return False
        best: dict[str, str] | None = None
        best_ts = ""
        for uid, item in users.items():
            if uid == SHARED_USAGE_SCOPE or not isinstance(item, dict):
                continue
            if not (item.get("sessionToken") or item.get("cursorEmail")):
                continue
            ts = str(item.get("updatedAt") or "")
            if best is None or ts >= best_ts:
                best_ts = ts
                best = self._parse_user_row(item)
        if not best:
            return False
        users[SHARED_USAGE_SCOPE] = {
            k: v for k, v in best.items() if k != "label"
        }
        return True

    def _load_accounts(self) -> dict[str, dict[str, str]]:
        with self._lock:
            doc = self._read_document()
            users = doc["users"]
            accounts_raw = doc["accounts"]
            accounts: dict[str, dict[str, str]] = {}
            for aid, item in accounts_raw.items():
                key = str(aid or "").strip()
                if not key or not isinstance(item, dict):
                    continue
                accounts[key] = self._parse_user_row(item)
            if self._migrate_legacy_users(users, accounts):
                self._write_document(users, accounts)
            elif accounts_raw != accounts and accounts:
                self._write_document(users, accounts)
            return accounts

    def _save_accounts(self, accounts: dict[str, dict[str, str]]) -> None:
        doc = self._read_document()
        users = doc["users"]
        shared = accounts.get(DEFAULT_ACCOUNT_ID) or next(iter(accounts.values()), None)
        if shared and (shared.get("sessionToken") or shared.get("cursorEmail")):
            users[SHARED_USAGE_SCOPE] = {
                "sessionToken": shared.get("sessionToken", ""),
                "cursorEmail": shared.get("cursorEmail", ""),
                "cursorApiKey": shared.get("cursorApiKey", ""),
                "teamId": shared.get("teamId", ""),
                "workosId": shared.get("workosId", ""),
                "updatedAt": shared.get("updatedAt", ""),
            }
        elif SHARED_USAGE_SCOPE in users:
            users.pop(SHARED_USAGE_SCOPE, None)
        self._write_document(users, accounts)

    def list_accounts(self) -> list[dict[str, Any]]:
        accounts = self._load_accounts()
        rows: list[dict[str, Any]] = []
        for aid, row in accounts.items():
            if not (row.get("sessionToken") or row.get("cursorEmail")):
                continue
            label = (row.get("label") or row.get("cursorEmail") or aid).strip()
            rows.append(
                {
                    "id": aid,
                    "label": label,
                    "cursorEmail": (row.get("cursorEmail") or "").strip(),
                    "hasSessionToken": bool(row.get("sessionToken")),
                    "hasCursorEmail": bool(row.get("cursorEmail")),
                    "hasCursorApiKey": bool(row.get("cursorApiKey")),
                    "updatedAt": row.get("updatedAt") or None,
                }
            )
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def list_account_ids(self) -> list[str]:
        return [str(item["id"]) for item in self.list_accounts()]

    def get_account_credentials(self, account_id: str) -> dict[str, str]:
        aid = (account_id or "").strip() or DEFAULT_ACCOUNT_ID
        accounts = self._load_accounts()
        row = accounts.get(aid, _empty_cred_row())
        return dict(row)

    def get_credentials(self, staff_id: str) -> dict[str, str]:
        sid = (staff_id or "").strip()
        if not sid:
            return _empty_cred_row()
        if sid == SHARED_USAGE_SCOPE:
            accounts = self._load_accounts()
            if accounts:
                first_id = self.list_account_ids()[0] if self.list_account_ids() else DEFAULT_ACCOUNT_ID
                return self.get_account_credentials(first_id)
        doc = self._read_document()
        users = doc["users"]
        if sid == SHARED_USAGE_SCOPE and self._migrate_users_to_shared(users):
            with self._lock:
                self._write_document(users, doc["accounts"])
        row = users.get(sid, {}) if isinstance(users, dict) else {}
        if not isinstance(row, dict):
            row = {}
        parsed = self._parse_user_row(row)
        if sid == SHARED_USAGE_SCOPE and not (
            parsed.get("sessionToken") or parsed.get("cursorEmail")
        ):
            return self.get_account_credentials(DEFAULT_ACCOUNT_ID)
        return parsed

    def team_status(self) -> dict[str, Any]:
        accounts = self.list_accounts()
        first = accounts[0] if accounts else None
        return {
            "configured": bool(accounts),
            "accounts": accounts,
            "defaultAccountId": first["id"] if first else None,
            "hasSessionToken": bool(first and first.get("hasSessionToken")),
            "hasCursorEmail": bool(first and first.get("hasCursorEmail")),
            "updatedAt": (first or {}).get("updatedAt"),
        }

    def status_for_staff(self, staff_id: str) -> dict[str, Any]:
        if (staff_id or "").strip() == SHARED_USAGE_SCOPE:
            return self.team_status()
        creds = self.get_credentials(staff_id)
        return {
            "configured": bool(creds["sessionToken"] or creds["cursorEmail"]),
            "hasSessionToken": bool(creds["sessionToken"]),
            "hasCursorEmail": bool(creds["cursorEmail"]),
            "updatedAt": creds["updatedAt"] or None,
        }

    def upsert_account(
        self,
        account_id: str | None = None,
        *,
        label: str | None = None,
        session_token: str | None = None,
        cursor_email: str | None = None,
        cursor_api_key: str | None = None,
        team_id: str | None = None,
        workos_id: str | None = None,
    ) -> dict[str, Any]:
        token = (session_token or "").strip() if session_token is not None else None
        email = (cursor_email or "").strip().lower() if cursor_email is not None else None
        api_key = (cursor_api_key or "").strip() if cursor_api_key is not None else None
        team = (team_id or "").strip() if team_id is not None else None
        workos = (workos_id or "").strip() if workos_id is not None else None
        label_val = (label or "").strip() if label is not None else None
        if email is not None and email and "@" not in email:
            raise ValueError("Cursor 邮箱格式无效")

        with self._lock:
            accounts = self._load_accounts()
            aid = (account_id or "").strip()
            if not aid:
                aid = secrets.token_hex(4)
            current = accounts.get(aid, _empty_cred_row())
            next_row = dict(current)
            next_row["updatedAt"] = _now_iso()
            if label_val is not None:
                next_row["label"] = label_val
            if token is not None:
                next_row["sessionToken"] = token
            if email is not None:
                next_row["cursorEmail"] = email
            if api_key is not None:
                next_row["cursorApiKey"] = api_key
            if team is not None:
                next_row["teamId"] = team
            if workos is not None:
                next_row["workosId"] = workos
            if not next_row["sessionToken"] and not next_row["cursorEmail"]:
                accounts.pop(aid, None)
            else:
                if not next_row.get("label"):
                    next_row["label"] = next_row["cursorEmail"] or aid
                accounts[aid] = next_row
            self._save_accounts(accounts)
        status = self.team_status()
        status["accountId"] = aid
        return status

    def upsert(
        self,
        staff_id: str,
        *,
        session_token: str | None = None,
        cursor_email: str | None = None,
        team_id: str | None = None,
        workos_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (staff_id or "").strip()
        if not sid:
            raise ValueError("staff_id 不能为空")
        if sid == SHARED_USAGE_SCOPE:
            accounts = self._load_accounts()
            if not accounts:
                aid = DEFAULT_ACCOUNT_ID
            elif DEFAULT_ACCOUNT_ID in accounts:
                aid = DEFAULT_ACCOUNT_ID
            else:
                aid = self.list_account_ids()[0]
            return self.upsert_account(
                aid or None,
                session_token=session_token,
                cursor_email=cursor_email,
                team_id=team_id,
                workos_id=workos_id,
            )
        token = (session_token or "").strip() if session_token is not None else None
        email = (cursor_email or "").strip().lower() if cursor_email is not None else None
        team = (team_id or "").strip() if team_id is not None else None
        workos = (workos_id or "").strip() if workos_id is not None else None
        if email is not None and email and "@" not in email:
            raise ValueError("Cursor 邮箱格式无效")

        with self._lock:
            doc = self._read_document()
            users = doc["users"]
            current = users.get(sid, {})
            if not isinstance(current, dict):
                current = {}
            next_row = {
                "sessionToken": current.get("sessionToken", ""),
                "cursorEmail": current.get("cursorEmail", ""),
                "teamId": current.get("teamId", ""),
                "workosId": current.get("workosId", ""),
                "updatedAt": _now_iso(),
            }
            if token is not None:
                next_row["sessionToken"] = token
            if email is not None:
                next_row["cursorEmail"] = email
            if team is not None:
                next_row["teamId"] = team
            if workos is not None:
                next_row["workosId"] = workos
            if not next_row["sessionToken"] and not next_row["cursorEmail"]:
                users.pop(sid, None)
            else:
                users[sid] = next_row
            self._write_document(users, doc["accounts"])
        return self.status_for_staff(sid)

    def delete_account(self, account_id: str) -> dict[str, Any]:
        aid = (account_id or "").strip()
        if not aid:
            raise ValueError("account_id 不能为空")
        with self._lock:
            accounts = self._load_accounts()
            accounts.pop(aid, None)
            self._save_accounts(accounts)
        return self.team_status()

    def clear_all_accounts(self) -> dict[str, Any]:
        with self._lock:
            self._write_document({}, {})
        return self.team_status()

    def clear(self, staff_id: str) -> dict[str, Any]:
        sid = (staff_id or "").strip()
        if not sid:
            return {"configured": False, "hasSessionToken": False, "hasCursorEmail": False}
        if sid == SHARED_USAGE_SCOPE:
            return self.clear_all_accounts()
        with self._lock:
            doc = self._read_document()
            users = doc["users"]
            users.pop(sid, None)
            self._write_document(users, doc["accounts"])
        return self.status_for_staff(sid)


_STORE: CursorUsageCredentialStore | None = None


def get_cursor_usage_store() -> CursorUsageCredentialStore:
    global _STORE
    if _STORE is None:
        _STORE = CursorUsageCredentialStore()
    return _STORE