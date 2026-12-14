"""Chicago inspection dashboard. Run with Python 3.9+; only the standard library is required."""
import argparse
import csv
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
FILES = ["Fact_Inspection", "Dim_Date", "Dim_Result", "Dim_Risk", "Dim_Facility",
         "Dim_Location", "Dim_Violations", "Dim_Inspection Type"]


def records(folder, name):
    with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def database(folder):
    csv.field_size_limit(16_000_000)
    signature = [(n, (folder / (n + ".csv")).stat().st_size,
                  (folder / (n + ".csv")).stat().st_mtime_ns) for n in FILES]
    token = hashlib.sha256(repr((str(folder.resolve()), signature)).encode()).hexdigest()[:20]
    target = Path(tempfile.gettempdir()) / ("chi-inspections-v1-" + token + ".sqlite")
    if target.exists():
        return target
    fd, name = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    db = sqlite3.connect(name)
    try:
        db.executescript("""
            CREATE TABLE i(id INTEGER PRIMARY KEY, day TEXT, year TEXT, risk TEXT, result TEXT,
              facility TEXT, kind TEXT, zip TEXT, chicago INTEGER, lat REAL, lon REAL,
              inspection_type TEXT, has_v INTEGER DEFAULT 0);
            CREATE TABLE v(id INTEGER, note BLOB);
        """)
        def dimension(name, key):
            return {r[key]:r for r in records(folder, name)}
        dates = dimension("Dim_Date","Inspection Date_ID")
        risks = dimension("Dim_Risk","Risk_ID")
        results = dimension("Dim_Result","Result_ID")
        facilities = dimension("Dim_Facility","Facility_ID")
        locations = dimension("Dim_Location","Location_ID")
        types = dimension("Dim_Inspection Type","Inspection Type_ID")
        def facts():
            for r in records(folder,"Fact_Inspection"):
                day = dates.get(r["Inspection Date_ID"],{}).get("Inspection Date","")[:10]
                f = facilities.get(r["Dim_Facility.Facility_ID"],{})
                loc = locations.get(r["Location_ID"],{})
                chicago = loc.get("City","").strip().upper()=="CHICAGO" and loc.get("State","").strip().upper()=="IL"
                yield (r["Inspection ID"],day,day[:4],risks.get(r["Risk_ID"],{}).get("Risk","Unknown"),
                       results.get(r["Result_ID"],{}).get("Results","Unknown"),f.get("DBA Name") or "Unknown",
                       f.get("Facility Type") or "Unknown",loc.get("Zip",""),int(chicago),
                       loc.get("Latitude") or None,loc.get("Longitude") or None,
                       types.get(r["Inspection Type_ID"],{}).get("Inspection Type",""))
        db.executemany("INSERT OR IGNORE INTO i VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)",facts())
        def notes():
            for r in records(folder,"Dim_Violations"):
                note = r["Violations"].strip()
                if note and note.casefold() != "no violation recorded":
                    yield (r["Inspection ID"],zlib.compress(note.encode(),1))
        db.executemany("INSERT INTO v VALUES (?,?)",notes())
        db.executescript("""CREATE INDEX notes_id ON v(id);
            UPDATE i SET has_v=1 WHERE id IN (SELECT id FROM v);
            CREATE INDEX by_date ON i(day DESC,id DESC);
            CREATE INDEX by_filters ON i(year,risk);
            CREATE INDEX by_zip ON i(zip);""")
        db.commit()
        db.close()
        os.replace(name,target)
    finally:
        db.close()
        Path(name).unlink(missing_ok=True)
    return target


def known_label(column):
    # Filter display categories before grouping/ranking, preserving total inspection counts.
    return f"lower(trim(coalesce({column}, ''))) NOT IN ('', 'unknown', 'null', 'none', 'n/a', 'nan', '(blank)', '(null)', 'قانون')"


