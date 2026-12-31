from django.conf import settings

from extraction.base import Extractor
from extraction.fake import FakeExtractor
from extraction.openai_provider import OpenAIExtractor


def get_extractor() -> Extractor:
    if settings.EXTRACTION_PROVIDER == "openai":
        return OpenAIExtractor()
    return FakeExtractor()
