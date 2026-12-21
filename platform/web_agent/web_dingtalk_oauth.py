"""钉钉登录：H5 免登 authCode，以及浏览器扫码/授权 OAuth。"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
GATEWAY_DIR = WEB_AGENT_DIR.parent / "dingtalk_gateway"

if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

from env_loader import load_env_local  # noqa: E402
from web_agent_urls import web_agent_public_base_url  # noqa: E402
from web_otp_auth import WebAuthUser, get_web_otp_store  # noqa: E402

logger = logging.getLogger("web-agent")

GETUSERINFO_URL = "https://oapi.dingtalk.com/topapi/v2/user/getuserinfo"
GETBYUNIONID_URL = "https://oapi.dingtalk.com/topapi/user/getbyunionid"
SCAN_AUTH_URL = "https://login.dingtalk.com/oauth2/auth"
USER_ACCESS_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/userAccessToken"
CONTACT_USERS_ME_URL = "https://api.dingtalk.com/v1.0/contact/users/me"
SCAN_STATE_COOKIE = "web_agent_dingtalk_oauth_state"
SCAN_STATE_TTL_S = 600
SCAN_CALLBACK_PATHS = frozenset(
    {
        "/",
        "/login",
        "/login.html",
        "/api/auth/dingtalk-callback",
    }
)


def _env_bool(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "no", "off")


def dingtalk_oauth_enabled() -> bool:
    """是否启用钉钉 OAuth 免登（需 ClientId + CorpId）。"""
    if not _env_bool("WEB_AGENT_DINGTALK_OAUTH", True):
        return False
    load_env_local()
    client_id = os.environ.get("DINGTALK_CLIENT_ID", "").strip()
    corp_id = os.environ.get("DINGTALK_CORP_ID", "").strip()
    return bool(client_id and corp_id)


def dingtalk_scan_login_enabled() -> bool:
    """浏览器扫码/授权登录：需 ClientId + Secret；回调地址取登记的站点根。"""
    if not dingtalk_oauth_enabled():
        return False
    load_env_local()
    secret = os.environ.get("DINGTALK_CLIENT_SECRET", "").strip()
    return bool(secret and dingtalk_scan_redirect_uri())


def dingtalk_scan_redirect_uri() -> str:
    """与开放平台登记的重定向 URL 逐字一致（无路径、无末尾 /）。"""
    load_env_local()
    override = os.environ.get("WEB_AGENT_DINGTALK_REDIRECT_URI", "").strip()
    if override:
        first = override.split(",")[0].strip().rstrip("/")
        if first:
            return first
    return web_agent_public_base_url().rstrip("/")


def dingtalk_oauth_public_config() -> dict[str, object]:
    """供前端 JSAPI / 扫码登录使用的公开配置（不含 Secret）。"""
    load_env_local()
    enabled = dingtalk_oauth_enabled()
    scan_enabled = dingtalk_scan_login_enabled()
    return {
        "enabled": enabled,
        "clientId": os.environ.get("DINGTALK_CLIENT_ID", "").strip() if enabled else "",
        "corpId": os.environ.get("DINGTALK_CORP_ID", "").strip() if enabled else "",
        "scanEnabled": scan_enabled,
        "scanLoginPath": "/api/auth/dingtalk-login" if scan_enabled else "",
        "redirectUri": dingtalk_scan_redirect_uri() if scan_enabled else "",
    }


def new_scan_oauth_state() -> str:
    return secrets.token_urlsafe(24)


def cookie_header_value(cookie_header: str, name: str) -> str:
    prefix = f"{name}="
    for part in (cookie_header or "").split(";"):
        piece = part.strip()
        if piece.startswith(prefix):
            return piece.split("=", 1)[1].strip()
    return ""


def scan_state_cookie_header(state: str, *, secure: bool = False) -> str:
    secure_flag = "; Secure" if secure else ""
    return (
        f"{SCAN_STATE_COOKIE}={state}; HttpOnly; Path=/; "
        f"Max-Age={SCAN_STATE_TTL_S}; SameSite=Lax{secure_flag}"
    )


def clear_scan_state_cookie_header(*, secure: bool = False) -> str:
    secure_flag = "; Secure" if secure else ""
    return (
        f"{SCAN_STATE_COOKIE}=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax{secure_flag}"
    )


def query_has_scan_callback(query: str) -> bool:
    params = urllib.parse.parse_qs(query or "", keep_blank_values=True)
    if params.get("error"):
        return True
    code = _first_query(params, "authCode") or _first_query(params, "code")
    state = _first_query(params, "state")
    return bool(code or state)


def is_scan_callback_request(path: str, query: str) -> bool:
    normalized = (path or "").rstrip("/") or "/"
    if normalized not in SCAN_CALLBACK_PATHS:
        return False
    return query_has_scan_callback(query)


def parse_scan_callback_query(query: str) -> tuple[str, str, str | None]:
    """返回 (auth_code, state, error_message)。"""
    params = urllib.parse.parse_qs(query or "", keep_blank_values=True)
    err = _first_query(params, "error")
    if err:
        desc = _first_query(params, "error_description") or err
        if err in ("access_denied", "consent_required"):
            return "", "", "已取消钉钉授权"
        return "", "", f"钉钉授权失败：{desc}"
    code = _first_query(params, "authCode") or _first_query(params, "code")
    state = _first_query(params, "state")
    if not code:
        return "", state, "缺少钉钉授权码"
    if not state:
        return code, "", "缺少登录状态校验"
    return code, state, None


def scan_states_match(cookie_state: str, query_state: str) -> bool:
    left = (cookie_state or "").strip()
    right = (query_state or "").strip()
    if not left or not right:
        return False
    return hmac.compare_digest(left, right)


def build_scan_authorize_url(state: str) -> str:
    load_env_local()
    client_id = os.environ.get("DINGTALK_CLIENT_ID", "").strip()
    redirect_uri = dingtalk_scan_redirect_uri()
    query = urllib.parse.urlencode(
        {
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "client_id": client_id,
            "scope": "openid",
            "state": state,
            "prompt": "consent",
        }
    )
    return f"{SCAN_AUTH_URL}?{query}"


def _first_query(params: dict[str, list[str]], key: str) -> str:
    values = params.get(key) or []
    if not values:
        return ""
    return str(values[0] or "").strip()


def _get_app_access_token() -> str:
    from alidocs_upload import get_access_token  # noqa: WPS433

    return get_access_token()


def _decode_json_body(raw_bytes: bytes) -> dict[str, object]:
    raw = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(raw, dict):
        raise RuntimeError("钉钉接口返回格式异常")
    return raw


def _request_json(
    url: str,
    *,
    method: str,
    payload: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, object]:
    data = None
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return _decode_json_body(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        message = body[:300]
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                message = str(
                    parsed.get("message")
                    or parsed.get("errmsg")
                    or parsed.get("error_description")
                    or message
                )
        except json.JSONDecodeError:
            pass
        raise RuntimeError(f"钉钉接口 HTTP {exc.code}: {message}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"钉钉接口网络错误: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("钉钉接口返回非 JSON") from exc


def _post_topapi(url: str, payload: dict[str, object]) -> dict[str, object]:
    return _request_json(url, method="POST", payload=payload)


def resolve_user_from_auth_code(auth_code: str) -> tuple[WebAuthUser | None, str | None]:
    """用免登 authCode 解析钉钉用户；返回 (user, error_message)。"""
    if not dingtalk_oauth_enabled():
        return None, "钉钉 OAuth 免登未启用"
    code = (auth_code or "").strip()
    if not code:
        return None, "缺少 authCode"

    try:
        access_token = _get_app_access_token()
    except (RuntimeError, OSError, urllib.error.URLError) as exc:
        logger.warning("OAuth 获取 access_token 失败: %s", exc)
        return None, "钉钉应用凭证未配置或无效"

    url = f"{GETUSERINFO_URL}?access_token={access_token}"
    try:
        data = _post_topapi(url, {"code": code})
    except RuntimeError as exc:
        logger.warning("OAuth getuserinfo 失败: %s", exc)
        return None, str(exc)

    errcode = int(data.get("errcode") or 0)
    if errcode != 0:
        errmsg = str(data.get("errmsg") or "未知错误")
        logger.warning("OAuth getuserinfo errcode=%s msg=%s", errcode, errmsg)
        if errcode in (40078, 40079, 40080):
            return None, "免登授权码无效或已过期，请关闭页面重试"
        return None, f"钉钉身份验证失败：{errmsg}"

    result = data.get("result")
    if not isinstance(result, dict):
        return None, "钉钉返回用户信息为空"

    staff_id = str(result.get("userid") or "").strip()
    if not staff_id:
        return None, "未能解析钉钉用户 ID"

    display_name = ""
    for key in ("name", "nick", "nickname"):
        value = str(result.get(key) or "").strip()
        if value:
            display_name = value
            break

    return WebAuthUser(staff_id=staff_id, display_name=display_name), None


def _exchange_scan_user_token(auth_code: str) -> tuple[str, str, str | None]:
    load_env_local()
    client_id = os.environ.get("DINGTALK_CLIENT_ID", "").strip()
    client_secret = os.environ.get("DINGTALK_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return "", "", "钉钉应用凭证未配置或无效"
    try:
        data = _request_json(
            USER_ACCESS_TOKEN_URL,
            method="POST",
            payload={
                "clientId": client_id,
                "clientSecret": client_secret,
                "code": auth_code,
                "grantType": "authorization_code",
            },
        )
    except RuntimeError as exc:
        logger.warning("扫码登录换 userAccessToken 失败: %s", exc)
        return "", "", "钉钉授权码无效或已过期，请重新登录"
    token = str(data.get("accessToken") or "").strip()
    corp_id = str(data.get("corpId") or "").strip()
    if not token:
        return "", "", "未能获取钉钉用户凭证"
    return token, corp_id, None


def _fetch_scan_contact_me(user_token: str) -> tuple[dict[str, object] | None, str | None]:
    try:
        data = _request_json(
            CONTACT_USERS_ME_URL,
            method="GET",
            headers={"x-acs-dingtalk-access-token": user_token},
        )
    except RuntimeError as exc:
        logger.warning("扫码登录 users/me 失败: %s", exc)
        text = str(exc)
        if "HTTP 403" in text or "Forbidden" in text or "AccessTokenPermissionDenied" in text:
            return None, "钉钉应用缺少通讯录个人信息读权限，请在开放平台开通 Contact.User.Read"
        return None, "读取钉钉用户信息失败"
    return data, None


def _userid_by_unionid(union_id: str) -> tuple[str, str | None]:
    try:
        access_token = _get_app_access_token()
    except (RuntimeError, OSError, urllib.error.URLError) as exc:
        logger.warning("扫码登录获取 access_token 失败: %s", exc)
        return "", "钉钉应用凭证未配置或无效"
    url = f"{GETBYUNIONID_URL}?access_token={urllib.parse.quote(access_token)}"
    try:
        data = _post_topapi(url, {"unionid": union_id})
    except RuntimeError as exc:
        logger.warning("扫码登录 getbyunionid 失败: %s", exc)
        return "", "无法将钉钉账号映射到本企业用户"
    errcode = int(data.get("errcode") or 0)
    if errcode != 0:
        errmsg = str(data.get("errmsg") or "未知错误")
        logger.warning("扫码登录 getbyunionid errcode=%s msg=%s", errcode, errmsg)
        return "", "该钉钉账号不属于本企业，或应用缺少通讯录权限"
    result = data.get("result")
    if not isinstance(result, dict):
        return "", "未能解析钉钉用户 ID"
    staff_id = str(result.get("userid") or "").strip()
    if not staff_id:
        return "", "未能解析钉钉用户 ID"
    return staff_id, None


def resolve_user_from_scan_code(auth_code: str) -> tuple[WebAuthUser | None, str | None]:
    """浏览器官方授权码 → 本企业 userid。"""
    if not dingtalk_scan_login_enabled():
        return None, "钉钉扫码登录未启用"
    code = (auth_code or "").strip()
    if not code:
        return None, "缺少 authCode"

    user_token, token_corp_id, err = _exchange_scan_user_token(code)
    if err:
        return None, err

    expected_corp = os.environ.get("DINGTALK_CORP_ID", "").strip()
    if expected_corp and token_corp_id and token_corp_id != expected_corp:
        return None, "该钉钉账号不属于本企业"

    profile, profile_err = _fetch_scan_contact_me(user_token)
    if profile is None:
        return None, profile_err or "读取钉钉用户信息失败"

    union_id = str(profile.get("unionId") or "").strip()
    display_name = str(profile.get("nick") or profile.get("name") or "").strip()
    staff_id = str(profile.get("userid") or profile.get("userId") or "").strip()
    if not staff_id:
        if not union_id:
            return None, "未能解析钉钉用户标识"
        staff_id, map_err = _userid_by_unionid(union_id)
        if map_err:
            return None, map_err

    return WebAuthUser(staff_id=staff_id, display_name=display_name), None


def login_with_auth_code(auth_code: str) -> tuple[str | None, WebAuthUser | None, str | None]:
    """authCode 换用户并创建 Web 会话。返回 (token, user, error)。"""
    user, err = resolve_user_from_auth_code(auth_code)
    if user is None:
        return None, None, err or "钉钉登录失败"
    return get_web_otp_store().create_session_for_staff(
        user.staff_id,
        display_name=user.display_name,
    )


def login_with_scan_code(auth_code: str) -> tuple[str | None, WebAuthUser | None, str | None]:
    """浏览器扫码/授权码换用户并创建 Web 会话。"""
    user, err = resolve_user_from_scan_code(auth_code)
    if user is None:
        return None, None, err or "钉钉登录失败"
    return get_web_otp_store().create_session_for_staff(
        user.staff_id,
        display_name=user.display_name,
    )
