# QC交付流程完整性检查

工具：`scripts/check_delivery.py`，Python标准库，无网络、不读取凭据、不改输入、不覆写输出。正式批量逐份QC交付前运行；它检查记录结构，语义裁决仍由当前代理结合题意和原文完成。

## 使用

从[未填写模板](../assets/delivery-template.json)开始。先从原始数据和本轮范围提取稳定ID、应审回答单元，记录题意映射；候选由实际检索产生，保留发现记录；必需检查清单在启动时固定。真实新发现可以版本化追加并记录理由，不能事后删除未完成项来获得通过。

```sh
python3 scripts/check_delivery.py INPUT.json REPORT.json
```

`REPORT.json`必须不存在，父目录需已存在。报告绑定确切输入JSON的SHA256，并另记录声明的原始输入哈希。工具没有加载原始文件验证后一个哈希，来源核对仍由当前任务完成。

退出码0意味着结构可交付，可能仍有真实待核；退出码2表示存在阻断或读写/JSON错误。**不能只看退出码就写“QC全部通过”。** 检查`status`和未决分布：

|状态|含义|允许的表述|
|---|---|---|
|not_ready|缺项、未审、未完成必需检查、无依据或缺处理动作等|继续补完；需要阶段性交付时明确范围，不称整批终审完成|
|ready_with_pending|已记录的流程结构满足要求，但单题、候选或整份仍有真实待核/无法评估|结构检查完成，明确列出未决内容和下一动作，不称全样本合格或全部终判|
|ready|已记录项完整，没有记录中的待核|流程记录检查完成；不代表保留者无错、标签准确或已做独立验证|

报告始终明确`process_integrity_only=true`、`semantic_accuracy_verified=false`、`implementation_audited=false`。不同层级的待核计数不能相加当独立人数。

## 输入字段

|对象|必要内容|
|---|---|
|批次|run_id、rule_version、scope为非空文本；input_sha256为原材料/冻结输入清单的64位十六进制哈希|
|覆盖清单|source_case_ids、expected_unit_ids、expected_check_names为非空唯一字符串数组；expected_candidate_ids为显式数组，可以为空，但必须确实完成相应检索才能如此声明|
|units|每个unit_id恰有一条；case_id属于原始样本；source_ref；明确status；审读后有review_record_ref；除not_assessable外有context_ref。review/not_assessable另有missing_evidence、next_action；not_applicable另有reason。not_assessed阻断终审|
|candidates|每个candidate_id恰有一条，case_ids非空且属于本批；evidence_refs。closed需非空证据及decision_record_ref；多人组还需case_resolution_refs对象恰好覆盖每个成员。pending需missing_evidence、next_action、closure_condition；not_assessed阻断终审|
|decisions|每个源case_id恰有一条；decision为retain/exclude/review/not_assessable；basis_refs及review_record_ref非空；review/not_assessable另有missing_evidence、next_action、closure_condition|
|required_checks|每个预定name恰有一条；completed有evidence_ref；not_applicable有evidence_ref和reason。未完成/漏项阻断终审|
|integrity_declarations|fixed_exclusion_count、default_unreviewed_as_usable、group_source_only_decision都须经实际实现检查后明确为false。缺失、null、true均阻断|

每个样本至少有一个与声明范围相关的审查单元。单元可以表示一次逐人上下文审查；如粒度为具体题目，需保持该范围内预期题目完整，不能为了省事把需逐题判断的全部内容合为一个无明细单元。

局部unusable不会被自动升级为整份exclude；候选关闭也不意味着该样本必须剔除。多人模板组可以有不同最终处置，每个人都需要自己的记录。不能把关联渠道或同组成员身份当作全部成员的质量结论。

## 能阻断什么，不能证明什么

能阻断已登记清单中的重复、未知键、漏项、未审、缺少必需的依据引用与后续动作，以及显式声明仍在采用禁止做法的输入。没有任何固定剔除人数或剔除率门槛。

**覆盖清单必须正确。** 若上游把样本/题目/候选漏登或从筛后的结果倒造清单，本工具无法凭空知道遗漏。引用仅检查非空格式，未读取其文件内容；伪造引用、伪造阅读、错误题意或语义判断不会由本工具自动识别。三项实现声明是自述，不是代码审计器，不能声称它已自动发现任意脚本中的预先固定的剔除数量。实际脚本仍要审查，原文仍要复核。

## 验收方式

针对性测试位于`tests/test_delivery_gate.py`。测试覆盖流程失败场景与合法待核，输入不修改、输出不覆盖、超过12份剔除仍允许等。测试是合成结构测试，不含真实语义准确率。

```sh
python3 -B -m unittest discover -s tests -p 'test_delivery_gate.py'
```
