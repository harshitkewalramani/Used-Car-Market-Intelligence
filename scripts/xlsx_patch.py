"""Update only specified XLSX XML entries, preserving all other archive members."""
from pathlib import Path
import math, re, zipfile
from datetime import datetime,date
from openpyxl.utils.datetime import to_excel
import xml.etree.ElementTree as ET
import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter,range_boundaries,column_index_from_string
S="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
C="http://schemas.openxmlformats.org/drawingml/2006/chart"
ET.register_namespace("",S)
def value_cell(ref,value,style=None):
    node=ET.Element("{%s}c"%S,{"r":ref})
    if style is not None:node.set("s",style)
    if value is None or (not isinstance(value,str) and pd.isna(value)):return node
    if isinstance(value,bool):
        node.set("t","b");ET.SubElement(node,"{%s}v"%S).text=str(int(value))
    elif isinstance(value,(datetime,date,pd.Timestamp)):
        ET.SubElement(node,"{%s}v"%S).text=str(to_excel(value))
    elif isinstance(value,str):
        node.set("t","inlineStr");ET.SubElement(ET.SubElement(node,"{%s}is"%S),"{%s}t"%S).text=value
    else:ET.SubElement(node,"{%s}v"%S).text=str(value)
    return node
def patch_workbook(path,tables,cell_updates):
    with zipfile.ZipFile(path) as z:original={i.filename:z.read(i.filename) for i in z.infolist()};infos=z.infolist()
    wb=load_workbook(path)
    changed={}
    for idx,sheet in enumerate(wb.worksheets,1):
        if sheet.title not in tables and sheet.title not in cell_updates:continue
        name=f"xl/worksheets/sheet{idx}.xml"
        tree=ET.fromstring(original[name]);data=tree.find("{%s}sheetData"%S)
        if sheet.title in tables:
            frame=tables[sheet.title]
            old_styles={c.get("r"):c.get("s") for c in data.iter("{%s}c"%S)}
            data.clear()
            for rowno,row in enumerate([list(frame.columns)]+frame.values.tolist(),1):
                rr=ET.SubElement(data,"{%s}row"%S,{"r":str(rowno)})
                for colno,val in enumerate(row,1):
                    ref=f"{get_column_letter(colno)}{rowno}"
                    style=old_styles.get(ref,old_styles.get(f"{get_column_letter(colno)}{1 if rowno==1 else 2}"))
                    rr.append(value_cell(ref,val,style))
            dim=tree.find("{%s}dimension"%S)
            if dim is not None:dim.set("ref",f"A1:{get_column_letter(len(frame.columns))}{len(frame)+1}")
        for ref,val in cell_updates.get(sheet.title,{}).items():
            rowno=int(re.search(r"\d+",ref).group())
            rr=next((r for r in data if int(r.get("r"))==rowno),None)
            if rr is None:rr=ET.SubElement(data,"{%s}row"%S,{"r":str(rowno)})
            old=next((c for c in rr if c.get("r")==ref),None)
            style=old.get("s") if old is not None else None
            if old is not None:rr.remove(old)
            rr.append(value_cell(ref,val,style))
        for row in data:
            row[:]=sorted(row,key=lambda c:column_index_from_string(re.match(r"[A-Z]+",c.get("r")).group()))
        changed[name]=ET.tostring(tree,encoding="utf-8",xml_declaration=True)
    temp=path.with_suffix(".updated.xlsx")
    with zipfile.ZipFile(temp,"w") as z:
        for info in infos:z.writestr(info,changed.get(info.filename,original[info.filename]))
    # Refresh native chart caches from actual worksheet values while retaining chart definitions.
    wb2=load_workbook(temp,data_only=True)
    for name,content in original.items():
        if "/charts/" not in name or not name.endswith(".xml"):continue
        chart=ET.fromstring(content);dirty=False
        for ref in chart.findall(".//{%s}numRef"%C)+chart.findall(".//{%s}strRef"%C):
            formula=ref.find("{%s}f"%C)
            if formula is None or "!" not in formula.text:continue
            sh,rng=formula.text.rsplit("!",1);sh=sh.strip("'").replace("''","'")
            if sh not in wb2.sheetnames:continue
            try:a,b,c,d=range_boundaries(rng)
            except ValueError:continue
            vals=[wb2[sh].cell(rr,cc).value for rr in range(b,d+1) for cc in range(a,c+1)]
            cache_tag="numCache" if ref.tag.endswith("numRef") else "strCache"
            old=ref.find("{%s}%s"%(C,cache_tag))
            if old is not None:ref.remove(old)
            cache=ET.SubElement(ref,"{%s}%s"%(C,cache_tag))
            ET.SubElement(cache,"{%s}ptCount"%C,{"val":str(len(vals))})
            for i,val in enumerate(vals):
                if val is None:continue
                pt=ET.SubElement(cache,"{%s}pt"%C,{"idx":str(i)})
                ET.SubElement(pt,"{%s}v"%C).text=str(val)
            dirty=True
        if dirty:changed[name]=ET.tostring(chart,encoding="utf-8",xml_declaration=True)
    with zipfile.ZipFile(temp,"w") as z:
        for info in infos:z.writestr(info,changed.get(info.filename,original[info.filename]))
    temp.replace(path)
    with zipfile.ZipFile(path) as z:
        assert all(z.read(n)==b for n,b in original.items() if n not in changed)
        assert z.testzip() is None
    return {"changed_archive_members":list(changed),"unchanged_archive_members":len(original)-len(changed)}
