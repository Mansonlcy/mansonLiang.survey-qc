# 按本版问卷配置四类跨题核查

先确定本批哪些测量必须指向同一人、品牌、媒介和时期，以及选项与跳转的实际含义。在[示例配置](../assets/cross-mapping.json)填入新项目的字段名、题号与码域，用下面的命令从 [prepare 的答格格式](tools.md)生成逐人审查卡。每张卡附实际题号、源格、原答及提交的语义注记，最终处置由研究员结合项目规则与整卷证据作出。

## 运行虚构示例

以下命令从 Skill 目录运行。先将原文与选择、路由日志整理到同一份答格长表。随包[示例答格](../assets/cross-answers.csv)中有两个受访者。PINE-A 声称当期没有有效订阅却选择了当期会员，PINE-B 先试用后购买。两人也各有工具行为、提示认知和访谈状态的对照。

```bash
python3 scripts/survey_qc.py prepare assets/cross-answers.csv prepared.json
python3 scripts/check_cross_questions.py prepared.json assets/cross-mapping.json cross-first.json
python3 scripts/check_cross_questions.py prepared.json assets/cross-mapping.json cross-reviewed.json --annotations assets/cross-annotations.json
python3 -B -m unittest discover -s tests -p test_cross_questions.py
```

第三步示例使用[已读原文的注记](../assets/cross-annotations.json)。结果有8张卡，4张 `candidate`、2张 `no_candidate`、2张 `not_applicable`。没有提供注记时，涉及原答含义的卡会提醒研究员读原文。普通产品介绍、复杂文风、出现某个品牌词均不会被程序用作语义标签。

## 配置与证据

- `dimensions` 把市场、表单版本、回收波次、可比较时期、品牌、媒介这六个键映射到输入答格的附加字段。每次均在同一受访者内关联。一般规则要求六键一致；完成状态核对前四键。稳定的个人标识有跨市场重号时，先建复合匿名键。
- `profiles` 按市场和版本分别填 `checks`。在每条检查的 `roles` 下把原题编码填在 `questions`，可指定多个可能来源，如增加／减少的两条追问。一个角色在同一情境应有一个已核实的原格。如果正负追问字段总是成对导出，先保留实际展示的那一格；两格的展示归属未知时，卡中标出绑定歧义。
- 结构化字段的 `codes` 由业务语义映射到实际字符串码值。如 `current` 代表本期当前订阅，填本市场定义的一个或多个码值。某语义在该版不存在时可置空数组。不同题目可各自使用不同数字码。同一角色把一个码分给两种含义会被拒绝；遇见未映射原值会留下 `unknown_code`。多选题应先按实际品牌选项展开、核实展示，存对应的被选／未选证据并保留原格或原格组合。未展示、未抽中或导出缺失要有相应状态。
- `period` 是项目确认可比较的时间口径。例子中的 `exercise-month` 指明这次工具实操、订阅陈述、认知与访问所要对读的时间范围。受访者说“前年”，应保留该语境并按注记处理；直接把不同期原答改标为同月会产生假冲突。动态图文槽位应映射到实际品牌名和媒介。一个原格谈了不同品牌时，按原意拆成几个摘录，各自使用唯一 `response_id`，保留同一实际原格并保存未截断的原答。
- 少数分支声明可在确认适用范围后共享。示例的 `branch.shared` 写入 `brand, medium`，表示原题问的是该时期全部创作。若只问视频方法，就要保留媒介键，并据实际题本修改配置。波次、时期或市场均不可通过此设置共享。
- 项目从原始名册建立当期与历史范围之后，按需用 `prepare --roster`；历史答卷不会产生新的跨题处置建议。名册有新样本但完全没有原文会记入 `coverage`。

## 根据证据判读结果

| 检查 | 查看哪些字段 | 一般如何复核 |
|---|---|---|
| `subscription` 使用变化与会员 | 变化方向、理由原格及当期同品牌会员 | 原文明确说本人当前已／未付费，检查选择是否相反，并核席位由谁付款。谈免费功能、以前试用或产品价格都可成立。方向为持平却给出增减理由时，先查为何被追问。 |
| `traditional_ai` 声明与实操 | 方法分支、同一作品的工具实操、同品牌AI认同选择和归因原答 | 纯传统又明确说本次使用AI功能时，实操原文可以直接提出冲突，即使另一个归因题缺失也会保留这个线索及缺口。仅确认用了某款工具时，还要核认同分数及开放解释。实际步骤为手动裁切、只提名称、以前用过均要依据原文区分。 |
| `awareness_route` 提示认知与指标漏采 | 同口径的前段提示认知、后段品牌选择、实际展示记录及品牌追问原格 | 前认知、后漏选、后续空白，且路由证据明确为因该次漏选跳过品牌追问时，提示关键指标漏采。另有合格随机跳过可记录为豁免。显示过却空白需查原因；完全没有展示日志会记证据缺口。 |
| `completion` 完成状态 | 明确的系统状态／有来源的现场确认和该分支必答或豁免记录 | 必答且明确退出可按项目现行硬规则处理。合法跳过单列；条件结束与问卷资格不符需对照前选。空状态或只有访谈摘要都不足以认定中途退出。 |

