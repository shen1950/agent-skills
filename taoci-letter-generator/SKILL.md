---
name: taoci-letter-generator
version: 1.3.0
description: "Generate personalized套磁信（cold emails）and陈述信（personal statements）for Chinese graduate school保研/推免 applications. Workflow: research professor homepage → download/read papers → fill docx templates with run-level XX placeholder replacement. Use when the user asks to write套磁信, 陈述信, cold emails to professors, or mentions保研, 推免, 套磁, or asks to find suitable advisors at a university."
description_zh: "为保研/推免申请生成针对性的套磁信和个人陈述。流程：调研导师主页→下载阅读文献→用python-docx在docx模板中做run级别XX占位符替换。当用户要求写套磁信、陈述信、给导师发邮件，或提及保研、推免、套磁，或要求在某个大学找适合的导师时使用。"
---

# 套磁信与陈述信生成器

为保研/推免学生生成针对特定导师的套磁信和个人陈述。核心流程：调研导师 → 阅读文献 → 填充模板 → 输出文档。

## 关键文件

- **套磁信模板**: `<套磁文件夹>\套磁信模板.docx`
- **陈述信模板**: `<套磁文件夹>\陈述信模板.docx`
- **输出目录**: `<套磁文件夹>\套磁\`（生成文件直接保存到此）

> ⚠️ 所有操作均在 `<套磁文件夹>\` 下完成，不要再往 `项目\` 文件夹放任何套磁信或脚本文件。

## 模板占位符结构

**重要**：模板中每个段落由多个 run 组成，每个 run 有独立的字体/大小/加粗格式。替换时必须定位到具体的 run，只替换 XX 占位符文本，保留其余 run 不变。

### 陈述信 Para[3] 综测成绩更新（2026-07 模板修订）

旧版（已废弃）：`加权平均成绩为88.24，综合测评排名专业前10%（7/71）`

新版：Para[3] 的 run 结构已拆分，固定文本如下——
- Run[0] = `'首先，请允许我简要介绍个人情况。在学习方面，我目前'`
- Run[1] = `'综合测评'`（固定）
- Run[2] = `'成绩为96.25'`（固定，综测分数已更新为96.25）
- Run[3] = `'，'`（固定）
- Run[4] = `'专业'`（固定）
- Run[5] = `'排名前10%（7/71）'`（固定）
- Run[6] = `'，第二课堂成绩始终位于专业第一'`（固定）
- Run[7] = `'。本科期间...等多项荣誉。'`（固定长文本）

**生成脚本中无需修改 Para[3] 的任何 run**，所有文本已在模板中固定。只需替换 Para[2]、Para[7] 的占位符和 Para[12] 的日期。

**⚠️ 关键警告**：模板文件可能被更新，run 索引会随之变化。下表的索引对应**截至 2026-07-14 的模板版本**。生成前**必须**先运行 Step 0 结构检查脚本，以实际打印出的 run 结构为准，不要盲信下表索引。已知历史版本差异：套磁信 Para[0] 曾在 "大学" 字面 run 前后变动；日期 run 位置曾调整。

### 套磁信 XX 位置（2026-07-14 验证版本）

实际结构 `Para[0]: [0]'尊敬的' [1]'XX' [2]'大学' [3]'XX老师：'`

| 段落 | Run | 占位符 | 替换内容 |
|------|-----|--------|----------|
| Para[0] | Run[1] | `XX` | 大学简称（不含"大学"，如"天津"）—— Run[2] 已有字面"大学" |
| Para[0] | Run[3] | `XX老师：` | 教授姓名+"老师："（如"示例教授老师："）—— 注意是 Run[3] 不是 Run[2] |
| Para[2] | Run[1] | `XXXXXXXXXX` | 导师研究方向概括（10-15字） |
| Para[2] | Run[3] | `XXXXXXXXXXXXXXXXXXXXXX`（22个X） | 学生匹配经历方向（15-22字，描述"我本科阶段在___方面的经历"） |
| Para[4] | Run[2] | `继续聚焦XXXX` | "继续聚焦"+方向关键词（替换整个字符串） |
| Para[4] | Run[5] | `XXXXXXXXXXXX` | 具体研究子方向（15-25字） |
| Para[10] | Run[1] | `X` | 月份（如"7"）—— Run[0] 已有字面"2026年"、Run[2] 已有字面"月" |
| Para[10] | Run[3] | `X` | 日期（如"15"）—— Run[4] 已有字面"日" |

**称呼格式**：套磁信称呼为"尊敬的`<大学>``<教授名>老师：`"，如"尊敬的天津大学示例教授老师："。
- Run[1] = `XX` → 大学简称（如"天津"，与 Run[2] 字面"大学"拼成"天津大学"）
- Run[3] = `XX老师：` → 教授姓名+"老师："（如"示例教授老师："）
- **切勿**把 Run[1] 填成"天津大学"，否则与 Run[2]"大学"重复成"天津大学大学"。
- **切勿**按旧文档写 Run[2] 为教授占位符，那会覆盖字面"大学"并残留 Run[3] 占位符。

**日期规则**：日期设为**当天的下一个工作日**（跳过周末）。即今天+1天，若落在周末则顺延到周一。用 Python `datetime` 计算：
```python
from datetime import date, timedelta
today = date.today()
nwd = today + timedelta(days=1)          # 取下一个工作日（次日）
while nwd.weekday() >= 5:                # 5=周六, 6=周日 → 顺延到周一
    nwd = nwd + timedelta(days=1)
