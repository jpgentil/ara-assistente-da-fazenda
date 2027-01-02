from datetime import date, timedelta
from decimal import Decimal

from django.test import SimpleTestCase
from hypothesis import example, given, settings
from hypothesis import strategies as st

from assistant.expense_query import UnsupportedQuestion, parse_expense_query
from assistant.records import RECORDS
from extraction.dates import MONTHS, read_expected_date, read_past_date
from extraction.fake import FakeExtractor
from extraction.values import (
    NUMBER_RE,
    read_count_answer,
    read_decimal_answer,
    read_lot_answer,
    read_lots,
    read_money,
)
from scripts.check_single_reader import findings

TODAY = date(2027, 1, 2)
FIXED = settings(max_examples=400, derandomize=True, database=None, deadline=None)
SPOKEN = st.text(alphabet="0123456789.,/- lotedianãsuçhjr$º", max_size=40)


def grouped(number: int) -> str:
    return f"{number:,}".replace(",", ".")


class SpokenNumberTests(SimpleTestCase):
    @FIXED
    @given(st.integers(1, 9_999_999), st.sampled_from(["", ",5", ",50", ",05", ".5", ".50"]))
    def test_written_number_is_the_number_read(self, whole, cents):
        value = Decimal(f"{whole}{cents.replace(',', '.')}")
        texts = [f"{whole}{cents}"]
        if not cents.startswith("."):
            texts.append(f"{grouped(whole)}{cents}")
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(Decimal(read_decimal_answer(f"R$ {text}")), value)
                self.assertEqual(Decimal(read_money(f"gastei {text} reais")), value)

    @FIXED
    @given(st.integers(1, 9_999_999))
    def test_written_count_is_the_count_read(self, count):
        self.assertEqual(read_count_answer(f"{count} cabeças"), count)
        self.assertEqual(read_count_answer(grouped(count)), count)

    @FIXED
    @given(SPOKEN)
    @example("1.23.4")
    @example("-300")
    def test_any_text_gives_a_number_it_contains_or_nothing(self, text):
        found = read_decimal_answer(text)
        if found is not None:
            tokens = NUMBER_RE.findall(text)
            self.assertEqual(len(tokens), 1)
            digits = tokens[0].replace(".", "").replace(",", "")
            self.assertEqual(int(found.replace(".", "")), int(digits))

    def test_ambiguous_number_is_not_read(self):
        for text in ("1,900", "1,234.56", "1.23.4", "1234.567", "1.900,500", "0.123", "-300"):
            with self.subTest(text=text):
                self.assertIsNone(read_decimal_answer(text))
                self.assertIsNone(read_money(f"gastei {text} reais de sal"))


class SpokenLotTests(SimpleTestCase):
    @FIXED
    @given(st.integers(1, 999), st.integers(1, 999))
    def test_denied_lot_is_never_the_answer(self, denied, right):
        if denied == right:
            return
        for text in (
            f"não é do lote {denied}, é do lote {right}",
            f"é do lote {right}, não do lote {denied}",
            f"lote {denied} não, lote {right}",
        ):
            with self.subTest(text=text):
                self.assertEqual(read_lot_answer(text), right)
        for word in ("e", "ou", "a", ","):
            self.assertIsNone(read_lot_answer(f"lote {denied} {word} {right}"))

    def test_quantity_after_the_lot_is_not_another_lot(self):
        for text in (
            "lote 1, 30 cabeças e 412 quilos",
            "lote 1 e 30 bezerros",
            "lote 1 e 412 kg",
            "lote 1 e 2 mil reais",
            "lote 1, 10/11",
            "lote 1, não paguei",
        ):
            with self.subTest(text=text):
                self.assertEqual(read_lots(text).affirmed, {1})


class SpokenDateTests(SimpleTestCase):
    @FIXED
    @given(st.integers(0, 330))
    def test_written_date_is_the_date_read(self, distance):
        past, coming = TODAY - timedelta(days=distance), TODAY + timedelta(days=distance)
        for reader, day in ((read_past_date, past), (read_expected_date, coming)):
            name = MONTHS[day.month - 1]
            for text in (
                f"{day:%d/%m}",
                f"{day.day}/{day.month}/{day:%y}",
                f"{day:%d/%m/%Y}",
                f"dia {day.day} de {name}",
                f"{day.day} de {name.upper()} de {day.year}",
            ):
                with self.subTest(text=text):
                    self.assertEqual(reader(text, TODAY), day)

    @FIXED
    @given(st.integers(0, 330), st.integers(0, 330))
    def test_two_dates_are_never_chosen(self, first, second):
        if first == second:
            return
        days = [TODAY - timedelta(days=item) for item in (first, second)]
        self.assertIsNone(read_past_date(f"{days[0]:%d/%m/%Y} ou {days[1]:%d/%m}", TODAY))

    @FIXED
    @given(SPOKEN)
    def test_any_text_never_gives_a_future_event(self, text):
        found = read_past_date(text, TODAY)
        self.assertTrue(found is None or found <= TODAY)
        read_expected_date(text, TODAY)
        read_lot_answer(text)


class SameReadingEverywhereTests(SimpleTestCase):
    def opening(self, text):
        return FakeExtractor().extract(text, TODAY, []).fields

    def test_date_is_the_same_in_answer_opening_and_question(self):
        spent_on = RECORDS["expense"].field("spent_on")
        for text in (
            "hoje",
            "ontem",
            "anteontem",
            "10/11",
            "10/11/2025",
            "10/11/25",
            "dia 5",
            "dia 31",
            "dia 5/11",
            "5 de novembro",
            "dia 5 de novembro",
            "1º de março de 2025",
            "29/02",
            "31/02",
            "ontem ou hoje",
            "hoje não, ontem",
            "10/11 ou 12/11",
        ):
            with self.subTest(text=text):
                answer = spent_on.read_answer(text, TODAY)
                opening = self.opening(f"Gastei 50 reais de sal {text}").get("spent_on")
                self.assertEqual(opening, answer)
                try:
                    period = parse_expense_query(f"quanto gastei {text}", TODAY).period
                except UnsupportedQuestion:
                    self.assertIsNone(answer)
                else:
                    self.assertEqual(period.start.isoformat(), answer)

    def test_number_and_lot_are_the_same_in_answer_and_opening(self):
        amount = RECORDS["expense"].field("amount")
        for text in ("300", "1.900", "1.900,50", "412,5", "1900.50", "1,900", "1.23.4", "-300"):
            with self.subTest(text=text):
                opening = self.opening(f"Gastei {text} reais de sal").get("amount")
                self.assertEqual(opening, amount.read_answer(text, TODAY))
        for text in (
            "lote 2",
            "não é do lote 1, é do lote 2",
            "é do lote 2, não do lote 1",
            "não é do lote 1",
            "lote 1 ou lote 2",
            "lote 1, 2 e 3",
        ):
            with self.subTest(text=text):
                opening = self.opening(f"Gastei 50 reais de sal, {text}").get("lot_code")
                self.assertEqual(opening, read_lot_answer(text))


class SingleReaderCheckTests(SimpleTestCase):
    def test_reading_digits_elsewhere_is_refused(self):
        self.assertEqual(findings('import re\nLOT = re.compile(r"lote (\\d+)")\n'), [2])
        self.assertEqual(findings('LOT = f"[0-9]+{1}"\n'), [1])
        self.assertEqual(findings('NAME = "lote"\n'), [])
