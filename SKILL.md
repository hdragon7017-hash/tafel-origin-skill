---
name: tafel-origin
description: 按本人的硕士论文样式生成可编辑的 Tafel Origin OPJU。用于从 CHI TXT 做 Tafel 拟合并导出双图，或把既有 Origin 工程中的一个或多个样品拆成实测图和拟合交点图。适用于此 Tafel 分析器和个人论文图样式。
---

# Tafel Origin 论文绘图

通过后台的 OriginPro 独立会话绘图。以 Tafel 分析器的 `templates/ThesisTafelStyle.json` 和 `templates/TafelOrigin.opju` 为样式和模板的唯一维护来源。用 `--analyzer-dir`、环境变量 `TAFEL_ANALYZER_DIR` 或本机配置 `%LOCALAPPDATA%/TafelOriginSkill/config.json` 的 `analyzer_dir` 指向现有分析器项目。在分析器项目内运行时也可自动识别。优先用该项目的 `.venv/Scripts/python.exe`，或有 `originpro`、NumPy、Pillow 和分析器依赖的 Python。原生 OPJU 需要本机可用的 Origin。

## 图和数据

- 每个样品有两个独立、可编辑的图页。实测页只画处理后的 Tafel 曲线。拟合页用浅灰连线和间隔显示的空心点叠加实际参与拟合的阴、阳极实测选区。以蓝色、赭色实线画拟合结果，以同色虚线外推至交点。全部选区数据写入 `FitObservations` 工作表。标出交点、腐蚀电位和腐蚀电流密度。
- 沿用论文配置的 Times New Roman 字重、字号、线宽和轴标题位置。拟合页的额外左侧留白用来容纳小数刻度。科学样式和数据计算以分析器中的现行实现为准。
- 在既有工程中按图页的真实数据绑定确认绘图列和单位。保留已有实测曲线的数据顺序和对数单位。优先查清原拟合区间、报告和图上手输标注的区别。历史注释仅用于对照。
- 优先采用可核实的原拟合区间。据原工程的处理后 `log10(|i|/(mA cm^-2))` 重新计算时，明确说明数值口径。原选区缺失时，可以对对应的 CHI TXT 自动建议区间，再以工程原绘图列拟合。区间来源写入工程结果表。没有可核实的选区或可用于推荐选区的匹配 TXT 时，让用户确认选区。
- 复制现有 OPJU，在副本的 **Tafel Split** 文件夹中添加每个样品的实测页和拟合页。保留原有页面和工作簿。重开检查图页、数据绑定、交点与结果表。保存到源工程旁或用户给出的目录。

## 执行

运行 [scripts/tafel_origin.py](scripts/tafel_origin.py)。参数帮助使用 `--help`，子命令参数使用 `txt --help` 或 `split --help`。

- `txt` 接收源 TXT、目标 OPJU 和电极面积。若同时传入两个 `--cathodic`、`--anodic` 区间就按给定区间拟合，否则沿用分析器的自动选区。
- `split` 接收源 OPJU、目标 OPJU 和一个 JSON 清单。清单用 `samples` 列表描述样品，条目含 `graph`（原图短名）、`id`（以英文开头的字母数字短名）、`label`（图例样品名）、`sheet`（例如 `[Book1]Sheet1`）、`x`、`y`（列短名）和 `range_source`（区间依据）。提供 `cathodic` 和 `anodic` 两个电位区间，或提供 `raw_txt` 让脚本在匹配的 TXT 中推荐区间。清单中的相对 TXT 路径以清单所在位置解析。可选字段 `area_cm2`、`area_basis`、`legacy_annotation` 用于结果溯源。用 `remove_objects` 列出确认属于旧拟合的绘图对象名，脚本按名称从新实测副本移除这些对象。
