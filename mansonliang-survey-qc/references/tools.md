# 本地工具与演练

以下命令在解压后的 Skill 目录中运行。核心工具用 Python 3.9 或以上的标准库，所有业务文件保留在本机。示例数据、标签和序号均为虚构。

## 从样例跑通一轮

在包目录打开终端，运行以下命令。演练包含一名历史受访者、三名当期受访者，其中一名只有名册记录，一格原答为空。最后一步用已确认的两份标签计分，输出命中一份、漏判一份，第三份进入未标注名单。文件已存在时请换用新文件名，以便保留上次交付。

```bash
python3 scripts/survey_qc.py prepare assets/tool-answers.csv prepared.json --roster assets/tool-roster.csv
python3 scripts/survey_qc.py screen prepared.json candidates.json --recall-slots first_video more_video first_image more_image assistant --near 0.85
python3 scripts/survey_qc.py freeze prepared.json assets/tool-decisions.csv frozen.json --version training-1
python3 scripts/survey_qc.py compare frozen.json assets/tool-reference.csv comparison.json
```

直接运行 `python3 -B scripts/selftest.py`，在临时目录重放五种候选检索，检查缺失候选复核、重复写入与冻结文件被改动时的行为。演练成绩仅说明程序能否重现设计好的输入输出。

## 自己的问卷如何进入工具

从Excel所选工作表抽出每一个实际答格，整理为UTF-8 CSV长表，或JSON的 `{"records": [...]}`。保留受访者原文、原文件版本、原表名和地址。在有合法跳转的问卷中，结合展示标志、前选、缺失原因和版本复原题意。下表的字段名与脚本一致。

| 字段 | 填法 |
|---|---|
| response_id | 唯一的答格标识，如 `wave2.R08.Q5.p2` |
| respondent_key | 同一人跨表和跨批一致的脱敏键，保留前导零 |
| comparison_group | 同版本、可比问题及对象的分组；需要比对不同语言译本时，可把确实等义的原题归入同组 |
| question_id、question_text | 实际展示的问题编号与题文；同品牌不同媒介、不同时间一并写清 |
| language、answer_text | 原答语言与逐字原答。空字符串表示该格无文本 |
| source_ref | 可回查的版本、表页和地址，如 `wave2/data!H16` |

附加的选项、路由、品牌、媒介与职业字段会在准备文件中保留，可供人工复核。不应把“无”“不知道”改为空。不同问卷版本或不同国家重复使用编号时，分批准备或在可比字段中加入明确范围。按名册统计人数比按非空答格统计更可靠。名册格式为 `case_id,scope`，其中 `scope` 可填 `new`、`changed`、`history`。历史作为对照；本轮提交覆盖新增和确认发生变化的人。整批没有开放回答也可传空JSON数组和完整名册。省略名册时，范围只能覆盖输入表实际出现的受访者。

## 逐条读候选

`screen` 给出每个候选的 `members`，内容为答格ID，可在 `prepared.json` 查回问题、原文和地址。

- 同组的相同原答，以及同一人跨不同问题的相同原答分别汇集。工作访谈还会对比换行或标记为追问的独立片段。请核实是否是调查员固定话术、否定词或常见短句。
- `--near 0.85` 同时检索可比组中字符序列相似的回答；该值是演练参数。提高阈值可能漏掉改写和错拼，降低阈值会引入大量普通表达。
- 五栏无提示品牌的顺序由 `--recall-slots` 指定。候选包括四栏同位相同，或三栏相同且另一栏有词形近似。相同位置保留实际填写的None、NA，真正空白不参与匹配。短词的近似匹配、不同文字系统的别名及跨语种译名仍需人工查找；多个常见品牌顺序相同，需再核作品、操作、来源与出错细节。
- 近似检索和品牌检索各自默认最多比较一百万对，可用 `--max-pairs` 调整。运行超出上限会明确结束；按可比的问卷组拆分，或估算资源后提高预算。按受访者机械切块会漏掉跨块配对。对于大规模近义检索可用下面的本地向量工具。

记录每条候选怎样关闭。复核文件为CSV或JSON的 `{"closures":[...]}`，每条包含 `candidate_id`、`resolution`、`reason`、`evidence`。可用的处理值为 `supports_exclusion`、`local_issue`、`explained`、`needs_evidence`；最后一种还须写明 `next_action`。可选交付核验逐条检查候选是否有记录，并在冻结包列出仍缺证据的ID。

```bash
python3 scripts/survey_qc.py freeze prepared.json decisions.csv frozen-v2.json --version fieldwork-v2 --screen candidates.json --closures closures.csv
```

## 冻结及对照研究员反馈

整卷结论文件有 `case_id,decision,reason,evidence` 四列。`decision` 取 `retain`、`exclude`、`review` 或 `not_assessable`。每个当期序号一行，理由写关键指标和判断，证据写题号、原格或已核对的状态。另存本期问卷、输入、交付名单及版本后再接收反馈。冻结文件会写入时间和内容摘要；可读文件与摘要一起改写仍可能改变记录，保留原交付副本。

反馈文件有 `case_id,reference_decision,source` 三列，明确最终废卷填 `exclude`、最终保留填 `retain`，`source` 指向名单位置或确认记录。已列与未列的含义要向签发人核实，未决者暂不加入参考。比较按序号输出混淆矩阵、漏判和误剔明细、召回率及有效比较覆盖率；缺参考另列。待核者不计入二元一致率，查看 `binary_decision_coverage` 的分母与 `unlabelled_cases` 后再引用百分比。独立效果评测采用未见批次，隔离同人和同模板族，先由独立研究员裁决，再读取待测系统的冻结输出。

## 可选的离线多语言语义检索

数值与模型依赖只用于本节。本机准备好 `numpy`、`torch`、`transformers`、`sentence-transformers` 及本地模型后，推理可以离线运行。本发行版用固定版本的 `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` 适配中文、英文及其他覆盖语言，权重由研究员另行取得。下载固定提交的完整模型快照，传入包含 `model.safetensors` 等文件的目录。程序在加载前校验 `assets/tool-model-lock.json` 所列文件，禁用远程代码与自动联网。[模型固定版本及许可](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42)

```bash
python3 scripts/embed_responses.py prepared.json embeddings.json --model-dir /path/to/model-directory
python3 scripts/retrieve_neighbors.py embeddings.json neighbors.json --top-k 5
python3 -B scripts/selftest.py --model-dir /path/to/model-directory
```

按模型长度将长答分块，逐token检查覆盖，句向量按块长度合并。空答另列，超过资源预算的批次会报错。近邻只在 `comparison_group` 范围内比较。`language` 需来自实际原答，两个译本同组时才会产生跨语言线索。多义词、否定、长答末尾相反的限定语都会影响判断。语料、向量、候选与结论文件均可能包含研究内容，保存在该项目授权的本地位置。
