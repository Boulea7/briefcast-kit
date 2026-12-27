"""Validate the editor's issue and provenance contract before any media or network I/O."""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from unicodedata import category
from urllib.parse import urlsplit, unquote

IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,47}")
URL_HOST = re.compile(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}")
SENSITIVE = re.compile(
    r"(?i)(?:bearer\s+|(?:token|password|secret|api[-_]?key|cookie|authorization)\s*[:=]"
    r"|https?://[^/\s]*@|\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{10,}"
    r"|AKIA[A-Z0-9]{16}|eyJ[\w-]+\.[\w-]+\.[\w-]+|-----BEGIN [^\n]*PRIVATE KEY)"
)
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")
TOP = {"id", "date", "cutoff", "desk", "mode", "title", "stories"}
STORY = {"id", "title", "spoken", "detail", "sources", "visual"}
EVIDENCE = {"evidence_id", "asset_id", "frame_range"}
PLACEMENT = {"evidence_id", "source_id", "cue", "caption", "asset_id", "sha256", "source_range"}
SOURCE = {"id", "title", "url"}
PROVENANCE = {"published", "observed", "locator", "kind"}
KINDS = ("primary", "report", "background")


def _fields(row, keys, label):
    if not isinstance(row, dict) or set(row) != keys:
        raise ValueError(f"{label} 字段不符，应提供 " + ", ".join(sorted(keys)))


def _text(value, label, maximum, minimum=1):
    if (not isinstance(value, str) or not minimum <= len(value) <= maximum
            or not value.strip() or value != value.strip()
            or any(category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value)
            or SENSITIVE.search(value)):
        raise ValueError(f"{label} 应为 {minimum} 至 {maximum} 字的单行公开文本")
    return value


def _id(value, label):
    if not IDENT.fullmatch(_text(value, label, 48)):
        raise ValueError(f"{label} 格式不对")
    return value


def _array(value, label, minimum, maximum):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f"{label} 应为 {minimum} 至 {maximum} 项的数组")
    return value


def instant(value):
    if not isinstance(value,str) or not TIME.fullmatch(value) or value.endswith("-00:00"):
        raise ValueError("时间需要秒数与明确时区，如 2026-01-02T08:00:00+08:00")
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("无效的日期或时间") from None


def link(url):
    _text(url, "url", 2048)
    try:
        parsed = urlsplit(url)
        decoded = unquote(parsed.path, errors="strict")
    except ValueError:
        raise ValueError("无效的来源链接") from None
    if (parsed.scheme != "https" or len(parsed.netloc) > 253 or not URL_HOST.fullmatch(parsed.netloc)
            or parsed.netloc.lower().endswith((".internal", ".local", ".lan", ".localhost", ".arpa"))
            or not re.fullmatch(r"(?:[a-zA-Z0-9/_.~+-]|%[a-fA-F0-9]{2})*", parsed.path)
            or any(c in decoded for c in "\\%?#@;:=") or "#" in url
            or any(category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in decoded)
            or SENSITIVE.search(decoded) or re.search(r"(?i)/(?:token|api[-_]?key|password|secret|session)/", decoded)
            or (parsed.query and not re.fullmatch(r"(?:id|p|page|item|story)=[0-9]{1,20}", parsed.query))):
        raise ValueError("使用无跟踪参数的公开 HTTPS 来源地址")
    return url


def _trend(v):
    _fields(v, {"kind", "unit", "items", "note", "dates"} | ({"focus"} & v.keys()), "trend")
    _text(v["unit"], "unit", 8)
    _text(v["note"], "note", 32)
    days = _array(v["dates"], "dates", 3, 14)
    previous = None
    for raw in days:
        current = date.fromisoformat(_text(raw, "date", 10, 10))
        if current.isoformat() != raw or (previous and (current - previous).days != 1):
            raise ValueError("趋势日期应逐日递增，缺报保留日期并填 null")
        previous = current
    labels = set()
    for item in _array(v["items"], "items", 2, 6):
        _fields(item, {"label", "values"}, "item")
        name = _text(item["label"], "label", 18)
        if name in labels:
            raise ValueError("同图标签不能重名")
        labels.add(name)
        values = _array(item["values"], "values", len(days), len(days))
        if all(x is None for x in values):
            raise ValueError("整行缺报，请改为文字说明")
        for x in values:
            if x is not None and (type(x) not in (int, float) or not 0 <= x < 1_000_000
                                  or Decimal(str(x)).as_tuple().exponent < -2):
                raise ValueError("趋势值须为非负数，最多六位整数、两位小数，缺报填 null")


