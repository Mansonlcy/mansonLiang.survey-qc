# 国内七页反馈工作簿

用 `scripts/module_workbook.py` 生成独立的七页反馈册。研究员先按问卷决定整卷去留、查明问题模块和原格。这个导出器只根据已冻结的决定制表。需要 Python 3.9+ 和 openpyxl 3.1+。

## 配置、抽取和冻结

使用现行表头核对[虚构映射示例](../assets/module-mapping.json)。一个字段所属模块可填 `recall`（品牌无提示）、`survey`（问卷开放题）、`interview`（访谈开放题）或 `comparison`（访谈与问卷对照）。同一原格可给多个模块提供证据，在问题配置的 `also_modules` 中列明其余适用模块。题文、品牌、方向、语言、时期和展示状态的动态取数方法与[Excel说明](workbook.md)相同。源页用稳定键逐人对应。多个源字段重名时，使用带原表头断言的显式列选择。

以下命令均在 Skill 根目录执行。准备一份含全体源样本的 `roster.csv`。用 `new` 表示新增、`changed` 表示本期已核实发生变化或补完、`history` 表示历史原答未变。每一次冻结都覆盖全部新增及变更者。填完新访谈须按最新材料重审。可在 decisions.csv 增加 `event` 列具体说明“补访完成”或“访谈归属已修正”，脚本不会将所有 changed 都解释为补完。保留、待核和未评估也要有明确的决定和依据。

```bash
python3 scripts/module_workbook.py extract source.xlsx mapping.json answers.csv
python3 scripts/survey_qc.py prepare answers.csv prepared.json --roster roster.csv
python3 scripts/survey_qc.py screen prepared.json candidates.json
python3 scripts/survey_qc.py freeze prepared.json decisions.csv frozen.json --version example-v1 --screen candidates.json --closures closures.csv
python3 scripts/module_workbook.py export source.xlsx mapping.json prepared.json frozen.json marks.csv result.xlsx --history previous.csv
```

`decisions.csv` 用 `case_id,decision,reason,evidence`；`closures.csv` 和冻结检查详见[本地工具](tools.md)。`marks.csv` 每行是一处已评过的原格。至少提供与 prepared.json 完全相符的 `response_id,respondent_key,source_ref` 以及本模块的短 `reason`。可带 `module` 指定此格参与的哪个已映射模块、`peer_response_id` 标出另一处对照原答、`blank_basis` 说明为何原格应当有答。比较对象可属于同人或另一人，比如不同品牌用法矛盾或同一罕见操作高度重复。工具会拦截与主格身份不符的标记、找不到的对照ID及自我对照。选择了另一处真实存在的原格时，研究员须复核双方原文、对象和时期，确认对照成立。对于多条合理解释，先在内部台账决定哪项能支持该模块问题。

```csv
response_id,respondent_key,source_ref,module,reason,peer_response_id,blank_basis
wave-b/调查原答!B2,001,wave-b/调查原答!B2,recall,首提填入材质未给品牌,,
wave-b/调查原答!D2,001,wave-b/调查原答!D2,comparison,同一任务两处使用陈述相反,wave-b/调查原答!C2,
```

合法跳转留在审查卡中。当 `route_status` 映射为 `skipped` 或 `not_shown` 时，空白原格不能登记为受访者漏答。若问题在于上游漏选导致品牌形象追问没有展示，请标实际损害发生的上游原格。其他空格要标问题时，填写已核实的展示日志或应答路径依据。

`--history` 可选，用来带入已确认的返场处置。历史清单每行 `case_id,decision,source_batch,reason,evidence`，`decision` 可写 `exclude`、`retain` 或 `transfer`。本次仍在档、标为 history 且原决定为 exclude 的序号进入返场移除名单。changed 按本期复核结论处理。已经缺席的旧样本不会进入当前名单。若只提供历史废卷名单，其他历史人的正式状态依原项目台账；省略此参数时汇总仅含本期剔除。

## 七页的范围

| 页 | 谁会出现 |
|---|---|
| 原始数据 | 源页所有行列按原坐标复制。保留数值、文本、日期和编号显示格式，原始文件依然是权威版本。 |
| 品牌无提示、问卷开放题、访谈开放题、访谈与问卷对照 | 每页仅列新增／变更后整卷剔除、且本模块有相应标记的受访者，每人每模块一行，附本模块的原因、原答和原格。跨模块的真实问题分别呈现。 |
| QC时间 | 当前新增及变更剔除、已确认历史废卷返场，以范围与批次区分，显示可选补访说明。批次标签来自配置，由项目填写实际审查批次或日期。 |
| RE反馈 | 跟 QC时间 使用同一组去重编号；证据来自该人整卷裁决。因领取资格、完成状态等原因判废的人可以没有上述四个模块问题。 |

同一人在一个模块有多处问题时，按相同的方括号编号配对短原因、原格、原答和对照。不同原格里的相同原答分别保留。某条标记只有编号时，表示这一栏没有对应内容。

命令同时报告当期各类决定数及三类移除人数。局部有问题但整卷保留者不列入四张模块表；已冻结的待核仍留在原始名册与正式决策文件中。这个模式不删除原始数据。

## 复杂来件与原件保护

支持 .xlsx 和 .xlsm 中选定的工作表。完整模式复制该页的单元格值。源页自身含公式时使用下列旁册模式；工具不运行宏或重算公式。仅映射、比对原始的字面值单元。若需读的编号、原答或上下文由公式产生，先在可信环境核实结果，导出保留稳定ID和原格关系的值版，将它作为本次冻结来源。.xlsb 请先转换成经核对的 .xlsx 值版。源文件、配置或答格在冻结后发生变更，会阻止输出。

```bash
python3 scripts/module_workbook.py export source.xlsm mapping.json prepared.json frozen.json marks.csv sidecar.xlsx --mode sidecar
```

旁册的首页是「原始数据索引」，按全量序号列出源文件、源页、原行和SHA-256。联合保存原件与旁册；其余六页与完整模式相同。复杂公式、图表、宏、合并单元格、批注、图片和样式仍由原件承载。两种输出都另建文件，已有目标路径会报错。保存后逐格核实原始数据页的非空坐标、值、类型及数字格式，或在旁册模式核实全体索引，再按实际编号回查模块与汇总。外部ID、问题文本、以等号开头的回答，在反馈部分作为字面文字写入。
