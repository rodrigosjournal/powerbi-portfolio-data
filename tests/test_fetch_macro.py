"""Offline tests: every API is replaced by a small simulated response."""
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_macro as fm

TODAY = pd.Timestamp("2026-12-23")
MONTHS = pd.date_range("2000-01-01", "2026-11-01", freq="MS")


class Reply:
    def __init__(self, data):
        self.data, self.text = data, data

    def json(self):
        return self.data


def fake_http(method, url, params=None, json=None, **_):
    if "bea.gov" in url:
        q = [p for p in pd.period_range("2000Q1", "2026Q3", freq="Q")]
        return Reply({"BEAAPI": {"Results": {"Data": [
            {"LineNumber": n, "TimePeriod": str(p), "DataValue": v} for p in q for n, v in (("1", "2.5"), ("2", "9"))]}}})
    if "bls.gov" in url:
        a, b = int(json["startyear"]), int(json["endyear"])
        assert b - a <= 9
        return Reply({"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": k, "data": [
            {"year": str(d.year), "period": f"M{d.month:02}", "value": "-" if (d.year, d.month) == (2025, 10) else ("4.1" if k[0] == "L" else "250")}
            for d in MONTHS if a <= d.year <= b][::-1] + [{"year": str(a), "period": "M13", "value": "999"}]} for k in json["seriesid"]]}})
    if "newyorkfed" in url:
        return Reply({"refRates": [{"effectiveDate": f"{d:%Y-%m-%d}", "type": "EFFR", "percentRate": 3.88}
                                   for d in pd.bdate_range(params["startDate"], params["endDate"])]})
    if "treasury.gov" in url:
        y = params["field_tdr_date_value"]
        days = pd.bdate_range(f"{y}-01-01", min(pd.Timestamp(y, 12, 31), TODAY))[::-1]
        return Reply('Date,"1 Mo","2 Yr","10 Yr"\n' + "\n".join(f"{d:%m/%d/%Y},4,4.85,5.02" for d in days))
    if "eia.gov" in url:
        return Reply({"response": {"data": [{"period": f"{d:%Y-%m}", "value": "70.1"} for d in MONTHS]}})
    if "imf.org" in url:
        vals = {str(y): 2.0 for y in range(1980, 2032)}
        return Reply({"indicators": {"NGDP_RPCH": {"source": "World Economic Outlook (October 2026)"}},
                      "values": {"NGDP_RPCH": {c: vals for c in ("USA", "EURO", "WEOWORLD", "DEU")}}})
    if "KR.DFR" in url:  # only the dates on which the rate changed
        return Reply("KEY,TIME_PERIOD,OBS_VALUE\nx,1999-01-01,2.0\nx,2026-11-16,3.0")
    v = 1.1 if "EXR" in url else (110 if "bis.org" in url else 2.2)
    return Reply("KEY,TIME_PERIOD,OBS_VALUE\n" + "\n".join(f"x,{d:%Y-%m},{v}" for d in MONTHS))


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "OUT", tmp_path)
    monkeypatch.setenv("BEA_API_KEY", "bea-secret")
    monkeypatch.setenv("EIA_API_KEY", "eia-secret")

    def go(http=fake_http):
        monkeypatch.setattr(fm, "http", http)
        code = fm.main(TODAY)
        return code, {p.stem: pd.read_csv(p) for p in tmp_path.glob("*.csv")}
    return go


def test_all_sources_ok(run):
    code, t = run()
    assert code == 0, t["refresh_log"].to_string()
    f = t["fact_macro"]
    assert set(f.series_id) == set(t["dim_series"].series_id) and len(t["dim_series"]) == 11
    assert not f.duplicated(["date", "series_id"]).any()
    assert f.date.min() >= "2000-01-01" and f.date.max() == "2026-11-01"      # December is unfinished
    cpi = f[f.series_id == "US_CPI"]
    assert "2025-10-01" not in set(cpi.date) and len(cpi) == len(MONTHS) - 1  # shutdown gap stays empty
    gdp = f[f.series_id == "US_GDP_GROWTH"]
    assert gdp.date.max() == "2026-09-01" and (gdp.value == 2.5).all()
    dfr = f[f.series_id == "EA_DEPOSIT_RATE"].set_index("date").value
    assert dfr["2026-10-01"] == 2.0 and dfr["2026-11-01"] == 2.5              # 15 days at 2, 15 at 3
    w = t["fact_forecast"]
    assert set(w.region) == {"United States", "Euro area", "World"}
    assert w[w.is_forecast].year.min() == 2026


def test_failed_source_keeps_old_data_and_hides_key(run):
    _, before = run()

    def broken(method, url, **kw):
        if "eia.gov" in url:
            raise RuntimeError("HTTP 500 https://api.eia.gov/?api_key=eia-secret&x=1")
        return fake_http(method, url, **kw)
    code, after = run(broken)
    assert code == 1
    pd.testing.assert_frame_equal(before["fact_macro"], after["fact_macro"])
    log = after["refresh_log"].set_index("source")
    assert log.status["EIA"] == "FAILED" and (log.status.drop("EIA") == "OK").all()
    assert "eia-secret" not in log.to_string()


def test_bad_values_are_rejected(run):
    _, before = run()

    def silly(method, url, **kw):
        r = fake_http(method, url, **kw)
        return Reply(r.text.replace(",1.1", ",110")) if "EXR" in url else r
    code, after = run(silly)
    assert code == 1
    pd.testing.assert_frame_equal(before["fact_macro"], after["fact_macro"])


def test_new_imf_edition_keeps_old_one(run):
    run()

    def april(method, url, **kw):
        r = fake_http(method, url, **kw)
        if "imf.org" in url:
            r.data["indicators"]["NGDP_RPCH"]["source"] = "World Economic Outlook (April 2027)"
        return r
    _, t = run(april)
    w = t["fact_forecast"]
    assert set(w.edition) == {"2026-10", "2027-04"}
    assert set(w[w.is_latest].edition) == {"2027-04"}


@pytest.mark.parametrize("labels", [False, True])
def test_bis_falls_back_to_bulk_file(run, labels):
    def bis_down(method, url, **kw):
        if "stats.bis.org" in url:
            raise RuntimeError("HTTP 503")
        if "data.bis.org" in url:
            head = ["FREQ", "EER_TYPE", "EER_BASKET", "REF_AREA"]
            rows = [["M", "N", "B", "US"], ["M", "R", "B", "US"], ["D", "N", "B", "US"]]
            if labels:
                head, rows = [h + ":Label" for h in head], [[c + ": Label" for c in r] for r in rows]
            lines = [",".join(head + ["2000-01-03"] + [f"{d:%Y-%m}" for d in MONTHS])]
            lines += [",".join(r + [""] + [str(100 + i)] * len(MONTHS)) for i, r in enumerate(rows)]
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("WS_EER_csv_col.csv", "\n".join(lines))
            reply = Reply("")
            reply.content = buf.getvalue()
            return reply
        return fake_http(method, url, **kw)
    code, t = run(bis_down)
    usd = t["fact_macro"].query("series_id == 'USD_BROAD'")
    assert code == 0 and len(usd) == len(MONTHS) and (usd.value == 100).all()
