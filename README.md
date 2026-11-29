# mansonLiang.survey-qc

供消费者研究员使用的问卷质控 Skill。从一份访谈原答、一个量表分数，到当天是否要删掉整份问卷，都能回到同一人的题目和证据。内含跨样本相似筛查、多语原文复核、日批交付、研究员反馈对照，以及24个原创合成案例的题册与参考解答。

## 安装

从[私有仓库发布页](https://github.com/Mansonlcy/mansonLiang.survey-qc/releases/tag/v1.0.0)下载 `mansonLiang.survey-qc-v1.0.0.zip`，解压后将整个 `mansonliang-survey-qc` 文件夹放进当前 Codex 项目的 `.agents/skills/` 下。最终路径应为 `.agents/skills/mansonliang-survey-qc/SKILL.md`。重新打开项目聊天。包名和界面名保留作者拼写，技术调用名采用小写与连字符。

## 第一次使用

把待审数据、对应版本问卷及交付模板交给助手。滚动项目另附上期确认名单，并指明本次允许读哪些表。可直接输入：

> 请使用 $mansonliang-survey-qc 审查本期新增和发生变化的问卷。优先复核拟保留者的漏判风险，按模板标色问题原格，废卷原因各写一句。

收到研究员反馈后可输入：

> 按序号对照反馈前的提交，核对本期分母，逐人复盘漏判和误剔，把有原文和反例支持的新经验存入本项目。

想先练手，可请助手只读 `assets/training-cases.json`，逐例给出题格判断、整卷结论和理由，保存后再打开 `assets/training-key.json`。核心判断手册可直接阅读。本地命令行工具用 Python 3.9+，在 Skill 目录执行 `python3 -B scripts/selftest.py` 可运行合成数据自检。Excel辅助和可选本地多语言模型的依赖见配套文档。[技能入口](mansonliang-survey-qc/SKILL.md) · [工具说明](mansonliang-survey-qc/references/tools.md) · [Excel 取数与标色](mansonliang-survey-qc/references/workbook.md) · [训练与校准](mansonliang-survey-qc/references/calibration.md)

## 使用边界

包内练习全部虚构，附带的是研究方法与判定边界。实际表现取决于题本、原文、模板、使用的模型以及各团队确认的裁决。跨项目用独立新批次计算准确率与废卷召回。团队自己的案例、训练记录和客户材料保存在各自项目，Skill 版本更新时可继续沿用。
