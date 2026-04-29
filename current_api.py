import os
from typing import Any, Optional, Tuple

import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("EXCHANGE_RATE_API_KEY")
CONVERT_URL = "http://api.exchangerate.host/convert"


def _api_error_info(data: dict) -> str:
    err: Any = data.get("error")
    if isinstance(err, dict):
        return str(err.get("info") or err.get("type") or err)
    if err is not None:
        return str(err)
    return "Неизвестная ошибка API."


def convert_currency(amount: float, from_currency: str, to_currency: str) -> Tuple[Optional[float], Optional[str]]:
    """
    Все денежные и курсовые пересчёты через единый endpoint /convert.
    Возвращает (result, None) или (None, human_message_ошибки).
    """
    if not API_KEY:
        return None, "Ключ EXCHANGE_RATE_API_KEY не задан в конфигурации (.env)."

    a = from_currency.strip().upper()
    b = to_currency.strip().upper()
    if len(a) != 3 or len(b) != 3:
        return None, "Коды валют должны быть из 3 букв (например RUB, EUR)."

    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return None, "Сумма для пересчёта указана неверно."

    params: dict = {
        "access_key": API_KEY,
        "from": a,
        "to": b,
        "amount": amt,
    }
    try:
        response = requests.get(CONVERT_URL, params=params, timeout=30)
    except requests.RequestException as e:
        return None, f"Сеть недоступна. Попробуйте позже.\n{str(e)}"
    if response.status_code != 200:
        return None, f"Сервер ответил кодом {response.status_code}."

    try:
        data: dict = response.json()
    except ValueError:
        return None, "Сервер вернул неверный формат. Повторите попытку чуть позже."

    if not data.get("success", False):
        return None, _api_error_info(data)
    r = data.get("result")
    if r is None:
        return None, "В ответе нет пересчитанной суммы — проверьте валюты (например, CNY, RUB)."

    return float(r), None


def get_rate_dest_to_home(dest_currency: str, home_currency: str) -> Tuple[Optional[float], Optional[str]]:
    """
    Сколько единиц home_currency за 1 dest_currency: convert(1, dest, home).
    """
    return convert_currency(1, dest_currency, home_currency)
