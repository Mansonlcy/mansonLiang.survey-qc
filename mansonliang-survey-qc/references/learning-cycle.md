# 怎样验证一次改进

## 初次安装或升级

用 [原版训练题](../assets/training-cases.json) 和[边界训练题](../assets/boundary-cases.json)分两轮盲练。先只给执行人题册与当期项目口径，逐案写 `case_id,decision,reason` 的 UTF-8 CSV；若用 JSON，可用记录数组或 `{"decisions":[...]}`。每份预测可取 retain、exclude、review、not_assessable。将实际提交另存并固定版本，再让不同角色打开相应答案册运行：

```bash
python3 scripts/review_cycle.py exercise exercise-decisions.csv assets/boundary-key.json exercise-report.json
```

输出自动核对逐人ID、整卷答案、分歧序号和输入摘要。再让研究员读双方理由，确认命中的原格、受损指标和可接受的反证。整卷答案相同但判断依据错误，应记为理由分歧。练习数据已经公开，成绩可用于回归；对真实新批的表现单独计量。

## 同批两版如何对照

1. 收到反馈前，按[准备与冻结说明](tools.md)保存同批的初版与复核版。保留相同名册及版本输入，附实际原表、项目配置和裁决日志。
2. 预先给名册每人指定一个互斥分组，例为“确有未完成证据”“已命中明确结构规则”“其余需语义审读”。若同时命中多类，记录排序；单项规则可另列多值，但不能将重叠组的人数直接相加。文件为 `case_id,stratum`，涵盖尚无反馈者；分组依据及指纹随初判保存。比较时不要按研究员结论倒推分组。
3. 收到最终反馈后准备 `case_id,reference_decision,source`。只有明确最终处置才进入指标。若名单只列部分人，继续列未获确认者。只有得到委托方确认后，才能为其余人填保留并记录依据。
4. 运行一次成对对照。在同一批改变规则后重跑，也可用此命令复盘，但需要在记录中注明“看过反馈后的回放”。

```bash
python3 scripts/review_cycle.py compare-waves frozen-initial.json frozen-final.json confirmed.csv report.json --strata strata.csv
```

结果含每组的分母、两版废卷召回与剔除精确率、仅有明确二元判断的准确率、预测覆盖和逐人变更。若某组没有参考，保留该组人数并将指标置空。若某类分母为零，相应比例为空。查 `transitions` 时，例如 reference=exclude、before=retain、after=exclude 是补回漏判；方向相反是新增漏判。review 与 not_assessable 各自保留。逐人列表保留仍有分歧及已纠正的分歧。

## 如何把反馈变成下一次实际行动

在自己的研究目录内复制 [案例记忆卡](../assets/case-memory.md)。为每个改变写清业务口径、原答定位、起作用的筛查或裁决步骤及一个限制其适用范围的反例。下一批启动时先读项目口径与最近一次已确认的记忆卡。多人独立反馈时保留各自的原始结论，记录最终裁决者。如果明确不需要调整通用规则，把这条经验留在本项目配置。对新版本的真实提升，用下一批提前冻结的预测和独立反馈检验。

## 将记忆交给新聊天

在使用者自己的项目内建立一个记忆目录，给项目取一个稳定的英文或数字短名。把目录、短名及“启动QC时先读有效记忆”的约定写入项目说明。助手可在授权范围内根据已取得的反馈保存记录。先从[合成记忆示例](../assets/lesson-example.json)复制一份到项目工作区，按实际证据填写。以下路径相对于当前研究项目，脚本路径替换为安装位置。

```bash
python3 .agents/skills/mansonliang-survey-qc/scripts/project_memory.py remember qc-memory lesson.json
python3 .agents/skills/mansonliang-survey-qc/scripts/project_memory.py recall qc-memory audio-demo
```

每轮开始运行 recall；按 scope 选择本批可用的经验。trial 作为待验证假设，adopted 用于有依据的适用口径。另一个项目使用不同短名。要收窄、撤回或更新经验，复制最新 lesson，将 revision 加一，把 recall 返回的摘要填入 previous_sha256，再修改状态、证据和下批验证动作。retired 从有效记录中移出，历史版本保留。一次反馈可以产生一条待检验经验；更新底层模型、跨团队共享数据均不属于这个本地流程。
