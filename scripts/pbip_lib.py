"""Small generator for Power BI Project (PBIP) files: a TMDL semantic model and a PBIR report.

Derived from the generator of the author's steel-industry study, whose output has been opened,
refreshed and rendered in Power BI Desktop 2.161. Schema versions match that tested output.
"""
import json
import re
import shutil
import uuid
from pathlib import Path

BASE = "https://developer.microsoft.com/json-schemas/fabric/"
NAVY, BLUE, ORANGE, AQUA, GREY, RED, GREEN = "#0f2744", "#257de0", "#f47230", "#00b894", "#5f6b7a", "#d64550", "#2e9e6a"
INK, PAGE_BG = "#37445a", "#f1f3f6"
M_TYPE = {"string": "type text", "int64": "Int64.Type", "double": "type number", "dateTime": "type date"}


def schema(part):
    return f"{BASE}{part}/schema.json"


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(content, str):
        content = json.dumps(content, indent=2, ensure_ascii=False)
    path.write_text(content.rstrip("\n") + "\n", encoding="utf-8", newline="\n")


def q(name):
    """Quote a TMDL object name when needed."""
    return f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) else name


def tag(*parts):
    """Stable lineage tag, so rebuilding does not churn the files."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "pbip/" + "/".join(parts)))


# ------------------------------------------------------------------ semantic model
class Table:
    def __init__(self, name, columns, m, hidden=False):
        """columns: list of dicts with name, type, and optional sort, fmt, hidden, summarize."""
        self.name, self.columns, self.m, self.hidden, self.measures = name, columns, m, hidden, []

    def measure(self, name, expr, fmt=None, folder=None, desc=None):
        self.measures.append((name, expr.strip("\n"), fmt, folder, desc))
        return self

    def tmdl(self):
        out = [f"table {q(self.name)}", f"\tlineageTag: {tag(self.name)}", ""]
        for name, expr, fmt, folder, desc in self.measures:
            if desc:
                out.append(f"\t/// {desc}")
            body = expr.splitlines()
            if len(body) == 1:
                out.append(f"\tmeasure {q(name)} = {body[0]}")
            else:
                out.append(f"\tmeasure {q(name)} =")
                out += ["\t\t\t" + b for b in body]
            if fmt:
                out.append(f"\t\tformatString: {fmt}")
            if folder:
                out.append(f"\t\tdisplayFolder: {folder}")
            out += [f"\t\tlineageTag: {tag(self.name, 'm', name)}", ""]
        for c in self.columns:
            out += [f"\tcolumn {q(c['name'])}", f"\t\tdataType: {c['type']}"]
            if c.get("fmt"):
                out.append(f"\t\tformatString: {c['fmt']}")
            if c.get("hidden") or self.hidden:
                out.append("\t\tisHidden")
            out.append(f"\t\tsummarizeBy: {c.get('summarize', 'none')}")
            out.append(f"\t\tsourceColumn: {c['name']}")
            if c.get("sort"):
                out.append(f"\t\tsortByColumn: {q(c['sort'])}")
            out += [f"\t\tlineageTag: {tag(self.name, 'c', c['name'])}", ""]
        out += [f"\tpartition {q(self.name)} = m", "\t\tmode: import", "\t\tsource ="]
        out += ["\t\t\t\t" + line for line in self.m.strip("\n").splitlines()]
        return "\n".join(out)


def csv_query(path_expr, columns, extra_steps=(), select=True):
    """Power Query that reads a CSV under ProjectRoot, keeps and types the listed columns."""
    types = ", ".join(f'{{"{c["name"]}", {M_TYPE[c["type"]]}}}' for c in columns if not c.get("derived"))
    names = ", ".join(f'"{c["name"]}"' for c in columns if not c.get("derived"))
    lines = ["let",
             f'    Source = Csv.Document(File.Contents(ProjectRoot & "{path_expr}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
             "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),"]
    prev = "Promoted"
    renames = ", ".join(f'{{"{c["src"]}", "{c["name"]}"}}' for c in columns if c.get("src"))
    if renames:
        lines.append(f"    Renamed = Table.RenameColumns({prev}, {{{renames}}}),")
        prev = "Renamed"
    if select:
        lines.append(f"    Selected = Table.SelectColumns({prev}, {{{names}}}),")
        prev = "Selected"
    lines.append(f'    Typed = Table.TransformColumnTypes({prev}, {{{types}}}, "en-US")' + ("," if extra_steps else ""))
    prev = "Typed"
    for i, step in enumerate(extra_steps):
        name, expr = step
        lines.append(f"    {name} = {expr.replace('{prev}', prev)}" + ("," if i < len(extra_steps) - 1 else ""))
        prev = name
    lines += ["in", f"    {prev}"]
    return "\n".join(lines)


def measure_table(name="KPI"):
    m = 'let\n    Source = #table(type table [Placeholder = text], {})\nin\n    Source'
    return Table(name, [{"name": "Placeholder", "type": "string", "hidden": True}], m)


def write_model(folder, db_name, tables, relationships, root_default):
    d = folder / "definition"
    for t in tables:
        put(d / "tables" / f"{t.name}.tmdl", t.tmdl())
    put(d / "database.tmdl", f"database {q(db_name)}\n\tcompatibilityLevel: 1567")
    put(d / "model.tmdl", "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
        "\tsourceQueryCulture: en-US\n\tdiscourageImplicitMeasures\n\n" + "\n".join(f"ref table {q(t.name)}" for t in tables))
    root = root_default.replace('"', '""')
    put(d / "expressions.tmdl",
        f'expression ProjectRoot = "{root}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag(db_name, 'ProjectRoot')}\n\n\tannotation PBI_ResultType = Text")
    rels = []
    for frm, to in relationships:
        ft, fc = frm.split("."); tt, tc = to.split(".")
        rels.append(f"relationship {tag(frm, to)}\n\tfromColumn: {q(ft)}.{q(fc)}\n\ttoColumn: {q(tt)}.{q(tc)}")
    put(d / "relationships.tmdl", "\n\n".join(rels))
    put(folder / "definition.pbism", {"$schema": schema("item/semanticModel/definitionProperties/1.0.0"),
                                      "version": "4.2", "settings": {}})


# ------------------------------------------------------------------ report
def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def text(s):
    return lit("'" + s.replace("'", "''") + "'")


def solid(color):
    return {"solid": {"color": text(color)}}


def field(entity, prop, kind):
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def col(entity, prop, display=None):
    p = {"field": field(entity, prop, "Column"), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def mea(entity, prop, display=None):
    p = {"field": field(entity, prop, "Measure"), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def in_filter(entity, prop, values, name):
    ref = {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}
    vals = [[{"Literal": {"Value": f"'{v}'" if isinstance(v, str) else f"{v}L"}}] for v in values]
    return {"name": name, "field": field(entity, prop, "Column"), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": entity, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [ref], "Values": vals}}}]}}


class Page:
    def __init__(self, name, display, width=1600, height=960):
        self.name, self.display, self.w, self.h, self.visuals = name, display, width, height, []

    def add(self, kind, x, y, w, h, body=None, title=None, fill="#ffffff", background=True, filters=None):
        name = f"{self.name}_{len(self.visuals):02d}"
        visual = {"visualType": kind, **(body or {})}
        cont = {"background": [{"properties": {"show": lit("true" if background else "false"),
                                               "color": solid(fill), "transparency": lit("0D")}}]}
        cont["title"] = ([{"properties": {"show": lit("true"), "text": text(title), "fontSize": lit("12D"),
                                          "fontColor": solid(NAVY), "bold": lit("true")}}]
                         if title else [{"properties": {"show": lit("false")}}])
        visual["visualContainerObjects"] = cont
        z = len(self.visuals)
        out = {"$schema": schema("item/report/definition/visualContainer/2.4.0"), "name": name,
               "position": {"x": x, "y": y, "z": z * 1000, "width": w, "height": h, "tabOrder": z * 1000},
               "visual": visual}
        if filters:
            out["filterConfig"] = {"filters": filters}
        self.visuals.append(out)
        return out

    # --- building blocks
    def textbox(self, x, y, w, h, runs, fill="#ffffff", background=True):
        paras = [{"textRuns": [{"value": t, "textStyle": {"fontSize": f"{size}pt", "color": color,
                                                          **({"fontWeight": "bold"} if bold else {})}}]}
                 for t, size, color, bold in runs]
        return self.add("textbox", x, y, w, h, {"objects": {"general": [{"properties": {"paragraphs": paras}}]}},
                        fill=fill, background=background)

    def header(self, title, subtitle):
        self.textbox(16, 12, self.w - 32, 64, [(title, 20, "#ffffff", True), (subtitle, 10, "#dbe4f0", False)], fill=NAVY)

    def card(self, x, y, w, h, measure, title, size=22, color=NAVY, filters=None):
        body = {"query": {"queryState": {"Values": {"projections": [measure]}}},
                "objects": {"labels": [{"properties": {"fontSize": lit(f"{size}D"), "color": solid(color),
                                                       "labelDisplayUnits": lit("1D")}}],
                            "categoryLabels": [{"properties": {"show": lit("false")}}]}}
        return self.add("card", x, y, w, h, body, title=title, filters=filters)

    def slicer(self, x, y, w, h, column, mode="Dropdown"):
        body = {"query": {"queryState": {"Values": {"projections": [{**column, "active": True}]}}},
                "objects": {"data": [{"properties": {"mode": text(mode)}}],
                            "header": [{"properties": {"show": lit("true"), "fontColor": solid(NAVY), "textSize": lit("10D")}}],
                            "items": [{"properties": {"textSize": lit("10D")}}]}}
        return self.add("slicer", x, y, w, h, body)

    def chart(self, kind, x, y, w, h, title, category, measures, colors, sort=None, labels=True,
              label_fmt=None, filters=None, legend=None, series=None):
        state = {"Category": {"projections": [{**category, "active": True}]},
                 "Y": {"projections": measures}}
        if series:
            state["Series"] = {"projections": [series]}
        query = {"queryState": state}
        by, direction = sort or (category["field"], "Ascending")
        query["sortDefinition"] = {"sort": [{"field": by, "direction": direction}]}
        if len(measures) == 1 and not series:
            points = [{"properties": {"fill": solid(colors[0])}}]
        else:
            points = [{"properties": {"fill": solid(c)}, "selector": {"metadata": m["queryRef"]}}
                      for m, c in zip(measures, colors)]
        size = {"fontSize": lit("10D")}
        objects = {"dataPoint": points, "categoryAxis": [{"properties": {**size, "showAxisTitle": lit("false")}}],
                   "valueAxis": [{"properties": {**size, "showAxisTitle": lit("false")}}],
                   "legend": [{"properties": {**size, "show": lit("true" if (legend if legend is not None else len(measures) > 1 or series) else "false")}}]}
        if labels:
            objects["labels"] = [{"properties": {"show": lit("true"), **size}}]
        return self.add(kind, x, y, w, h, {"query": query, "objects": objects}, title=title, filters=filters)

    def donut(self, x, y, w, h, title, category, measure, filters=None):
        body = {"query": {"queryState": {"Category": {"projections": [{**category, "active": True}]},
                                         "Y": {"projections": [measure]}}},
                "objects": {"legend": [{"properties": {"show": lit("true"), "position": text("Right"), "fontSize": lit("10D")}}],
                            "labels": [{"properties": {"labelStyle": text("Category, percent of total"), "fontSize": lit("9D")}}]}}
        return self.add("donutChart", x, y, w, h, body, title=title, filters=filters)

    def table(self, x, y, w, h, title, fields, sort=None, filters=None):
        query = {"queryState": {"Values": {"projections": fields}}}
        if sort:
            query["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}]}
        body = {"query": query,
                "objects": {"columnHeaders": [{"properties": {"fontColor": solid("#ffffff"), "backColor": solid(NAVY), "fontSize": lit("9D")}}],
                            "values": [{"properties": {"fontSize": lit("9D")}}],
                            "grid": [{"properties": {"rowPadding": lit("2D")}}],
                            "total": [{"properties": {"totals": lit("false")}}]}}
        return self.add("tableEx", x, y, w, h, body, title=title, filters=filters)


def write_report(folder, model_folder_name, pages):
    defs = folder / "definition"
    for p in pages:
        for v in p.visuals:
            put(defs / "pages" / p.name / "visuals" / v["name"] / "visual.json", v)
        put(defs / "pages" / p.name / "page.json",
            {"$schema": schema("item/report/definition/page/2.0.0"), "name": p.name, "displayName": p.display,
             "displayOption": "FitToPage", "height": p.h, "width": p.w,
             "objects": {"background": [{"properties": {"color": solid(PAGE_BG), "transparency": lit("0D")}}]}})
    put(defs / "pages" / "pages.json", {"$schema": schema("item/report/definition/pagesMetadata/1.0.0"),
                                        "pageOrder": [p.name for p in pages], "activePageName": pages[0].name})
    put(defs / "version.json", {"$schema": schema("item/report/definition/versionMetadata/1.0.0"), "version": "2.0.0"})
    put(defs / "report.json", {"$schema": schema("item/report/definition/report/3.0.0"), "themeCollection": {},
                               "objects": {"outspacePane": [{"properties": {"expanded": lit("false")}}]}})
    put(folder / "definition.pbir", {"$schema": schema("item/report/definitionProperties/2.0.0"), "version": "4.0",
                                     "datasetReference": {"byPath": {"path": f"../{model_folder_name}"}}})


def write_project(out, name, db_name, tables, relationships, pages, root_default):
    shutil.rmtree(out / f"{name}.SemanticModel", ignore_errors=True)
    shutil.rmtree(out / f"{name}.Report", ignore_errors=True)
    write_model(out / f"{name}.SemanticModel", db_name, tables, relationships, root_default)
    write_report(out / f"{name}.Report", f"{name}.SemanticModel", pages)
    put(out / f"{name}.pbip", {"$schema": schema("pbip/pbipProperties/1.0.0"), "version": "1.0",
                               "artifacts": [{"report": {"path": f"{name}.Report"}}],
                               "settings": {"enableAutoRecovery": True}})
    put(out / ".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")
