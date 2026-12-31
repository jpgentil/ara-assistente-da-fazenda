from datetime import date, datetime
from zoneinfo import ZoneInfo

FARM_TZ = ZoneInfo("America/Boa_Vista")


def today() -> date:
    return datetime.now(FARM_TZ).date()
