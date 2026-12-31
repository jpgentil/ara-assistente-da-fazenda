from datetime import date

from extraction.schema import Extraction


class Extractor:
    def extract(self, text: str, today: date, lots: list[dict]) -> Extraction:
        raise NotImplementedError
