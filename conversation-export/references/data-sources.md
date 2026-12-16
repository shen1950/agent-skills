# 数据源与验证方法

以下为 2026 年 12 月 14 日本机抽查到的格式。来源名用于 `--source` 或 `--sid "来源|ID"`。支持解析某种来源不代表产品已经安装或一定会自动加载此技能。

## 定位与只读检查

- AgentFind 索引在 `~/.agentfind/index.sqlite`。读取 session 表的 sid、source、src_file、project、day 等字段，回退时按完整 sid 查询 msg_fts 并按 seq 排序。数据库一律以只读方式打开。只查指定会话的消息和分块。
- `current` 尝试读取 CODEX_THREAD_ID、CODEBUDDY_SESSION_ID、WORKBUDDY_SESSION_ID、CLAUDE_CODE_SESSION_ID、QODER_SESSION_ID、OPENCODE_SESSION_ID、ZCODE_SESSION_ID、DSH_SESSION_ID。各产品是否提供相应变量取决于启动环境。多重标识用 `--source` 限定或直接指定完整 ID。不要用进程启动时间推测。
- 索引没有匹配项时，尝试本地 projects 记录、Codex 的 sessions / archived_sessions、DSH 和配置了 AGENTFIND_ASTUDIO_HOME 的 AStudio。数据库类来源通常依赖 AgentFind 提供文件路径。列表和批量优先使用已有索引，可能遗漏刚创建的会话。
- 只检查时用 `current --inspect` 或 `--sid "来源|ID" --inspect --strict`。报告事件数量、来源、层级、附件引用数，不生成对话包。严格模式禁止自动回退，仍允许来源本身是摘要或分块。附件引用数不代表实际可复制数量。

## 本机 17 个来源

| 来源 | 保存格式 | 可用内容和处理 |
|---|---|---|
| .workbuddy、.workbuddy-ai、.codebuddy | 各自的 projects/*/*.jsonl | 扁平 message、function_call、function_call_result、文件快照、上下文用量和 turnFileChanges。按存在情况读取同名回滚记录、ACP 会话信息与 tool-results 文本。WorkBuddy 桌面端补充 workbuddy.db 的 sessions 和 session_usage。 |
| .claude、.qoder、.qoder-cn、.qwenworkcn | projects/*/*.jsonl | 解析 message.content 的文本、图片、tool_use、tool_result、usage 和快照，工具结果不会计成用户提问。 |
| .catpaw | projects/*/*.jsonl | 读取嵌套消息的 toolCallId、toolName、toolParams、toolResult 和图片引用。 |
| codex、astudio | 按日期保存的 rollout JSONL | 读取 session_meta、turn_context、response_item、token_count、patch_apply_end 等。优先使用 response_item，避免重复计算 event_msg。受支持的分叉会话跳过继承的父会话历史。 |
| zcode、opencode | SQLite session、message、part | 按会话 ID 筛选，重组消息、工具状态、输出、附件和用量。有 sequence 列时优先按该列排序。合成文本单列为上下文。 |
| dsh | .dsh/sessions/*/*/session.*.jsonl.zstd | 解压后读取消息、工具和请求用量。Python 3.14 使用 compression.zstd，旧版需可选 zstandard。按来源区分用户输入与运行时信息。 |
| doubao | .sessions 下的 trajectory.jsonl | 读取 role、content、tool_calls、tool_call_id。部分记录没有时间，保留文件顺序。 |
| raccoon | local-chat.sqlite3 | 按 seq 读取 active、visible 的 messages，解析正文、工具阶段和变动预览。仅有路径的外部文件不会自动复制。 |
| antigravity | conversation_summaries.db | conversations_fts 的 user_body 和 agent_body，按非负 chunk_index 排序。标为 chunks。 |
| trae-cn | session_memory_*.jsonl 或主题索引 | 按 message_id 选取 intent、actions、outcome、learned。topics 等记录通过索引获取。标为 summary。 |

同一产品的版本、模型、运行模式和记录设置都可能改变可用字段。原生层级表示直接读到本地记录，不保证逐字节复原。来源里未出现的调用结果、计费信息或附件无法补写。

## 附件与来源摘录

- 可保存内嵌图片、产品 blobs 中的图片、DSH 按 SHA-256 寻址的图片，以及同会话 ZCode artifact 中的图片。按魔数识别 PNG、JPEG、GIF、BMP、WebP，单份上限 32 MiB。以内容哈希命名，同图复用。
- 原始摘录 `raw/session.jsonl` 仅收录所选会话的可用记录。数据库来源为按消息重组的记录。图片内容单独保存，远程 URL、缺失引用、外部文件和不支持的类型不自动取回。浏览 HTML 时保留同目录下的 attachments。
- 会话可能仍在写入。末行损坏时跳过并标注，完成后可再导出。工作记录里的 token 项区分请求、消息、上下文或累计值，不应把所有采样相加当成总费用。

## 记忆与脱敏

- 默认 none。project 只匹配项目路径或名称相同的 AgentHub notes，并在工作区匹配时读取指定目录下 .workbuddy/memory/*.md。all 还包括用户记忆、入口规则和 .agenthub/sources.json 登记的原生记忆。未限定日期的 all 还包括 dispatches 中的调度摘要。原生记忆默认最多 400 个文件，每份 256 KiB。
- 文本按敏感键名、常见访问令牌、Cookie、私钥、命令行参数、URL 凭据及长编码串进行规则脱敏。脱敏命中按文件和字段累计，会重复计算相同内容，无法保证涵盖自定义格式。PII 规则可选。不要把导出包提交到公开仓库。
- `manifest.json` 列出其他文件的相对路径、大小、SHA-256、生成参数和限制。退出码 0 表示命令成功，1 表示至少一项导出失败，2 表示参数或会话定位失败。禁止把错误或空结果报告为完整导出。

## 维护验证

在技能目录执行 `py -3 -B -m unittest discover -s tests -v`。测试使用独立的模拟日志、SQLite 和临时输出目录。手工核验真实来源时优先用 `--inspect --strict`，不要在测试目录保存真实会话。
