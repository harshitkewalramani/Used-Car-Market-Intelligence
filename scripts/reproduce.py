"""Reproduce the published used-car analysis from the two checked-in CSVs.

Run from any directory: python scripts/reproduce.py
Outputs and verification records are regenerated; source data is never changed.
"""
from pathlib import Path
import hashlib, json, platform, zipfile
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs/reproduced"
AGE = ["0-2 years","3-5 years","6-8 years","9-12 years","13+ years"]

def score(x):
    """Clip at the 5th/95th percentiles and scale to 0–100."""
    lo, hi = x.quantile([.05,.95])
    return (x.clip(lo,hi)-lo)/(hi-lo)*100

def analytical_tables():
    cars = pd.read_csv(ROOT/"data/cardekho_cleaned_for_project.csv")
    vahan = pd.read_csv(ROOT/"data/vahan_snapshot_with_brand_match.csv")
    cohorts = cars.groupby(["brand","age_band"]).selling_price.agg(n="size",median="median")
    rows=[]
    for brand in sorted(cars.brand.unique()):
        for younger,older in zip(AGE,AGE[1:]):
            if (brand,younger) not in cohorts.index or (brand,older) not in cohorts.index: continue
            a,b=cohorts.loc[(brand,younger)],cohorts.loc[(brand,older)]
            if min(a["n"],b["n"])>=50:
                rows.append([brand,younger,older,int(a["n"]),int(b["n"]),a["median"],b["median"],b["median"]/a["median"]])
    retention=pd.DataFrame(rows,columns=["brand","younger_age_band","older_age_band","younger_n","older_n","younger_median","older_median","Observed Price Retention Proxy"])
    grouped=cars.groupby(["brand","age_band","fuel_type"]).selling_price
    variance=grouped.agg(listings="size",mean_price="mean",std_dev="std",median_price="median").reset_index()
    variance["q1"]=grouped.quantile(.25).to_numpy()
    variance["q3"]=grouped.quantile(.75).to_numpy()
    variance["iqr"]=variance.q3-variance.q1
    variance["cv"]=variance.std_dev/variance.mean_price
    variance=variance[variance.listings>=30].copy()
    variance["pricing_risk"]=np.where(variance.cv>=variance.cv.quantile(.75),"High","Standard")
    variance=variance.merge(retention[["brand","older_age_band","Observed Price Retention Proxy"]],left_on=["brand","age_band"],right_on=["brand","older_age_band"],how="left").drop(columns="older_age_band").rename(columns={"Observed Price Retention Proxy":"retention_proxy"})
    inventory=variance.dropna(subset=["retention_proxy"]).copy()
    inventory["retention_score"]=score(inventory.retention_proxy)
    inventory["price_score"]=score(inventory.median_price)
    inventory["volume_score"]=score(np.log1p(inventory.listings))
    inventory["stability_score"]=100-score(inventory.cv)
    inventory["attractiveness_score"]=.35*inventory.retention_score+.30*inventory.price_score+.20*inventory.volume_score+.15*inventory.stability_score
    inventory["priority"]=np.select([inventory.attractiveness_score>70,inventory.attractiveness_score>=40],["Green","Yellow"],default="Red")
    brands=cars.groupby("brand").selling_price.median()
    matched=vahan[vahan.car_brand_match.isin(brands.index)].copy()
    matched["weighted_price"]=matched["count"]*matched.car_brand_match.map(brands)
    state=vahan.groupby("state")["count"].sum().rename("vahan_registration_count").to_frame()
    state["registration_share_pct"]=state.vahan_registration_count/state.vahan_registration_count.sum()*100
    state["matched_car_registration_count"]=matched.groupby("state")["count"].sum()
    state["pricing_attractiveness_proxy"]=matched.groupby("state").weighted_price.sum()/state.matched_car_registration_count
    state["car_registration_coverage_pct"]=state.matched_car_registration_count/state.vahan_registration_count*100
    for c in ["matched_car_registration_count","pricing_attractiveness_proxy"]:state[c+"_score"]=score(state[c])
    state["YoY_growth_pct"]=np.nan
    state["YoY_growth_score"]=np.nan
    state["Expansion Opportunity Score"]=.65*state.matched_car_registration_count_score+.35*state.pricing_attractiveness_proxy_score
    state=state.reset_index().sort_values("Expansion Opportunity Score",ascending=False)
    return cars,retention,variance,inventory,state

