from datetime import date

from extraction.schema import Extraction


class Extractor:
    def extract(
        self, text: str, today: date, lots: list[dict], pastures: list[dict] | None = None
    ) -> Extraction:
        raise NotImplementedError
