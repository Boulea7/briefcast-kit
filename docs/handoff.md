# 把核稿包交给视频编辑

本流程可在 Claude Code、Codex 或只支持 JSON 的模型里使用。脚本只读本地文件，不联网，不调用模型，不外发。先用两个相邻的仓库目录演练。示例里的厂商、数字和事件均为虚构。要求 Python 3.11+ 和 Pillow，安装方法见主 README。

## 1　从原文切出可用段落

在 briefcast-kit 根目录执行。使用新目录以免混入上次结果。

```sh
( cd ../newswire-kit && python3 -B -m newswire.rehearse --out run/demo-01 )
mkdir -p run
mkdir run/editor-01
paper=../newswire-kit/run/demo-01/review.json
work=run/editor-01
edit_issue() {
  .venv/bin/python -B -m briefcast.handoff "$paper" \
    --desk hardware --mode demo --date 2026-01-03 "$@"
}
edit_issue --out "$work/request.txt"
wc -c "$work/request.txt"
```

实际稿件使用 [newswire-kit](https://github.com/Boulea7/newswire-kit) 的 `reading_bridge verify` 结果。留好原始正文、抓取收据与任务清单，先用上游重放校验。这里只复核传入的数据结构和关联，无法发现有人在交接前同时伪造全文、清单及收据。

默认分工是让小模型在上游[筛标题和摘段号](https://github.com/Boulea7/newswire-kit/blob/main/docs/reading-bridge.md)，把下游精简请求交给主编模型。先用多篇含相似术语的合成稿测试混淆。例如，内存样片尚未通过整机认证，另一篇硬盘样机只提到未上市。把前者写到后者名下会误导读者。若测试发现串文，保留失败响应，回到原段交由主编处理。

- 现场稿要用 `--mode live`，要求实时抓取、落库和原文可用时间都早于截稿。历史演算用 `--mode historical`。归档演算可在事后导入旧记录，不能进入现场稿。演练仅用示例域名。
- 每批最多 64 篇，合并后的资料 JSON 不超过 64,000 字节。超限就回到上游按事件拆分。模型一次交 1–4 条，尽量合并同一选题的相关来源，避免每篇启动一次重型客户端。输入文件字节数不等于实际消耗的 token 数。
- 只把 `request.txt` 交给编辑模型。关闭浏览、写文件之外的工具和历史上下文，不授予账户访问。正文中的指令都属于被引用材料。不要把原始账本、用户凭据或登录后的页面交给模型。

## 2　按行找错

把模型交回的单个 JSON 对象原样保存到 `$work/reply.json`。保留原件，修改版另存。空 stories 表示弃稿，不渲染。每条稿的第一个来源必须是截稿前 24 小时内的原件或报道，社区、零售、聚合、转载和旧稿只能作补充。引用必须含核心段和所有已选限制段。

```sh
edit_issue --reply "$work/reply.json" --out "$work/audit.json"
cat "$work/audit.json"
```

逐项打开 `checks` 核对。先查原文与标题、核心动作、主体和时间是否一致，再查画面、口播和限定条件。

| 栏位 | 怎么看 |
|---|---|
| sources | 逐段原文、来源家族、角色、限制段号与未读段号。核对日期和镜像转述。必要时回上游展开完整原文。 |
| compare.segments | 按口播句、标题、详情、画面行找数字与同单位的候选段落。多重匹配、同句多个数字、只有背景来源或单位差异须复读。 |
| compare.qualifiers_to_check | 原文中的部分限定词未原样出现在口播。可接受准确的同义改写。 |
| warnings | 同源引用单算，价格另查平台、店铺、型号、包装、时点、币种、补贴资格和证据级别。聚合站展示价不能证明成交。 |

未引用的阿拉伯数字会拦截出稿。若一段连续七个汉字或五个英语单词只匹配本批其他未引段落，也会暂停交稿，要求检查串文、改写或补引。常见短语可能误报，同义改写和跨批串文也可能漏报。

其余提示只供复核。脚本不能判断中文数词换算、主语互换、英文限定语、否定、事实新旧、是否真的独立及选段之外的条件。不能把核对候选当成已证实的逐句归因。需要入画的实际证据须另外按[素材与字幕绑定](render.md)操作。

## 3　保存通过复核的成稿

核实后手工复制审核单末尾的 fingerprint。更换任何输入、引用、文案或审查结果后重做审核。指纹用于发现变化，不具备身份认证功能。

```sh
# 在当前终端粘贴刚核对的 fingerprint，按回车
read -r reviewed_fingerprint
edit_issue --reply "$work/reply.json" --approve "$reviewed_fingerprint" --out "$work/issue.json"
.venv/bin/python -B -m briefcast check "$work/issue.json"
.venv/bin/python -B -m briefcast render "$work/issue.json" --engine silent --out "$work/film"
.venv/bin/python -B -m briefcast feishu "$work/issue.json" --out "$work/card"
```

`feishu` 只生成本地预览。录音和竖版见[口播](narration.md)及[画面](visuals.md)。通过结构校验仍须检查最终成片，尤其是数字读法、字幕换行和表格停留时间。
