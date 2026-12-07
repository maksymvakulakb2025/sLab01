"""Консольна утиліта: запис про вразливість NVD і звіт за правилом варіанта."""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import requests

from labs.lab04 import analysis, api_client
from shared.student import VARIANT_NUMBER

CVE_PATTERN = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}")


def cve_argument(value: str) -> str:
    """Перевірити формат ідентифікатора CVE (регістр має значення)."""
    if CVE_PATTERN.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(
            "очікується формат CVE-РРРР-NNNN, наприклад CVE-2021-44228"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    """Створити парсер аргументів командного рядка."""
    parser = argparse.ArgumentParser(
        description="Звіт про вразливість із NVD за правилом варіанта."
    )
    parser.add_argument("--cve", required=True, type=cve_argument)
    parser.add_argument(
        "--input", help="шлях до локальної відповіді NVD (без мережевих запитів)"
    )
    return parser


def load_response(path: str | Path) -> Any:
    """Прочитати JSON-файл у кодуванні UTF-8."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _fail(message: str, code: int = 1) -> int:
    """Вивести повідомлення про помилку в stderr і повернути код завершення."""
    print(f"Помилка: {message}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    """Виконати утиліту й повернути код завершення (0, 1 або 2)."""
    variant = VARIANT_NUMBER
    if isinstance(variant, bool) or not isinstance(variant, int):
        return _fail("номер варіанта має бути цілим числом від 1 до 15.", 2)
    if not 1 <= variant <= 15:
        return _fail("номер варіанта має бути цілим числом від 1 до 15.", 2)
    args = build_parser().parse_args(argv)
    try:
        if args.input:
            payload = load_response(args.input)
        else:
            payload = api_client.fetch_response(args.cve)
        record = analysis.extract_record(payload, args.cve)
        report = analysis.build_report(record, args.cve, variant)
    except requests.exceptions.HTTPError as error:
        status = getattr(error.response, "status_code", None)
        return _fail(f"NVD повернув HTTP-помилку, код статусу: {status}.")
    except requests.exceptions.Timeout:
        return _fail("перевищено час очікування відповіді NVD.")
    except requests.exceptions.ConnectionError:
        return _fail("не вдалося з'єднатися з NVD.")
    except (json.JSONDecodeError, requests.exceptions.JSONDecodeError):
        return _fail("відповідь не є коректним JSON.")
    except requests.exceptions.RequestException:
        return _fail("запит до NVD не вдався.")
    except UnicodeDecodeError:
        return _fail("файл має бути в кодуванні UTF-8.")
    except OSError:
        return _fail(f"не вдалося прочитати файл {args.input}.")
    except ValueError as error:
        return _fail(f"некоректні дані: {error}")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