# 套磁信 Para[10]: Run[1]=月, Run[3]=日（Run[0]='YYYY年'、Run[2]='月'、Run[4]='日' 均为字面）
# 陈述信 Para[12]: Run[2]=月, Run[4]=日（Run[1]='YYYY年'、Run[3]='月'、Run[5]='日' 均为字面）
```
> 旧版代码用 `if today.weekday()<5: next_wd=today` 会把日期设为"今天"，与"下一个工作日"语义冲突，已弃用。

### 陈述信 XX 位置（2026-07-14 验证版本）

实际结构 `Para[0]: [0]'尊敬的' [1]'XX' [2]'老师：'`

| 段落 | Run | 占位符 | 替换内容 |
|------|-----|--------|----------|
| Para[0] | Run[1] | `XX` | 大学+教授名合并（如"天津大学示例教授"）—— Run[2] 为字面"老师："，无教授占位符 |
| Para[2] | Run[3] | `xxxxxxxxxxxxxxxxxxxxxxxxxxxxx`（约29个小写x） | 研究方向描述（不含"的研究"后缀，模板已有"等方向的研究"） |
| Para[7] | Run[1] | `xxxxxxxxxxxxxxxxxxxxxxxxxxxx`（约28个小写x） | 感兴趣的具体问题 |
| Para[7] | Run[2] | （无占位符，但含写死文本） | Run[2] 末尾含写死的方向关键词"新能源电力电子系统稳定性与可靠性"，**必须**按导师方向做子串替换（如替换为"电池储能状态估计与车网互动"），否则陈述信结尾方向与导师不符 |
| Para[12] | Run[2] | `X` | 月份 —— Run[1]='YYYY年'、Run[3]='月'、Run[5]='日' 均为字面 |
| Para[12] | Run[4] | `X` | 日期 |

**注意**：陈述信的研究方向 run 使用**小写 x**，不是大写 X。用 `re.search(r'x{5,}', run.text)` 匹配更稳健。陈述信 Para[0] 只有一个 `XX` 占位符，须把"大学+教授名"一起填入 Run[1]（或覆盖 Run[2] 为"<教授>老师："，二选一，勿两者都做）。

## 生成流程

### Step 0: 检查模板结构（必做，防止 run 索引漂移）

模板文件可能被更新，run 索引会变化。生成前**必须**先打印实际结构，确认占位符 run 位置后再替换：

```python
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from docx import Document
tpl_dir = r'<套磁文件夹>'
for name in ['套磁信模板.docx', '陈述信模板.docx']:
    print("=" * 60); print(name); print("=" * 60)
    doc = Document(tpl_dir + '\\' + name)
    for i, p in enumerate(doc.paragraphs):
        info = ' '.join(f"[{j}]{repr(r.text)}" for j, r in enumerate(p.runs))
        print(f"Para[{i}]: {info}")
