"""myAISky - AI Weather & Agent Monitoring Dashboard backend"""
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import requests
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import database

log = logging.getLogger("myaisky")
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()
    yield


app = FastAPI(title="myAISky", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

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


class WeatherLog(BaseModel):
    id: int
    temperature: float
    condition: str
    timestamp: str


def _fetch_kma() -> Weather:
    """기상청 초단기실황 (공공데이터포털). 환경변수 KMA_SERVICE_KEY 필요. (초안)"""
    key = os.getenv("KMA_SERVICE_KEY")
    if not key:
        raise RuntimeError("KMA_SERVICE_KEY not set")
    now = datetime.now()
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
    w = fetch_weather()
    try:
        database.insert_log(w.temperature, w.condition)
    except Exception:
        log.exception("weather log insert failed")
    return w


@app.get("/api/logs", response_model=list[WeatherLog])
def api_logs(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    return database.get_logs(limit)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
