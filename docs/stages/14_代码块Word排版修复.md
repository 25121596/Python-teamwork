# 阶段十四：代码块 Word 排版修复

完成日期：2026 年 11 月 7 日。承接第十三阶段，本阶段只修排版，不改动任何模型、划分、指标或实验产物。

## 目标

把从源码摘出的代码块变成"贴进 Word 就不变形"的纯文本：取消行内多余空格、取消过大的行间距，去掉灰底与边框，缩进改由段落属性承载而不是靠制表符或空格。

受影响的两份交付件：

- `deliverables/关键代码摘录.docx`（8 段关键代码，新增）
- `deliverables/项目报告.docx` 第 9.1 / 9.2 节的代码块（教师模板正式件）

## 问题定位

用 Word COM 逐段读取渲染后的实际几何量，问题分三层，每一层都单独造成一种"变形"：

| 现象 | 根因 | 证据 |
|---|---|---|
| 行内字符被推 apart | `autoSpaceDE` / `autoSpaceDN` 默认开启，中西文交界处自动加空格 | 代码里 `if token == "base64":` 每个标识符旁边都被塞进空隙 |
| 行距明显偏大 | `Normal` 样式行距 22pt，且段落带段前段后间距 | 读取 `Format.LineSpacing` 得 22pt |
| 个别行下方出现双倍间隙 | 缩进用字面制表符。Word 默认制表位 0.5 英寸，7 个制表符把行顶到 3.5 英寸、越过文本列右边界（550.8pt），Word 折行，一个段落占两行，行距翻倍 | 渲染后该段 `ComputeStatistics(wdStatisticLines)` 返回 2 |

第三层是先前两版没能消掉的"还是有很大的行间距"的真正来源——不是行距参数设小了，而是**段落本身被折成了两行**。

## 做法

### 关键代码摘录

- 每行代码一个段落。段落的行距由 `space_before=0`、`space_after=0` 与固定行距 `12pt` 单独决定，不再依赖 `Normal` 样式的 22pt。
- 缩进改为段落级 `left_indent = Inches(0.18 × 层级)`。段落缩进从页边距起算，不会像制表符那样逐级累积，深层嵌套的行不会被顶出文本列。
- 去掉灰底（`w:shd`）与边框（`w:pBdr`），改为纯文本。
- 关闭 `autoSpaceDE`、`autoSpaceDN` 与 `adjustRightInd`。
- 折行宽度按实际版面算：页宽 8.5 英寸、左右边距各 0.85 英寸，正文宽 489.6pt；Consolas 9pt 的字符步进按 0.55 em 计，再按缩进层级递减（第 0 级 97 字符，第 7 级 80 字符）。不再用拍脑袋的固定宽度。

### 项目报告

`build_report.py` 的 `code()` 原来把整个代码块塞进一个段落，段落内的换行在 Word 里是软换行（`<w:br/>`），软换行的行距由正文字体决定、也无法承载固定行距。改为每行一个段落，与摘录文档用同一套参数。

## 验证

用 Word COM 打开两份文档，逐段读取渲染后的真实几何量：

**关键代码摘录.docx**

```
code paragraphs      : 148
wrapped paragraphs   : 0
same-page extra gaps : 6      （均为片段之间的标题与说明行，属预期分隔）
page breaks between  : 3
pitch set            : [12.0]
space before set     : [0.0]
space after set      : [0.0]
left indent set      : [0.0, 12.9, 25.9, 38.9, 51.8, 64.8, 77.8, 90.7, 103.7]  (pt)
first indent set     : [0.0]
```

**项目报告.docx**

```
code paragraphs      : 10
wrapped paragraphs   : 0
pitch set            : [12.0]
space before set     : [0.0]
space after set      : [0.0]
left indent set      : [0.0]
```

关键指标：`wrapped paragraphs = 0` 说明没有任何一段被折行，`pitch set = [12.0]` 说明全部代码行行距恒为 12pt，段前段后均为 0。渲染后 4 页（原先 5 页）。

## 改动文件

| 文件 | 改动 |
|---|---|
| `scripts/build_code_snippets.py` | 新增。摘录与 Word 渲染 |
| `scripts/build_report.py` | `code()` 改为每行一段 |
| `tests/test_code_snippets.py` | 新增。8 项测试锁定排版契约 |
| `deliverables/关键代码摘录.docx` | 新增 |
| `deliverables/关键代码摘录.md` | 新增 |
| `deliverables/项目报告.docx` | 重新生成 |
| `artifacts/audit/code_snippets.json` | 新增。摘录来源与排版参数记录 |

## 检查结果

- `python -m pytest -q`：142 passed, 1 skipped, 27 subtests passed
- `python scripts/check_guide_consistency.py`：`passed: true`，28 项数字一致
- Word COM 渲染测量：见上

## 遗留事项

成员信息、人工错分签认、讲解视频仍待小组完成，本阶段未代填。
