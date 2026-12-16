"""Refresh Excel and Tableau result tables after scripts/reproduce.py."""
from pathlib import Path
import io,json,zipfile
import pandas as pd
from reproduce import analytical_tables,ROOT,OUT
from xlsx_patch import patch_workbook
from importlib.util import spec_from_file_location,module_from_spec
cars,ret,var,inv,state=analytical_tables()
raw=pd.read_csv(OUT/"price_model_raw.csv");log=pd.read_csv(OUT/"price_model_log_target.csv")
spec=spec_from_file_location("forecast",ROOT/"notebooks/used_car_forecast.py");f=module_from_spec(spec);spec.loader.exec_module(f)
history=[];future=[];evaluation=[]
for brand,fuel in f.SEGMENTS:
    s=f.median_by_age(cars,brand,fuel);alpha,level=f.ses_fit(s.to_numpy(float))
    for age,price in s.items():history.append([brand,fuel,age,price,"observed"])
    for age in [int(s.index.max())+1,int(s.index.max())+2]:future.append([brand,fuel,age,level,"Simple Exponential Smoothing"])
    e=f.evaluate(s);evaluation.append([brand,fuel,int(s.index[-3]),int(s.index[-1]),"3-point moving average (rolling)",*e["ma_rolling"],"Simple Exponential Smoothing",*e["ses_fixed"],(1-e["ses_fixed"][0]/e["ma_rolling"][0])*100,(1-e["ses_fixed"][1]/e["ma_rolling"][1])*100])
best=inv.nlargest(1,"attractiveness_score").iloc[0];st=state.iloc[0];level=f.ses_fit(f.median_by_age(cars,"Toyota","Diesel").to_numpy(float))[1]
kpis=pd.DataFrame([["Listings",len(cars)],["Mean listing price (INR)",cars.selling_price.mean()],["Median listing price (INR)",cars.selling_price.median()],["Top inventory segment",f"{best.brand} {best.age_band} {best.fuel_type}"],["Top inventory score",best.attractiveness_score],["Top expansion state",st.state],["Top expansion score",st["Expansion Opportunity Score"]],["Eligible inventory segments",len(inv)]],columns=["KPI","Value"])
tables={"Inventory Matrix":inv,"Retention Analysis":ret,"State Opportunity":state,"Price Model Raw":raw,"Price Model Log":log,"Dashboard KPIs":kpis,"Forecast History":pd.DataFrame(history,columns=["brand","fuel_type","vehicle_age","actual_median_price","series"]),"Forecast Results":pd.DataFrame(future,columns=["brand","fuel_type","forecast_vehicle_age","forecast_price","method"]),"Forecast Evaluation":pd.DataFrame(evaluation,columns=["brand","fuel_type","holdout_start_age","holdout_end_age","baseline","baseline_mae","baseline_rmse","method","ses_mae","ses_rmse","mae_improvement_pct","rmse_improvement_pct"])}
updates={"Power BI Dashboard Preview":{"A1":"Used-Car Market Intelligence — Excel analytical preview","A6":"Static Excel analysis and Python exports; no editable Power BI report is shipped.","D24":level,"D25":level,"G25":level,"G26":level},"Methodology":{"B6":"Simple exponential smoothing; existing standalone grid-fit implementation","B7":"Three-age holdout; rolling 3-point baseline and fixed SES predictions"}}
record=patch_workbook(ROOT/"powerbi/Used_Car_Market_Intelligence_POWERBI.xlsx",tables,updates)
# Keep the native Tableau workbook intact; update only its model-result CSV.
p=ROOT/"tableau/Used_Car_Market_Intelligence_Tableau_Project.twbx"
if p.exists():  # Optional private package; never required or published.
    models=pd.concat([raw.assign(target_type="raw target"),log.assign(target_type="log1p target")],ignore_index=True)
    with zipfile.ZipFile(p) as z:infos=z.infolist();data={i.filename:z.read(i.filename) for i in infos}
    name="Data/Data/pricing_models_tableau.csv";original=pd.read_csv(io.BytesIO(data[name]));models=models[original.columns]
    temp=p.with_suffix(".updated.twbx")
    with zipfile.ZipFile(temp,"w") as z:
        for info in infos:z.writestr(info,models.to_csv(index=False).encode() if info.filename==name else data[info.filename])
    temp.replace(p)
    with zipfile.ZipFile(p) as z:assert all(z.read(n)==v for n,v in data.items() if n!=name)
    record["tableau_changed_member"]=name
else:
    record["tableau_package_update"]="not present; public native definition and aggregate references retained"
(OUT/"artifact_verification.json").write_text(json.dumps(record,indent=2))
print(json.dumps(record,indent=2))
