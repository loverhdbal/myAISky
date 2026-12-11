"""myAISky - AI Weather & Agent Monitoring Dashboard backend"""
import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import requests
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import database

log = logging.getLogger("myaisky")
COLLECT_INTERVAL_SEC = 600  # 서버 측 수집 주기 (10분)
ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"


def _load_env(path: Path) -> None:
    """프로젝트 루트의 .env(KEY=VALUE)를 읽어 환경변수로 설정 (git 제외 파일)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"\''))


_load_env(ROOT_DIR / ".env")


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.init_db()
    task = asyncio.create_task(_collector_loop(COLLECT_INTERVAL_SEC))
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="myAISky", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

# 서울 기준 기상청 격자(nx, ny)
KMA_SOURCE = "Korea Meteorological Administration (KMA)"
KMA_NX, KMA_NY = 55, 127
KMA_BASE = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"
KMA_NCST_URL = f"{KMA_BASE}/getUltraSrtNcst"
KMA_FCST_URL = f"{KMA_BASE}/getUltraSrtFcst"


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


PTY_TEXT = {1: "비", 2: "비/눈", 3: "눈", 5: "빗방울", 6: "빗방울/눈날림", 7: "눈날림"}
SKY_TEXT = {1: "맑음", 3: "구름많음", 4: "흐림"}


class KmaError(Exception):
    """기상청 호출 실패 (kind: timeout/network/auth/http/parse/result)."""

    def __init__(self, kind: str, msg: str):
        super().__init__(f"[{kind}] {msg}")
        self.kind = kind


_last_good: Weather | None = None  # 마지막 정상 KMA 값 (메모리 캐시)
CACHE_TAG = " [cached]"


def _kma_items(url: str, base: datetime, num_rows: int) -> list[dict]:
    key = os.getenv("KMA_SERVICE_KEY")
    if not key:
        raise RuntimeError("KMA_SERVICE_KEY not set")
    params = {
        "serviceKey": key, "pageNo": 1, "numOfRows": num_rows, "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"), "base_time": base.strftime("%H%M"),
        "nx": KMA_NX, "ny": KMA_NY,
    }
    r = None
    for attempt in (1, 2):  # 타임아웃만 1회 재시도
        try:
            r = requests.get(url, params=params, timeout=5)
            break
        except requests.Timeout:
            if attempt == 2:
                raise KmaError("timeout", "request timed out after retry")
        except requests.RequestException as e:
            raise KmaError("network", type(e).__name__)
    try:
        r.raise_for_status()
    except requests.HTTPError:
        code = r.status_code
        kind = "auth" if code in (401, 403) else "http"
        raise KmaError(kind, f"HTTP {code}")  # URL/키는 로그에 남기지 않음
    try:
        resp = r.json()["response"]
        header = resp["header"]
    except (ValueError, KeyError, TypeError):
        raise KmaError("parse", "invalid JSON/response structure")
    if header.get("resultCode") != "00":
        raise KmaError("result", f"resultCode={header.get('resultCode')} resultMsg={header.get('resultMsg')}")
    try:
        return resp["body"]["items"]["item"]
    except (KeyError, TypeError):
        raise KmaError("parse", "items missing or empty")


def _fetch_kma() -> Weather:
    """기상청 초단기실황(기온·습도·풍속·강수형태) + 초단기예보(하늘상태) 연동."""
    now = datetime.now()
    # 실황: 매시 정각 생성, 약 10분 후 제공. 날짜 경계는 timedelta로 처리
    ncst_base = (now - timedelta(minutes=10)).replace(minute=0, second=0, microsecond=0)
    v = {i["category"]: float(i["obsrValue"]) for i in _kma_items(KMA_NCST_URL, ncst_base, 10)}

    cond = PTY_TEXT.get(int(v.get("PTY", 0)))
    if cond is None:  # 강수 없음 -> 초단기예보의 하늘상태(SKY)로 보강
        cond = "맑음/구름"
        try:
            t = now - timedelta(minutes=45)
            fbase = t.replace(minute=30, second=0, microsecond=0)
            if t.minute < 30:
                fbase -= timedelta(hours=1)
            sky = [i for i in _kma_items(KMA_FCST_URL, fbase, 60) if i["category"] == "SKY"]
            if sky:
                cond = SKY_TEXT.get(int(min(sky, key=lambda i: i["fcstTime"])["fcstValue"]), cond)
        except Exception:
            log.warning("KMA SKY lookup failed", exc_info=True)
    return Weather(temperature=v["T1H"], condition=cond, humidity=v.get("REH"),
                   wind=v.get("WSD"), source=KMA_SOURCE, updated_at=now.isoformat(timespec="seconds"))


def fetch_weather() -> Weather:
    """기상청(KMA) 조회, 실패 시 샘플 값으로 폴백."""
    global _last_good
    try:
        w = _fetch_kma()
        _last_good = w
        return w
    except KmaError as e:
        log.warning("KMA fetch failed kind=%s: %s", e.kind, e)
    except Exception:
        log.warning("KMA fetch failed (unexpected)", exc_info=True)
    if _last_good is not None:
        log.warning("using cached KMA value from %s", _last_good.updated_at)
        return _last_good.model_copy(update={
            "source": KMA_SOURCE + CACHE_TAG,
            "condition": f"{_last_good.condition} (캐시)",
        })
    return Weather(temperature=18.0, condition="맑음 (샘플)", humidity=55, wind=2.0,
                   source="sample", updated_at=datetime.now().isoformat(timespec="seconds"))


def collect_weather() -> Weather:
    """날씨 조회 + DB 적재 (API 핸들러와 백그라운드 수집 루프가 공유)."""
    w = fetch_weather()
    if w.source == KMA_SOURCE:  # sample/캐시 값은 DB에 적재하지 않음
        try:
            database.insert_log(w.temperature, w.condition)
        except Exception:
            log.exception("weather log insert failed")
    return w


async def _collector_loop(interval: float) -> None:
    """서버 측 주기 수집: 시작 즉시 1회 후 interval초마다 반복. 예외가 나도 루프는 유지."""
    while True:
        try:
            await asyncio.to_thread(collect_weather)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("collector iteration failed")
        await asyncio.sleep(interval)


@app.get("/api/weather", response_model=Weather)
def api_weather() -> Weather:
    return collect_weather()


@app.get("/api/logs", response_model=list[WeatherLog])
def api_logs(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    return database.get_logs(limit)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
