# Tafel Origin 论文绘图

Codex 技能 `$tafel-origin` 用于生成可编辑的 Origin 工程。它能从 CHI TXT 导出实测和拟合双图，也能在既有 OPJU 的副本中给多个样品分别添加这两张图。拟合页叠加参与回归的实测区间，并把完整的选区数据保存在 `FitObservations` 工作表。

把本仓库放在项目的 `.agents/skills/tafel-origin`，或放在用户技能目录中供多个项目调用。工作流程和命令参数见 [SKILL.md](SKILL.md)。

运行需要 Windows、OriginPro 和兼容的 Tafel 分析器项目。该项目应包含 `tafel_analyzer.py`、`tafel_origin_export.py`、`templates/ThesisTafelStyle.json` 和 `templates/TafelOrigin.opju`。用 `--analyzer-dir` 指向这个项目，或使用 `TAFEL_ANALYZER_DIR` 环境变量。
