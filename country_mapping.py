"""
Соответствие стран (рус/англ) к основной валюте; также можно ввести 3-буквенный ISO-код.
"""
import re
import unicodedata
from typing import Optional, Tuple

COUNTRY_TO_CCY: dict[str, str] = {
    "россия": "RUB", "рф": "RUB", "russia": "RUB", "russian federation": "RUB",
    "беларусь": "BYN", "белоруссия": "BYN", "belarus": "BYN",
    "украина": "UAH", "ukraine": "UAH",
    "молдова": "MDL", "moldova": "MDL",
    "грузия": "GEL", "georgia": "GEL",
    "армения": "AMD", "armenia": "AMD",
    "азербайджан": "AZN", "azerbaijan": "AZN",
    "казахстан": "KZT", "kazakhstan": "KZT",
    "узбекистан": "UZS", "uzbekistan": "UZS",
    "туркменистан": "TMT", "turkmenistan": "TMT",
    "кыргызстан": "KGS", "kyrgyzstan": "KGS", "киргизия": "KGS",
    "таджикистан": "TJS", "tajikistan": "TJS",
    "сша": "USD", "америка": "USD", "us": "USD", "usa": "USD",
    "united states": "USD", "united states of america": "USD",
    "канада": "CAD", "canada": "CAD",
    "мексика": "MXN", "mexico": "MXN",
    "китай": "CNY", "кнр": "CNY", "china": "CNY",
    "япония": "JPY", "japan": "JPY",
    "корея": "KRW", "южная корея": "KRW", "south korea": "KRW", "korea": "KRW",
    "тайвань": "TWD", "taiwan": "TWD",
    "гонконг": "HKD", "hong kong": "HKD",
    "сингапур": "SGD", "singapore": "SGD",
    "малайзия": "MYR", "malaysia": "MYR",
    "тайланд": "THB", "таиланд": "THB", "thailand": "THB",
    "вьетнам": "VND", "vietnam": "VND",
    "индонезия": "IDR", "indonesia": "IDR",
    "индия": "INR", "india": "INR",
    "турция": "TRY", "туреччина": "TRY", "turkey": "TRY", "türkiye": "TRY",
    "оаэ": "AED", "дубаи": "AED", "эмираты": "AED", "uae": "AED", "dubai": "AED", "emirates": "AED",
    "иордания": "JOD", "jordan": "JOD",
    "израиль": "ILS", "israel": "ILS",
    "египет": "EGP", "egypt": "EGP",
    "тунис": "TND", "tunisia": "TND",
    "марокко": "MAD", "morocco": "MAD",
    "юар": "ZAR", "south africa": "ZAR",
    "кения": "KES", "kenya": "KES",
    "норвегия": "NOK", "norway": "NOK",
    "швеция": "SEK", "sweden": "SEK",
    "дания": "DKK", "denmark": "DKK",
    "великобритания": "GBP", "британия": "GBP", "uk": "GBP", "england": "GBP",
    "united kingdom": "GBP",
    "швейцария": "CHF", "switzerland": "CHF", "suisse": "CHF",
    "польша": "PLN", "poland": "PLN",
    "чехия": "CZK", "czechia": "CZK", "czech republic": "CZK",
    "словакия": "EUR", "slovakia": "EUR",
    "венгрия": "HUF", "hungary": "HUF",
    "румыния": "RON", "romania": "RON",
    "болгария": "BGN", "bulgaria": "BGN",
    "сербия": "RSD", "serbia": "RSD",
    "хорватия": "EUR", "croatia": "EUR",
    "словения": "EUR", "slovenia": "EUR",
    "греция": "EUR", "greece": "EUR",
    "кипр": "EUR", "cyprus": "EUR",
    "мальта": "EUR", "malta": "EUR",
    "италия": "EUR", "italy": "EUR",
    "испания": "EUR", "spain": "EUR",
    "португалия": "EUR", "portugal": "EUR",
    "франция": "EUR", "france": "EUR",
    "германия": "EUR", "germany": "EUR", "deutschland": "EUR",
    "нидерланды": "EUR", "голландия": "EUR", "netherlands": "EUR",
    "бельгия": "EUR", "belgium": "EUR",
    "австрия": "EUR", "austria": "EUR",
    "финляндия": "EUR", "finland": "EUR",
    "ирландия": "EUR", "ireland": "EUR",
    "эстония": "EUR", "estonia": "EUR", "eesti": "EUR",
    "литва": "EUR", "lithuania": "EUR",
    "латвия": "EUR", "latvia": "EUR",
    "australia": "AUD", "австралия": "AUD",
    "new zealand": "NZD", "новая зеландия": "NZD",
    "бразилия": "BRL", "brazil": "BRL",
    "аргентина": "ARS", "argentina": "ARS",
    "чили": "CLP", "chile": "CLP",
    "уругвай": "UYU", "uruguay": "UYU",
    "колумбия": "COP", "colombia": "COP",
}

