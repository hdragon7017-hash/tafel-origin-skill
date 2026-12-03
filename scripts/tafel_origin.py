"""Use the Tafel analyzer's native Origin template for TXT and legacy OPJU inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from PIL import Image


ANALYZER_FILES = (
    "tafel_analyzer.py",
    "tafel_origin_export.py",
    "templates/ThesisTafelStyle.json",
    "templates/TafelOrigin.opju",
)


def find_analyzer(explicit: Path | None) -> Path:
    local_data = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    local_config = local_data / "TafelOriginSkill" / "config.json"
    configured = explicit or os.environ.get("TAFEL_ANALYZER_DIR")
    if not configured and local_config.is_file():
        configured = json.loads(local_config.read_text(encoding="utf-8-sig")).get("analyzer_dir")
    current = Path.cwd()
    candidates = (Path(configured).expanduser(),) if configured else (current, *current.parents)
    for candidate in candidates:
        if all((candidate / file).is_file() for file in ANALYZER_FILES):
            return candidate.resolve()
    raise ValueError("Set --analyzer-dir or TAFEL_ANALYZER_DIR to a Tafel analyzer checkout with the Origin template and thesis style.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analyzer-dir", type=Path, help="Path to a compatible Tafel analyzer checkout")
    commands = parser.add_subparsers(dest="mode", required=True)
    txt = commands.add_parser("txt", help="Fit an instrument TXT and write an OPJU and dual-panel preview")
    txt.add_argument("source", type=Path)
    txt.add_argument("output", type=Path)
    txt.add_argument("--area", type=float, required=True, help="Electrode area in cm²")
    txt.add_argument("--sample")
    txt.add_argument("--cathodic", nargs=2, type=float)
    txt.add_argument("--anodic", nargs=2, type=float)
    split = commands.add_parser("split", help="Append named measured/fit graph pairs to a copy of an OPJU")
    split.add_argument("source", type=Path)
    split.add_argument("output", type=Path)
    split.add_argument("manifest", type=Path)
    split.add_argument("--preview-dir", type=Path, help="Optional directory for native review PNGs")
    return parser.parse_args()


def fit_curve(analyzer, options, path, potential, log_j):
    cathodic, anodic = options.get("cathodic"), options.get("anodic")
    if cathodic is None and anodic is None:
        raw = analyzer.load_chi_file((path.parent / options["raw_txt"]).resolve())
        if not np.all(np.isin(np.round(potential, 8), np.round(raw.potentials_v, 8))):
            raise ValueError(f"{options['graph']}: raw TXT potentials do not match the plotted dataset.")
        cathodic, anodic = analyzer.automatic_tafel_ranges(raw, options.get("area_cm2", 1.0))
    if cathodic is None or anodic is None:
        raise ValueError("Provide both fitted voltage windows, or give the matching raw TXT.")
    cathode = analyzer._fit_branch("Cathodic", potential, log_j, cathodic, -1)
    anode = analyzer._fit_branch("Anodic", potential, log_j, anodic, 1)
    if cathode.potential_high_v >= anode.potential_low_v:
        raise ValueError("Cathodic and anodic voltage windows overlap or are reversed.")
    crossing = (anode.intercept - cathode.intercept) / (cathode.slope - anode.slope)
    log_intersection = cathode.slope * crossing + cathode.intercept
    density = 10 ** log_intersection
    if not math.isfinite(crossing) or not math.isfinite(density) or density <= 0:
        raise ValueError("The corrosion intersection is outside finite numeric range.")
    return analyzer.TafelResult(cathode, anode, crossing, log_intersection, density, log_j)


def measured_copy(op, exporter, graph, options, folder, style):
    graph.activate()
    copied = graph.duplicate()
    if copied.name == graph.name:
        raise RuntimeError(f"Could not duplicate {graph.name}.")
    copied.name = options["id"] + "Measured"
    copied.lname = options["label"] + " - Measured Tafel"
    op.pe.move(copied.name, folder)
    copied.activate()
    layer = copied[0]
    for index in range(len(layer.plot_list()) - 1, 0, -1):
        layer.remove_plot(index)
    for name in options.get("remove_objects", []):
        label = layer.label(name)
        if label is not None:
            label.remove()
    legend = layer.label("Legend")
    if legend is not None:
        special_chars = str.maketrans({"\\": "＼", "(": "（", ")": "）", "%": "％", "$": "＄"})
        name = options["label"].translate(special_chars)
        legend.text = r"\l(1)" + exporter._weighted(" " + name, style["text"]["legend_and_annotation"]["bold"])
        legend.set_float("fsize", style["text"]["legend_and_annotation"]["size_pt"])
    exporter._apply_thesis_style(layer, style, measured=True)
    offset = style["layout"]["origin_y_title_offset_percent_of_reference_plot_width"]
    layer.lt_exec(f"page.ytitle={offset};")
    return copied.name


def add_fit(op, exporter, graph_template, options, potential, result, style):
    data = op.new_sheet("w", lname=options["label"] + " - Tafel fit data")
    data.get_book().name = options["id"] + "FitData"
    data.name = "Segments"
    data.cols = 10
    fit_x, fit_y = [result.equilibrium_potential_v], [result.log_j0]
    for start, label, branch in ((0, "Cathodic", result.cathodic), (2, "Anodic", result.anodic)):
        x, y, extra_x, extra_y = exporter._fit_segments(branch, result.equilibrium_potential_v)
        fit_x.extend(x)
        fit_y.extend(y)
        data.from_list(start, x, label + " fit potential", "V", axis="X")
        data.from_list(start + 1, y, label + " fitted log current density", axis="Y")
        data.from_list(start + 4, extra_x or [math.nan, math.nan], label + " extrapolation potential", "V", axis="X")
        data.from_list(start + 5, extra_y or [math.nan, math.nan], label + " extrapolated log current density", axis="Y")
    data.from_list(8, [result.equilibrium_potential_v], "Intersection potential", "V", axis="X")
    data.from_list(9, [result.log_j0], "Intersection log current density", axis="Y")

    summary = data.get_book().add_sheet("Results")
    label = options.get("raw_txt", options["graph"])
    provenance = SimpleNamespace(potentials_v=potential, source_name=Path(label).name)
    exporter._write_results(summary, provenance, result, options.get("area_cm2", "--"))
    extra_fields = [
        ("Measured plot source", f"{options['sheet']}!{options['x']}, {options['y']}"),
        ("Fit basis", "Original plotted log current density (mA/cm^2)"),
        ("Fit range source", options["range_source"]),
    ]
    if "area_basis" in options:
        extra_fields.append(("Electrode area basis", options["area_basis"]))
    if "legacy_annotation" in options:
        extra_fields.append(("Legacy graph annotation (for comparison)", options["legacy_annotation"]))
    keys, values = zip(*extra_fields)
    summary.from_list(0, list(keys), start=18)
    summary.from_list(1, list(values), start=18)

    graph = op.new_graph(lname=options["label"] + " - Tafel Fit", template=str(graph_template))
    graph.name = options["id"] + "Fit"
    graph.activate()
    layer = graph[0]
    for index, column, color in ((1, 4, "#355F7B"), (2, 6, "#A25333"),
                                (3, 0, "#355F7B"), (4, 2, "#A25333")):
        plot = layer.add_plot(data, colx=column, coly=column + 1, type="l")
        plot.color = color
        layer.lt_exec(f"range fitSegment = !{index}; set fitSegment -l 1; set fitSegment -d {int(index < 3)};")
    point = layer.add_plot(data, colx=8, coly=9, type="s")
    point.color = "#303234"
    point.symbol_kind = 2
    point.symbol_interior = 1
    point.symbol_size = 7
    if layer.label("Legend") is not None:
        layer.label("Legend").remove()
    exporter._apply_thesis_style(layer, style, measured=False)
    observations = exporter._fit_observations(potential, result)
    observed_y = [value for _, _, y in observations for value in (float(y.min()), float(y.max()))]
    exporter._prepare_fit(layer, result, fit_x, fit_y + observed_y, style)
    exporter._add_fit_observations(layer, data.get_book(), observations, style)
    layout = style["layout"]
    width = layout["plot_frame_percent_of_page"]["width"]
    offset = layout["origin_y_title_offset_percent_of_reference_plot_width"]
    extra = layout["fit_tick_gutter_percent_of_page"]
    layer.lt_exec(f"page.ytitle={(width * offset + 100 * extra) / (width - extra)};")
    return graph.name, data.get_book().name


def numeric_column(sheet, column):
    return np.array([math.nan if value in (None, "") else float(value) for value in sheet.to_list(column)])


def split_project(args, analyzer, exporter):
    import originpro as op

    if not op.oext:
        raise RuntimeError("Launch this script from a separate Python process using OriginExt.")
    source, output = args.source.resolve(), args.output.resolve()
    if source.suffix.lower() != ".opju" or output.suffix.lower() != ".opju" or output.exists():
        raise ValueError("Use an existing source OPJU and a new output OPJU path.")
    samples = json.loads(args.manifest.read_text(encoding="utf-8-sig"))["samples"]
    if not samples:
        raise ValueError("Specify at least one sample.")
    ids = [item["id"] for item in samples]
    if not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,14}", name) for name in ids) or len(set(ids)) != len(ids):
        raise ValueError("Each sample ID must be distinct and start with an English letter.")
    style = json.loads(exporter._THESIS_STYLE.read_text(encoding="utf-8-sig"))
    original_hash = hashlib.sha256(source.read_bytes()).digest()
    artifacts = []
    with TemporaryDirectory(prefix=".tafel-split-", dir=output.parent) as directory:
        directory = Path(directory)
        graph_template = directory / "TafelFit.otpu"
        local = directory / "input.opju"
        staged = directory / output.name
        copyfile(source, local)
        try:
            op.set_show(False)
            if not op.open(str(exporter._TEMPLATE), readonly=True):
                raise RuntimeError("Could not open the analyzer template.")
            op.lt_exec(f'save -t TafelFit "{graph_template}";')
            if not graph_template.is_file() or not op.open(str(local), readonly=True):
                raise RuntimeError("Could not create the graph template or open the copied project.")

            originals = {graph.name: len(graph[0].plot_list()) for graph in op.pages("g")}
            for sample in samples:
                if sample["graph"] not in originals:
                    raise ValueError(f"Graph {sample['graph']} was not found in the project.")
                if any(sample["id"] + suffix in originals for suffix in ("Measured", "Fit")):
                    raise ValueError(f"Existing graph name conflicts with the proposed pair for {sample['id']}.")

            op.pe.cd(op.pe.root_folder().path)
            folder = op.pe.mkdir("Tafel Split", chk=True)
            if not folder:
                raise RuntimeError("Could not create the Tafel Split project folder.")
            for sample in samples:
                old = op.find_graph(sample["graph"])
                worksheet = op.find_sheet("w", sample["sheet"])
                potential = numeric_column(worksheet, sample["x"])
                log_j = numeric_column(worksheet, sample["y"])
                shared = min(len(potential), len(log_j))
                good = np.isfinite(potential[:shared]) & np.isfinite(log_j[:shared])
                potential, log_j = potential[:shared][good], log_j[:shared][good]
                result = fit_curve(analyzer, sample, args.manifest, potential, log_j)
                measured = measured_copy(op, exporter, old, sample, folder, style)
                op.pe.cd(folder)
                fitted, book = add_fit(op, exporter, graph_template, sample, potential, result, style)
                artifacts.append((sample, measured, fitted, book, len(potential), result))

            op.pe.cd(folder)
            op.find_graph(artifacts[0][1]).activate()
            if not op.save(str(staged)) or not op.open(str(staged), readonly=True):
                raise RuntimeError("Could not save and reopen the output project.")
            for name, count in originals.items():
                assert len(op.find_graph(name)[0].plot_list()) == count, name
            for sample, measured, fitted, book, count, result in artifacts:
                for name, expected in ((measured, 1), (fitted, 7)):
                    assert len(op.find_graph(name)[0].plot_list()) == expected, name
                summary = op.find_sheet("w", f"[{book}]Results")
                saved = dict(zip(summary.to_list(0), summary.to_list(1)))
                assert math.isclose(saved["Corrosion current density"], result.j0_ma_cm2, rel_tol=1e-12)
                print(f"{sample['label']}: {count} points; E_corr={result.equilibrium_potential_v:.9g} V; "
                      f"i_corr={result.j0_ma_cm2:.9g} mA/cm²; {sample['range_source']}")
                if args.preview_dir is not None:
                    args.preview_dir.mkdir(parents=True, exist_ok=True)
                    for name in (measured, fitted):
                        png = args.preview_dir / (name + ".png")
                        if not op.find_graph(name).save_fig(str(png), width=1100):
                            raise RuntimeError(f"Could not render {name}.")
                        with Image.open(png) as image:
                            rgba = image.convert("RGBA")
                        white = Image.new("RGB", rgba.size, "white")
                        white.paste(rgba, mask=rgba.getchannel("A"))
                        white.save(png)
        finally:
            op.exit()
        if hashlib.sha256(source.read_bytes()).digest() != original_hash:
            raise RuntimeError("The source project changed while the copied project was being prepared.")
        staged.rename(output)
    print(output)


def main():
    args = cli()
    sys.path.insert(0, str(find_analyzer(args.analyzer_dir)))
    import tafel_analyzer as analyzer
    import tafel_origin_export as exporter

    if not callable(getattr(exporter, "_add_fit_observations", None)):
        raise RuntimeError("Use the Tafel analyzer version that supports measured fit observations.")

    if args.mode == "split":
        split_project(args, analyzer, exporter)
        return
    data = analyzer.load_chi_file(args.source)
    if (args.cathodic is None) != (args.anodic is None):
        raise ValueError("Supply both fitted voltage intervals.")
    ranges = (args.cathodic, args.anodic) if args.cathodic is not None else analyzer.automatic_tafel_ranges(data, args.area)
    result = analyzer.analyse_tafel(data, args.area, *ranges)
    for path in exporter.export_origin_project(args.output, data, result, area_cm2=args.area, sample_name=args.sample):
        print(path)


if __name__ == "__main__":
    main()