def _visual(v):
    if isinstance(v, dict) and v.get("kind") == "trend":
        return _trend(v)
    _fields(v, {"kind","unit","items","note"} | ({"focus"} if isinstance(v,dict) and "focus" in v else set()), "visual")
    if v["kind"] not in ("bars","steps","compare","stat"):
        raise ValueError("未知的图形类型")
    for key, size in (("note",32),("unit",8)):
        if v[key] != "":
            _text(v[key],key,size)
    labels=set()
    for item in _array(v["items"], "items",2,4):
        _fields(item,{"label","value"},"item")
        label = _text(item["label"],"label",12)
        if label in labels:
            raise ValueError("同图标签不能重名")
        labels.add(label)
        val = item["value"]
        if type(val) in (int,float):
            if len(str(val)) > 16 or not math.isfinite(val) or (v["kind"] == "bars" and val < 0):
                raise ValueError("柱图需用非负数，数字最多 16 位")
        elif v["kind"] == "bars":
            raise ValueError("柱图仅支持数值")
        else:
            _text(val,"value",16)


def _validate_evidence(story, assets):
    from .speech import segments
    captions = segments({"stories": [story]})
    assigned, ids = set(), set()
    for evidence in _array(story["evidence"], "evidence", 1, 16):
        if isinstance(evidence, dict) and set(evidence) == PLACEMENT:
            ident = _id(evidence["evidence_id"], "evidence_id")
            src = _id(evidence["source_id"], "source_id")
            if src not in {r["id"] for r in story["sources"]}:
                raise ValueError("证据来源未列在本条 sources")
            cue = evidence["cue"]
            if (type(cue) is not int or not 1 <= cue <= len(captions)
                    or evidence["caption"] != captions[cue - 1]["text"]):
                raise ValueError("证据分句序号或字幕不匹配")
            if cue in assigned or ident in ids:
                raise ValueError("本条证据编号或分句重复")
            assigned.add(cue)
            ids.add(ident)
            asset = _id(evidence["asset_id"], "asset_id")
            digest = evidence["sha256"]
            if (not asset.endswith((".png", ".mp4")) or not isinstance(digest, str)
                    or not re.fullmatch("[a-f0-9]{64}", digest)):
                raise ValueError("证据需要 PNG 或 MP4 文件名与 SHA-256")
            if assets.setdefault(asset, (src, digest)) != (src, digest):
                raise ValueError("同一素材的来源或摘要冲突")
            frames = evidence["source_range"]
            if (not isinstance(frames, list) or len(frames) != 2
                    or any(type(v) is not int or v < 0 for v in frames)
                    or frames[1] != frames[0] + 1
                    or (asset.endswith(".png") and frames != [0, 1])):
                raise ValueError("source_range 应为单帧区间，图片仅有第 0 帧")
            continue
        _fields(evidence, EVIDENCE, "evidence item")
        _id(evidence["evidence_id"], "evidence_id")
        asset = evidence["asset_id"]
        if asset is not None:
            _id(asset, "asset_id")
        frame_range = evidence["frame_range"]
        if frame_range is not None:
            if (not isinstance(frame_range, list) or len(frame_range) != 2
                    or any(type(v) is not int or v < 0 for v in frame_range)
                    or frame_range[1] <= frame_range[0]):
                raise ValueError("frame_range 需要两个递增的非负帧号")
        if asset is None and frame_range is not None:
            raise ValueError("缺少 asset_id 时不能提供 frame_range")