# Названия валют для отображения в боте (рус.): ISO 4217 → краткое пояснение.
CCY_NAME_RU: dict[str, str] = {
    "RUB": "Российский рубль",
    "BYN": "Белорусский рубль",
    "UAH": "Украинская гривна",
    "MDL": "Молдавский лей",
    "GEL": "Грузинский лари",
    "AMD": "Армянский драм",
    "AZN": "Азербайджанский манат",
    "KZT": "Тенге",
    "UZS": "Сум (Узбекистан)",
    "TMT": "Туркменский манат",
    "KGS": "Сом (Киргизия)",
    "TJS": "Сомони",
    "USD": "Доллар США",
    "CAD": "Канадский доллар",
    "MXN": "Мексиканский песо",
    "CNY": "Китайский юань",
    "JPY": "Иена",
    "KRW": "Вона",
    "TWD": "Новый тайваньский доллар",
    "HKD": "Гонконгский доллар",
    "SGD": "Сингапурский доллар",
    "MYR": "Малайзийский ринггит",
    "THB": "Тайский бат",
    "VND": "Донг",
    "IDR": "Рупия (Индонезия)",
    "INR": "Индийская рупия",
    "TRY": "Турецкая лира",
    "AED": "Дирхам ОАЭ",
    "JOD": "Иорданский динар",
    "ILS": "Новый шекель",
    "EGP": "Египетский фунт",
    "TND": "Тунисский динар",
    "MAD": "Марокканский дирхам",
    "ZAR": "Рэнд",
    "KES": "Кенийский шиллинг",
    "NOK": "Норвежская крона",
    "SEK": "Шведская крона",
    "DKK": "Датская крона",
    "GBP": "Фунт стерлингов",
    "CHF": "Швейцарский франк",
    "PLN": "Злотый",
    "CZK": "Крона (Чехия)",
    "EUR": "Евро",
    "HUF": "Форинт",
    "RON": "Новая лея",
    "BGN": "Лев",
    "RSD": "Сербский динар",
    "AUD": "Австралийский доллар",
    "NZD": "Новозеландский доллар",
    "BRL": "Бразильский реал",
    "ARS": "Аргентинское песо",
    "CLP": "Чилийское песо",
    "UYU": "Уругвайское песо",
    "COP": "Колумбийское песо",
}


def currency_ru_name(code: str) -> str:
    """Краткое русское наименование валюты по ISO 4217."""
    c = (code or "").strip().upper()
    if not c or len(c) != 3:
        return "—"
    return CCY_NAME_RU.get(c, c)


def _norm_key(s: str) -> str:
    s = " ".join(s.strip().split())
    return unicodedata.normalize("NFC", s).lower()


def resolve_country_to_currency(name: str) -> Tuple[Optional[str], Optional[str]]:
    """
    (currency_code, error_message). Принимает страну или 3-буквенный ISO-код валюты.
    """
    raw = name.strip()
    if not raw:
        return None, "Пустой ввод. Напишите страну (например, Россия) или код валюты (RUB)."

    t = _norm_key(raw)
    if re.fullmatch(r"[a-z]{3}", t):
        return t.upper(), None

    if t in COUNTRY_TO_CCY:
        return COUNTRY_TO_CCY[t], None

    return None, (
        "Не смог сопоставить с валютой. Попробуйте другое написание страны "
        "или укажите трёхбуквенный код валюты (например RUB, CNY, EUR)."
    )
