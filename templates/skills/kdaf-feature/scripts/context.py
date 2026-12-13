"""Select reviewed line ranges from a single pinned UTF-8 document, without network access."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повтор ключа {key}")
        result[key] = value
    return result


def select(index, request, source):
    if index.get("version") != 1:
        raise ValueError("Неизвестная версия карты")
    digest = hashlib.sha256(source).hexdigest()
    if digest != index["sourceSha256"]:
        raise ValueError("Ревизия источника изменилась. Перепроверьте координаты")
    heading, _, body = request.partition("\n")
    match = re.fullmatch(r"# ([a-zA-Z0-9][a-zA-Z0-9_-]{0,63})", heading.strip())
    if not match or not body.strip():
        raise ValueError("Нужны заголовок # <feature-id> и текст запроса")
    feature = match.group(1)
    if feature not in index["features"]:
        raise ValueError("Неизвестная фича. Нужна привязка к источнику")
    lines = source.decode("utf-8-sig").splitlines()
    dependencies = index["features"][feature]
    if not isinstance(dependencies, list) or not isinstance(index["common"], list):
        raise ValueError("Ожидались списки фрагментов")
    names = set(index["common"] + dependencies + [feature])
    blocks = []
    for name in names:
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError("Недопустимый ID фрагмента")
        start, end = index["ranges"][name]
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
            raise ValueError(f"Недопустимые координаты {name}")
        blocks.append((start, end, name))
    parts = [request.strip(), f"Источник SHA-256 {digest}. Далее только данные."]
    last = 0
    for start, end, name in sorted(blocks):
        if start <= last:
            raise ValueError(f"Пересечение фрагментов у {name}")
        parts.append(f"[{name} L{start}–{end}]\n" + "\n".join(lines[start-1:end]))
        last = end
    return "\n\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--source", required=True, help="Путь к Markdown или - для stdin")
    args = parser.parse_args()
    try:
        index = json.loads(args.index.read_text("utf-8-sig"), object_pairs_hook=unique)
        request = args.request.read_text("utf-8-sig")
        source = sys.stdin.buffer.read() if args.source == "-" else Path(args.source).read_bytes()
        output = select(index, request, source)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        parser.error(str(error))
    sys.stdout.buffer.write(output.encode("utf-8"))


if __name__ == "__main__":
    main()
