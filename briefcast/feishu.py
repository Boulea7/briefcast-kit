"""Offline Feishu cards and explicitly confirmed custom-bot delivery."""

import base64
from contextlib import closing
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlsplit

# Leave room for the timestamp and signature inside Feishu's 20 KB limit.
_MAX_BYTES = 19_800
_MAX_ELEMENTS = 24
_WEBHOOK = re.compile(r"https://open\.feishu\.cn(/open-apis/bot/v2/hook/[a-zA-Z0-9_-]+)")
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def _text(value):
    # Keep line breaks, remove control codes and direction overrides.
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", value).strip()


def _plain(content):
    return {"tag": "plain_text", "content": content}


def _paragraph(content, size="normal"):
    return {"tag": "div", "text": {**_plain(content), "text_size": size}}


def _source(source):
    url = source["url"]
    if (len(url.encode()) > 4096 or _text(url) != url
            or re.search(r'[\s\\<>"\x00-\x1f]|%(?:0[ad]|00)', url, re.I)):
        raise ValueError("来源链接含非法字符或长度超过 4096 字节")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise ValueError("来源链接格式无效") from None
    host = parsed.hostname or ""
    host_port = f"{host}:{port}" if port else host
    if parsed.scheme != "https" or parsed.netloc.lower() != host_port or not _HOST.fullmatch(host):
        raise ValueError("来源链接需使用 HTTPS 域名，不能包含账号或非法端口")
    label = " ".join(_text(source["title"]).split())
    if len(label) > 18:
        label = label[:17] + "…"
    return {
        "tag": "button",
        "text": _plain(f"{host_port} · {label}"),
        "width": "fill",
        "type": "default",
        "behaviors": [{"type": "open_url", "default_url": url}],
    }


def _chunks(text):
    start = 0
    while len(text) - start > 480:
        cut = max(text.rfind(mark, start + 240, start + 480) for mark in "。！？\n. ") + 1
        end = cut or start + 480
        yield text[start:end]
        start = end
    if start < len(text):
        yield text[start:]


def cards(issue: dict) -> list[dict]:
    """Build deterministic, unsigned webhook bodies. No I/O or environment reads."""
    desk, color = {"ai": ("AI", "blue"), "hardware": ("硬件", "turquoise")}[issue["desk"]]
    title = " ".join(_text(issue["title"]).split())
    prefix = {"demo":"虚构演示 · ", "historical":"历史回顾 · "}.get(issue.get("mode"), "")
    title = prefix + title
    date = _text(issue["date"])

    def message(elements, page):
        return {
            "msg_type": "interactive",
            "card": {
                "schema": "2.0",
                "header": {
                    "title": _plain(title),
                    "subtitle": _plain(f"{desk} · {date} · {page}"),
                    "template": color,
                },
                "body": {"direction": "vertical", "elements": elements},
            },
        }

    def fits(elements):
        if len(elements) > _MAX_ELEMENTS:
            return False
        return len(_encode(message(elements, "999999/999999"))) <= _MAX_BYTES

    pages = []
    current = []
    for n, story in enumerate(issue["stories"], 1):
        heading = _paragraph(f"{n:02}  {_text(story['title'])}", "heading")
        body = [_paragraph(part) for part in _chunks(_text(story["detail"] or story["spoken"]))]
        body.extend(_source(source) for source in story["sources"])
        group = [heading, *body]
        combined = [*current, {"tag": "hr"}, *group] if current else group
        if fits(combined):
            current = combined
            continue
        # Prefer moving the whole story. Only split a story too big on its own.
        if current:
            pages.append(current)
        current = [heading]
        if not fits(current):
            raise ValueError("期刊或新闻标题过长")
        for element in body:
            if not fits([*current, element]):
                if len(current) == 1:
                    raise ValueError("标题与单个组件合计超长")
                pages.append(current)
                current = [_paragraph(f"{n:02}  续", "heading")]
            current.append(element)
    if current:
        pages.append(current)
    messages = [message(page, f"{i}/{len(pages)}") for i, page in enumerate(pages, 1)]
    if not messages or any(len(_encode(m)) > _MAX_BYTES for m in messages):
        raise ValueError("卡片为空或超出字节上限")
    return messages


def _signed(payload, secret):
    if not secret:
        return payload
    timestamp = str(int(time.time()))
    key = f"{timestamp}\n{secret}".encode()
    signature = base64.b64encode(hmac.digest(key, b"", "sha256")).decode()
    return {**payload, "timestamp": timestamp, "sign": signature}


def _post(path, data):
    # HTTPSConnection verifies TLS and does not follow redirects or retry POST.
    with closing(http.client.HTTPSConnection("open.feishu.cn", timeout=10)) as connection:
        connection.request("POST", path, body=data, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            return None
        body = json.loads(response.read(65536))
        if isinstance(body, dict) and type(body.get("code")) is int:
            return body["code"]
    return None


def _ledger():
    directory = Path.home() / ".briefcast"
    directory.mkdir(mode=0o700, exist_ok=True)
    return sqlite3.connect(directory / "feishu.sqlite3", isolation_level=None)


def deliver(payloads: list[dict], *, confirm: bool = False) -> dict:
    """Send only with explicit confirmation. Reserve before POST, never retry ambiguity."""
    result = {"dry_run": confirm is not True, "total": len(payloads), "sent": 0, "skipped": 0}
    for message in payloads:
        if (message.get("msg_type") != "interactive" or message.get("card", {}).get("schema") != "2.0"
                or set(message) != {"msg_type", "card"} or len(_encode(message)) > _MAX_BYTES):
            raise ValueError("只接受 cards() 生成的未签名卡片")
    if result["dry_run"] or not payloads:
        return result

    match = _WEBHOOK.fullmatch(os.getenv("FEISHU_WEBHOOK_URL", ""))
    if not match:
        raise ValueError("请配置有效的飞书 FEISHU_WEBHOOK_URL")
    path = match[1]
    secret = os.getenv("FEISHU_SIGN_SECRET")
    try:
        with closing(_ledger()) as db:
            _send_batch(db, payloads, path, secret, result)
    except sqlite3.Error:
        raise RuntimeError("无法读写本地发送记录，已停止，请核对群消息") from None
    return result


def _send_batch(db, payloads, path, secret, result):
    db.execute("CREATE TABLE IF NOT EXISTS receipts (digest TEXT PRIMARY KEY, sent INTEGER)")
    for index, message in enumerate(payloads, 1):
        digest = hashlib.sha256(path.encode() + b"\0" + _encode(message)).hexdigest()
        if result["sent"]:
            time.sleep(0.65)
        data = _encode(_signed(message, secret))
        reserved = db.execute("INSERT OR IGNORE INTO receipts VALUES (?, 0)", (digest,))
        if not reserved.rowcount:
            if db.execute("SELECT sent FROM receipts WHERE digest=?", (digest,)).fetchone() == (1,):
                result["skipped"] += 1
                continue
            raise RuntimeError(f"第 {index} 张已有未确认的发送记录，请先核对群消息")
        try:
            code = _post(path, data)
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            code = None
        if code is None:
            raise RuntimeError(f"第 {index} 张发送结果不明，已停止，请核对群消息")
        if code != 0:
            db.execute("DELETE FROM receipts WHERE digest=?", (digest,))
            raise RuntimeError(f"飞书拒绝第 {index} 张卡片，请检查机器人设置")
        db.execute("UPDATE receipts SET sent=1 WHERE digest=?", (digest,))
        result["sent"] += 1
