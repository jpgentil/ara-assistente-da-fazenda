from datetime import date, datetime
from zoneinfo import ZoneInfo

FARM_TZ = ZoneInfo("America/Boa_Vista")


def today() -> date:
    return farm_date(datetime.now(FARM_TZ))


def farm_date(moment: datetime) -> date:
    return moment.astimezone(FARM_TZ).date()