def price_models():
    from sklearn.model_selection import GroupKFold
    from sklearn.compose import ColumnTransformer
    from sklearn.preprocessing import OneHotEncoder
    from sklearn.pipeline import Pipeline
    from sklearn.linear_model import LinearRegression
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    cd = pd.read_csv(ROOT / "data/cardekho_cleaned_for_project.csv")
    features = ["brand","model","seller_type","fuel_type","transmission_type",
                "vehicle_age","km_driven","mileage","engine","max_power","seats"]
    X = cd[features]
    y = cd["selling_price"].astype(float)
    groups = cd["model"].fillna("Unknown").astype(str)
    cat = ["brand","model","seller_type","fuel_type","transmission_type"]
    num = [c for c in features if c not in cat]

    models = {
        "Linear Regression": LinearRegression(),
        "Gradient Boosting": GradientBoostingRegressor(
            n_estimators=180, learning_rate=0.05, max_depth=3,
            random_state=42, loss="huber"
        )
    }

    gkf = GroupKFold(n_splits=5)

    def make_preprocessor():
        return ColumnTransformer([
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat),
            ("num", "passthrough", num)
        ])

    def evaluate(log_target=False):
        rows=[]
        for name, regressor in models.items():
            baseline_metrics=[]; model_metrics=[]
            for fold,(train_idx,test_idx) in enumerate(gkf.split(X,y,groups),1):
                if log_target:
                    y_train=np.log1p(y.iloc[train_idx])
                    fold_median=float(np.median(y_train))
                    baseline_pred=np.expm1(np.full(len(test_idx),fold_median))
                else:
                    y_train=y.iloc[train_idx]
                    fold_median=float(np.median(y_train))
                    baseline_pred=np.full(len(test_idx),fold_median)
                y_test=y.iloc[test_idx]
                baseline_metrics.append([
                    mean_absolute_error(y_test,baseline_pred),
                    np.sqrt(mean_squared_error(y_test,baseline_pred)),
                    r2_score(y_test,baseline_pred)
                ])
                pipe=Pipeline([("pre",make_preprocessor()),("reg",regressor)])
                pipe.fit(X.iloc[train_idx],y_train)
                pred=pipe.predict(X.iloc[test_idx])
                if log_target: pred=np.expm1(pred)
                model_metrics.append([
                    mean_absolute_error(y_test,pred),
                    np.sqrt(mean_squared_error(y_test,pred)),
                    r2_score(y_test,pred)
                ])
            b=np.mean(baseline_metrics,axis=0); m=np.mean(model_metrics,axis=0)
            rows.append({
                "model":name,"baseline_mae":b[0],"baseline_rmse":b[1],"baseline_r2":b[2],
                "mae":m[0],"rmse":m[1],"r2":m[2],
                "mae_improvement_pct":(b[0]-m[0])/b[0]*100,
                "rmse_improvement_pct":(b[1]-m[1])/b[1]*100
            })
        return pd.DataFrame(rows)

    raw_results=evaluate(False)
    log_results=evaluate(True)
    return raw_results, log_results

