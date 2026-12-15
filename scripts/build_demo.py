"""Build an educational, static demo from the IBM capstone's historical dataset."""
import json
from pathlib import Path
from urllib.request import urlopen
from io import BytesIO
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier
from sklearn.model_selection import GridSearchCV, StratifiedKFold, train_test_split
from sklearn.metrics import accuracy_score, confusion_matrix

URL = "https://cf-courses-data.s3.us.cloud-object-storage.appdomain.cloud/IBMDeveloperSkillsNetwork-DS0701EN-SkillsNetwork/api/dataset_part_2.csv"
NUM = ["PayloadMass", "Flights", "Block"]
CAT = ["Orbit", "LaunchSite"]
ROOT = Path(__file__).resolve().parents[1]

def build():
    with urlopen(URL, timeout=45) as response:
        df = pd.read_csv(BytesIO(response.read()))
    required = set(NUM + CAT + ["Class", "Date", "FlightNumber"])
    assert required <= set(df.columns), required - set(df.columns)
    assert len(df) == 90 and set(df.Class.unique()) == {0, 1}
    x = df[NUM + CAT].copy()
    y = df.Class.astype(int)
    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=.2, random_state=2, stratify=y)
    pre = ColumnTransformer([
        ("num", SimpleImputer(strategy="median"), NUM),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT),
    ])
    pipe = Pipeline([("pre", pre), ("tree", DecisionTreeClassifier(random_state=2))])
    search = GridSearchCV(pipe, {"tree__max_depth":[2,3,4,5], "tree__min_samples_leaf":[2,4,6]},
                         cv=StratifiedKFold(5, shuffle=True, random_state=2), scoring="accuracy")
    search.fit(x_train, y_train)
    best = search.best_estimator_
    prediction = best.predict(x_test)
    fitted = best.named_steps["pre"]
    tree = best.named_steps["tree"].tree_
    encoder = fitted.named_transformers_["cat"]
    records = df[["Date","FlightNumber","Class"] + NUM + CAT].to_dict("records")
    # Missing numeric observations remain null rather than invalid JSON.
    records = [{k: None if pd.isna(v) else v for k,v in r.items()} for r in records]
    out = {
        "source": URL, "records": records,
        "metrics": {"n":len(df), "train":len(x_train), "test":len(x_test),
                    "cv":float(search.best_score_), "accuracy":float(accuracy_score(y_test,prediction)),
                    "confusion":confusion_matrix(y_test,prediction,labels=[0,1]).tolist(), "params":search.best_params_},
        "model": {"numeric":NUM,"categorical":CAT,
                  "medians":fitted.named_transformers_["num"].statistics_.tolist(),
                  "categories":[a.tolist() for a in encoder.categories_],
                  "classes":best.named_steps["tree"].classes_.tolist(),
                  "left":tree.children_left.tolist(),"right":tree.children_right.tolist(),
                  "feature":tree.feature.tolist(),"threshold":tree.threshold.tolist(),
                  "values":tree.value[:,0,:].tolist()},
    }
    # Check the exported traversal against sklearn predictions for every held-out record.
    def infer(row):
        m=out["model"]
        v=[m["medians"][i] if pd.isna(row[k]) else float(row[k]) for i,k in enumerate(NUM)]
        v += [float(row[k]==c) for k,cats in zip(CAT,m["categories"]) for c in cats]
        node=0
        while m["left"][node]!=-1:
            node=m["left"][node] if v[m["feature"][node]]<=m["threshold"][node] else m["right"][node]
        return m["classes"][max(range(len(m["classes"])),key=lambda i:m["values"][node][i])]
    assert [infer(row) for _,row in x_test.iterrows()] == prediction.tolist()
    dest=ROOT/"site"
    dest.mkdir(exist_ok=True)
    (dest/"data.json").write_text(json.dumps(out,allow_nan=False))
    print(json.dumps(out["metrics"],indent=2))
if __name__=="__main__":
    build()