```

对照打印结果定位每个 `XX` / `X` / `x{5,}` 占位符所在段落与 run 下标，再据此编写替换脚本。**永远不要不经检查直接套用下文 Step 3 的固定索引。**

### Step 1: 调研导师

1. **访问主页**：用 WebFetch 或浏览器 MCP 工具获取教授个人主页
2. **提取信息**：姓名、职称、研究方向、邮箱、代表性论文/项目
3. **下载文献**（如有条件）：
   - 搜索 CNKI（知网）、IEEE Xplore、ScienceDirect
   - 用 Task agent 并行读取 PDF（PyMuPDF/fitz）
   - 如遇付费墙，记录 DOI 链接供用户自行下载
4. **提炼研究方向**：从主页+文献中总结2-3个核心研究方向，用于填充模板

### Step 2: 生成文档（Python 脚本）

> 以下索引对应 2026-07-14 验证的模板版本。若 Step 0 打印结果与此不符，**以 Step 0 实际结果为准**修改下标。

```python
import sys, io, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pathlib import Path
from datetime import date, timedelta
from docx import Document

# 模板和输出都在套磁文件夹下
tpl_dir = Path(r'<套磁文件夹>')
out_dir = Path(r'<套磁文件夹>\套磁')

# 计算下一个工作日（今天+1，跳过周末）
today = date.today()
nwd = today + timedelta(days=1)
while nwd.weekday() >= 5:
    nwd = nwd + timedelta(days=1)

# ===== 套磁信 =====（结构: Para[0] Run[1]=XX大学简称 / Run[2]='大学'字面 / Run[3]=XX老师：）
doc = Document(str(tpl_dir / '套磁信模板.docx'))

# 称呼: "尊敬的<大学简称>大学<教授名>老师："
doc.paragraphs[0].runs[1].text = '<大学简称>'           # 如"天津"（勿含"大学"，Run[2]已有）
doc.paragraphs[0].runs[3].text = '<教授姓名>老师：'      # 如"示例教授老师："（是 Run[3] 不是 Run[2]）

# 研究方向: Para[2] 有两处占位符
doc.paragraphs[2].runs[1].text = '<导师研究方向概括>'     # 如"物联网智能感知与数字孪生"
doc.paragraphs[2].runs[3].text = '<学生匹配经历方向>'     # 如"数字孪生建模、控制仿真与电池健康预测"

# Para[4] 继续聚焦 + 子方向
doc.paragraphs[4].runs[2].text = '继续聚焦<方向关键词>'   # 替换整个 '继续聚焦XXXX'
doc.paragraphs[4].runs[5].text = '<具体子方向>'           # 如"可穿戴智能感知与设备健康管理的数字孪生建模方法"

# 日期: Para[10] Run[1]=月, Run[3]=日（Run[0]='YYYY年' Run[2]='月' Run[4]='日' 均字面）
doc.paragraphs[10].runs[1].text = str(nwd.month)
doc.paragraphs[10].runs[3].text = str(nwd.day)

doc.save(str(out_dir / '<教授名>三段式套磁信.docx'))

# ===== 陈述信 =====（结构: Para[0] Run[1]=XX / Run[2]='老师：'字面，仅一个占位符）
doc2 = Document(str(tpl_dir / '陈述信模板.docx'))

# 称呼: 把"大学+教授名"合并填入 Run[1]，Run[2]'老师：'保持不动
doc2.paragraphs[0].runs[1].text = '<大学全称><教授姓名>'  # 如"天津大学示例教授"

# Para[2] 研究方向（小写x，不含"的研究"后缀）
doc2.paragraphs[2].runs[3].text = '<研究方向描述>'        # 如"物联网智能感知、数字孪生与设备健康管理"

# Para[7] 感兴趣问题（小写x）
doc2.paragraphs[7].runs[1].text = '<感兴趣的具体问题>'    # 如"可穿戴传感数据驱动下的设备健康状态评估与剩余寿命预测"
# Para[7] Run[2] 含写死方向关键词"新能源电力电子系统稳定性与可靠性"，必须按导师方向替换
_old = '新能源电力电子系统稳定性与可靠性'
doc2.paragraphs[7].runs[2].text = doc2.paragraphs[7].runs[2].text.replace(_old, '<导师方向关键词>')  # 如"电池储能状态估计与车网互动"

# 日期: Para[12] Run[2]=月, Run[4]=日
doc2.paragraphs[12].runs[2].text = str(nwd.month)
doc2.paragraphs[12].runs[4].text = str(nwd.day)

