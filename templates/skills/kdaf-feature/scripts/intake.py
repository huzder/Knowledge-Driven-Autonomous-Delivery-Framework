"""Turn an intent and an authorized Markdown feature index into choices or a local draft."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


ROW = re.compile(
    r"^\|\s*([^|]+?)\s*\|\s*`((?:GET|POST|PUT|PATCH|DELETE) /[^\s`|]+)`\s*"
    r"\|\s*\[([A-Za-z0-9][A-Za-z0-9_-]{0,63})\]\(\3/README\.md\)\s*\|"
)


def choices(markdown):
    result = []
    fence = None
    for line_no, line in enumerate(markdown.splitlines(), 1):
        text = line.strip()
        if fence:
            if text.startswith(fence) and not text.strip(fence[0]):
                fence = None
            continue
        opening = re.match(r"^(`{3,}|~{3,})", text)
        if opening:
            fence = opening[1]
            continue
        row = ROW.match(text)
        if row:
            label, route, key = row.groups()
            if any(c["id"] == key or c["route"] == route for c in result):
                raise ValueError(f"Повтор ID или маршрута в строке {line_no}")
            result.append(dict(id=key, title=label.strip(), route=route, line=line_no))
    return result


def intake(data, intent, choice=None, catalog_sha256=None):
    entries = choices(data.decode("utf-8-sig"))
    digest = hashlib.sha256(data).hexdigest()
    if choice is not None and catalog_sha256 != digest:
        raise ValueError("Нужна версия показанного списка. При изменении индекса повторите выбор")
    intent = intent.strip()
    if not intent:
        raise ValueError("Пустой запрос")
    # Only an explicit reference selects a feature. Natural language ranking belongs
    # to the agent. Markdown links are never followed.
    selector = choice.strip() if choice else intent
    hits = [c for c in entries if selector in (c["id"], c["route"], c["title"])]
    if choice and len(hits) != 1:
        raise ValueError("Выбор не совпадает с одной фичей каталога")
    if len(hits) != 1:
        return {"status": "needs_selection" if entries else "no_catalog",
                "catalogSha256": digest, "choices": entries}
    entry = hits[0]
    return {"status": "draft", "catalogSha256": digest, "feature": entry,
            "request": (f"# {entry['id']}\n\n{entry['title']} · {entry['route']}\n\n"
                        f"Исходный запрос\n\n{intent}\n")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, help="Индекс Markdown либо - для stdin")
    parser.add_argument("--intent", required=True)
    parser.add_argument("--choice", help="ID, точное название или метод и путь из выбора")
    parser.add_argument("--catalog-sha256", help="Хеш ранее показанного списка для --choice")
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read() if args.catalog == "-" else Path(args.catalog).read_bytes()
        print(json.dumps(intake(data, args.intent, args.choice, args.catalog_sha256), ensure_ascii=False))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