def validate(issue):
    _fields(issue,TOP,"issue")
    _id(issue["id"],"issue.id")
    _text(issue["title"],"title",30)
    day = _text(issue["date"],"date",10,10)
    if not re.fullmatch(r"\d{4}-\d\d-\d\d",day):
        raise ValueError("date 请用 YYYY-MM-DD")
    issue_date = date.fromisoformat(day)
    stop = instant(issue["cutoff"])
    mode = issue["mode"]
    if mode not in ("demo","historical","live") or issue["desk"] not in ("ai","hardware"):
        raise ValueError("无效的 mode 或 desk")
    local_cutoff = datetime.fromisoformat(issue["cutoff"])
    local_close = local_cutoff.date()
    if mode == "live" and (issue_date - local_close).days not in (0, 1):
        raise ValueError("现场刊期须是截稿当地日期或其下一日")
    seen, used, versions, assets = set(), {}, {}, {}
    for index, story in enumerate(_array(issue["stories"],"stories",1,48),1):
        
        if not isinstance(story, dict) or set(story) - (STORY | {"evidence"}) or not STORY <= set(story):
            raise ValueError(f"story {index} 字段不符")
        key = _id(story["id"],"story.id")
        if key in seen:
            raise ValueError("同一期的 story.id 不能重复")
        seen.add(key)
        _text(story["title"],"story.title",30)
        _text(story["detail"],"detail",100)
        _text(story["spoken"],"spoken",480,15)
        if "[[" in story["spoken"]:
            raise ValueError("口播中不能含语音控制指令")
        _visual(story["visual"])
        trend_end = None
        if story["visual"]["kind"] == "trend":
            trend_end = date.fromisoformat(story["visual"]["dates"][-1])
            if trend_end > local_close:
                raise ValueError("趋势日期不得晚于截稿当地日期")
        if "focus" in story["visual"]:
            from .motion import validate_focus
            validate_focus(story)
        links=set()
        for n, src in enumerate(_array(story["sources"],"sources",1,8)):
            _fields(src,SOURCE if mode=="demo" else SOURCE|PROVENANCE,f"story {index} source {n+1}")
            sid = _id(src["id"], "source.id")
            url = link(src["url"])
            _text(src["title"],"source.title",80)
            if (sid in used and used[sid]!=url) or url in links:
                raise ValueError("来源标识冲突或同条链接重复")
            used[sid]=url
            fingerprint = (url, src["title"], src.get("kind"),
                           instant(src["published"]) if mode != "demo" else None,
                           instant(src["observed"]) if mode != "demo" else None)
            if versions.setdefault(sid, fingerprint) != fingerprint:
                raise ValueError("同一来源编号须指向同一版材料，请给新版本另编编号")
            links.add(url)
            if mode == "demo":
                continue
            if src["kind"] not in KINDS or (not n and src["kind"]=="background"):
                raise ValueError("首项需要原件或独立报道，其他项可作背景")
            _text(src["locator"],"source.locator",180)
            published, observed = instant(src["published"]), instant(src["observed"])
            if not n and trend_end and trend_end > observed.astimezone(local_cutoff.tzinfo).date():
                raise ValueError("趋势日期不得晚于首项来源的观察日期")
            if published >= stop or published > observed:
                raise ValueError("资料需在截稿前发布，观察时间不得早于发布")
            if mode=="live" and observed >= stop:
                raise ValueError("截稿后取得的材料只能用于历史回顾")
        if "evidence" in story:
            _validate_evidence(story, assets)
    return issue


def _unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:
            raise ValueError("检测到重复的 JSON 键")
        obj[k]=v
    return obj


def _read_float(token):
    # Keep the public float API without silently rounding the source amount
    # before validation, e.g. a tiny negative observation underflowing to -0.
    value = float(token)
    try:
        if math.isfinite(value) and Decimal(token) == Decimal(str(value)):
            return value
    except InvalidOperation:
        pass
    raise ValueError("JSON 数值超出可保留精度的范围")


def load(path: Path):
    with path.open("rb") as f:
        raw=f.read(2_000_001)
    if len(raw)>2_000_000:
        raise ValueError("单期文件上限为 2 MB")
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_float=_read_float)
    except (UnicodeError,json.JSONDecodeError,RecursionError):
        raise ValueError("请提供 UTF-8 编码的完整 JSON") from None
    return validate(obj)


def feed(issue, *, published, approved=False):
    validate(issue)
    when=instant(published)
    if when < instant(issue["cutoff"]):
        raise ValueError("不能把发布日期回填到截稿前")
    badge={"historical":"历史回顾 · ","demo":"虚构演示 · ","live":""}[issue["mode"]]
    prefix = ":".join((issue["desk"],issue["mode"],issue["date"].replace("-",""),issue["id"]))
    result=[]
    for story in issue["stories"]:
        if any(instant(s["observed"])>when for s in story["sources"] if "observed" in s):
            raise ValueError("不能把发布日期回填到材料获取前")
        result.append(dict(id=f"{prefix}:{story['id']}",desk=issue["desk"],
                           title=badge+story["title"],summary=story["detail"],published=published,
                           url=story["sources"][0]["url"],approved=approved is True))
    return result

