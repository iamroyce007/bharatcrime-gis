"""API tests against the bundled DEMO dataset (file backend)."""
import pytest

DEMO = "demo_synthetic_v1"


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_datasets_are_labelled(client):
    ds = client.get("/api/datasets").json()
    demo = next(d for d in ds if d["dataset_id"] == DEMO)
    assert demo["kind"] == "demo"
    assert "NOT OFFICIAL NCRB DATA" in demo["notice"]


def test_every_analytical_response_names_its_dataset(client):
    for url in ["/api/summary", "/api/crimes/choropleth", "/api/hotspots", "/api/data-quality"]:
        body = client.get(url, params={"dataset": DEMO}).json()
        assert body["dataset"]["kind"] == "demo" and body["dataset"]["notice"]


def test_datasets_are_listed_in_the_order_the_app_should_prefer(client):
    """A justice-only dataset has no crime records, so it must never lead the list: the client takes
    the first entry as its default and would otherwise open on an empty dashboard."""
    ds = client.get("/api/datasets").json()
    assert ds, "no datasets available"
    assert (ds[0].get("coverage") or {}).get("records_accepted")


def test_unknown_dataset_404(client):
    assert client.get("/api/summary", params={"dataset": "nope"}).status_code == 404


def test_summary(client):
    d = client.get("/api/summary").json()["data"]
    assert d["districts_covered"] == 735 and d["states_covered"] == 36
    assert d["years_available"] == list(range(2015, 2025))


def test_districts_pagination(client):
    r = client.get("/api/districts", params={"page": 2, "page_size": 50}).json()
    assert r["total"] == 735 and len(r["items"]) == 50 and r["page"] == 2


def test_crimes_pagination_and_filter(client):
    r = client.get("/api/crimes", params={"year": 2020, "category": "theft", "page_size": 10}).json()
    assert len(r["items"]) == 10 and r["total"] > 700
    assert all(i["year"] == 2020 and i["category_id"] == "theft" for i in r["items"])


def test_search_uses_aliases(client):
    hits = client.get("/api/search", params={"q": "Bengaluru"}).json()
    assert any(h["id"] == "KA-bangalore" for h in hits)


def test_boundaries_geojson_etag(client):
    r = client.get("/api/geo/states.geojson")
    assert r.status_code == 200 and r.json()["type"] == "FeatureCollection" and len(r.json()["features"]) == 36
    r2 = client.get("/api/geo/states.geojson", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304


@pytest.mark.parametrize("metric", ["count", "rate", "yoy", "share", "density"])
def test_choropleth_metrics(client, metric):
    r = client.get("/api/crimes/choropleth", params={"metric": metric, "year": 2022, "category": "theft"})
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["metric"] == metric and len(d["values"]) == 735 and d["breaks"]


def test_choropleth_missing_population_is_null_not_zero(client):
    d = client.get("/api/crimes/choropleth", params={"metric": "rate", "year": 2022}).json()
    nulls = [v for v in d["data"]["values"] if v["value"] is None]
    assert 0 < len(nulls) <= 10
    assert any("Population denominator missing" in w for w in d["warnings"])


def test_choropleth_bad_year(client):
    assert client.get("/api/crimes/choropleth", params={"year": 1900}).status_code == 422


def test_trends(client):
    d = client.get("/api/crimes/trends", params={"level": "state", "ids": "MH,KA", "categories": "theft", "metric": "rate"}).json()["data"]
    assert len(d["series"]) == 2 and len(d["series"][0]["points"]) == 10
    assert d["series"][0]["trend"]["status"] == "ok"


def test_distribution_shares_sum_to_100(client):
    d = client.get("/api/crimes/distribution", params={"level": "district", "id": "MH-pune", "year_from": 2020, "year_to": 2022}).json()["data"]
    assert sum(c["share"] for c in d["categories"]) == pytest.approx(100, abs=0.05)


def test_ranking_is_descriptive_table(client):
    d = client.get("/api/crimes/ranking", params={"sort": "rate", "order": "desc", "page_size": 5}).json()["data"]
    rates = [r["rate"] for r in d["rows"]]
    assert rates == sorted(rates, reverse=True)
    assert "Descriptive" in d["note"]


def test_district_profile(client):
    d = client.get("/api/district/MH-pune").json()["data"]
    assert d["name"] == "Pune" and d["composition"] and len(d["similar_districts"]) == 8
    assert abs(sum(c["share"] for c in d["composition"]) - 100) < 0.1


def test_district_404(client):
    assert client.get("/api/district/XX-nowhere").status_code == 404


def test_hotspots_gistar(client):
    d = client.get("/api/hotspots", params={"metric": "rate", "year": 2022}).json()["data"]
    classes = {r["classification"] for r in d["results"]}
    assert classes <= set(d["classes"].keys())
    assert "insufficient_data" in classes  # districts without population
    assert len(d["results"]) == 735
    assert "not any individual" in d["tooltip"]


def test_hotspots_lisa(client):
    r = client.get("/api/hotspots", params={"method": "lisa", "category": "theft"})
    assert r.status_code == 200 and len(r.json()["data"]["results"]) == 735


def test_kde_requires_points(client):
    d = client.get("/api/hotspots/kde", params={"district_id": "MH-mumbai", "category": "theft"}).json()["data"]
    assert d["status"] == "ok" and d["features"]


def test_clusters(client):
    for method in ["kmeans", "dbscan", "hdbscan"]:
        d = client.get("/api/clusters", params={"method": method}).json()["data"]
        assert d["status"] == "ok"
        assert all(a["cluster"].startswith("Cluster") or a["cluster"] == "Noise" for a in d["assignments"])


def test_relationship_reports_causation_note(client):
    d = client.get("/api/spatial-analysis", params={"variable": "road_density_km_per_km2"}).json()["data"]
    assert d["status"] == "ok" and "not causation" in d["causation_note"]
    assert "residual_morans_i" in d


def test_temporal(client):
    assert client.get("/api/temporal/monthly", params={"state_code": "MH"}).json()["data"]["status"] == "ok"
    assert client.get("/api/temporal/weekday").json()["data"]["status"] == "ok"


def test_data_quality(client):
    d = client.get("/api/data-quality").json()["data"]
    assert d["duplicate_records"] == 13
    assert d["unknown_districts"][0]["district"].startswith("EXAMPLE NAGAR")
    assert d["missing_population_values"] == 6
    assert d["invalid_coordinates"] == 0


def test_exports(client):
    csv = client.get("/api/export/csv", params={"category": "theft"})
    assert csv.status_code == 200 and "DEMO DATA" in csv.text.splitlines()[1]
    gj = client.get("/api/export/geojson", params={"metric": "count"}).json()
    assert gj["metadata"]["kind"] == "demo" and len(gj["features"]) == 735


def test_upload_rejects_personal_data(client, tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(type(get_settings()), "uploads_dir", property(lambda self: tmp_path))
    csv = b"State,District,Year,Theft,Name of Accused\nGoa,North Goa,2020,5,someone\n"
    r = client.post("/api/datasets/upload", files={"file": ("t.csv", csv, "text/csv")}, data={"name": "test upload"})
    assert r.status_code == 200
    assert any("personal data" in e for e in r.json()["report"]["errors"])


def test_upload_wrong_type(client):
    r = client.post("/api/datasets/upload", files={"file": ("t.txt", b"hello", "text/plain")}, data={"name": "x"})
    assert r.status_code == 415
