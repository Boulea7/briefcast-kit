"""Local-first editor commands. No remote reads and no implicit delivery."""
import argparse
import json
import sys
from pathlib import Path

from . import issue


def parser():
    root = argparse.ArgumentParser(prog="briefcast",description="从核过来源的稿件生成视频、字幕和订阅稿")
    sub = root.add_subparsers(dest="command", required=True)
    for name, summary in (("check","核对字段和日期"), ("segments","导出逐句录音表"),
                          ("render","生成视频"), ("feishu","预览飞书卡片"), ("feed","导出订阅条目")):
        p = sub.add_parser(name,help=summary)
        p.add_argument("source",type=Path)
        if name != "check":
            p.add_argument("--out",type=Path,required=True)
        if name == "render":
            p.add_argument("--portrait",action="store_true")
            p.add_argument("--font",type=Path,help="本地中文字体文件")
            p.add_argument("--engine",choices=("silent","say","clips"),default="silent")
            p.add_argument("--voice")
            p.add_argument("--audio-dir",type=Path)
            p.add_argument("--media-dir",type=Path,help="已核对的分句证据素材目录")
        elif name == "feishu":
            p.add_argument("--confirm-send",action="store_true", help="把本次预览发送至已配置的机器人")
        elif name == "feed":
            p.add_argument("--published",required=True,help="本条简报的公开发布时间，包括时区")
            p.add_argument("--approve",action="store_true",help="明确批准导出的条目进入公开订阅")
    return root


def _write(out, obj, *, lines=False):
    if lines:
        text="".join(json.dumps(v,ensure_ascii=False,separators=(",",":"))+"\n" for v in obj)
    else:
        text=json.dumps(obj,ensure_ascii=False,indent=2)+"\n"
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("x",encoding="utf-8") as fp:
        fp.write(text)


def execute(args):
    doc=issue.load(args.source)
    cmd=args.command
    if cmd in ("check","segments"):
        from .speech import segments
        script=segments(doc)
        if cmd=="segments":
            _write(args.out,script)
        return dict(id=doc["id"],mode=doc["mode"],stories=len(doc["stories"]),segments=len(script))
    if cmd=="feed":
        rows=issue.feed(doc,published=args.published,approved=args.approve)
        _write(args.out,rows,lines=True)
        return dict(approved=args.approve,items=len(rows))
    if cmd=="feishu":
        from . import feishu
        batch=feishu.cards(doc)
        _write(args.out,batch)
        return feishu.deliver(batch,confirm=args.confirm_send)
    if (args.engine=="clips") != (args.audio_dir is not None):
        raise ValueError("仅 clips 需要 --audio-dir")
    if args.voice is not None and args.engine!="say":
        raise ValueError("仅 say 可以指定 --voice")
    if args.font is not None and not args.font.is_file():
        raise ValueError("找不到字体文件")
    from .render import render
    return render(doc,args.out,engine=args.engine,voice=args.voice,audio_dir=args.audio_dir,media_dir=args.media_dir,
                  font=str(args.font) if args.font else None,portrait=args.portrait)


def main():
    args=parser().parse_args()
    try:
        info=execute(args)
    except (ValueError,OSError,RuntimeError,ImportError) as exc:
        print("briefcast:", str(exc), file=sys.stderr)
        return 2
    if hasattr(args,"out"):
        info["out"]=str(args.out)
    print(json.dumps(info,ensure_ascii=False,separators=(",",":")))
    return 0


if __name__=="__main__":
    raise SystemExit(main())