语义注记单独列出 `response_id, tag, quote`。每条需要选取该原格的逐字片段，记录结论和反证可另外保留在项目裁决台账。程序校验引用是否真的出自原格，理解是否准确由研究员负责。可能的 `tag` 如下。

| 角色 | 标签 |
|---|---|
| 变化理由 | `current_paid`、`current_unpaid`、`product_or_trial`、`no_payment_claim`、`unclear` |
| 实操作品 | `used_ai_here`、`used_tool_here`、`ordinary_manual_action`、`name_only`、`unclear` |
| AI属性解释 | `recognizes_ai`、`denies_ai`、`unclear` |

`candidate` 表示有可定位的组合值得裁决；`needs_review` 记录含义或资格仍需核实的卡；`not_evaluable` 说明证据未能唯一绑定、码表缺项或原格缺失。上述三种卡也列入 `candidates`。其他两种状态只反映该次规则。另查 `coverage` 中没有适用版本、没有规则锚点、缺比较键或无答格的记录；查 `unused_annotation_ids` 中未实际绑定的注记。尚未确认的路由缺口应逐项解释。流程没有逐人形成某类卡时，要区分合法未展示和资料不足。

如需在同一份冻结中同时核验常规相似候选与本次跨题卡，给 `check_cross_questions.py` 传 `--screen` 和 `survey_qc.py screen` 的结果。输出将校验准备文件摘要并保留两组候选的来源。按[工具说明](tools.md)逐条写好 closures，再执行 `survey_qc.py freeze ... --screen 合并后的结果.json --closures 逐条复核.csv`。全卷裁决与局部证据保持各自的审读记录。

## 重复选择矩阵

使用[虚构矩阵配置及答格](../assets/matrix-example.json)作为新项目的输入示例。给每人、市场、版本、波次、时期及矩阵一道题建一个独立实例，从展示或分配日志登记 `expected_objects` 和 `roster_ref`。在每个对象下填写实际展示状态、可选项编码、选项或排名的顺序以及原格。只有选择已知的答格可用于比较。名单缺人无法靠答格反推；应将已授权的当期审查名单与输入实例对账。

```bash
python3 scripts/check_matrix.py assets/matrix-example.json matrix-cards.json
python3 -B -m unittest discover -s tests -p test_matrix.py
```

`profiles` 按市场、版本和题号定义合法选项、展示码、允许的选项组合及阈值。示例在3个以上可比对象全部给出同一组合时提示复核，三个对象阈值仅供演练。实际矩阵的对象数、例外、单选／多选／排序和业务规则按当期问卷填。`selection_mode=multi` 将相同多选集合视为一致；排序题用 `ranked` 保留名次。将 `min_fraction` 调到低于1时会找出近似整齐的模式，报告另记 `all_displayed_answered_same` 供核对。明确允许的“以上皆无”等组合写入 `allowed_patterns`，须真实展示给受访者。程序还会识别只有一种可选答案的强制选择。

同一对象的重复导出在内容一致时合并计一次并保留全部证据格。日志明确未展示的对象即使有结构零也排除；若零是已展示且项目明确允许的真实选项，按正常选项处理。展示对象缺答、对象名单不全、两次导出互相矛盾、选项程度不可比或对象可选项集合不同，卡片标明 `not_evaluable`。选择列分散在多个原始选项格时，先回到原题的显示逻辑和码表，将各对象的实际选择按项目规则组合成数组，并在 `source_ref` 保存可回查的全组地址。数值“0”须在明确知道其角色后再转换。

示例的4张卡各有1张 `candidate`、`profile_exception`、`no_candidate`、`not_evaluable`。匹配模式只能说明已显示、已作答的多个对象共同选择了哪些项目。针对所有对象都觉得“易用”的回答，可进一步检查该人对不同对象的具体理由是否有信息、是否另有客观冲突。只有委托方明确当前硬性规则并核实该规则阈值和例外时才据此决定整卷处置。矩阵卡引用的是项目原格；如要并入统一候选台账，应按源格映射转换为同一 prepare 文件中的 response_id。