doc2.save(str(out_dir / '<教授名>陈述信.docx'))
```

**Python 运行时必须加 `-X utf8` 标志**，否则 Windows 下中文会乱码。

### Step 3: 验证内容

生成后必须用 python-docx 读回并打印每段文字，检查：
- 教授姓名是否正确替换
- 研究方向是否通顺自然
- 陈述信 Para[2] 是否出现"的研究等方向的研究"这类冗余（如有，去掉替换文本末尾的"的研究"）

### Step 4: 输出教师联系信息

生成文档后，**必须**向用户输出以下教师信息，便于用户确认和发邮件：
- 教师姓名、职称
- 邮箱地址
- 个人主页 URL
- 核心研究方向（1-2句话概括）

## 研究方向填写指南

替换文本需要自然嵌入模板句式，注意语法衔接（索引以 Step 0 实际打印为准）：

- **套磁信 Para[0] Run[1]+Run[3]**："尊敬的`<大学简称>大学``<教授名>老师：`" → 如"尊敬的天津大学示例教授老师："（Run[1] 只填简称"天津"，"大学"由 Run[2] 字面提供）
- **套磁信 Para[2] Run[1]**："长期从事`<方向>`方向的研究" → 填导师研究方向名词短语，如"物联网智能感知与数字孪生"
- **套磁信 Para[2] Run[3]**："与我本科阶段在`<方向>`方面的经历极为契合" → 填学生匹配经历方向，如"数字孪生建模、控制仿真与电池健康预测"
- **套磁信 Para[4] Run[2]**："继续聚焦`<方向>`方面的研究" → 替换整个字符串"继续聚焦XXXX"，如"继续聚焦物联网智能感知与数字孪生"
- **套磁信 Para[4] Run[5]**："在`<方向>`相关方向继续深入探索" → 填具体子方向，如"可穿戴智能感知与设备健康管理的数字孪生建模方法"
- **陈述信 Para[2] Run[3]**："长期从事`<方向>`等方向的研究" → 模板已有"等方向的研究"，替换文本**不要**以"的研究"结尾
- **陈述信 Para[7] Run[1]**："我对`<问题>`等问题产生了更深入的兴趣" → 填具体问题
- **陈述信 Para[7] Run[2]**：该 run 末尾写死了"新能源电力电子系统稳定性与可靠性相关方向继续深入探索"，**必须**把"新能源电力电子系统稳定性与可靠性"子串替换为导师方向关键词（用 `run.text.replace(old, new)`），否则与导师方向不符。例：替换为"电池储能状态估计与车网互动"。

## 寻找适合导师的流程

**多校批量模式**：当用户一次给出多所学校（每校找1位）时：
1. 先 `ls <套磁文件夹>\套磁\` 提取全部已有老师姓名，整理成避开名单
2. 按 4-6 校一组启动多个 Task agent 并行调研，prompt 中必须写入：学生背景、避开名单全文、"必须给出官网核实的邮箱和主页URL，找不到邮箱就换人"、输出字数上限
3. **调研结果回来后，逐一核对推荐姓名是否在避开名单中**（agent 可能漏检，曾出现推荐已联系过的"吴秋伟"的失误），重复者用其备选或重新调研替换
4. 批量生成用单个 Python 脚本+配置列表（每位老师一个 dict：uni_short/uni_full/name/t_dir/t_match/t_focus/t_sub/c_dir/c_q/c_kw），循环生成后统一验证（检查残留XX/xxxx、"大学大学"重复、"的研究等方向的研究"冗余）
5. 生成文件直接保存到 `<套磁文件夹>\套磁\`，无需额外复制

当用户要求在某个学院找适合的导师时：

1. 访问学院师资页面（WebFetch 或浏览器 MCP）
2. 按研究所/教研室分类获取教师列表
3. 用 Task agent 并行调研多位教师的详细主页
4. 根据学生背景匹配研究方向，按匹配度排序
5. 为首选导师生成套磁信+陈述信
6. **必须输出选定导师的邮箱和主页URL**，方便用户确认和发邮件
7. 为备选导师提供：姓名、职称、研究方向、**邮箱**、**主页URL**、匹配亮点

学生背景参考（更新时修改）：
- 河北工业大学，新能源科学与工程，加权88.24，综测前10%
- 机械转新能源 + 辅修数字孪生
- 兴冀车队ABS/Simulink/卡尔曼滤波（全国一等奖）
- 太阳能储能大创（省级铜奖+专利）
- 扩散模型电池寿命预测
- 团校主席，3国奖4省奖

## 常见问题

详见 [troubleshooting.md](troubleshooting.md)。
