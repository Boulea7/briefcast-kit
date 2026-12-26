# 用飞书群机器人发布简报

## 先离线预览

在项目根目录执行以下命令。

```sh
python -m briefcast feishu examples/hardware.json --out run/cards.json
```

打开 `run/cards.json`，检查期号、新闻顺序和每个来源按钮的 `default_url`。文件是一个数组，每项都是一条完整的未签名消息，可以逐条检查。预览不会读取机器人配置、写入发送记录或连接飞书。JSON 可用于检查内容和结构，实际换行、折叠和按钮宽度以飞书客户端为准。

在 Python 中可直接调用两个函数。

```python
import json
from pathlib import Path
from briefcast.feishu import cards, deliver

issue = json.loads(Path("examples/hardware.json").read_text(encoding="utf-8"))
messages = cards(issue)
print(deliver(messages))  # dry_run 为 True，sent 为 0
```

## 卡片内容

自定义机器人支持 `interactive` 消息，字段 `card` 是 JSON 对象。这里使用 `schema: "2.0"`，需要飞书 7.20 或更高版本。旧客户端会显示标题和升级提示。参见[自定义机器人使用指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)和[卡片 2.0 组件概览](https://open.feishu.cn/document/feishu-cards/card-json-v2-components/component-json-v2-overview?lang=zh-CN)。

- 每张卡片用单列排列，顶部标明栏目、日期和页码。每条新闻展示标题和 `detail`，详情为空时用 `spoken`。卡片不上传素材，也不读取 `visual`。
- 标题、正文和按钮文字使用[普通文本](https://open.feishu.cn/document/feishu-cards/card-json-v2-components/content-components/plain-text?lang=zh-CN)。输入中的 Markdown 和提及标签按文字展示。
- 来源用通栏[按钮](https://open.feishu.cn/document/feishu-cards/card-json-v2-components/interactive-components/button?lang=zh-CN)，只配置 `open_url`。先显示域名和可选端口，来源名超过 18 个字符时缩写。仅接受不含用户信息的 HTTPS 域名链接，支持合法端口，最长 4,096 字节。生成时不访问链接，也无法判断目标内容是否可信。
- 飞书将单次请求体限制在 20 KB。程序以紧凑 JSON 的 UTF-8 字节数计量，将未签名消息限制为 19,800 字节，每张最多 24 个正文组件。优先按新闻分页，单条过长时拆为续页。标题过长或无法容纳单个组件时会报错。上述预留空间和组件数量是本项目的选择。

## 确认发送

先在目标群添加自定义机器人。通过本机的密钥管理工具向运行进程提供 `FEISHU_WEBHOOK_URL`。若机器人开启签名校验，还要提供 `FEISHU_SIGN_SECRET`。不要把这些值写进稿件、代码、命令历史或版本库。签名按[飞书签名校验说明](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)生成，依赖正确的系统时间。

确认内容和目标群后，在预览命令末尾加上 `--confirm-send` 才会发送。在 Python 中，明确传入 `deliver(messages, confirm=True)` 才会发送。只向该函数传入自己用 `cards()` 生成的消息。

发送端仅接受 `https://open.feishu.cn/open-apis/bot/v2/hook/…`，不跟随重定向。单批逐张发送，相邻请求至少间隔 0.65 秒。飞书对同一租户的单个机器人限流为每秒 5 次、每分钟 100 次。共用机器人时需另行协调其他发送任务。[飞书频率与大小限制](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)

## 重复提交与失败

本机 `~/.briefcast/feishu.sqlite3` 仅记录机器人路径与未签名消息合并后的摘要、发送状态。每次提交前先占位。返回结果中 `total` 表示输入张数，`sent` 是本次成功张数，`skipped` 是因过去成功而跳过的张数。预览不查历史。

| 结果 | 下一步 |
| --- | --- |
| HTTP 200 且业务码为整数 0 | 记为成功。相同机器人收到相同卡片的再次提交时，本机会跳过该卡片。 |
| HTTP 200 且业务码为非零整数 | 本批停止，释放该张的占位。排查签名、关键词、IP 白名单或限流后，可手动重新执行。 |
| 超时、重定向、其他 HTTP 状态、响应无法识别，或占位后进程中断 | 保留未确认记录，停止本批。先核对群消息，后续提交遇到该记录仍会停止。没有自动重发或强制覆盖开关。 |

该记录仅在共用同一数据库时生效。换机器、换机器人、丢失数据库或修改卡片内容和分页，都可能产生新提交。机器人没有提供本地程序可用的送达查询，无法保证端到端只送达一次。

## 离线测试

```sh
python -m unittest discover -s tests -p test_feishu.py -v
```

测试使用模拟 HTTPS 连接、虚构配置和临时数据库。未验证真实群送达、手机渲染或目标网站。
