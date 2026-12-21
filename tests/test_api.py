import io

from tests.conftest import login

GOOD = {"type": "TRANSFER", "amount": 181, "oldbalanceOrg": 181, "newbalanceOrig": 0,
        "oldbalanceDest": 0, "newbalanceDest": 0, "step": 1, "nameOrig": "C1305486145"}
DRAIN = {"type": "TRANSFER", "amount": 900000, "oldbalanceOrg": 900000, "newbalanceOrig": 0,
         "oldbalanceDest": 0, "newbalanceDest": 0, "step": 5, "nameOrig": "C42"}


def test_health_is_public_and_reports_model(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json["model_loaded"] is True


def test_protected_endpoints_require_login(client):
    for path in ("/api/transactions", "/api/alerts", "/api/dashboard"):
        assert client.get(path).status_code == 401
    assert client.post("/api/predict", json=GOOD).status_code == 401


def test_login_bad_and_good(client):
    assert login(client, "admin", "wrong").status_code == 401
    assert client.post("/api/auth/login", json={}).status_code == 400
    assert login(client).status_code == 200
    assert client.get("/api/auth/me").json["user"]["role"] == "admin"


def test_predict_returns_scored_result_and_stores_it(admin):
    r = admin.post("/api/predict", json=DRAIN)
    assert r.status_code == 201
    body = r.json
    assert 0 <= body["fraud_probability"] <= 1 and 0 <= body["risk_score"] <= 100
    assert body["risk_level"] in ("Low", "Medium", "High")
    assert any(t["id"] == "balance_depletion" for t in body["rules_triggered"])
    assert "not" in body["disclaimer"].lower()
    assert admin.get(f"/api/transactions/{body['transaction_id']}").status_code == 200


def test_client_supplied_scores_are_ignored(admin):
    r = admin.post("/api/predict", json={**GOOD, "amount": 5000, "oldbalanceOrg": 9000,
                                         "newbalanceOrig": 4000, "isFraud": 1,
                                         "risk_score": 100, "fraud_probability": 1})
    assert r.status_code == 201 and r.json["risk_score"] < 100


def test_validation_errors(admin):
    for bad in ({**GOOD, "type": "HACK"}, {**GOOD, "amount": -5}, {**GOOD, "amount": "abc"},
                {**GOOD, "oldbalanceOrg": None}, {**GOOD, "nameOrig": "x'; DROP TABLE users;--"},
                {**GOOD, "amount": float("inf")}):
        r = admin.post("/api/predict", json=bad)
        assert r.status_code == 400 and "fields" in r.json
    assert admin.post("/api/predict", data="notjson").status_code == 400


def test_viewer_cannot_write(client):
    login(client, "viewer")
    assert client.post("/api/predict", json=GOOD).status_code == 403
    assert client.get("/api/dashboard").status_code == 200


def test_alert_flow(admin):
    res = admin.post("/api/predict", json=DRAIN).json
    assert res["alert_id"] is not None
    alerts = admin.get("/api/alerts?status=open").json
    assert alerts["total"] >= 1
    aid = alerts["items"][0]["id"]
    assert admin.patch(f"/api/alerts/{aid}", json={"status": "bogus"}).status_code == 400
    assert admin.patch(f"/api/alerts/{aid}", json={"status": "reviewed"}).json["alert"]["status"] == "reviewed"
    assert admin.patch("/api/alerts/99999", json={"status": "reviewed"}).status_code == 404


def test_transactions_pagination_filters_and_sort(admin):
    for i in range(5):
        admin.post("/api/predict", json={**GOOD, "amount": 10 + i, "oldbalanceOrg": 500, "newbalanceOrig": 490 - i})
    r = admin.get("/api/transactions?per_page=2&page=2&sort=amount&order=asc")
    assert r.status_code == 200 and len(r.json["items"]) == 2 and r.json["total"] == 5
    assert admin.get("/api/transactions?sort=password_hash").status_code == 400
    assert admin.get("/api/transactions?q=%27%20OR%201=1--").json["total"] == 0


def test_batch_upload(admin):
    csv_text = ("step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,oldbalanceDest,newbalanceDest\n"
                "1,TRANSFER,900000,C1,900000,0,C2,0,0\n"
                "2,PAYMENT,50,C3,1000,950,M1,0,0\n"
                "3,BADTYPE,50,C3,1000,950,M1,0,0\n")
    r = admin.post("/api/predict/batch", data={"file": (io.BytesIO(csv_text.encode()), "t.csv")},
                   content_type="multipart/form-data")
    assert r.status_code == 201
    assert r.json["analyzed"] == 2 and r.json["invalid_rows"] == 1
    assert r.json["row_errors"][0]["row"] == 4
    bad = admin.post("/api/predict/batch", data={"file": (io.BytesIO(b"a,b\n1,2\n"), "t.csv")},
                     content_type="multipart/form-data")
    assert bad.status_code == 400
    assert admin.post("/api/predict/batch", data={"file": (io.BytesIO(b"x"), "t.txt")},
                      content_type="multipart/form-data").status_code == 400


def test_dashboard_and_export(admin):
    admin.post("/api/predict", json=DRAIN)
    d = admin.get("/api/dashboard").json
    assert d["totals"]["transactions"] == 1 and sum(d["risk_distribution"].values()) == 1
    assert admin.get("/api/transactions/export").mimetype == "text/csv"


def test_missing_model_gives_503(tmp_path):
    from backend.app import create_app
    app = create_app({"TESTING": True, "MODEL_DIR": str(tmp_path / "none"),
                      "DATABASE_PATH": str(tmp_path / "x.db"), "SECRET_KEY": "k",
                      "ADMIN_PASSWORD": "Admin@12345"})
    c = app.test_client()
    assert c.get("/api/health").json["model_loaded"] is False
    login(c)
    assert c.post("/api/predict", json=GOOD).status_code == 503
