# 常见问题与解决方案

## 模板文件被锁定

**现象**：`PermissionError: [Errno 13] Permission denied` 打开模板 .docx 时

**原因**：文件被其他程序（如 Word）占用或 OneDrive 同步锁定

**解决**：关闭占用程序，或在 Python 中使用 `shutil.copy2` 先复制为临时文件名再操作

## python-docx 中文路径报错

**现象**：`PackageNotFoundError` 或路径乱码

**原因**：python-docx 对含中文的路径支持不佳

**解决**：模板文件名本身不含中文（`套磁信模板.docx` 在套磁根目录），直接引用即可

## Python 中文输出乱码

**现象**：print 中文时显示乱码或 `UnicodeEncodeError`

**解决**：
1. 运行时加 `-X utf8` 标志
2. 脚本开头加：
```python
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
```

## PowerShell 变量中的中文乱码

**现象**：PowerShell 循环中使用 `$变量` 含中文时编码异常

**解决**：避免在 PowerShell 中使用中文变量和循环，改用单独的 `Copy-Item` 命令

## WebFetch 返回 HTTP 412

**现象**：访问教授主页时 `412 Precondition Failed`

**原因**：目标网站有反爬机制

**解决**：改用浏览器 MCP 工具（`tabs_create_mcp` → `navigate` → `get_page_text`）

## 陈述信 Para[2] 语法冗余

**现象**：生成后出现"长期从事XXX的研究等方向的研究"

**原因**：替换文本末尾包含"的研究"，与模板已有的"等方向的研究"重复

**解决**：替换文本不要以"的研究"结尾。验证时重点检查此段落。

## 论文下载失败

**现象**：IEEE/CNKI 论文需要付费

**解决**：
- 提供 DOI 链接供用户通过学校图书馆下载
- 记录论文标题和期刊信息，便于后续手动获取
- 优先使用 ResearchGate、Google Scholar 寻找开放获取版本

## 模板 Run 位置变化

**现象**：按固定 Para/Run 索引找不到 XX

**原因**：模板被编辑过，Run 结构改变

**解决**：每次操作前先运行检查脚本，打印所有含文本的 Run 内容：

```python
for i, para in enumerate(doc.paragraphs):
    for j, run in enumerate(para.runs):
        if run.text.strip():
            print(f"Para[{i}]Run[{j}] = '{run.text}'")
```
