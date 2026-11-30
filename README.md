# mansonLiang.survey-qc

供消费者研究员使用的问卷质控 Skill。从一份访谈原答、一个量表分数，到当天是否要删掉整份问卷，都能回到同一人的题目和证据。内含跨样本相似筛查、多语原文复核、日批交付、研究员反馈对照，以及基础与边界两套合成训练题册。

## 安装

从[公开发布页](https://github.com/Mansonlcy/mansonLiang.survey-qc/releases/tag/v1.1.0)下载 `mansonLiang.survey-qc-v1.1.0.zip`，解压后将整个 `mansonliang-survey-qc` 文件夹放进当前 Codex 项目的 `.agents/skills/` 下。最终路径应为 `.agents/skills/mansonliang-survey-qc/SKILL.md`。重新打开项目聊天。包名和界面名保留作者拼写，技术调用名采用小写与连字符。

## v1.1 新增

- [经验覆盖表](mansonliang-survey-qc/references/experience-coverage.md)为39项研究经验列出适用条件、容易误剔的反例、训练入口和可执行检查。
- [跨题与矩阵核对](mansonliang-survey-qc/references/cross-checks.md)从本版题本建立映射，找出需要对读的同品牌订阅、AI工具使用、认知漏采和访谈完成状态。矩阵检查可配置品牌数、全同或部分重复阈值，区分未展示、合法同选与真实疑点。
- [分模块工作簿](mansonliang-survey-qc/references/module-workbook.md)给每个问题保留原格，交付时可按模块核对哪些废卷实际命中。
- [反馈对照与本地记忆](mansonliang-survey-qc/references/learning-cycle.md)支持对照同批两版的错判、分层计算，以及新聊天读取项目已确认的经验。
- [边界盲练](mansonliang-survey-qc/assets/boundary-cases.json)新增38例，与首版24例合计62例。先保存独立结论，再对照参考答案。

## 第一次使用

把待审数据、对应版本问卷及交付模板交给助手。滚动项目另附上期确认名单，并指明本次允许读哪些表。可直接输入：

> 请使用 $mansonliang-survey-qc 审查本期新增和发生变化的问卷。优先复核拟保留者的漏判风险，按模板标色问题原格，废卷原因各写一句。

收到研究员反馈后可输入：

> 按序号对照反馈前的提交，核对本期分母，逐人复盘漏判和误剔，把有原文和反例支持的新经验存入本项目。

想先练手，可请助手只读 `assets/training-cases.json`，逐例给出题格判断、整卷结论和理由，保存后再打开 `assets/training-key.json`。核心判断手册可直接阅读。本地命令行工具用 Python 3.9+，在 Skill 目录执行 `python3 -B scripts/selftest.py` 可运行合成数据自检。Excel辅助和可选本地多语言模型的依赖见配套文档。[技能入口](mansonliang-survey-qc/SKILL.md) · [工具说明](mansonliang-survey-qc/references/tools.md) · [Excel 取数与标色](mansonliang-survey-qc/references/workbook.md) · [训练与校准](mansonliang-survey-qc/references/calibration.md)

## 使用边界

包内练习全部虚构，附带的是研究方法与判定边界。实际表现取决于题本、原文、模板、使用的模型以及各团队确认的裁决。跨项目用独立新批次计算准确率与废卷召回。团队自己的案例、训练记录和客户材料保存在各自项目，Skill 版本更新时可继续沿用。