def query(db, path, params):
    if path == "/options":
        return {k:[row[0] for row in db.execute(f"SELECT DISTINCT {k} FROM i WHERE {known_label(k)} ORDER BY {k}")] for k in ("year","risk")}
    parts, args = [], []
    for key in ("year","risk"):
        if params.get(key):
            parts.append(key+"=?")
            args.append(params[key])
    if path == "/locations":
        parts.append("chicago=1")
    def rows(columns, suffix="", extra="", values=()):
        conditions = parts + ([extra] if extra else [])
        where = " WHERE "+" AND ".join(conditions) if conditions else ""
        return db.execute("SELECT "+columns+" FROM i"+where+" "+suffix,(*args,*values)).fetchall()
    rate = "100.0*avg(result='Fail')"
    if path == "/overview":
        return dict(kpi=rows("count(*),coalesce(sum(result='Fail'),0),"+rate)[0],
                    trend=rows("year,"+rate,"GROUP BY year ORDER BY year",known_label("year")),
                    results=rows("CASE WHEN result IN ('Pass','Fail','Pass W/ Conditions') THEN result ELSE 'Other outcomes' END AS label,count(*)","GROUP BY label ORDER BY count(*) DESC",known_label("result")),
                    risks=rows("risk,"+rate+",count(*)","GROUP BY risk ORDER BY risk","risk IN ('Risk 1 (High)','Risk 2 (Medium)','Risk 3 (Low)')"),
                    types=sorted(rows("kind,"+rate+",count(*)","GROUP BY kind ORDER BY count(*) DESC,kind LIMIT 5",known_label("kind")),key=lambda r:-r[1]))
    if path == "/performance":
        # Rank by inspection volume inside the active filters before comparing rates.
        groups = rows("kind, count(*), sum(result='Fail'), sum(result='Pass')",
                      "GROUP BY kind ORDER BY count(*) DESC, kind LIMIT 10",known_label("kind"))
        years = []
        if groups:
            placeholders = ",".join("?" for _ in groups)
            years = rows("kind, year, count(*), sum(result='Pass')",
                         "GROUP BY kind, year ORDER BY year, kind",
                         f"year<>'' AND kind IN ({placeholders})",
                         [group[0] for group in groups])
        quarters = rows(
            "1 + (cast(substr(day,6,2) as integer)-1)/3 AS quarter, count(*), "
            "sum(result='Pass'), sum(result='Pass W/ Conditions'), sum(result='Fail')",
            "GROUP BY quarter ORDER BY quarter", "substr(day,6,2) BETWEEN '01' AND '12' AND " + known_label("result"))
        return dict(groups=groups, years=years, quarters=quarters)
    if path != "/locations":
        raise ValueError("Unknown endpoint")
    zip_codes = [r[0] for r in rows("DISTINCT zip", "ORDER BY zip", "zip GLOB '[0-9][0-9][0-9][0-9][0-9]'")]
    if params.get("zip"):
        parts.append("zip=?")
        args.append(params["zip"])
    by_type = rows("inspection_type, sum(has_v), count(*)",
                   "GROUP BY inspection_type HAVING sum(has_v)>0 ORDER BY sum(has_v) DESC, inspection_type LIMIT 6",
                   known_label("inspection_type"))
    by_month = rows("substr(day,6,2) AS month, sum(has_v), count(*)",
                    "GROUP BY month ORDER BY month", "substr(day,6,2) BETWEEN '01' AND '12'")
    outcomes = rows("result, count(*)", "GROUP BY result ORDER BY count(*) DESC, result",
                    "has_v=1 AND " + known_label("result"))
    weekdays = rows("strftime('%w',day) AS weekday, sum(has_v), count(*)-sum(has_v)",
                    "GROUP BY weekday ORDER BY weekday", "strftime('%w',day) IS NOT NULL")
    return dict(zip_codes=zip_codes, by_type=by_type, by_month=by_month,
                outcomes=outcomes, weekdays=weekdays)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data",type=Path,default=Path.home()/"Downloads")
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    options=parser.parse_args()
    print("Preparing inspection data...",flush=True)
    dbfile=database(options.data)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url=urlsplit(self.path)
            if url.path=="/":
                body=(HERE/"dashboard.html").read_bytes()
                mime="text/html; charset=utf-8"
            elif url.path == "/report-background.png":
                body=(HERE/"report-background.png").read_bytes()
                mime="image/png"
            elif url.path in ("/overview","/locations","/performance","/options"):
                db=sqlite3.connect(dbfile)
                try:
                    payload=query(db,url.path,{k:v[0] for k,v in parse_qs(url.query).items()})
                    body=json.dumps(payload).encode()
                except ValueError as error:
                    return self.send_error(400,str(error))
                finally:
                    db.close()
                mime="application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):
                pass
    server=ThreadingHTTPServer(("127.0.0.1",options.port),Handler)
    url=f"http://127.0.0.1:{server.server_port}/"
    print(url,flush=True)
    if not options.no_browser:
        threading.Timer(0.4,webbrowser.open,args=(url,)).start()
    server.serve_forever()

if __name__=="__main__":
    main()
