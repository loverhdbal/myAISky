"""myAISky - AI Weather & Agent Monitoring Dashboard (1교시 백엔드)"""
import os
from datetime import datetime
from pathlib import Path

import requests
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="myAISky")
app.mount("/images", StaticFiles(directory=BASE_DIR / "images"), name="images")

# 서울 기준 좌표 / 기상청 격자(nx, ny)
LAT, LON = 37.5665, 126.9780
KMA_NX, KMA_NY = 60, 127
KMA_URL = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
WMO_CODES = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개",
    51: "이슬비", 53: "이슬비", 55: "이슬비", 61: "비", 63: "비", 65: "강한 비",
    71: "눈", 73: "눈", 75: "강한 눈", 80: "소나기", 81: "소나기", 82: "강한 소나기",
    95: "뇌우",
}


class Weather(BaseModel):
    temperature: float
    condition: str
    humidity: float | None = None
    wind: float | None = None
    source: str
    updated_at: str


def _fetch_kma() -> Weather:
    """기상청 초단기실황 (공공데이터포털). 환경변수 KMA_SERVICE_KEY 필요. (초안)"""
    key = os.getenv("KMA_SERVICE_KEY")
    if not key:
        raise RuntimeError("KMA_SERVICE_KEY not set")
    now = datetime.now()
    # 실황은 매시 정각 생성, 10분 이후 제공 -> 안전하게 이전 시각 사용
    hour = now.hour if now.minute >= 10 else (now.hour - 1) % 24
    params = {
        "serviceKey": key, "pageNo": 1, "numOfRows": 10, "dataType": "JSON",
        "base_date": now.strftime("%Y%m%d"), "base_time": f"{hour:02d}00",
        "nx": KMA_NX, "ny": KMA_NY,
    }
    r = requests.get(KMA_URL, params=params, timeout=5)
    r.raise_for_status()
    items = r.json()["response"]["body"]["items"]["item"]
    v = {i["category"]: float(i["obsrValue"]) for i in items}
    pty = int(v.get("PTY", 0))
    cond = {0: "맑음/구름", 1: "비", 2: "비/눈", 3: "눈", 5: "빗방울", 6: "빗방울눈날림", 7: "눈날림"}.get(pty, "알 수 없음")
    return Weather(temperature=v["T1H"], condition=cond, humidity=v.get("REH"),
                   wind=v.get("WSD"), source="KMA", updated_at=now.isoformat(timespec="seconds"))


def _fetch_open_meteo() -> Weather:
    """키가 필요 없는 공개 날씨 API (폴백)."""
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={"latitude": LAT, "longitude": LON,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "timezone": "Asia/Seoul"},
        timeout=5,
    )
    r.raise_for_status()
    c = r.json()["current"]
    return Weather(temperature=c["temperature_2m"],
                   condition=WMO_CODES.get(c["weather_code"], "알 수 없음"),
                   humidity=c["relative_humidity_2m"], wind=c["wind_speed_10m"],
                   source="Open-Meteo", updated_at=datetime.now().isoformat(timespec="seconds"))


def fetch_weather() -> Weather:
    """기상청 -> Open-Meteo -> 샘플 순으로 시도."""
    for fn in (_fetch_kma, _fetch_open_meteo):
        try:
            return fn()
        except Exception:
            continue
    return Weather(temperature=18.0, condition="맑음 (샘플)", humidity=55, wind=2.0,
                   source="sample", updated_at=datetime.now().isoformat(timespec="seconds"))


@app.get("/api/weather", response_model=Weather)
def api_weather() -> Weather:
    return fetch_weather()


HTML = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>myAISky</title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;font-family:'Pretendard','Segoe UI','Malgun Gothic',sans-serif;color:#2b2b2b;
 background-image:url('/images/sky.jpg');background-size:cover;background-position:center;background-attachment:fixed;padding:32px 16px}
.container{max-width:1200px;margin:0 auto;background:rgba(248,245,238,.93);border-radius:24px;padding:28px 32px;
 box-shadow:0 12px 40px rgba(0,0,0,.18)}
