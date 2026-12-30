---
name: feishu-doc-anti-ai-style
description: >-
  Anti-AI-slop writing and minimal diagramming standard for documents and Feishu whiteboards.
  Activate ONLY when drafting, editing, or reviewing documents (especially Feishu Docs/Wiki) or
  creating, updating, or reviewing Feishu whiteboards (Mermaid, DSL, SVG). Do NOT activate for
  general coding, debugging, or codebase-only tasks.
---

# 文档与飞书配图反 AI 味规范

## 1. 优先级与外部 Skill 覆盖边界

本规范优先级高于 `lark-doc` 与 `lark-whiteboard` 的默认视觉引导：

1. **必须忽略的外部引导**（禁止遵从，也不得转述给 SubAgent）：
   - `lark-doc`（`references/lark-doc-whiteboard.md`）与 `lark-whiteboard`（`routes/svg.md`）中关于“打破单调的 `<rect>` 牢笼”“发挥顶级艺术创造力”“大胆使用图标路径 `<path>` 与各种环境氛围点缀”“给节点加光环/对称天平隐喻”“输入简略时利用领域知识扩写”的提示。
   - `lark-whiteboard`（`routes/dsl.md`）中“推荐使用图标，运行 `whiteboard-cli --icons`”的建议。
2. **保留的技术安全约束**：仅保留格式解析、字宽计算、禁用不兼容 SVG filter/clipPath、`@larksuite/whiteboard-cli --check` 以及 `lark-cli whiteboard +update` / `+export` 的工程校验指令。

---

## 2. 写作前：读者任务与信息优先级梳理

动笔前先做减法，不以“把输入材料全写进文档”为目标，而以**读者 1 分钟扫读抓住重点**为唯一目标：

1. **明确读者视角**：回答读者想在 1 分钟内确认哪几个关键判断（核心方案、真实收益、技术边界/风险）。
2. **先立 1 个核心结论**：每个一级/二级章节动笔前，先定出本节唯一要让读者记住的 `1` 个核心结论；所有论据严格围绕该结论展开。
3. **剔除噪音与黑话**：
   - 删去修饰性大词与空洞黑话（如“全方位赋能”“深度协同闭环”“行业领先”等），改用具体动作 + 一手事实结果。
   - 删去过程性废话、不显著的微弱趋势数据或弱相关凑数条目，保持宁缺毋滥。
   - 已有明确结论和表格时，不要再用排比长句反复铺陈同一观点。

---

## 3. 图表与组件选型路由（10 秒看懂原则）

严格按信息关系选择表达形式，禁止“为显饱满而画图”：

| 信息关系 | 强制选用 | 禁止写法 |
| --- | --- | --- |
| 分层架构、时序流转、调用链、状态机、决策分支 | 极简 `Mermaid` 或极简原生画板节点 | 信息图海报、大卡片多栏看板 |
| 纯数值对比、实验收益、机型/分端覆盖、参数矩阵 | **飞书原生表格** | 伪仪表盘、SVG 条形卡片、指标海报 |
| 线性 3～5 步操作、≤3 项并列要点 | 有序列表或短句正文 | 为凑数硬塞流程图或图标网格 |

### 图文严格互补边界

- **图只画骨架**：只保留模块边界、流向、关键分支与少于 15 字的短标签。
- **文只补图外**：正文不逐字复述图里已经写明的节点名称与连线，而是补充图里画不出的原因、前提假设、边界条件和一手链接/数据口径。

---

## 4. 画板极简硬约束与 SubAgent 防回退流程

### 4.1 单图定量与元素红线

- **规模上限**：单张画板节点数 `≤ 12` 个，单节点文本 `≤ 15` 字。
- **视觉禁用清单**：
  - 禁用每格小图标（含 SVG `<path>` 手绘图标与 `whiteboard-cli --icons`）。
  - 禁用深色/渐变大海报页眉、底部“总结横幅”、右上角状态/指标胶囊（badge/pill）。
  - 禁用节点内大段文字解释（多行小字 bullet 解释直接移入正文或删去）。
  - 禁用弱关联跨区虚线乱指与无意义背景光环；配色仅保留轻量语义区分（白底节点 + 极浅分区框 + 清晰文字对比度）。

### 4.2 派发画板 / SVG SubAgent 防回退约束

当任务拆分给 SubAgent 生成画板 DSL / SVG / Mermaid 时：

1. **禁止携带炫技文档**：绝对不要把 `lark-doc` 原文中的“画板 SVG 设计指南 / SVG 设计 Workflow”抄进 SubAgent Prompt。
2. **显式注入硬约束**：必须在 SubAgent Prompt 中明确写死以下指令：
   > 硬约束：无图标、少字（单节点 ≤15 字）、总节点 ≤12 个、禁止深色渐变海报头与右上角胶囊角标、禁止信息图海报风、只画核心结构/时序/决策骨架；纯数字对比交由飞书原生表格表达，禁止在图里画卡片柱状图或框内大段解释。
3. **写前本地校验（SVG/DSL）**：若产出 SVG/DSL，先执行 `npx -y @larksuite/whiteboard-cli@^0.2.13 ... --check` 确认无溢出或重叠。
4. **写后必检线上预览（`preview`）**：通过 `lark-cli whiteboard +update` 写入后，必须执行：
   ```bash
   lark-cli whiteboard +export --whiteboard-token <board_token> --output-type preview --output <path> --overwrite --as user
   ```
   并用 `read_file` 实际查看导出的预览图，确认文字完整无遮挡、无多余装饰元素、符合“10 秒看懂骨架”后，才允许交付。

---

## 5. 写完后：减法自检清单

文档与配图定稿前逐条复核：

- [ ] **结论聚焦**：每个章节是否只突出 1 个核心结论，无与主线无关的次要信息或流水账堆砌？
- [ ] **语言平实**：是否删净 AI 腔修饰词、重复排比、过程性表述与不显著收益？
- [ ] **表格归位**：是否不存在“纯数值/收益/参数对比却被画成画板海报”的情况（全部改用飞书原生表格）？
- [ ] **画板克制**：每张画板是否满足 `≤12` 节点、单节点 `≤15` 字、零图标、无深色海报头/状态胶囊、遮住正文后 10 秒看懂？
- [ ] **图文解耦**：是否删去了“画板里写一遍、紧邻正文又抄一遍”的重复解释？
- [ ] **渲染已验**：所有新建/改写画板均已拉取飞书线上 `preview` 图并人工/视觉核验通过？
