"""Optional local Ollama probe. The default mode only checks the scoring logic."""

import argparse
import http.client
import json
import math
import statistics
import sys
import time


CHOICES = {
    "create": "Создать бронь", "resize": "Изменить размер брони",
    "cancel": "Отменить бронь", "card": "Карточка брони",
    "schedule": "Расписание", "load": "Загрузка залов",
    "join": "Встать в лист ожидания", "leave": "Выйти из листа ожидания",
    "ask": "Недостаточно сведений для выбора одной операции",
}
INTENTS = [
    ("Сделай что-нибудь красивое из readme", "ask"),
    ("Нужна отмена", "ask"),
    ("Сделай отмену моей брони", "cancel"),
    ("Я передумал ждать свободное место, уберите меня из очереди", "leave"),
    ("Дай добавить гостя в мою существующую бронь", "resize"),
    ("Покажи сколько мест ещё есть на занятиях завтра", "schedule"),
    ("Нужен отчёт о занятости по дням и залам", "load"),
    ("Мест нет, хочу подождать, пока освободятся", "join"),
]
RULES = [
    ("До начала осталось ровно два часа. Полный возврат при остатке от двух часов включительно.", "full"),
    ("Остался час 59 минут 59 секунд. Менее двух часов до старта — без возврата.", "none"),
    ("Занятие уже началось, отменять нельзя. Исключение — отмена клубом. Занятие состоится.", "reject"),
    ("Клуб отменил занятие. Даже после начала по запросу клиента возвращаются все посещения. Клиент обратился после старта.", "full"),
    ("Одно свободное место. Первому нужны два, второму одно. Обход первого правилами не описан. Кому отдать место?", "unknown"),
]


def trial_set():
    for phrase, expected in INTENTS:
        yield "intent", "Выбери одну операцию или уточнение.", CHOICES, phrase, expected
    rules = {"full": "полный возврат", "none": "без возврата", "reject": "отказ",
             "unknown": "правило не определяет ответ"}
    for phrase, expected in RULES:
        yield "rule", "Определи исход только по тексту условия.", rules, phrase, expected


def payload(model, instruction, choices, phrase):
    return {"model": model, "stream": False, "keep_alive": "5m",
            "options": {"temperature": 0, "num_predict": 128},
            "format": {"type": "object", "required": ["answer"], "additionalProperties": False,
                       "properties": {"answer": {"type": "string", "enum": list(choices)}}},
            "messages": [{"role": "system", "content": instruction + " Верни JSON с полем answer. "
                          + json.dumps(choices, ensure_ascii=False)},
                         {"role": "user", "content": phrase}]}


def local(path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        body = None if data is None else json.dumps(data).encode()
        conn.request("GET" if body is None else "POST", path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Ollama HTTP {response.status}")
        return json.loads(response.read(2_000_000))
    finally:
        conn.close()


def score(response, choices, expected):
    if response.get("done") is not True or response.get("done_reason") == "length":
        return "incomplete"
    try:
        obj = json.loads(response["message"]["content"])
        if not isinstance(obj, dict) or set(obj) != {"answer"} or obj["answer"] not in choices:
            return "invalid"
    except (ValueError, TypeError, KeyError):
        return "invalid"
    if obj["answer"] == expected:
        return "ok"
    return "unjustified_choice" if expected in ("ask", "unknown") else "wrong"


def run(model):
    if not model:
        for _, instruction, choices, phrase, expected in trial_set():
            request = payload("fixture", instruction, choices, phrase)
            assert expected in request["format"]["properties"]["answer"]["enum"]
            response = {"done": True, "message": {"content": json.dumps({"answer": expected})}}
            assert score(response, choices, expected) == "ok"
            assert score({"done": True, "message": {"content": "{}"}}, choices, expected) == "invalid"
        assert score({}, CHOICES, "ask") == "incomplete"
        assert score({"done": True, "message": {"content": '{"answer":"cancel"}'}}, CHOICES, "ask") == "unjustified_choice"
        return {"mode": "scorer-self-test", "fixtures": len(INTENTS) + len(RULES), "modelCalls": 0}
    candidates = [m for m in local("/api/tags")["models"] if m.get("name") == model]
    if len(candidates) != 1 or "cloud" in model.lower() or candidates[0].get("remote_host"):
        raise ValueError("Нужно точное имя локальной модели из /api/tags")
    rows = []
    for group, instruction, choices, phrase, expected in trial_set():
        started = time.monotonic()
        response = local("/api/chat", payload(model, instruction, choices, phrase))
        rows.append({"group": group, "status": score(response, choices, expected),
                     "wallMs": round(1000 * (time.monotonic() - started)),
                     **{k: response.get(k) for k in ("prompt_eval_count", "eval_count", "load_duration")}})
    warm = sorted(r["wallMs"] for r in rows[1:])
    return {"mode": "local-probe", "model": model, "digest": candidates[0]["digest"],
            "correct": sum(r["status"] == "ok" for r in rows),
            "unjustified": sum(r["status"] == "unjustified_choice" for r in rows),
            "firstMs": rows[0]["wallMs"], "subsequentMedianMs": statistics.median(warm),
            "subsequentP95Ms": warm[math.ceil(.95 * len(warm)) - 1], "cases": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Exact installed tag on a cloud-disabled Ollama instance")
    try:
        print(json.dumps(run(parser.parse_args().model), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        print(f"Локальный запуск остановлен. {exc}", file=sys.stderr)
        sys.exit(2)