header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:24px}
h1{margin:0;font-size:32px;letter-spacing:-.5px}
.sub{color:#7a7468;margin-top:4px;font-size:14px}
.badge{background:#e3f1e4;color:#2e7d32;padding:8px 16px;border-radius:999px;font-weight:600;font-size:13px}
.badge::before{content:'';display:inline-block;width:8px;height:8px;border-radius:50%;background:#43a047;margin-right:8px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:20px}
.card{background:#fff;border-radius:16px;padding:18px 20px;box-shadow:0 4px 14px rgba(0,0,0,.06)}
.stat .label{font-size:12px;color:#8a8478}.stat .value{font-size:28px;font-weight:700;margin-top:6px}
.main{display:grid;grid-template-columns:1.4fr 1fr;gap:20px;margin-bottom:20px}
h2{margin:0 0 12px;font-size:17px}
#trend{width:100%;height:160px}
.log{background:#2d2f33;color:#d8d8d8;border-radius:16px;padding:18px 20px;font-family:Consolas,monospace;font-size:13px;
 min-height:300px;max-height:360px;overflow:auto;box-shadow:0 4px 14px rgba(0,0,0,.2)}
.log h2{color:#fff;font-family:inherit}.log .t{color:#8ab4f8}.log div{margin-bottom:6px}
.panel{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
button{border:0;border-radius:12px;padding:12px 22px;font-size:14px;font-weight:600;cursor:pointer;background:#3d6fb6;color:#fff}
button.alt{background:#e8e2d4;color:#4a463e}button:hover{opacity:.88}
@media(max-width:800px){.stats{grid-template-columns:1fr 1fr}.main{grid-template-columns:1fr}}
</style></head><body>
<div class="container">
 <header>
  <div><h1>myAISky</h1><div class="sub">AI Weather &amp; Agent Monitoring Dashboard</div></div>
  <div class="badge">24/7 Sandbox Active</div>
 </header>
 <section class="stats">
  <div class="card stat"><div class="label">현재 기온</div><div class="value" id="s-temp">--</div></div>
  <div class="card stat"><div class="label">날씨 상태</div><div class="value" id="s-cond">--</div></div>
  <div class="card stat"><div class="label">습도</div><div class="value" id="s-hum">--</div></div>
  <div class="card stat"><div class="label">풍속</div><div class="value" id="s-wind">--</div></div>
 </section>
 <section class="main">
  <div class="card"><h2>실시간 기상 데이터 분석 · 온도 트렌드</h2>
   <div class="sub" id="meta" style="margin-bottom:10px">데이터 불러오는 중...</div>
   <svg id="trend" viewBox="0 0 400 160" preserveAspectRatio="none"></svg></div>
  <div class="log" id="log"><h2>AI 에이전트 실시간 로그</h2></div>
 </section>
 <section class="card"><h2>Manual Control Panel</h2>
  <div class="panel"><button onclick="syncData()">데이터 동기화</button>
  <button class="alt" onclick="makeReport()">리포트 생성</button></div></section>
</div>
<script>
const temps=[];
function log(msg){const l=document.getElementById('log'),d=document.createElement('div');
 d.innerHTML='<span class="t">['+new Date().toLocaleTimeString()+']</span> '+msg;l.appendChild(d);l.scrollTop=l.scrollHeight}
function draw(){const s=document.getElementById('trend');if(temps.length<2){s.innerHTML='';return}
 const mn=Math.min(...temps)-1,mx=Math.max(...temps)+1,
 pts=temps.map((t,i)=>(i/(temps.length-1)*400)+','+(150-(t-mn)/(mx-mn)*140)).join(' ');
 s.innerHTML='<polyline fill="none" stroke="#3d6fb6" stroke-width="3" points="'+pts+'"/>'}
async function syncData(){log('날씨 데이터 동기화 요청...');
 try{const w=await (await fetch('/api/weather')).json();
  document.getElementById('s-temp').textContent=w.temperature+'°C';
  document.getElementById('s-cond').textContent=w.condition;
  document.getElementById('s-hum').textContent=(w.humidity??'--')+'%';
  document.getElementById('s-wind').textContent=(w.wind??'--')+' m/s';
  document.getElementById('meta').textContent='출처: '+w.source+' · 갱신 '+w.updated_at;
  temps.push(w.temperature);if(temps.length>20)temps.shift();draw();
  log('동기화 완료 ('+w.source+') '+w.temperature+'°C, '+w.condition)}
 catch(e){log('오류: 동기화 실패')}}
function makeReport(){log('리포트 생성 요청 접수 (1교시: UI 초안)')}
log('에이전트 시작, 샌드박스 연결됨');syncData();setInterval(syncData,60000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML


if __name__ == "__main__":
    print("서버 실행: uvicorn app:app --reload --host 0.0.0.0 --port 8000")
    print("브라우저: http://localhost:8000  |  API: http://localhost:8000/api/weather")