def previews(cars,inventory,state,raw):
    plt.rcParams.update({"font.size":11,"axes.spines.top":False,"axes.spines.right":False})
    top=inventory.nlargest(10,"attractiveness_score").sort_values("attractiveness_score")
    labels=top.brand+" | "+top.age_band+" | "+top.fuel_type
    fig,ax=plt.subplots(figsize=(13,6.5));ax.barh(labels,top.attractiveness_score,color="#2878a0")
    ax.set(xlim=(0,100),xlabel="Attractiveness score /100",title="Inventory acquisition priorities")
    for y,v in enumerate(top.attractiveness_score):ax.text(v+.5,y,f"{v:.1f}",va="center")
    fig.tight_layout();fig.savefig(ROOT/"powerbi/Inventory_Intelligence.png",dpi=160);fig.savefig(ROOT/"outputs/inventory_attractiveness.png",dpi=160);plt.close(fig)
    st=state.head(8).sort_values("Expansion Opportunity Score")
    fig,ax=plt.subplots(figsize=(11,6));ax.barh(st.state,st["Expansion Opportunity Score"],color="#2878a0");ax.set(xlim=(0,100),xlabel="Directional supply-potential proxy /100",title="State expansion priorities")
    fig.tight_layout();fig.savefig(ROOT/"powerbi/Expansion_Intelligence.png",dpi=160);fig.savefig(ROOT/"outputs/state_opportunity_map.png",dpi=160);plt.close(fig)
    from importlib.util import spec_from_file_location,module_from_spec
    spec=spec_from_file_location("forecast",ROOT/"notebooks/used_car_forecast.py");forecast=module_from_spec(spec);spec.loader.exec_module(forecast)
    series=forecast.median_by_age(cars,"Toyota","Diesel");alpha,level=forecast.ses_fit(series.to_numpy(float))
    fig,ax=plt.subplots(figsize=(11,5));ax.plot(series.index,series.values,marker="o",label="Toyota Diesel observed age-cohort median")
    future=[int(series.index.max())+1,int(series.index.max())+2];ax.plot([series.index.max()]+future,[series.iloc[-1],level,level],"o--",label="SES age projection")
    ax.set(xlabel="Vehicle age (years)",ylabel="Median listing price (INR)",title="Toyota Diesel: cross-sectional age trajectory");ax.legend();fig.tight_layout()
    fig.savefig(ROOT/"powerbi/Pricing_Forecast.png",dpi=160);fig.savefig(ROOT/"outputs/02_Pricing_Forecast.png",dpi=160);plt.close(fig)
    best=inventory.nlargest(1,"attractiveness_score").iloc[0];s=state.iloc[0]
    fig=plt.figure(figsize=(13,7));grid=fig.add_gridspec(2,2,height_ratios=[1,3])
    a=fig.add_subplot(grid[0,:]);a.axis("off");a.text(0,.8,"Used-car market intelligence",fontsize=22,weight="bold")
    a.text(0,.15,f"{len(cars):,} listings   |   Top inventory: {best.brand} {best.age_band} {best.fuel_type} ({best.attractiveness_score:.1f}/100)\nTop state: {s.state} ({s['Expansion Opportunity Score']:.1f}/100); directional proxy",fontsize=12)
    a=fig.add_subplot(grid[1,0]);a.barh(labels.iloc[-5:],top.attractiveness_score.iloc[-5:]);a.set(xlim=(0,100),xlabel="Inventory score /100")
    a=fig.add_subplot(grid[1,1]);a.barh(st.state.iloc[-5:],st["Expansion Opportunity Score"].iloc[-5:]);a.set(xlim=(0,100),xlabel="State opportunity /100")
    fig.tight_layout();fig.savefig(ROOT/"powerbi/Executive_Overview.png",dpi=160);plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,5));ax.bar(raw.model,raw.mae/1000);ax.axhline(raw.baseline_mae.iloc[0]/1000,color="grey",ls="--",label="Fold-specific median baseline");ax.set(ylabel="5-fold mean MAE (INR thousands)",title="Grouped validation by vehicle model");ax.legend();fig.tight_layout();fig.savefig(ROOT/"outputs/pricing_model_comparison.png",dpi=160);plt.close(fig)
    return {"alpha":alpha,"projection_price":level,"evaluation":{k:list(v) for k,v in forecast.evaluate(series).items()}}

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    cars,ret,var,inv,state=analytical_tables()
    raw,log=price_models()
    tables={"retention_analysis":ret,"variance_analysis":var,"inventory_attractiveness_matrix":inv,"expansion_opportunity_snapshot":state,"price_model_raw":raw,"price_model_log_target":log}
    for name,d in tables.items():d.to_csv(OUT/(name+".csv"),index=False)
    # Existing Tableau data is a comparison only, never an input to the calculations.
    reference=pd.read_csv(ROOT/"tableau/reference_inventory.csv")
    joined=inv.merge(reference,on=["brand","age_band","fuel_type"],suffixes=("_new","_old"),validate="one_to_one")
    assert len(joined)==len(inv)==len(reference)
    score_error=float(abs(joined.attractiveness_score_new-joined.attractiveness_score_old).max())
    assert score_error<1e-9
    ref_state=pd.read_csv(ROOT/"tableau/reference_state.csv")
    j=state.merge(ref_state,on="state",suffixes=("_new","_old"),validate="one_to_one")
    state_error=float(abs(j["Expansion Opportunity Score"]-j.Expansion_Opportunity_Score).max())
    assert state_error<1e-9
    best=inv.nlargest(1,"attractiveness_score").iloc[0];gb=raw.loc[raw.model=="Gradient Boosting"].iloc[0]
    result={"executed_at":datetime.now(timezone.utc).isoformat(),"python":platform.python_version(),"rows":len(cars),"duplicates":int(cars.duplicated().sum()),"eligible_inventory_segments":len(inv),"top_segment":{"brand":best.brand,"age_band":best.age_band,"fuel":best.fuel_type,"score":best.attractiveness_score},"top_state":{"state":state.iloc[0].state,"score":state.iloc[0]["Expansion Opportunity Score"]},"gradient_boosting_raw":gb.to_dict(),"gradient_boosting_log":log.loc[log.model=="Gradient Boosting"].iloc[0].to_dict(),"linear_raw":raw.loc[raw.model=="Linear Regression"].iloc[0].to_dict(),"inventory_reference_max_error":score_error,"state_reference_max_error":state_error,"source_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/"data").glob("*.csv")},"forecast":previews(cars,inv,state,raw)}
    (OUT/"verification.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    return result

if __name__=="__main__":main()
