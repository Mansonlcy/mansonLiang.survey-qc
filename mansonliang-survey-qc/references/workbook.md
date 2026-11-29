# 用 Excel 原格连接抽取、审查与汇总

`scripts/workbook.py` 是可选的 Excel 接口，运行条件为 Python 3.9 或以上及 openpyxl 3.1 或以上。用运行脚本的同一个解释器安装 openpyxl。基本流程与[本地工具与演练](tools.md)共用答格、受访者和冻结文件的格式。

## 工作簿与映射

**抽取**仅要求一个有单行字段名、稳定调查编号和原答的原始数据页。打开文件时只抽取配置指定的表和列。每名册行与每个映射题的组合都会输出，包括空答；空答的展示状态与路由可用辅助字段记录。实际展示范围、正常跳题按问卷逻辑核实。问卷编号建议存为文本，前导零将随值保留。常规非负整数及纯零补位显示格式也可识别。空键、重复键、同名歧义字段及选定原格中的公式会给出报错。

**写回**适用于三页静态工作副本。原始页和过程页均含所有受访者及待审问题的原答，按稳定编号匹配，支持两页顺序不同。过程页额外有每板块一个空白原因栏和一个空白处置栏；汇总页预放表头，数据区为空。可以先用 Excel 复制原始页作过程页。请在抽取之前准备好三页，再开始整个流程。复杂来件如有宏、计算公式、透视表、外部连接、特殊对象或合并表头，可在原件旁建立三页纯值工作副本。如委托方要求保留原件公式、宏或特定原版布局，按其模板单独交付和验证。此助手对输出原始页的非空字面值、类型、数字格式和行列坐标逐格回读。

以下合成示例使用这个布局。

| 工作表 | 第一行表头 |
|---|---|
| 原始数据 | 序号、工具原答、增减原因、实际品牌、选择方向 |
| 删数模版 | 序号、工具原答、增减原因、工具问题、用量问题、处置 |
| 错题汇总 | 序号、工具问题、用量问题、主要原因、是否废卷 |

将下面的示例保存为 `mapping.json`，按实际题面、列名、语言、媒介与对象调整。列选择器可以写唯一表头，也可以用 `letter` 与预期表头共同定位。源表和过程页的列位置、表头可分别指定。同题不同对象在不同列时给每个列不同的题目标识。

```json
{
  "batch": "wave-demo",
  "raw_sheet": "原始数据",
  "header_row": 1,
  "id": "序号",
  "language": "zh",
  "questions": [
    {"id": "recall", "text": "首先想起哪款工具？", "group": "工具首提",
     "column": "工具原答", "module": "品牌"},
    {"id": "change", "text": "为什么改变使用频率？", "group": {"from": "实际品牌"},
     "column": {"letter": "C", "header": "增减原因"}, "process_column": "增减原因",
     "module": "用量", "context": {"brand": {"from": "实际品牌"}, "direction": {"from": "选择方向"}}}
  ],
  "process": {"sheet": "删数模版", "header_row": 1, "id": "序号", "decision": "处置",
              "modules": {"品牌": "工具问题", "用量": "用量问题"}},
  "summary": {"sheet": "错题汇总", "header_row": 1, "id": "序号", "decision": "是否废卷",
              "reason": "主要原因", "modules": {"品牌": "工具问题", "用量": "用量问题"}}
}
```

`text`、`group`、`language` 和补充字段可以是固定值或 `{"from":"表头"}`。使用多个变量绑定展示题或比较组时，先在值副本中整理一列完整题面或可比组名称，如“图像／品牌甲／减少”。比较组应覆盖会影响可比性的关键维度。未展示的记录可使用注明路由的可比组，保留空原答；需要判断实际问卷覆盖率时，将展示标志作为辅助字段一同提供。

## 从原格生成答格和冻结判断

```bash
python3 scripts/workbook.py extract survey.xlsx mapping.json answers.csv
python3 scripts/survey_qc.py prepare answers.csv prepared.json --roster roster.csv
python3 scripts/survey_qc.py screen prepared.json candidates.json
```

这些 CSV 是机器交换文件。保留 UTF-8、原样文本、前导零以及原答开头的特殊字符；用电子表格编辑时按文本导入。答格ID与原格定位均由“批次/原表!地址”组成。若原始文件、映射、行号或问题发生变化，请重新抽取和冻结，避免将旧标色写到新版。

逐人裁决写入 `decisions.csv`，字段为 `case_id,decision,reason,evidence`。候选逐条写入 `closures.csv`，闭环后冻结。需要突出显示的具体原格另填 `marks.csv`；它包含已核实的单元级问题，允许一名整卷保留者有局部标色。复制 `answers.csv` 中的三个定位字段，补一句对应板块原因。下例中假定该位置的原始键为文本 `001`。

```csv
response_id,respondent_key,source_ref,reason
wave-demo/原始数据!B2,001,wave-demo/原始数据!B2,工具首提仅描述购买渠道
```

```bash
python3 scripts/survey_qc.py freeze prepared.json decisions.csv frozen.json --version demo-v1 --screen candidates.json --closures closures.csv
python3 scripts/workbook.py apply survey.xlsx mapping.json prepared.json frozen.json marks.csv qc-output.xlsx
```

## 检查交付结果

过程页以红字浅橙底标出实际答格，并在对应模块栏写入去重的原因。整卷处置显示剔除为Y、保留为空、待核和未评估为相应文字。错题汇总按当次冻结的整卷剔除名单一人一行，可按板块筛选。本轮未审的历史行保留在原始及过程页；若项目要求累计废卷清单，另行承接历史已确认业务处置。只有完成状态等结构性证据而没有可标的开放答格时，可让分栏留空，在冻结的主因和证据中指明原始位置。

脚本会校验文件及映射摘要、每条答格和序号、两页间的实际原答、冻结范围以及每处标色，回读输出检查原始值、标色和汇总ID。输出使用新文件名。交付时实际打开工作簿核可见列、筛选范围、行高及跨页可读性。提前结束、合法跳转及可恢复写串等语义结论由研究员另行核实。
