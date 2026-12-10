"""
YFC01 fuel station relay.
Logs in to the lead-fun portal (WebSocket, port 9011), pulls dispensing
records from the Record API (port 9013) and posts them to the Google Sheet
web app. Runs on GitHub Actions; needs no browser and no open session.

Required environment variables (GitHub repository secrets):
  PORTAL_HOST      singapore.lead-fun.cn
  PORTAL_USER      portal login name
  PORTAL_PASSWORD  portal password
  PORTAL_CID       company/site id (89)
  SHEET_WEBAPP_URL Apps Script web app URL (ends in /exec)
  SHEET_TOKEN      token shown by Fuel Station > Set up relay
Optional: WS_PORT (9011), API_PORT (9013), DAYS_BACK (2)
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from websocket import create_connection

HOST = os.environ["PORTAL_HOST"].strip()
WS_PORT = os.environ.get("WS_PORT", "9012")
API_PORT = os.environ.get("API_PORT", "9013")
USER = os.environ["PORTAL_USER"].strip()
PASSWORD = os.environ["PORTAL_PASSWORD"].strip()
CID = os.environ["PORTAL_CID"].strip()
WEBAPP_URL = os.environ["SHEET_WEBAPP_URL"].strip()
TOKEN = os.environ["SHEET_TOKEN"].strip()
DAYS_BACK = int(os.environ.get("DAYS_BACK", "2"))
UGANDA = dt.timezone(dt.timedelta(hours=3))
COMPACT = (",", ":")


def login():
    """Returns (userid, key) from a fresh portal login."""
    last_err = None
    for attempt in range(3):
        try:
            ws = create_connection(
                f"ws://{HOST}:{WS_PORT}",
                timeout=20,
                origin=f"http://{HOST}:{API_PORT}",
            )
            msg = {"fun": "login", "data": {"user": USER, "password": PASSWORD}, "userid": "", "key": ""}
            ws.send(json.dumps({"fun": "ping", "data": {}, "userid": "", "key": ""}, separators=COMPACT)); time.sleep(1.5); ws.send(json.dumps(msg, separators=COMPACT))
            deadline = time.time() + 20
            while time.time() < deadline:
                raw = ws.recv()
                try:
                    reply = json.loads(raw)
                except ValueError:
                    continue
                if reply.get("fun") != "login":
                    continue
                ws.close()
                data = reply.get("data")
                if not isinstance(data, dict) or not data.get("key"):
                    sys.exit(f"Portal login refused (check PORTAL_USER / PORTAL_PASSWORD): {str(reply)[:150]}")
                return str(data.get("user") or USER), str(data["key"])
            ws.close()
            last_err = "no login reply within 20s"
        except Exception as e:  # network hiccup -> retry
            last_err = repr(e)
        time.sleep(5 * (attempt + 1))
    sys.exit(f"Could not log in to portal: {last_err}")


def api(fun1, data, userid, key):
    aa = {"fun": "AA06WEB", "fun1": fun1, "data": data, "userid": userid, "key": key, "cid": CID}
    url = f"http://{HOST}:{API_PORT}/api9010.php?aa=" + urllib.parse.quote(json.dumps(aa, separators=COMPACT))
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                outer = json.loads(r.read().decode("utf-8", "replace"))
            payload = outer.get("data")
            if payload == "No permission":
                sys.exit("Portal said 'No permission' right after login - check PORTAL_CID.")
            if payload == "error":
                raise RuntimeError(f"portal error {outer.get('err')} {outer.get('msg')}")
            return json.loads(payload) if payload else {"data": [], "len": 0}
        except SystemExit:
            raise
        except Exception as e:
            last_err = repr(e)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"API {fun1} failed: {last_err}")


def fetch_day(day, userid, key):
    rows, page, pages = [], 0, 1
    while page < pages and page < 50:
        res = api("day", {"zt": "see", "y": f"{day:%Y}", "m": f"{day:%m}", "d": f"{day:%d}", "p": str(page)}, userid, key)
        rows.extend(str(s) for s in (res.get("data") or []))
        pages = int(res.get("len") or 1)
        page += 1
    return rows


def post_to_sheet(records):
    body = json.dumps({"token": TOKEN, "records": records}).encode("utf-8")
    req = urllib.request.Request(WEBAPP_URL, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:  # Apps Script answers via a redirect; urllib follows it
        text = r.read().decode("utf-8", "replace")
    try:
        res = json.loads(text)
    except ValueError:
        sys.exit(f"Sheet web app did not return JSON (check deployment access = Anyone): {text[:200]}")
    if not res.get("ok"):
        sys.exit(f"Sheet rejected the data: {res}")
    return res


def main():
    userid, key = login()
    today = dt.datetime.now(UGANDA).date()
    records = []
    for i in range(DAYS_BACK - 1, -1, -1):
        day = today - dt.timedelta(days=i)
        got = fetch_day(day, userid, key)
        print(f"{day}: {len(got)} record(s)")
        records.extend(got)
    res = post_to_sheet(records)
    print(f"Sheet: {res.get('added', 0)} new record(s) added")


if __name__ == "__main__":
    main()
