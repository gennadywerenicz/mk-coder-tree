# -*- coding: utf-8 -*-
"""mk-coder-tree: ТЗ нисходящим деревом ветвления к кирпичам.

Использование:
  python3 main.py version
  python3 main.py init ~/test-tree "Контроллер вентилятора"
  python3 main.py tz ~/test-tree
  python3 main.py tz ~/test-tree --answers examples/ntc-fan.answers.txt
  python3 main.py status ~/test-tree
  python3 main.py migrate ~/test-tree
  python3 main.py bricks [brick_id]
  python3 main.py run-model ~/test-tree [qwen2.5-coder:3b] [--predict 2048] [--ctx 6144]
  python3 main.py validate-model ~/test-tree
  python3 main.py run-model-files ~/test-tree [qwen2.5-coder:7b] [--strong-model qwen2.5-coder:32b]
  python3 main.py validate-model-files ~/test-tree

Один вопрос — один короткий ответ. Вариант кирпича владелец утверждает
явно («д») или отклоняет («н», тогда предлагается следующий вариант).
«не знаю» не прячется: разработка при закрытых воротах не начинается.
«назад» возвращает предыдущий вопрос.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mktree.catalog import BRICKS, GITHUB_REPO
from mktree.engine import (VERSION, AnswerError, answer, choice_of, current, gate, recommended_value,
                           queue_missing_joint_decisions, realism_warnings,
                           load_state, new_state, run_answers, save_state)
from mktree.render import card_text, write_project
from mktree import modelcheck
from mktree.tree import NODES


def format_question(state):
    item = current(state)
    if item is None:
        return "Вопросов нет. ТЗ заполнено."
    lines = []
    done_path = " → ".join(p["label"] for p in state["path"][-3:])
    if done_path:
        lines.append("Путь: ... %s" % done_path)
    if item["type"] == "node":
        node = NODES[item["id"]]
        lines.append("")
        lines.append(node["question"])
        for i, c in enumerate(node["choices"], 1):
            extra = ""
            if c["bricks"]:
                extra = "  [кирпичи: %s]" % ", ".join(c["bricks"])
            lines.append("  %d. %s%s" % (i, c["label"], extra))
        lines.append("  ?. Не знаю / решить позже (разработку это заблокирует)")
        lines.append("  другое. Экзотика вне дерева (нужна отдельная карточка)")
        lines.append("Ответ: номер варианта")
    elif item["type"] == "variant":
        brick = BRICKS[item["brick"]]
        v = brick["variants"][item["index"]]
        lines.append("")
        lines.append("Кирпич: %s (`%s`)" % (brick["title"], item["brick"]))
        lines.append("Предлагаю вариант %d из %d: %s"
                     % (item["index"] + 1, len(brick["variants"]), v["name"]))
        lines.append("  Совет: %s" % v["advice"])
        lines.append("  Когда: %s" % v["when"])
        lines.append("  Когда нельзя: %s" % v["not_when"])
        lines.append("  Карточка целиком: docs/cards/%s.md" % item["brick"])
        lines.append("  Материалы владельца: %s" % GITHUB_REPO)
        lines.append("Все варианты: " + "; ".join("%d %s" % (i+1, x["name"]) for i, x in enumerate(brick["variants"])))
        lines.append("Выбрать вариант: номер — утвердить этот, д — текущий, н — следующий, назад — предыдущий вопрос")
    elif item["type"] == "param":
        spec = item["spec"]
        lines.append("")
        lines.append("%s (диапазон дерева %s..%s %s)"
                     % (spec["question"], spec["min"], spec["max"], spec["unit"]))
        rec = recommended_value(state, spec)
        if rec is not None:
            lines.append("Рекомендую для этого объекта: %s %s. "
                         "Ответ «=» принять рекомендацию, или своя цифра. "
                         "Рекомендация не замер: стенд потом подтвердит."
                         % (rec, spec["unit"]))
        lines.append("Ответ: одна цифра, например «%s» или «%s %s». "
                     "«не знаю» заблокирует разработку."
                     % (spec["min"] if spec["min"] > 0 else 1,
                        spec["min"] if spec["min"] > 0 else 1, spec["unit"]))
    lines.append("(«назад» — предыдущий вопрос, «b» — страница темы из учебника (book))")
    return "\n".join(lines)


def _state_path(directory):
    return os.path.join(directory, "state.json")


def cmd_init(directory, title):
    if os.path.exists(_state_path(directory)):
        print("Проект уже есть: %s. Продолжай командой tz или возьми другую папку."
              % directory)
        return 1
    state = new_state(title)
    write_project(state, directory)
    print("Создан проект: %s" % directory)
    print("Дальше: python3 main.py tz %s" % directory)
    return 0


def cmd_tz(directory, answers_file=None):
    state = load_state(_state_path(directory))
    if answers_file:
        with open(answers_file, encoding="utf-8") as f:
            tokens = [ln.strip() for ln in f
                      if ln.strip() and not ln.strip().startswith("#")]
        try:
            run_answers(state, tokens)
        except AnswerError as e:
            write_project(state, directory)
            print("Ошибка в ответах: %s" % e)
            return 1
        write_project(state, directory)
        print(cmd_status_text(state, directory))
        return 0 if gate(state)[0] else 2
    while current(state) is not None:
        print(format_question(state))
        try:
            token = input("> ")
        except (EOFError, KeyboardInterrupt):
            write_project(state, directory)
            print("\nСохранено. Продолжить: python3 main.py tz %s" % directory)
            return 0
        if token.strip().lower() in ("b", "book", "у", "учебник", "тема", "помощь"):
            item = current(state)
            print("\n--- Страница темы из учебника/карточки ---")
            if item and item.get("type") == "variant":
                print(card_text(item["brick"], deep=True))
            else:
                print("Тема текущего пункта ТЗ: смотри docs/G474-REALITY-PROFILE.md и материалы владельца %s" % GITHUB_REPO)
            while True:
                print("\nНавигация по учебнику: номер темы, Enter — вернуться в то же место ТЗ")
                topics = sorted(BRICKS.items())
                for i, (bid, brick) in enumerate(topics, 1):
                    print("  %d. %s (%s)" % (i, brick["title"], bid))
                choice = input("Тема учебника> ").strip()
                if not choice:
                    break
                if choice.isdigit() and 1 <= int(choice) <= len(topics):
                    print(card_text(topics[int(choice)-1][0], deep=True))
                else:
                    print("Нет такой темы. Enter — вернуться в ТЗ.")
            continue
        try:
            answer(state, token)
        except AnswerError as e:
            print("Не принято: %s" % e)
            continue
        write_project(state, directory)
    print(cmd_status_text(state, directory))
    return 0 if gate(state)[0] else 2


def cmd_migrate(directory):
    state = load_state(_state_path(directory))
    missing = queue_missing_joint_decisions(state)
    write_project(state, directory)
    if not missing:
        print("Миграция не нужна: решения стыков уже есть в ТЗ.")
        print(cmd_status_text(state, directory))
        return 0 if gate(state)[0] else 2
    print("В старое ТЗ добавлены только новые вопросы: %s" % ", ".join(missing))
    print("Ответь на них: python3 main.py tz %s" % directory)
    return 0


def cmd_status_text(state, directory):
    ok, reasons = gate(state)
    lines = ["Проект: %s (%s)" % (state["title"], directory),
             "Путь: %s" % (" → ".join(p["label"] for p in state["path"]) or "—"),
             "Кирпичей: %d, утверждено: %d, цифр ТЗ: %d, вопросов осталось: %d"
             % (len(state["bricks"]),
                sum(1 for r in state["bricks"].values() if r["approved"] is not None),
                len(state["params"]), len(state["queue"])),
             "Ворота перед разработкой: %s" % ("ОТКРЫТЫ" if ok else "ЗАКРЫТЫ")]
    for r in reasons:
        lines.append("  - %s" % r)
    for w in realism_warnings(state):
        lines.append("  ! Реалистичность: %s" % w)
    if ok:
        lines.append("Файлы: TZ.md, RESULT.md, MODEL-PACKET.md, firmware/")
    return "\n".join(lines)


def model_defaults(model):
    """Бюджет ответа по размеру модели: время не лечит обрезанный вывод."""
    name = model.lower()
    if ":3b" in name or ":7b" in name:
        return 6144, 2048
    return 4096, 1024


def cmd_run_model(directory, model="qwen2.5-coder:14b", predict=None, ctx=None):
    import json, urllib.request
    default_ctx, default_predict = model_defaults(model)
    ctx = ctx or default_ctx
    predict = predict or default_predict
    packet = open(os.path.join(directory, "MODEL-PACKET.md"), encoding="utf-8").read()
    critical = """КРИТИЧНО, ПРОВЕРКА ОТКЛОНИТ ОТВЕТ БЕЗ ЭТОГО:
1. Все комментарии в коде только по-русски и объясняют назначение, входы, выходы,
   безопасное состояние и почему так. Английский комментарий запрещён.
2. Первый блок кода Config/config.h начинается русским комментарием назначения файла.
3. Перед каждой функцией русский комментарий. Объявления и приведения типов объясняй в скобках.
4. Placeholder, TODO, Additional tests и пустые функции запрещены.

"""
    prompt = critical + packet + """

Задача модели: напиши проект только на C, не Python.
Не повторяй ТЗ, утверждённые кирпичи, стыки, введение и план. Начни сразу с дерева файлов.
До первого блока кода максимум 15 строк. Бюджет ответа трать на код и тесты, не на пересказ пакета.
Обязательно: каждый файл отдельным заголовком ### App/имя.c и блоком кода;
Config/config.h только один, App/config.h запрещён; Board/board_api.h и Board/board_stub.c;
расчёты CALC по краям; Config цифрами через #define точно по ключам ТЗ;
App состояниями, начальное состояние OFF/INIT/IDLE, не RUN;
логика настоящая: переходы IDLE->RUN по подтверждению, RUN->FAULT по аварии, FAULT только явный сброс;
host-тесты кодом C минимум с 8 assert, не описанием словами и без «Добавьте».
Комментируй по-русски как получится, назначение и опасные места важнее количества.
Рабочая логика, компиляция и тесты важнее плотности комментариев. Входы, выходы,
безопасное состояние и почему так; объявления и приведения типов объясняй в скобках;
стандартные и HAL-функции подписывай рядом. Английские заглушки вида // Enable PWM не считаются комментариями.
Запрещены Placeholder, TODO, Additional tests, «Добавьте», пустые тела и пустые ветки.
Команда/авария/питание не константы return 0/1. FAULT не переходит напрямую в RUN.
Watchdog не останавливать. Board-заглушка обязана
возвращать безопасное значение и в комментарии говорить, что реализовать по мануалу платы.
Не пиши, что всё реализовано, если есть заглушки или непроверенное железо.
Расчёты CALC не пересчитывай единицы выдуманно: 1 Гц = 1 Hz, 200000 Гц = 200000 Hz.
Драйвер конкретного МК не пиши. Не выдумывай пины, регистры и даташиты.
Все блоки кода закрой. Если места мало, сокращай пояснения, а не код и тесты.
Повтор критичного: комментарии только русские и объясняющие; английский комментарий = отклонение."""
    data = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": True,
        "options": {"num_ctx": ctx, "num_predict": predict},
    }).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    out = ""
    meta = {"model": model, "num_ctx": ctx, "num_predict": predict,
            "done_reason": "running", "chars": 0}
    meta_path = os.path.join(directory, "MODEL-RUN.json")
    with open(meta_path, "w", encoding="utf-8") as meta_file:
        json.dump(meta, meta_file, ensure_ascii=False, indent=2)
    print("Модель работает потоком: ctx=%d, predict=%d..." % (ctx, predict))
    output_path = os.path.join(directory, "MODEL-OUTPUT.md")
    interrupted = False
    try:
        with open(output_path, "w", encoding="utf-8") as output_file:
            with urllib.request.urlopen(req, timeout=1800) as response:
                for line in response:
                    if not line.strip():
                        continue
                    item = json.loads(line.decode())
                    chunk = item.get("response", "")
                    out += chunk
                    output_file.write(chunk)
                    output_file.flush()
                    print(chunk, end="", flush=True)
                    if item.get("done"):
                        meta["done_reason"] = item.get("done_reason")
                        meta["eval_count"] = item.get("eval_count")
                        meta["prompt_eval_count"] = item.get("prompt_eval_count")
    except KeyboardInterrupt:
        interrupted = True
        meta["done_reason"] = "interrupted"
        print("\nОстановлено владельцем. Частичный ответ сохранён в MODEL-OUTPUT.md.")
    meta["chars"] = len(out)
    with open(os.path.join(directory, "MODEL-RUN.json"), "w", encoding="utf-8") as meta_file:
        json.dump(meta, meta_file, ensure_ascii=False, indent=2)
    print("\nМодель написала MODEL-OUTPUT.md, символов: %d, причина остановки: %s"
          % (len(out), meta.get("done_reason") or "не сообщена"))
    if meta.get("done_reason") == "length":
        print("ВНИМАНИЕ: ответ обрезан лимитом токенов, а не закончен моделью.")
    return 130 if interrupted else 0


def model_errors(text, meta=None, state=None, compile_check=False):
    import re
    errs = []
    if re.search(r'BOARD_PIN_\w+\s+\d+', text):
        errs.append("пины числами: заменить на BOARD_PIN_UNASSIGNED")
    if re.search(r'\b(PA|PB|PC|PD|PE|PF|PG)\d+\b|GPIO\d+', text):
        errs.append("конкретные пины МК выдуманы")
    if re.search(r'\b(TIM|ADC|USART|SPI|I2C)\d+->', text):
        errs.append("регистры конкретного МК в App/Board заглушках")
    if text.count('```') % 2:
        errs.append("незакрытый блок кода: вывод обрезан")
    if meta and meta.get("done_reason") == "length":
        errs.append("ответ обрезан лимитом токенов: увеличить --predict или резать пакет")
    if meta and meta.get("done_reason") in ("interrupted", "running"):
        errs.append("прогон остановлен владельцем или не завершён: ответ частичный")
    if re.search(r'```\s*python\b|\bclass\s+App\b|\bdef\s+\w+\s*\(', text, re.I):
        errs.append("код не на C: Python вместо C-проекта")
    first_code = text.find('```')
    if first_code > 2500 or "Утверждённые кирпичи" in text[:first_code if first_code >= 0 else len(text)]:
        errs.append("модель пересказала пакет вместо кода: начать сразу с дерева файлов")
    if re.search(r'void\s+app_(init|loop)\s*\([^)]*\)\s*\{\s*(//[^\n]*\s*)?\}', text):
        errs.append("пустые app_init/app_loop: логика состояниями не написана")
    if re.search(r'\bPlaceholder\b|\bTODO\b|Additional tests', text, re.I):
        errs.append("заглушки Placeholder/TODO/Additional tests вместо логики и тестов")
    empty_bodies = re.findall(
        r'\b\w+\s+\w+\s*\([^;{}]*\)\s*\{\s*(?://[^\n]*\n\s*)*\}',
        text)
    if len(empty_bodies) >= 3:
        errs.append("много пустых тел функций: скелет без логики")
    cyrillic_comments = re.findall(r'//[^\n]*[А-Яа-яЁё]', text)
    cyrillic_comments += re.findall(r'/\*.*?\*/', text, re.S)
    function_defs = re.findall(r'^\s*(?:static\s+)?\w[\w\s\*]*\b\w+\s*\([^;{}]*\)\s*\{', text, re.M)
    cyrillic_comments = [c for c in cyrillic_comments if re.search(r"[А-Яа-яЁё]", c)]
    if len(cyrillic_comments) < max(5, len(function_defs) // 2):
        errs.append("нет русских комментариев: назначение, входы, выходы, безопасное состояние, почему")
    if re.search(r'\b(u?int(8|16|32|64)_t)\b', text) and 'stdint.h' not in text:
        errs.append("типы uint*_t без #include <stdint.h>")
    if re.search(r'everything is implemented|всё реализовано|все реализовано', text, re.I) and \
            re.search(r'Placeholder|BOARD_PIN_UNASSIGNED', text):
        errs.append("ложное заявление о полной реализации при заглушках")
    for path in ("App/", "Config/", "Board/", "Tests/"):
        if path not in text:
            errs.append("нет файлового раздела %s" % path)
    if not re.search(r'\b\w+\.[ch]\b', text):
        errs.append("нет файлов .c/.h: структура не доведена до кода")
    if "#define" not in text:
        errs.append("нет Config цифрами через #define")
    if "BOARD_PIN_UNASSIGNED" not in text:
        errs.append("нет Board-заглушек BOARD_PIN_UNASSIGNED")
    if not re.search(r'\btest_\w+\.c\b', text) or "assert" not in text:
        errs.append("host-тесты не кодом C с assert")
    if re.search(r'(state|состояние)\s*=\s*[\'"]RUN[\'"]|current_state\s*=\s*STATE_RUN', text, re.I):
        errs.append("начальное состояние RUN: старт должен быть OFF/INIT/IDLE")
    if re.search(r'case\s+RUN\s*:.*?if\s*\([^)]*(power_good|питание[^)]*хорош)', text, re.S | re.I) and 'FAULT' in text:
        errs.append("проверить условие аварии в RUN: FAULT при хорошем условии")
    for left, right in re.findall(
            r'CALC[^\n=]*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:Гц|Hz)\s*=\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:Гц|Hz)',
            text, re.I):
        if float(left.replace(",", ".")) != float(right.replace(",", ".")):
            errs.append("CALC частоты врёт: Гц и Hz одна единица, множитель выдуман")
            break
    if "STATE" not in text.upper() and "состояни" not in text.lower():
        errs.append("нет логики состояниями")
    files, duplicates = modelcheck.extract_files(text)
    for dup in duplicates:
        errs.append("дубль файла/заголовка: %s" % dup)
    # Старый тест формы без файлов не должен маскировать настоящий ответ:
    # если модель обещала файлы, проверяем извлечённый проект целиком.
    if files or "App/" in text:
        errs.extend(modelcheck.semantic_errors(text, files, state))
    if compile_check:
        errs.extend(modelcheck.compile_errors(files))
    # Один и тот же косяк не печатать пять раз.
    unique = _dedupe_errors(errs)
    return unique

def cmd_validate_model(directory):
    import json
    text = open(os.path.join(directory, "MODEL-OUTPUT.md"), encoding="utf-8").read()
    meta = None
    meta_path = os.path.join(directory, "MODEL-RUN.json")
    if os.path.exists(meta_path):
        try:
            meta = json.load(open(meta_path, encoding="utf-8"))
        except (OSError, ValueError):
            meta = None
    state = None
    if os.path.exists(_state_path(directory)):
        try:
            state = load_state(_state_path(directory))
        except Exception:
            state = None
    errs = model_errors(text, meta, state=state, compile_check=True)
    if errs:
        print("ВАЛИДАТОР: ОТКЛОНИТЬ")
        for e in errs: print("-",e)
        repair = "# Исправить только эти места" + chr(10) + chr(10) + chr(10).join("- " + e for e in errs) + chr(10)
        open(os.path.join(directory, "REPAIR-PACKET.md"), "w", encoding="utf-8").write(repair)

        print("Пакет исправления: REPAIR-PACKET.md")
        return 2
    print("ВАЛИДАТОР: принят только как host-скелет: компиляция и host-тесты прошли, железо не проверено")
    return 0


def _fmt_num(value):
    if float(value) == int(float(value)):
        return str(int(float(value)))
    return ("%g" % float(value))


CONTRACT_BRICKS = {
    "state_machine", "pwm_output", "diagnostics", "storage", "digital_input",
    "power_input", "watchdog_safety", "hmi", "i2c_spi", "heater_output",
    "protection_interlock", "filter_tau", "logger", "adc_sensor", "can", "uart", "radio_link", "dac_output", "relay_output", "motor_output", "smps_power", "foc_motor", "encoder", "pulse_capture", "rtc_sleep", "oscilloscope_capture",
}


def _uncovered_brick_errors(state):
    """Кирпич без системного контракта нельзя молча считать сделанным.

    Модель может написать что-то похожее, но без board-контракта,
    таблицы переходов и поведенческого теста это не проверено.
    """
    errors = []
    for bid, rec in sorted((state or {}).get("bricks", {}).items()):
        if rec.get("approved") is not None and bid not in CONTRACT_BRICKS:
            errors.append(
                "кирпич %s без системного контракта: нет board API, "
                "таблицы и поведенческого теста" % bid)
    return errors


APP_OUTPUT_BRICKS = ("dac_output", "relay_output", "motor_output", "smps_power", "foc_motor")
APP_LINK_BRICKS = ("can", "uart", "radio_link")
APP_HANDLED_BRICKS = ("state_machine", "pwm_output", "heater_output", "protection_interlock", "diagnostics", "hmi", "storage", "rtc_sleep")
def app_extra_integration(bricks):
    extra = [b for b in bricks if b not in APP_HANDLED_BRICKS]
    r = {"bricks": extra, "fields": "", "init": [], "measure": [], "valid": [], "command": [], "power": [], "outputs": [], "setup": "", "board_setup": "", "externs": ""}
    for bid in extra:
        if bid in APP_OUTPUT_BRICKS:
            r["fields"] += "    int32_t %s_value; // команда владельца\n    int32_t %s_min_value; // нижний край из ТЗ\n    int32_t %s_max_value; // верхний край из ТЗ\n" % (bid, bid, bid)
            r["init"].append("(void)%s_init(0);" % bid)
            r["outputs"].append("%s_command_t %s_command = {sm_out.state == STATE_RUN && !fault, !fault, inputs.%s_value, inputs.%s_min_value, inputs.%s_max_value}; if (!%s_apply(%s_command)) { fault = true; output_enabled = false; } вне RUN явное отключение каждый update." % (bid, bid, bid, bid, bid, bid, bid))
            r["setup"] += "    in.%s_value = 50; in.%s_min_value = 0; in.%s_max_value = 100;\n" % (bid, bid, bid)
        elif bid in APP_LINK_BRICKS:
            r["fields"] += "    uint32_t %s_timeout_ms; // свежесть команды из ТЗ\n" % bid
            r["init"].append("%s_init();" % bid)
            r["measure"].append("uint8_t %s_rx[8]; (void)%s_receive(inputs.now_ms, %s_rx, sizeof %s_rx); приём каждый update, кадр разбирает владелец." % (bid, bid, bid, bid))
            r["command"].append("%s_link_alive(inputs.now_ms, inputs.%s_timeout_ms)" % (bid, bid))
            r["setup"] += "    in.%s_timeout_ms = 1000;\n" % bid
        elif bid == "adc_sensor":
            r["fields"] += "    uint8_t adc_channel; // канал датчика\n    int32_t adc_raw_min; // нижний рельс\n    int32_t adc_raw_max; // верхний рельс\n"
            r["init"].append("adc_sensor_init();")
            r["measure"].append("adc_sensor_result_t adc_result = adc_sensor_update(inputs.now_ms, inputs.adc_channel, inputs.adc_raw_min, inputs.adc_raw_max);")
            r["valid"].append("adc_result.valid")
            r["setup"] += "    in.adc_raw_min = -1000; in.adc_raw_max = 1000;\n"
        elif bid == "encoder":
            r["fields"] += "    int32_t encoder_max_delta; // предел скачка счёта\n"
            r["init"].append("encoder_init();")
            r["measure"].append("encoder_result_t encoder_result = encoder_update(inputs.now_ms, inputs.encoder_max_delta);")
            r["valid"].append("encoder_result.valid")
            r["setup"] += "    in.encoder_max_delta = 1000;\n"
        elif bid == "pulse_capture":
            r["fields"] += "    uint32_t pulse_timeout_ms; // нет импульса: недостоверно\n    uint32_t pulse_min_period_us; // нижний край периода\n    uint32_t pulse_max_period_us; // верхний край периода\n"
            r["init"].append("pulse_capture_init();")
            r["measure"].append("pulse_capture_result_t pulse_result = pulse_capture_update(inputs.now_ms, inputs.pulse_timeout_ms, inputs.pulse_min_period_us, inputs.pulse_max_period_us);")
            r["valid"].append("pulse_result.valid")
            r["setup"] += "    in.pulse_timeout_ms = 1000; in.pulse_min_period_us = 100; in.pulse_max_period_us = 100000;\n"
            r["board_setup"] += "    board_pulse_result = true; board_pulse_period_us = 1000;\n"
            r["externs"] += "extern bool board_pulse_result;\nextern uint32_t board_pulse_period_us;\n"
        elif bid == "digital_input":
            r["fields"] += "    bool digital_raw_level; // сырой уровень\n    uint32_t digital_debounce_ms; // антидребезг из ТЗ\n"
            r["init"].append("digital_input_init(false);")
            r["measure"].append("digital_input_result_t digital_result = digital_input_update(inputs.digital_raw_level, inputs.valid, inputs.now_ms, inputs.digital_debounce_ms);")
            r["valid"].append("digital_result.valid")
        elif bid == "filter_tau":
            r["fields"] += "    int32_t filter_input; // измерение владельца\n    uint32_t filter_dt_ms; // шаг вызова\n    uint32_t filter_tau_ms; // постоянная фильтра\n"
            r["init"].append("filter_tau_init();")
            r["measure"].append("filter_tau_result_t filter_result = filter_tau_update(inputs.filter_input, inputs.valid, inputs.filter_dt_ms, inputs.filter_tau_ms);")
            r["valid"].append("filter_result.valid")
            r["setup"] += "    in.filter_dt_ms = 10; in.filter_tau_ms = 100;\n"
        elif bid == "power_input":
            r["fields"] += "    uint32_t power_voltage_mv; // питание, мВ\n"
            r["measure"].append("power_input_result_t power_result = power_input_evaluate(inputs.valid, inputs.power_voltage_mv);")
            r["power"].append("power_result.power_good")
            r["setup"] += "    in.power_voltage_mv = SUPPLY_MIN_V * 1000u;\n"
        elif bid == "watchdog_safety":
            r["init"].append("watchdog_safety_init();")
            r["outputs"].append("watchdog_safety_update(!fault); при аварии watchdog не кормить.")
        elif bid in ("i2c_spi", "logger", "oscilloscope_capture"):
            r["init"].append("%s_init();" % bid)
    return r

def _code_only(text):
    """Код из строки контракта: проза после ';' или '} вне...' отрезается."""
    text = re.sub(r";\s*[А-Яа-яЁё].*$", ";", text)
    text = re.sub(r"\}\s+вне.*$", "}", text)
    return text

def _system_app_c(bricks):
    """App/app.c рендерит система: интеграция задана контрактом шагов,
    слабая модель теряла шаги и платила попытками за известный ответ.
    Модель пишет листовые модули, стыковку знает система."""
    extra = app_extra_integration(bricks)
    has_pwm = "pwm_output" in bricks
    has_heater = "heater_output" in bricks
    has_protection = "protection_interlock" in bricks
    has_diagnostics = "diagnostics" in bricks
    has_hmi = "hmi" in bricks
    lines = [
        "/* Назначение: интеграция кирпичей приложения одним шагом update.",
        "   Входы: app_inputs_t владельца. Выходы: состояние, разрешение выхода, авария.",
        "   Безопасное состояние: вне RUN выход явно отключён каждый update,",
        "   при аварии board_outputs_safe() после отключения выхода.",
        "   Почему: стыковку задаёт система по контракту, модель пишет модули. */",
        '#include "App/app.h"',
        '#include "App/state_machine.h"',
        '#include "Board/board_api.h"',
    ]
    for bid in extra["bricks"]:
        lines.append('#include "App/%s.h"' % bid)
    for bid in ("pwm_output", "heater_output", "protection_interlock",
                "diagnostics", "hmi"):
        if bid in bricks:
            lines.append('#include "App/%s.h"' % bid)
    lines.append("")
    if has_diagnostics:
        lines.append("static bool previous_fault;")
        lines.append("")
    lines += ["void app_init(void) {",
              "    board_init_safe();",
              "    state_machine_init();"]
    if has_pwm:
        lines.append("    pwm_output_init();")
    if has_heater:
        lines.append("    heater_output_init();")
    if has_protection:
        lines.append("    protection_interlock_init();")
    if has_diagnostics:
        lines.append("    diagnostics_init();")
    for call in extra["init"]:
        lines.append("    " + _code_only(call))
    if has_diagnostics:
        lines.append("    previous_fault = false;")
    lines += ["}", "", "app_outputs_t app_update(app_inputs_t inputs) {"]
    if has_diagnostics:
        lines.append("    state_machine_state_t previous_state = state_machine_get_state();")
    for call in extra["measure"]:
        lines.append("    " + _code_only(call))
    if has_protection:
        lines.append("    protection_result_t protection = protection_interlock_update(")
        lines.append("        inputs.protection_value, inputs.protection_valid,")
        lines.append("        inputs.protection_limit, inputs.protection_reset_request);")
    lines.append("    state_machine_inputs_t sm = {0};")
    lines.append("    sm.now_ms = inputs.now_ms;")
    valid = "inputs.valid" + "".join(" && " + v for v in extra["valid"])
    power = "inputs.power_good" + "".join(" && " + v for v in extra["power"])
    command = "inputs.command_valid" + "".join(" && " + v for v in extra["command"])
    lines.append("    sm.valid = %s;" % valid)
    lines.append("    sm.power_good = %s;" % power)
    lines.append("    sm.command_valid = %s;" % command)
    lines.append("    sm.start_request = inputs.start_request;")
    lines.append("    sm.stop_request = inputs.stop_request;")
    lines.append("    sm.confirm = inputs.confirm;")
    lines.append("    sm.reset_request = inputs.reset_request;")
    lines.append("    sm.fault = inputs.fault%s;" %
                 (" || protection.tripped" if has_protection else ""))
    lines.append("    state_machine_outputs_t sm_out;")
    lines.append("    state_machine_update(sm, &sm_out);")
    fault = "sm_out.state == STATE_FAULT || inputs.fault"
    if has_protection:
        fault += " || protection.tripped || !protection.driver_allowed"
    lines.append("    bool fault = %s;" % fault)
    applied = []
    if has_pwm:
        lines.append("    pwm_output_command_t command = {inputs.pwm_frequency_hz,")
        lines.append("        inputs.pwm_duty_percent, sm_out.state == STATE_RUN && !fault, true};")
        lines.append("    bool pwm_applied = pwm_output_apply(command);")
        lines.append("    if (!pwm_applied) fault = true;")
        applied.append("pwm_applied")
    if has_heater:
        lines.append("    bool heater_applied = heater_output_update(inputs.now_ms,")
        lines.append("        inputs.heater_duty_percent, sm_out.state == STATE_RUN && !fault, true);")
        lines.append("    if (!heater_applied) fault = true;")
        applied.append("heater_applied")
    enabled = "sm_out.state == STATE_RUN && !fault"
    if has_protection:
        enabled += " && protection.driver_allowed"
    if has_pwm:
        enabled += " && pwm_output_is_enabled()"
    if applied:
        enabled = " && ".join(applied) + " && " + enabled
    lines.append("    bool output_enabled = %s;" % enabled)
    for call in extra["outputs"]:
        lines.append("    " + _code_only(call))
    lines.append("    if (fault) board_outputs_safe();")
    if has_hmi:
        lines.append("    hmi_show((uint8_t)sm_out.state, fault);")
    if has_diagnostics:
        lines.append("    if (previous_state == STATE_FAULT && sm_out.state == STATE_OFF)")
        lines.append("        diagnostics_record(APP_DIAGNOSTIC_RESET, inputs.now_ms);")
        lines.append("    else if (fault && !previous_fault)")
        lines.append("        diagnostics_record(APP_DIAGNOSTIC_FAULT, inputs.now_ms);")
        lines.append("    else if (sm_out.state != previous_state)")
        lines.append("        diagnostics_record(APP_DIAGNOSTIC_STATE_CHANGE, inputs.now_ms);")
        lines.append("    previous_fault = fault;")
    lines.append("    return (app_outputs_t){sm_out.state, output_enabled, fault};")
    lines += ["}", "",
              "state_machine_state_t app_get_state(void) {",
              "    return state_machine_get_state();",
              "}", ""]
    return "\n".join(lines)

def system_model_files(state):
    """Config и Board задаёт система, а не слабая модель.

    Цифры ТЗ и безопасные заглушки нельзя доверять переписыванию моделью:
    она уже теряла кирпичи, дублировала config.h и выдумывала вызовы платы.
    Модель пишет App-модули и тесты внутри этого контракта.
    """
    cfg = ["/* Назначение: цифры ТЗ одним местом для App и тестов.",
           "   Входы: утверждённое дерево ТЗ. Выходы: #define для логики.",
           "   Безопасное состояние: значения вне ТЗ здесь не появляются.",
           "   Почему: модель не переписывает нормы и не округляет их молча. */",
           "#ifndef CONFIG_H", "#define CONFIG_H", ""]
    for key, rec in state.get("params", {}).items():
        cfg.append("/* CALC %s = %s %s; %s */" % (
            key, _fmt_num(rec["value"]), rec["unit"], rec["question"]))
        cfg.append("#define %s (%s)" % (key.upper(), _fmt_num(rec["value"])))
    params = state.get("params", {})
    if "pwm_freq_hz" in params and "pwm_freq_min_hz" not in params:
        # ТЗ задала одну частоту, а не диапазон: min=max=она, иначе
        # behavior-тесты PWM/app не компилируются и дефекты прячутся.
        f = _fmt_num(params["pwm_freq_hz"]["value"])
        cfg.append("/* CALC pwm_freq_min_hz = pwm_freq_max_hz = %s Гц: ТЗ задала одну частоту. */" % f)
        cfg.append("#define PWM_FREQ_MIN_HZ (%s)" % f)
        cfg.append("#define PWM_FREQ_MAX_HZ (%s)" % f)
    if "pwm_freq_min_hz" in params and "pwm_freq_max_hz" in params:
        fmin = float(params["pwm_freq_min_hz"]["value"])
        fmax = float(params["pwm_freq_max_hz"]["value"])
        if fmin > 0 and fmax > 0:
            cfg.append("/* CALC pwm_period_max_s = 1 / %s = %g с */" % (_fmt_num(fmin), 1.0 / fmin))
            cfg.append("/* CALC pwm_period_min_s = 1 / %s = %g с */" % (_fmt_num(fmax), 1.0 / fmax))
    cfg += ["", "#endif", ""]

    bricks = [bid for bid, rec in state.get("bricks", {}).items()
              if rec.get("approved") is not None]
    board = ["/* Назначение: контракт платы без драйвера конкретного МК.",
             "   Входы: команды App. Выходы: valid-признаки и безопасные значения.",
             "   Безопасное состояние: выходы запрещены, недостоверный вход не разрешает RUN.",
             "   Почему: пины и регистры пишет человек по мануалу платы, не модель. */",
             "#ifndef BOARD_API_H", "#define BOARD_API_H", "",
             "#include <stdbool.h>", "#include <stddef.h>", "#include <stdint.h>", "",
             "#define BOARD_PIN_UNASSIGNED (-1)"]
    pins = []
    for bid in bricks:
        pins += BRICKS[bid].get("pins", [])
    for pin in sorted(set(pins)):
        board.append("#define %s BOARD_PIN_UNASSIGNED" % pin)
    board += ["",
              "/* Назначение: привести плату в безопасное состояние до App. */",
              "void board_init_safe(void);",
              "/* Назначение: запретить все выходы при аварии/reset. */",
              "void board_outputs_safe(void);",
              "/* Выход: true только при достоверном питании; почему: без питания RUN запрещён. */",
              "bool board_power_good(void);"]
    if "pwm_output" in bricks:
        board += ["/* Входы: частота Гц, скважность %, enable. Выход: false при неназначенной плате. */",
                  "bool board_pwm_apply(uint32_t frequency_hz, uint8_t duty_percent, bool enable);"]
    if "digital_input" in bricks:
        board += ["/* Выход: уровень через указатель; возврат false означает недостоверный вход. */",
                  "bool board_digital_input_read(bool *level);"]
    if "watchdog_safety" in bricks:
        board += ["/* Назначение: кормить watchdog только из живого главного цикла после проверок. */",
                  "void board_watchdog_kick(void);"]
    if "hmi" in bricks:
        board += ["/* Входы: код состояния и авария. Почему: авария видна без меню. */",
                  "void board_hmi_show(uint8_t state_code, bool fault);"]
    if "storage" in bricks:
        board += ["/* Входы: буфер и длина. Выход: false при отсутствии/битости хранилища. */",
                  "bool board_storage_read(uint8_t *data, size_t length);",
                  "bool board_storage_write(const uint8_t *data, size_t length);"]
    if "protection_interlock" in bricks:
        board += ["/* Вход: разрешение драйвера от защиты. Выход: false, если плата не применила запрет/разрешение. */",
                  "bool board_protection_driver_enable(bool enable);"]
    if "adc_sensor" in bricks:
        board += ["/* Выход: сырое значение через указатель; false означает недостоверный датчик. */",
                  "bool board_adc_read(uint8_t channel, int32_t *value);"]
    if "encoder" in bricks:
        board += ["/* Выход: счёт через указатель; false означает потерю достоверности счёта. */",
                  "bool board_encoder_read(int32_t *count);"]
    if "pulse_capture" in bricks:
        board += ["/* Выход: период последнего импульса в мкс через указатель;",
                  "   false означает, что нового импульса не было. */",
                  "bool board_pulse_capture_read(uint32_t *period_us);"]
    if "rtc_sleep" in bricks:
        board += ["/* Выход: код причины пробуждения через указатель: 0 неизвестно,",
                  "   1 по времени, 2 по событию; false если прочитать нельзя. */",
                  "bool board_rtc_wake_reason(uint8_t *reason);",
                  "/* Назначение: уйти в сон по мануалу; false если сон недоступен. */",
                  "bool board_rtc_enter_sleep(void);"]
    if "oscilloscope_capture" in bricks:
        board += ["/* Выходы: буфер отсчётов и длина; входы: уровень триггера;",
                  "   false если захвата нет или триггер не сработал. */",
                  "bool board_scope_capture(int32_t *samples, size_t length,",
                  "                         int32_t trigger_level);",
                  "/* Назначение: остановить захват, вход не нагружать. */",
                  "void board_scope_stop(void);"]
    for bid in bricks:
        if bid in ("relay_output", "motor_output", "heater_output", "dac_output", "smps_power", "foc_motor"):
            board += ["/* Входы: enable и значение; безопасное состояние enable=false. */",
                      "bool board_%s_apply(bool enable, int32_t value);" % bid]
        if bid == "i2c_spi":
            board += ["/* Назначение: привести шину в исходное состояние; регистры пишет человек по мануалу. */",
                      "void board_i2c_spi_init(void);",
                      "/* Входы: буфер и длина; выход false при тайм-ауте/недостоверной связи. */",
                      "bool board_i2c_spi_write(const uint8_t *data, size_t length);",
                      "/* Выходы: буфер и длина; выход false при тайм-ауте, буфер не считается принятым. */",
                      "bool board_i2c_spi_read(uint8_t *data, size_t length);"]
        if bid in ("uart", "can", "radio_link"):
            board += ["/* Назначение: привести канал связи в исходное состояние по мануалу. */",
                      "void board_%s_init(void);" % bid,
                      "/* Входы: буфер и длина; выход false при тайм-ауте/потере шины. */",
                      "bool board_%s_send(const uint8_t *data, size_t length);" % bid,
                      "/* Выходы: буфер и длина; выход false, кадра нет или он битый. */",
                      "bool board_%s_receive(uint8_t *data, size_t length);" % bid]
    board += ["", "#endif", ""]

    stub = ["/* Назначение: безопасные заглушки платы для host-тестов.",
            "   Входы: команды App. Выходы: исправная host-плата, достоверные нули/true.",
            "   Безопасное состояние: это только host-тест, на настоящей плате реализуются board_* по мануалу.",
            "   Почему: человек реализует функции по мануалу, модель пины не выдумывает. */",
            '#include "board_api.h"', "",
            "static bool board_safe_requested;",
            "static bool board_i2c_spi_initialized;",
            "static uint32_t board_watchdog_kicks;",
            "static uint8_t board_last_state_code;",
            "/* Назначение: до App выходы уже безопасны. */",
            "void board_init_safe(void) { board_outputs_safe(); }",
            "/* Назначение: заглушка ничего не включает; настоящая плата запрещает драйверы. */",
            "void board_outputs_safe(void) { board_safe_requested = true; }",
            "/* Выход: true, host-плата имитирует исправное питание. */",
            "bool board_power_good(void) { return true; }"]
    if "pwm_output" in bricks:
        stub += ["/* Входы игнорируются заглушкой; host-плата принимает команду PWM. */",
                 "bool board_pwm_apply(uint32_t frequency_hz, uint8_t duty_percent, bool enable)",
                 "{ (void)frequency_hz; (void)duty_percent; (void)enable; return true; }"]
    if "digital_input" in bricks:
        stub += ["/* Выход: true, уровень false, вход достоверен. */",
                 "bool board_digital_input_read(bool *level) { if (level) *level = false; return true; }"]
    if "watchdog_safety" in bricks:
        stub += ["/* Назначение: host-заглушка; на плате кормить только после проверок цикла. */",
                 "void board_watchdog_kick(void) { board_watchdog_kicks++; }"]
    if "hmi" in bricks:
        stub += ["/* Входы игнорируются host-заглушкой; авария в App при этом не теряется. */",
                 "void board_hmi_show(uint8_t state_code, bool fault) { board_last_state_code = fault ? 255u : state_code; }"]
    if "storage" in bricks:
        stub += ["/* Выход: false, битые/отсутствующие настройки не применяются. */",
                 "bool board_storage_read(uint8_t *data, size_t length) { (void)data; (void)length; return false; }",
                 "bool board_storage_write(const uint8_t *data, size_t length) { (void)data; (void)length; return false; }"]
    if "protection_interlock" in bricks:
        stub += ["/* Выход: true, host-плата разрешает драйвер по команде защиты. */",
                 "bool board_protection_driver_enable(bool enable) { (void)enable; return true; }"]
    if "adc_sensor" in bricks:
        stub += ["/* Выход: true, значение 0, датчик достоверен. */",
                 "bool board_adc_read(uint8_t channel, int32_t *value) { (void)channel; if (value) *value = 0; return true; }"]
    if "encoder" in bricks:
        stub += ["/* Выход: true, счёт 0, энкодер достоверен. */",
                 "bool board_encoder_read(int32_t *count) { if (count) *count = 0; return true; }"]
    if "pulse_capture" in bricks:
        stub += ["/* Выход: false, импульс не выдумывается. */",
                 "bool board_pulse_capture_read(uint32_t *period_us) { (void)period_us; return false; }"]
    if "rtc_sleep" in bricks:
        stub += ["/* Выход: true, причина 0. */",
                 "bool board_rtc_wake_reason(uint8_t *reason) { if (reason) *reason = 0; return true; }",
                 "/* Выход: true, host имитирует уход в сон. */",
                 "bool board_rtc_enter_sleep(void) { return true; }"]
    if "oscilloscope_capture" in bricks:
        stub += ["/* Выход: true, отсчёты заполнены уровнем триггера. */",
                 "bool board_scope_capture(int32_t *samples, size_t length, int32_t trigger_level)",
                 "{ if (samples && length) samples[0] = trigger_level; return true; }",
                 "/* Назначение: host-заглушка остановки захвата. */",
                 "void board_scope_stop(void) { }"]
    for bid in bricks:
        if bid in ("relay_output", "motor_output", "heater_output", "dac_output", "smps_power", "foc_motor"):
            stub += ["/* Выход: true, host-плата принимает команду выхода. */",
                     "bool board_%s_apply(bool enable, int32_t value) { (void)enable; (void)value; return true; }" % bid]
        if bid == "i2c_spi":
            stub += ["/* Назначение: host-заглушка; настоящая плата инициализирует шину по мануалу. */",
                     "void board_i2c_spi_init(void) { board_i2c_spi_initialized = true; }",
                     "/* Выход: false при отсутствии настоящей связи. */",
                     "bool board_i2c_spi_write(const uint8_t *data, size_t length) { (void)data; (void)length; return true; }",
                     "/* Выход: false, буфер не считается принятым. */",
                     "bool board_i2c_spi_read(uint8_t *data, size_t length) { if (data && length) data[0] = 0x5Au; return true; }"]
        if bid in ("uart", "can", "radio_link"):
            stub += ["/* Назначение: host-заглушка; настоящая плата настраивает канал по мануалу. */",
                     "static bool board_%s_initialized;" % bid,
                     "void board_%s_init(void) { board_%s_initialized = true; }" % (bid, bid),
                     "/* Выход: false при отсутствии настоящей связи. */",
                     "bool board_%s_send(const uint8_t *data, size_t length) { (void)data; (void)length; return true; }" % bid,
                     "/* Выход: false, кадр не выдумывается. */",
                     "bool board_%s_receive(uint8_t *data, size_t length) { if (data && length) data[0] = 0x5Au; return true; }" % bid]
    stub.append("")
    files = {"Config/config.h": "\n".join(cfg),
             "Board/board_api.h": "\n".join(board),
             "Board/board_stub.c": "\n".join(stub)}
    if "state_machine" in bricks:
        # Контракт состояний задаёт система. Живой прогон показал: если
        # заголовок пишет слабая модель, она выдумывает command=0x01/0x02,
        # теряет reset/confirm/now_ms, а исходник потом нельзя честно
        # проверить. Модель заполняет переходы, интерфейс не изобретает.
        files["App/state_machine.h"] = """/* Назначение: контракт конечного автомата приложения.
   Входы: достоверность, питание, явные start/stop/confirm/reset, авария, время.
   Выходы: текущее состояние и разрешение выхода.
   Безопасное состояние: OFF/FAULT, output_enabled=false.
   Почему: интерфейс задаёт система, модель не выдумывает коды команд. */
#ifndef STATE_MACHINE_H
#define STATE_MACHINE_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    STATE_OFF = 0,
    STATE_IDLE,
    STATE_CONFIRM,
    STATE_RUN,
    STATE_FAULT
} state_machine_state_t;

typedef struct {
    uint32_t now_ms;       /* системное время millis, переполнение допустимо */
    bool valid;            /* все обязательные входы достоверны и свежи */
    bool power_good;       /* питание в норме по плате */
    bool command_valid;    /* команда свежая, а не старая/битая */
    bool start_request;    /* явный запрос запуска */
    bool stop_request;     /* явный запрос остановки */
    bool confirm;          /* отдельное подтверждение запуска */
    bool reset_request;    /* явный сброс аварии владельцем */
    bool fault;            /* авария от защиты/диагностики */
} state_machine_inputs_t;

typedef struct {
    state_machine_state_t state;
    bool output_enabled;   /* true только в STATE_RUN при живых входах */
} state_machine_outputs_t;

/* Назначение: сброс автомата в STATE_OFF, выход запрещён. */
void state_machine_init(void);

/* Назначение: один шаг автомата по текущему состоянию и входам. */
void state_machine_update(state_machine_inputs_t inputs,
                          state_machine_outputs_t *outputs);

/* Назначение: текущее состояние для App и host-тестов. */
state_machine_state_t state_machine_get_state(void);

#endif
"""
    for bid in bricks:
        if bid in ("dac_output", "relay_output", "motor_output", "smps_power", "foc_motor"):
            guard = bid.upper() + "_H"
            files["App/%s.h" % bid] = """/* Назначение: контракт выхода %s до платы.
   Входы: enable, разрешение состояния, значение и его края из ТЗ.
   Выходы: применённая команда и is_enabled.
   Безопасное состояние: enable=false и безопасное значение из init;
   запрещённое состояние и авария дают то же самое.
   Почему: края и безопасное значение это цифры ТЗ, драйвер и пины
   остаются платой; значение за краями ограничивается, не заворачивается. */
#ifndef %s
#define %s

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool enable;       /* явная команда включить */
    bool permitted;    /* состояние разрешает выход, аварии нет */
    int32_t value;     /* значение: реле 0/1, мотор скорость со знаком, DAC код */
    int32_t min_value; /* нижний край из ТЗ */
    int32_t max_value; /* верхний край из ТЗ */
} %s_command_t;

/* Назначение: запомнить безопасное значение и сразу отдать его плате
   с enable=false; выход не прыгает при reset. */
bool %s_init(int32_t safe_value);
/* Назначение: ограничить значение краями min/max. */
int32_t %s_clamp_value(int32_t value, int32_t min_value, int32_t max_value);
/* Назначение: применить команду; min>max это ошибка ТЗ и отказ без платы;
   enable=false или permitted=false дают безопасное состояние. */
bool %s_apply(%s_command_t command);
/* Назначение: true только после успешного включения платой. */
bool %s_is_enabled(void);

#endif
""" % (bid, guard, guard, bid, bid, bid, bid, bid, bid)
    if "pwm_output" in bricks:
        files["App/pwm_output.h"] = """/* Назначение: контракт PWM-логики до платы.
   Входы: частота, скважность, enable и valid. Выходы: применённая команда.
   Безопасное состояние: enabled=false, скважность не считается включённой.
   Почему: пределы и valid проверяет App, таймер и пины остаются платой. */
#ifndef PWM_OUTPUT_H
#define PWM_OUTPUT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint32_t frequency_hz; /* частота из ТЗ, Гц */
    uint8_t duty_percent;  /* скважность 0..100 процентов */
    bool enabled;          /* явное разрешение выхода */
    bool valid;            /* команда свежая и достоверная */
} pwm_output_command_t;

/* Назначение: сброс PWM-логики в запрещённое состояние. */
void pwm_output_init(void);
/* Назначение: ограничить частоту краями PWM_FREQ_MIN_HZ/PWM_FREQ_MAX_HZ из Config. */
uint32_t pwm_output_clamp_frequency(uint32_t frequency_hz);
/* Назначение: ограничить скважность диапазоном 0..100 процентов. */
uint8_t pwm_output_clamp_duty(uint8_t duty_percent);
/* Назначение: проверить и применить команду; false при недостоверной/вне пределов/плата отказала. */
bool pwm_output_apply(pwm_output_command_t command);
/* Назначение: true только после успешного применения включённой команды платой. */
bool pwm_output_is_enabled(void);

#endif
"""
    if "diagnostics" in bricks:
        files["App/diagnostics.h"] = """/* Назначение: контракт журнала диагностики.
   Входы: код события и системное время. Выходы: счётчик, последнее событие, авария.
   Безопасное состояние: код 0 означает отсутствие активной аварии.
   Почему: App не лезет в static-журнал и не выдумывает API диагностики. */
#ifndef DIAGNOSTICS_H
#define DIAGNOSTICS_H

#include <stdbool.h>
#include <stdint.h>

#define DIAGNOSTICS_CODE_OK (0u)

/* Назначение: очистить журнал и активную аварию. */
void diagnostics_init(void);
/* Назначение: записать событие; код 0 не считается аварией. */
void diagnostics_record(uint16_t code, uint32_t now_ms);
/* Назначение: общее число записанных событий после init/clear, без переполнения в ноль. */
uint32_t diagnostics_count(void);
/* Назначение: код последнего события или DIAGNOSTICS_CODE_OK. */
uint16_t diagnostics_last_code(void);
/* Назначение: время последнего события или 0 после init/clear. */
uint32_t diagnostics_last_time_ms(void);
/* Назначение: true, если последнее событие является аварией с ненулевым кодом. */
bool diagnostics_has_fault(void);
/* Назначение: явно очистить журнал после сброса аварии владельцем. */
void diagnostics_clear(void);

#endif
"""
    if "storage" in bricks:
        files["App/storage.h"] = """/* Назначение: контракт хранения записи с CRC.
   Входы: байты записи и ожидаемая CRC. Выходы: valid только после проверки.
   Безопасное состояние: битая/отсутствующая запись не применяется.
   Почему: формат настроек проекта не выдумывается, проверяется целостность. */
#ifndef STORAGE_H
#define STORAGE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Назначение: CRC-16/CCITT-FALSE, poly=0x1021, init=0xFFFF, без отражения. */
uint16_t storage_crc16(const uint8_t *data, size_t length);
/* Назначение: true только для непустой записи с совпадающей CRC. */
bool storage_record_valid(const uint8_t *data, size_t length, uint16_t expected_crc);
/* Назначение: сохранить непустую запись через плату; false при отказе платы. */
bool storage_save(const uint8_t *data, size_t length);
/* Назначение: прочитать запись через плату и применить только при совпадающей CRC. */
bool storage_load(uint8_t *data, size_t length, uint16_t expected_crc);

#endif
"""
    if "digital_input" in bricks:
        files["App/digital_input.h"] = """/* Назначение: контракт дискретного входа с антидребезгом.
   Входы: сырой уровень, valid, время millis и время антидребезга.
   Выходы: стабильный уровень, valid и признак изменения.
   Безопасное состояние: недостоверный вход не меняет стабильный уровень.
   Почему: дребезг и потеря входа не должны выглядеть командой владельца. */
#ifndef DIGITAL_INPUT_H
#define DIGITAL_INPUT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool valid;   /* вход достоверен в этом обновлении */
    bool level;   /* последний стабильный уровень */
    bool changed; /* стабильный уровень изменился именно сейчас */
} digital_input_result_t;

/* Назначение: задать начальный стабильный уровень до первого обновления. */
void digital_input_init(bool initial_level);
/* Назначение: один шаг антидребезга; кандидат должен держаться debounce_ms. */
digital_input_result_t digital_input_update(bool raw_level, bool valid,
                                            uint32_t now_ms,
                                            uint32_t debounce_ms);

#endif
"""
    if "power_input" in bricks:
        files["App/power_input.h"] = """/* Назначение: контракт оценки питания логики.
   Входы: достоверность измерения и напряжение в милливольтах.
   Выходы: power_good и причина отказа.
   Безопасное состояние: недостоверное или вне диапазона ТЗ питание не разрешает RUN.
   Почему: чистая логика без float и без вызовов платы, края из Config. */
#ifndef POWER_INPUT_H
#define POWER_INPUT_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    POWER_INPUT_OK = 0,
    POWER_INPUT_INVALID,
    POWER_INPUT_LOW,
    POWER_INPUT_HIGH
} power_input_reason_t;

typedef struct {
    bool power_good;
    power_input_reason_t reason;
} power_input_result_t;

/* Назначение: оценить питание по краям SUPPLY_MIN_V/SUPPLY_MAX_V из Config, края включительно. */
power_input_result_t power_input_evaluate(bool valid, uint32_t voltage_mv);

#endif
"""
    if "watchdog_safety" in bricks:
        files["App/watchdog_safety.h"] = """/* Назначение: контракт watchdog и безопасного отключения.
   Входы: признак, что живой главный цикл дошёл до конца и проверки сошлись.
   Выходы: кормление watchdog только при пройденных проверках.
   Безопасное состояние: проверки не пройдены, выходы запрещены, watchdog не кормится.
   Почему: зависание или расхождение проверок обязано сбросить МК, а не маскироваться. */
#ifndef WATCHDOG_SAFETY_H
#define WATCHDOG_SAFETY_H

#include <stdbool.h>

/* Назначение: привести выходы в безопасное состояние, watchdog не кормить. */
void watchdog_safety_init(void);
/* Назначение: checks_passed=true кормит watchdog; false запрещает выходы без кормления. */
void watchdog_safety_update(bool checks_passed);

#endif
"""
    if "hmi" in bricks:
        files["App/hmi.h"] = """/* Назначение: контракт индикации состояния и аварии человеку.
   Входы: код состояния и признак аварии от App.
   Выходы: та же пара на плате без подмены.
   Безопасное состояние: авария видна всегда, не прячется в меню.
   Почему: кнопка это digital_input, решения это App, HMI только показывает. */
#ifndef HMI_H
#define HMI_H

#include <stdbool.h>
#include <stdint.h>

/* Назначение: начальная индикация, состояние 0 без аварии. */
void hmi_init(void);
/* Назначение: показать состояние и аварию дословно через плату. */
void hmi_show(uint8_t state_code, bool fault);

#endif
"""
    if "heater_output" in bricks:
        files["App/heater_output.h"] = """/* Назначение: контракт медленного PWM нагревателя.
   Входы: время millis, скважность 0..100, enabled, valid.
   Выходы: нагреватель включён только внутри своей доли периода.
   Безопасное состояние: выключен при недостоверности, запрете и вне доли.
   Почему: период HEATER_PERIOD_S из ТЗ, watchdog здесь не кормится.
   Плата: каждое init и update обязано вызвать
   board_heater_output_apply(enable, value) из Board/board_api.h.
   Состояние только в переменных без вызова платы не засчитывается.
   Фаза абсолютная: now_ms по модулю периода, не от первого вызова. */
#ifndef HEATER_OUTPUT_H
#define HEATER_OUTPUT_H

#include <stdbool.h>
#include <stdint.h>

/* Назначение: сброс в выключенное состояние, плата получает
   board_heater_output_apply(false, 0). */
void heater_output_init(void);
/* Таблица: valid=false или duty>100 -> выкл, возврат false.
   enabled=false или duty=0 -> выкл, возврат true.
   Иначе фаза = now_ms по модулю периода; включён, пока фаза меньше
   duty процентов периода. Плата вызывается при каждом update:
   board_heater_output_apply(включён, включён ? 100 : 0).
   Если плата вернула false, нагреватель включённым не считается
   и update возвращает false. */
bool heater_output_update(uint32_t now_ms, uint8_t duty_percent,
                          bool enabled, bool valid);
/* Назначение: true только если нагреватель сейчас реально включён.
   Возвращает сохранённое состояние, плату НЕ вызывает: запрос состояния
   не имеет права включать нагреватель. */
bool heater_output_is_on(void);

#endif
"""
    if "protection_interlock" in bricks:
        files["App/protection_interlock.h"] = """/* Назначение: независимая защита: предел режет драйвер вне регулятора.
   Входы: защищаемая величина, её valid, предел из ТЗ, явный сброс.
   Выходы: tripped, driver_allowed и причина.
   Безопасное состояние: драйвер запрещён при превышении, обрыве датчика
   и до первой достоверной величины ниже предела.
   Почему: защита не ждёт медленный фильтр управления и не сбрасывается
   сама, когда величина вернулась в норму. */
#ifndef PROTECTION_INTERLOCK_H
#define PROTECTION_INTERLOCK_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    PROTECTION_OK = 0,
    PROTECTION_NOT_READY,
    PROTECTION_OVER_LIMIT,
    PROTECTION_INVALID,
    PROTECTION_BOARD_REFUSED
} protection_reason_t;

typedef struct {
    bool tripped;         /* авария защёлкнута, нужен явный сброс */
    bool driver_allowed;  /* true только если плата приняла разрешение */
    protection_reason_t reason;
} protection_result_t;

/* Назначение: драйвер запрещён, причина NOT_READY, плата получает false. */
void protection_interlock_init(void);
/* Таблица: !valid -> tripped, INVALID, драйвер запрещён.
   valid && value >= limit -> tripped, OVER_LIMIT, драйвер запрещён.
   valid && value < limit && tripped && !reset_request -> tripped держится.
   valid && value < limit && tripped && reset_request -> сброс, OK.
   valid && value < limit && !tripped -> OK, драйвер разрешён.
   Плата вызывается при каждом update; если она вернула false при
   разрешении, driver_allowed=false и причина BOARD_REFUSED, но
   защёлки нет: следующий update повторяет попытку. */
protection_result_t protection_interlock_update(int32_t value, bool valid,
                                                int32_t limit,
                                                bool reset_request);
/* Назначение: защёлкнута ли авария; плату не вызывает. */
bool protection_interlock_is_tripped(void);

#endif
"""
    if "filter_tau" in bricks:
        files["App/filter_tau.h"] = """/* Назначение: экспоненциальный фильтр измерения с постоянной tau.
   Входы: значение, valid, dt и tau в миллисекундах из ТЗ.
   Выходы: отфильтрованное значение, valid, признак насыщения.
   Безопасное состояние: при недостоверном входе выход недостоверен,
   старая память сброшена и не выдаётся за свежее измерение.
   Почему: целые числа и int64 внутри, float и переполнение запрещены;
   защита этот фильтр не использует, у неё быстрый канал. */
#ifndef FILTER_TAU_H
#define FILTER_TAU_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int32_t value;    /* отфильтрованное значение в единицах входа */
    bool valid;       /* false при недостоверном входе */
    bool saturated;   /* true, если вход на краю int32: возможен рельс датчика */
} filter_tau_result_t;

/* Назначение: сброс памяти фильтра, следующего значения ещё нет. */
void filter_tau_init(void);
/* Таблица: !valid -> {последнее значение или 0, false, false}, память сброшена.
   valid и первое значение после init/invalid -> значение как есть.
   valid и tau_ms=0 -> значение как есть.
   Иначе value += (input - value) * dt_ms / (tau_ms + dt_ms),
   деление целочисленное к нулю, промежуточно int64.
   dt_ms=0 -> значение не меняется. */
filter_tau_result_t filter_tau_update(int32_t input, bool valid,
                                      uint32_t dt_ms, uint32_t tau_ms);

#endif
"""
    if "logger" in bricks:
        files["App/logger.h"] = """/* Назначение: кольцевой журнал событий в памяти.
   Входы: время, код и значение записи. Выходы: записи по порядку,
   счётчик потерь при переполнении.
   Безопасное состояние: переполнение перезаписывает самую старую запись
   и помечается потерей, запись никогда не блокирует управление.
   Почему: фиксированный буфер без malloc; сбой питания и носитель это
   storage, здесь только очередь до записи. */
#ifndef LOGGER_H
#define LOGGER_H

#include <stdbool.h>
#include <stdint.h>

#define LOGGER_CAPACITY (32u)

typedef struct {
    uint32_t time_ms;
    uint16_t code;
    int32_t value;
} logger_record_t;

/* Назначение: пустой журнал, потерь нет. */
void logger_init(void);
/* Назначение: добавить запись; при переполнении старая теряется и
   счётчик потерь растёт. Возвращает false, если запись вытеснила старую. */
bool logger_push(uint32_t time_ms, uint16_t code, int32_t value);
/* Назначение: число записей сейчас, не больше LOGGER_CAPACITY. */
uint32_t logger_count(void);
/* Назначение: сколько записей потеряно переполнением с init. */
uint32_t logger_lost(void);
/* Назначение: запись по индексу от самой старой; false вне диапазона. */
bool logger_get(uint32_t index, logger_record_t *record);

#endif
"""
    if "adc_sensor" in bricks:
        files["App/adc_sensor.h"] = """/* Назначение: опрос ADC-датчика с периодом и проверкой рельсов.
   Входы: время millis, канал, допустимый сырой диапазон из ТЗ/платы.
   Выходы: сырое значение, valid и возраст последнего хорошего измерения.
   Безопасное состояние: обрыв, короткое и отказ платы дают valid=false,
   старое значение свежим не притворяется.
   Почему: период SENSOR_PERIOD_MS из ТЗ; пересчёт в физические единицы
   делает вызывающий по калибровке ТЗ, здесь только достоверность. */
#ifndef ADC_SENSOR_H
#define ADC_SENSOR_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int32_t raw;      /* последнее хорошее сырое значение, иначе 0/старое */
    bool valid;       /* последнее чтение успешно и внутри диапазона */
    uint32_t age_ms;  /* возраст хорошего измерения; UINT32_MAX если не было */
} adc_sensor_result_t;

/* Назначение: сброс: измерения ещё не было, valid=false. */
void adc_sensor_init(void);
/* Таблица: raw_min > raw_max -> valid=false, плату не вызывать.
   Первый вызов или прошло >= SENSOR_PERIOD_MS от попытки ->
   board_adc_read(channel, &raw): отказ платы или raw вне
   [raw_min, raw_max] -> valid=false; иначе valid=true, возраст 0.
   Раньше периода плату не дёргать: вернуть прошлое состояние,
   age_ms пересчитать от последнего хорошего измерения. */
adc_sensor_result_t adc_sensor_update(uint32_t now_ms, uint8_t channel,
                                      int32_t raw_min, int32_t raw_max);

#endif
"""
    if "rtc_sleep" in bricks:
        files["App/rtc_sleep.h"] = """/* Назначение: сон и причина пробуждения.
   Входы: подтверждение, что выходы уже безопасны.
   Выходы: причина пробуждения и успех ухода в сон.
   Безопасное состояние: в сон уходим только с выключенными выходами;
   неизвестная причина это не событие и не время.
   Почему: ток сна это замер на стенде и цифра ТЗ, здесь только порядок:
   сначала безопасные выходы, потом сон. */
#ifndef RTC_SLEEP_H
#define RTC_SLEEP_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    RTC_WAKE_UNKNOWN = 0, /* причина неизвестна или плата отказала */
    RTC_WAKE_TIME = 1,    /* пробуждение по времени */
    RTC_WAKE_EVENT = 2    /* пробуждение по событию */
} rtc_wake_reason_t;

/* Назначение: прочитать причину пробуждения у платы; отказ и чужой код
   дают RTC_WAKE_UNKNOWN. */
rtc_wake_reason_t rtc_sleep_wake_reason(void);
/* Назначение: уйти в сон; outputs_safe=false запрещает сон без платы. */
bool rtc_sleep_enter(bool outputs_safe);

#endif
"""
    if "oscilloscope_capture" in bricks:
        files["App/oscilloscope_capture.h"] = """/* Назначение: захват буфера отсчётов по триггеру.
   Входы: буфер, длина и уровень триггера из ТЗ.
   Выходы: успех захвата и состояние захвата.
   Безопасное состояние: захват остановлен, вход объект не нагружает.
   Почему: масштаб времени и напряжения это плата и ТЗ; здесь только
   достоверность: нет триггера, нет буфера, успех не выдумывается. */
#ifndef OSCILLOSCOPE_CAPTURE_H
#define OSCILLOSCOPE_CAPTURE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Назначение: сброс в остановленное состояние через плату. */
void oscilloscope_capture_init(void);
/* Назначение: захватить length отсчётов по уровню триггера; NULL и
   нулевая длина запрещены без платы. */
bool oscilloscope_capture_run(int32_t *samples, size_t length,
                              int32_t trigger_level);
/* Назначение: остановить захват через плату. */
void oscilloscope_capture_stop(void);
/* Назначение: true только после успешного захвата и до остановки. */
bool oscilloscope_capture_is_running(void);

#endif
"""
    if "encoder" in bricks:
        files["App/encoder.h"] = """/* Назначение: счёт энкодера с проверкой достоверности.
   Входы: время millis и предельный шаг счёта за период опроса из ТЗ
   (максимальная частота фронтов, умноженная на период).
   Выходы: счёт, шаг с прошлого опроса, valid и возраст.
   Безопасное состояние: потеря счёта или невозможный скачок дают
   valid=false, движение запрещено до новой привязки.
   Почему: дребезг на месте это шаг туда-сюда, он достоверен;
   скачок больше физического предела означает потерю фронтов. */
#ifndef ENCODER_H
#define ENCODER_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int32_t count;    /* последний достоверный счёт */
    int32_t delta;    /* шаг с прошлого достоверного опроса, знак это направление */
    bool valid;       /* счёт достоверен прямо сейчас */
    uint32_t age_ms;  /* возраст достоверного счёта; UINT32_MAX если не было */
} encoder_result_t;

/* Назначение: сброс, привязки ещё нет, valid=false. */
void encoder_init(void);
/* Назначение: опрос платы; первый достоверный счёт это привязка с delta=0;
   скачок больше max_delta по модулю и отказ платы сбрасывают привязку. */
encoder_result_t encoder_update(uint32_t now_ms, int32_t max_delta);

#endif
"""
    if "pulse_capture" in bricks:
        files["App/pulse_capture.h"] = """/* Назначение: частота по периоду импульсов с проверкой свежести.
   Входы: время millis, тайм-аут пропадания и края периода из ТЗ.
   Выходы: период, частота в миллигерцах, valid и возраст импульса.
   Безопасное состояние: нет импульсов дольше тайм-аута, valid=false,
   старое значение свежим не притворяется.
   Почему: период вне краёв ТЗ это помеха или переполнение таймера,
   такое измерение не принимается и свежесть не обновляет. */
#ifndef PULSE_CAPTURE_H
#define PULSE_CAPTURE_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint32_t period_us;        /* последний принятый период, мкс */
    uint32_t frequency_millihz; /* 1000000000 / period_us, миллигерцы */
    bool valid;                /* импульс свежий и период внутри краёв */
    uint32_t age_ms;           /* возраст импульса; UINT32_MAX если не было */
} pulse_capture_result_t;

/* Назначение: сброс, импульсов ещё не было, valid=false. */
void pulse_capture_init(void);
/* Назначение: опрос платы; новый период внутри краёв обновляет свежесть;
   min_period_us > max_period_us или min равен 0 это ошибка ТЗ, valid=false. */
pulse_capture_result_t pulse_capture_update(uint32_t now_ms,
                                            uint32_t timeout_ms,
                                            uint32_t min_period_us,
                                            uint32_t max_period_us);

#endif
"""
    for bid in bricks:
        if bid in ("can", "uart", "radio_link"):
            guard = bid.upper() + "_H"
            max_note = (" Длина кадра не больше 8 байт классического CAN."
                        if bid == "can" else "")
            files["App/%s.h" % bid] = """/* Назначение: контракт канала %s до платы и свежесть связи.
   Входы: буферы, длина и время millis. Выходы: успех обмена и link_alive.
   Безопасное состояние: нет свежего кадра дольше тайм-аута ТЗ, связь
   считается потерянной и старая команда не действует.
   Почему: скорость, ID и протокол это цифры ТЗ и плата; здесь только
   достоверность и возраст последнего принятого кадра.%s */
#ifndef %s
#define %s

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Назначение: инициализация канала через плату, свежего кадра ещё нет. */
void %s_init(void);
/* Назначение: отправить кадр; NULL и нулевая длина запрещены. */
bool %s_send(const uint8_t *data, size_t length);
/* Назначение: принять кадр; успех записывает время свежести now_ms,
   отказ платы свежесть не обновляет. */
bool %s_receive(uint32_t now_ms, uint8_t *data, size_t length);
/* Назначение: true, только если кадр принимался и его возраст
   не больше timeout_ms из ТЗ. */
bool %s_link_alive(uint32_t now_ms, uint32_t timeout_ms);

#endif
""" % (bid, max_note, guard, guard, bid, bid, bid, bid)
    if "i2c_spi" in bricks:
        files["App/i2c_spi.h"] = """/* Назначение: контракт шины I2C/SPI до платы.
   Входы: буферы и длина от App. Выходы: true только при успешном обмене.
   Безопасное состояние: false, принятые данные не считаются достоверными.
   Почему: одна шина на проект; скорость и адрес это цифры ТЗ, регистры это плата. */
#ifndef I2C_SPI_H
#define I2C_SPI_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Назначение: инициализация шины через плату. */
void i2c_spi_init(void);
/* Назначение: отправить данные; пустой буфер и нулевая длина запрещены. */
bool i2c_spi_send(const uint8_t *data, size_t length);
/* Назначение: принять данные; пустой буфер и нулевая длина запрещены. */
bool i2c_spi_receive(uint8_t *data, size_t length);

#endif
"""
    if "state_machine" in bricks:
        pwm_fields = ""
        if "pwm_output" in bricks:
            pwm_fields = """    uint32_t pwm_frequency_hz; /* команда из сохранённых настроек вызывающего, Гц */
    uint8_t pwm_duty_percent;  /* команда из сохранённых настроек вызывающего, 0..100 */
"""
        if "heater_output" in bricks:
            pwm_fields += """    uint8_t heater_duty_percent; /* команда контура управления вызывающего, 0..100 */
"""
        if "protection_interlock" in bricks:
            pwm_fields += """    int32_t protection_value; /* защищаемая величина быстрым каналом, единицы ТЗ */
    int32_t protection_limit; /* предел из ТЗ, те же единицы; >= предела авария */
    bool protection_valid;    /* датчик защиты достоверен и свеж */
    bool protection_reset_request; /* явный сброс защёлкнутой защиты */
"""
        pwm_fields += app_extra_integration(bricks)["fields"]
        diagnostic_codes = ""
        if "diagnostics" in bricks:
            diagnostic_codes = """
#define APP_DIAGNOSTIC_STATE_CHANGE (1u)
#define APP_DIAGNOSTIC_FAULT (2u)
#define APP_DIAGNOSTIC_RESET (3u)
"""
        files["App/app.h"] = """/* Назначение: контракт интеграции приложения.
   Входы: достоверность, питание, явные команды, авария и время.
   Выходы: состояние и разрешение выхода; это не доказательство работы платы.
   Безопасное состояние: OFF/FAULT, output_enabled=false.
   Почему: App связывает кирпичи, но интерфейс задаёт система. */
#ifndef APP_H
#define APP_H

#include <stdbool.h>
#include <stdint.h>
#include "state_machine.h"
%s
typedef struct {
    uint32_t now_ms;
    bool valid;
    bool power_good;
    bool command_valid;
    bool start_request;
    bool stop_request;
    bool confirm;
    bool reset_request;
    bool fault;
%s} app_inputs_t;

typedef struct {
    state_machine_state_t state;
    bool output_enabled; /* true только в RUN после успешного применения выхода */
    bool fault;          /* true в STATE_FAULT, при входной аварии или отказе выхода */
} app_outputs_t;

/* Назначение: сброс приложения и кирпичей в безопасное состояние. */
void app_init(void);
/* Назначение: один шаг приложения по входам владельца и защиты. */
app_outputs_t app_update(app_inputs_t inputs);
/* Назначение: текущее состояние для HMI и host-тестов. */
state_machine_state_t app_get_state(void);

#endif
""" % (diagnostic_codes, pwm_fields)
        files["App/app.c"] = _system_app_c(bricks)
    return files


def model_file_plan(state):
    bricks = [bid for bid, rec in state.get("bricks", {}).items()
              if rec.get("approved") is not None]
    bricks.sort(key=lambda bid: (bid != "state_machine", bid))
    plan = []
    for bid in bricks:
        if bid not in CONTRACT_BRICKS:
            plan.append({"path": "App/%s.h" % bid, "brick": bid, "kind": "header"})
        plan.append({"path": "App/%s.c" % bid, "brick": bid, "kind": "source"})
    if "state_machine" not in bricks:
        plan.append({"path": "App/app.h", "brick": None, "kind": "app_header"})
    if "state_machine" not in bricks:
        plan.append({"path": "App/app.c", "brick": None, "kind": "app_source"})
    plan.append({"path": "Tests/test_app.c", "brick": None, "kind": "tests"})
    return plan


def _strip_code_fence(text):
    """Код файла: первый fenced block где угодно, проза вокруг отбрасывается."""
    fenced = modelcheck.extract_first_code_block(text)
    if fenced is not None:
        return fenced
    return text.strip() + "\n"


def _strip_outer_fence(text):
    """Архитектура: снять только внешнюю обёртку, внутренний markdown сохранить."""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip() + "\n"
    return stripped + "\n"


def ollama_generate(prompt, model, ctx, predict, seed=42):
    import json, urllib.request
    data = json.dumps({"model": model, "prompt": prompt, "stream": True,
                       "options": {"num_ctx": ctx, "num_predict": predict,
                                   "temperature": 0.1, "seed": seed}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=data,
                                 headers={"Content-Type": "application/json"})
    out = ""
    meta = {"done_reason": None}
    with urllib.request.urlopen(req, timeout=1800) as response:
        for line in response:
            if not line.strip():
                continue
            item = json.loads(line.decode())
            chunk = item.get("response", "")
            out += chunk
            print(chunk, end="", flush=True)
            if item.get("done"):
                meta["done_reason"] = item.get("done_reason")
                meta["eval_count"] = item.get("eval_count")
                meta["prompt_eval_count"] = item.get("prompt_eval_count")
    print()
    return out, meta



def ollama_unload(model):
    """Выгрузить модель из памяти: иначе 7b+14b вместе роняют Ollama."""
    import json, time, urllib.request
    try:
        data = json.dumps({"model": model, "prompt": "", "keep_alive": 0}).encode()
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=data,
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=120).read()
        print("Модель %s выгружена перед сильной." % model)
    except OSError:
        pass
    time.sleep(3)

def _syntax_errors(path, code, known_files):
    import shutil, subprocess, tempfile
    compiler = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not compiler:
        return ["нет gcc/clang/cc для проверки файла"]
    files = dict(known_files)
    files[path] = code
    with tempfile.TemporaryDirectory(prefix="mktree-one-") as tmp:
        for rel, text in files.items():
            full = os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        includes = ["-I", tmp]
        for section in ("App", "Config", "Board", "Tests"):
            includes += ["-I", os.path.join(tmp, section)]
        target = os.path.join(tmp, path)
        cmd = [compiler, "-std=c11", "-Wall", "-Wextra",
               "-Werror=implicit-function-declaration",
               "-Werror=unused-variable", "-Werror=unused-but-set-variable",
               "-fsyntax-only"] + includes
        if path.endswith(".h"):
            cmd += ["-x", "c", target]
        else:
            cmd += [target]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=60)
        if proc.returncode:
            tail = "\n".join(proc.stdout.strip().splitlines()[-10:])
            return ["[compile] синтаксис/типы файла не компилируются:\n" + tail]
    return []


def _behavior_test_source(path, accepted=None):
    """Системный поведенческий тест одного файла, а не тест модели о себе."""
    common = r'''
#include <stdio.h>
#include <string.h>
static int failures;
#define CHECK(cond, msg) do { if (!(cond)) { \
    printf("FAIL %s\n", msg); failures++; } } while (0)
'''
    base = os.path.basename(path)
    if base == "state_machine.c":
        return common + r'''
#include "state_machine.h"
static state_machine_inputs_t good(void) {
    state_machine_inputs_t in = {0};
    in.valid = true; in.power_good = true; in.command_valid = true;
    return in;
}
int main(void) {
    state_machine_inputs_t in = good();
    state_machine_outputs_t out = {STATE_FAULT, true};
    state_machine_init();
    CHECK(state_machine_get_state() == STATE_OFF, "init: ожидался OFF");
    in.valid = false;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_OFF && !out.output_enabled,
          "OFF без valid: ожидались OFF и запрещённый выход");
    in = good();
    state_machine_update(in, &out);
    CHECK(out.state == STATE_IDLE && !out.output_enabled,
          "OFF с valid/power: ожидался IDLE без выхода");
    in.start_request = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_CONFIRM && !out.output_enabled,
          "IDLE+start: ожидался CONFIRM, не RUN");
    state_machine_update(in, &out);
    CHECK(out.state == STATE_CONFIRM && !out.output_enabled,
          "CONFIRM без confirm: ожидалось удержание CONFIRM");
    in.confirm = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_RUN && out.output_enabled,
          "CONFIRM+confirm: ожидались RUN и разрешённый выход");
    in.stop_request = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_IDLE && !out.output_enabled,
          "RUN+stop: ожидались IDLE и запрещённый выход");
    in.stop_request = false; in.confirm = false;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_CONFIRM && !out.output_enabled,
          "IDLE+start после stop: ожидался CONFIRM");
    in.fault = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_FAULT && !out.output_enabled,
          "CONFIRM+fault: ожидались FAULT и запрещённый выход");
    in.fault = false; in.confirm = true; in.start_request = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_FAULT && !out.output_enabled,
          "FAULT без reset: ожидалось удержание FAULT");
    in.reset_request = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_OFF && !out.output_enabled,
          "FAULT+reset: ожидался OFF, не RUN/IDLE");
    in = good();
    state_machine_update(in, &out);
    in.start_request = true;
    state_machine_update(in, &out);
    in.confirm = true;
    state_machine_update(in, &out);
    CHECK(out.state == STATE_RUN && out.output_enabled,
          "повторный запуск: ожидался RUN перед проверкой init");
    state_machine_init();
    CHECK(state_machine_get_state() == STATE_OFF,
          "init после RUN: ожидался сброс в OFF");
    return failures ? 1 : 0;
}
'''
    if base == "pwm_output.c":
        return common + r'''
#include "config.h"
#include "pwm_output.h"
extern int board_pwm_calls;
extern uint32_t board_pwm_last_frequency_hz;
extern uint8_t board_pwm_last_duty_percent;
extern bool board_pwm_last_enable;
extern bool board_pwm_result;
int main(void) {
    pwm_output_command_t cmd = {PWM_FREQ_MIN_HZ, 50, true, true};
    board_pwm_result = true;
    pwm_output_init();
    CHECK(!pwm_output_is_enabled(), "init: PWM должен быть запрещён");
    CHECK(pwm_output_clamp_frequency(0) == PWM_FREQ_MIN_HZ,
          "частота ниже минимума: ожидался PWM_FREQ_MIN_HZ");
    CHECK(pwm_output_clamp_frequency(PWM_FREQ_MAX_HZ + 1u) == PWM_FREQ_MAX_HZ,
          "частота выше максимума: ожидался PWM_FREQ_MAX_HZ");
    CHECK(pwm_output_clamp_duty(0) == 0, "скважность 0: ожидался 0");
    CHECK(pwm_output_clamp_duty(100) == 100, "скважность 100: ожидался 100");
    CHECK(pwm_output_clamp_duty(255) == 100,
          "скважность выше 100: ожидалось ограничение 100");
    cmd.valid = false;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled(),
          "недостоверная команда: ожидались отказ и запрещённый PWM");
    cmd.valid = true; cmd.frequency_hz = PWM_FREQ_MAX_HZ + 1u;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled(),
          "частота вне ТЗ: ожидались отказ и запрещённый PWM");
    cmd.frequency_hz = PWM_FREQ_MIN_HZ; cmd.duty_percent = 101;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled(),
          "скважность вне 0..100: ожидались отказ и запрещённый PWM");
    cmd.duty_percent = 50; cmd.enabled = false;
    CHECK(pwm_output_apply(cmd) && !pwm_output_is_enabled() &&
          board_pwm_calls > 0 && !board_pwm_last_enable,
          "явное отключение: ожидались успех, запрещённый PWM и вызов платы disable");
    cmd.enabled = true;
    CHECK(pwm_output_apply(cmd) && pwm_output_is_enabled() &&
          board_pwm_last_enable &&
          board_pwm_last_frequency_hz == PWM_FREQ_MIN_HZ &&
          board_pwm_last_duty_percent == 50,
          "включение: ожидались успех, enabled и параметры на плате");
    cmd.frequency_hz = PWM_FREQ_MAX_HZ; cmd.duty_percent = 25;
    CHECK(pwm_output_apply(cmd) && pwm_output_is_enabled() &&
          board_pwm_last_enable &&
          board_pwm_last_frequency_hz == PWM_FREQ_MAX_HZ &&
          board_pwm_last_duty_percent == 25,
          "изменение при enabled: плата должна получить новые частоту и скважность");
    cmd.valid = false;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled() &&
          !board_pwm_last_enable,
          "invalid после enable: PWM и плата должны отключиться");
    cmd.valid = true; cmd.enabled = true;
    cmd.frequency_hz = PWM_FREQ_MIN_HZ; cmd.duty_percent = 50;
    CHECK(pwm_output_apply(cmd) && pwm_output_is_enabled(),
          "повторное включение перед out-of-range: ожидался enabled");
    cmd.frequency_hz = PWM_FREQ_MAX_HZ + 1u;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled() &&
          !board_pwm_last_enable,
          "частота вне ТЗ после enable: PWM и плата должны отключиться");
    cmd.frequency_hz = PWM_FREQ_MIN_HZ;
    CHECK(pwm_output_apply(cmd) && pwm_output_is_enabled(),
          "повторное включение перед duty out-of-range: ожидался enabled");
    cmd.duty_percent = 101;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled() &&
          !board_pwm_last_enable,
          "скважность вне 0..100 после enable: PWM и плата должны отключиться");
    cmd.duty_percent = 50; board_pwm_result = false;
    CHECK(!pwm_output_apply(cmd) && !pwm_output_is_enabled(),
          "плата отказала при включении: PWM не должен считаться включённым");
    board_pwm_result = true;
    CHECK(pwm_output_apply(cmd) && pwm_output_is_enabled(),
          "плата снова принимает: ожидался enabled");
    cmd.enabled = false;
    CHECK(pwm_output_apply(cmd) && !pwm_output_is_enabled() &&
          !board_pwm_last_enable,
          "явное отключение после enable: плата должна получить disable");
    return failures ? 1 : 0;
}
'''
    if base == "diagnostics.c":
        return common + r'''
#include "diagnostics.h"
int main(void) {
    diagnostics_init();
    CHECK(diagnostics_count() == 0 && !diagnostics_has_fault(),
          "init: ожидались пустой журнал и нет аварии");
    diagnostics_record(DIAGNOSTICS_CODE_OK, 10);
    CHECK(diagnostics_count() == 1 && diagnostics_last_code() == 0 &&
          diagnostics_last_time_ms() == 10 && !diagnostics_has_fault(),
          "код 0: ожидалась запись без аварии");
    diagnostics_record(42, 25);
    CHECK(diagnostics_count() == 2 && diagnostics_last_code() == 42 &&
          diagnostics_last_time_ms() == 25 && diagnostics_has_fault(),
          "код 42: ожидались авария, код и время последнего события");
    diagnostics_clear();
    CHECK(diagnostics_count() == 0 && diagnostics_last_code() == 0 &&
          diagnostics_last_time_ms() == 0 && !diagnostics_has_fault(),
          "clear: ожидались пустой журнал и нет аварии");
    return failures ? 1 : 0;
}
'''
    if base == "storage.c":
        return common + r'''
#include "storage.h"
int main(void) {
    const uint8_t data[] = "123456789";
    uint8_t buf[9] = {0};
    uint16_t crc = storage_crc16(data, 9);
    CHECK(crc == 0x29B1u, "CRC-16/CCITT-FALSE для 123456789: ожидалась 0x29B1");
    CHECK(storage_record_valid(data, 9, crc),
          "целая запись: ожидался valid");
    CHECK(!storage_record_valid(data, 9, (uint16_t)(crc ^ 1u)),
          "битая CRC: ожидался отказ");
    CHECK(!storage_record_valid(NULL, 0, crc),
          "пустая запись: ожидался отказ");
    CHECK(!storage_save(NULL, 0), "сохранение пустой записи: ожидался отказ");
    CHECK(!storage_load(buf, sizeof(buf), crc),
          "host-плата без хранилища: ожидался отказ загрузки");
    return failures ? 1 : 0;
}
'''
    if base == "digital_input.c":
        return common + r'''
#include "digital_input.h"
int main(void) {
    digital_input_result_t r;
    digital_input_init(false);
    r = digital_input_update(true, true, 100, 20);
    CHECK(r.valid && !r.level && !r.changed,
          "первый фронт: дребезг не должен менять уровень сразу");
    r = digital_input_update(false, true, 110, 20);
    CHECK(r.valid && !r.level && !r.changed,
          "возврат до debounce: уровень должен остаться прежним");
    r = digital_input_update(true, true, 120, 20);
    for (uint32_t t = 121; t < 140; t++) {
        r = digital_input_update(true, true, t, 20);
        CHECK(r.valid && !r.level && !r.changed,
              "частые вызовы кандидата: таймер debounce не должен сбрасываться");
    }
    CHECK(r.valid && !r.level && !r.changed,
          "кандидат короче debounce: уровень должен остаться прежним");
    r = digital_input_update(true, true, 140, 20);
    CHECK(r.valid && r.level && r.changed,
          "кандидат выдержал debounce: ожидались новый уровень и changed");
    r = digital_input_update(false, false, 200, 20);
    CHECK(!r.valid && r.level && !r.changed,
          "недостоверный вход: уровень не меняется, valid=false");
    r = digital_input_update(false, true, 210, 0);
    CHECK(r.valid && !r.level && r.changed,
          "debounce=0: ожидалось немедленное изменение");
    return failures ? 1 : 0;
}
'''
    if base == "power_input.c":
        return common + r'''
#include "config.h"
#include "power_input.h"
int main(void) {
    power_input_result_t r = power_input_evaluate(false, SUPPLY_MIN_V * 1000u);
    CHECK(!r.power_good && r.reason == POWER_INPUT_INVALID,
          "недостоверное питание: ожидались отказ и INVALID");
    r = power_input_evaluate(true, SUPPLY_MIN_V * 1000u - 1u);
    CHECK(!r.power_good && r.reason == POWER_INPUT_LOW,
          "ниже минимума: ожидались отказ и LOW");
    r = power_input_evaluate(true, SUPPLY_MIN_V * 1000u);
    CHECK(r.power_good && r.reason == POWER_INPUT_OK,
          "минимум включительно: ожидались power_good и OK");
    r = power_input_evaluate(true, SUPPLY_MAX_V * 1000u);
    CHECK(r.power_good && r.reason == POWER_INPUT_OK,
          "максимум включительно: ожидались power_good и OK");
    r = power_input_evaluate(true, SUPPLY_MAX_V * 1000u + 1u);
    CHECK(!r.power_good && r.reason == POWER_INPUT_HIGH,
          "выше максимума: ожидались отказ и HIGH");
    return failures ? 1 : 0;
}
'''
    if base == "watchdog_safety.c":
        return common + r'''
#include "watchdog_safety.h"
extern int board_outputs_safe_calls;
extern int board_watchdog_kicks;
int main(void) {
    watchdog_safety_init();
    CHECK(board_outputs_safe_calls == 1 && board_watchdog_kicks == 0,
          "init: ожидались безопасные выходы без кормления watchdog");
    watchdog_safety_update(true);
    CHECK(board_watchdog_kicks == 1 && board_outputs_safe_calls == 1,
          "проверки пройдены: ожидалось кормление watchdog");
    watchdog_safety_update(false);
    CHECK(board_watchdog_kicks == 1 && board_outputs_safe_calls == 2,
          "проверки не пройдены: ожидались запрет выходов и голодный watchdog");
    watchdog_safety_update(true);
    CHECK(board_watchdog_kicks == 2,
          "проверки снова пройдены: ожидалось кормление watchdog");
    return failures ? 1 : 0;
}
'''
    if base == "hmi.c":
        return common + r'''
#include "hmi.h"
extern int board_hmi_calls;
extern uint8_t board_hmi_last_state_code;
extern bool board_hmi_last_fault;
int main(void) {
    hmi_init();
    CHECK(board_hmi_calls == 1 && board_hmi_last_state_code == 0 &&
          !board_hmi_last_fault,
          "init: ожидалась индикация состояния 0 без аварии");
    hmi_show(3, true);
    CHECK(board_hmi_calls == 2 && board_hmi_last_state_code == 3 &&
          board_hmi_last_fault,
          "авария: код и fault обязаны дойти до платы дословно");
    hmi_show(2, false);
    CHECK(board_hmi_last_state_code == 2 && !board_hmi_last_fault,
          "норма: код состояния обязан дойти до платы дословно");
    return failures ? 1 : 0;
}
'''
    if base == "heater_output.c":
        return common + r'''
#include "config.h"
#include "heater_output.h"
extern int board_heater_calls;
extern bool board_heater_last_enable;
extern bool board_heater_result;
extern int board_watchdog_kicks;
int main(void) {
    const uint32_t period_ms = (uint32_t)HEATER_PERIOD_S * 1000u;
    board_heater_result = true;
    heater_output_init();
    CHECK(!heater_output_is_on() && !board_heater_last_enable,
          "init: нагреватель обязан быть выключен");
    CHECK(heater_output_update(0, 50, true, true) &&
          heater_output_is_on() && board_heater_last_enable,
          "начало периода duty=50: ожидалось включение");
    CHECK(heater_output_update(period_ms / 2u - 1u, 50, true, true) &&
          heater_output_is_on(),
          "конец включённой доли: ожидалось ещё включено");
    CHECK(heater_output_update(period_ms / 2u, 50, true, true) &&
          !heater_output_is_on() && !board_heater_last_enable,
          "граница доли duty=50: ожидалось выключение");
    CHECK(heater_output_update(period_ms, 50, true, true) &&
          heater_output_is_on(),
          "новый период: ожидалось включение снова");
    CHECK(heater_output_update(period_ms, 0, true, true) &&
          !heater_output_is_on() && !board_heater_last_enable,
          "duty=0: ожидалось выключение");
    CHECK(heater_output_update(period_ms, 100, true, true) &&
          heater_output_is_on(),
          "duty=100: ожидалось включение весь период");
    CHECK(heater_output_update(period_ms, 50, false, true) &&
          !heater_output_is_on() && !board_heater_last_enable,
          "enabled=false: ожидалось выключение");
    CHECK(heater_output_update(period_ms, 50, true, true) &&
          heater_output_is_on(),
          "повторное включение перед invalid: ожидалось включено");
    CHECK(!heater_output_update(period_ms, 50, true, false) &&
          !heater_output_is_on() && !board_heater_last_enable,
          "valid=false: ожидались отказ и выключение");
    CHECK(!heater_output_update(period_ms, 101, true, true) &&
          !heater_output_is_on(),
          "duty>100: ожидались отказ и выключение");
    board_heater_result = false;
    CHECK(!heater_output_update(period_ms, 50, true, true) &&
          !heater_output_is_on(),
          "плата отказала: включённым считаться нельзя");
    CHECK(board_watchdog_kicks == 0,
          "watchdog: нагреватель кормить его не имеет права");
    return failures ? 1 : 0;
}
'''
    if base == "protection_interlock.c":
        return common + r'''
#include "protection_interlock.h"
extern int board_protection_calls;
extern bool board_protection_last_enable;
extern bool board_protection_result;
extern int board_watchdog_kicks;
int main(void) {
    protection_result_t r;
    board_protection_result = true;
    protection_interlock_init();
    CHECK(!board_protection_last_enable && !protection_interlock_is_tripped(),
          "init: драйвер запрещён, защёлки ещё нет");
    r = protection_interlock_update(50, true, 100, false);
    CHECK(!r.tripped && r.driver_allowed && r.reason == PROTECTION_OK &&
          board_protection_last_enable,
          "норма ниже предела: драйвер разрешён платой");
    r = protection_interlock_update(99, true, 100, false);
    CHECK(r.driver_allowed, "предел минус единица: ещё норма");
    r = protection_interlock_update(100, true, 100, false);
    CHECK(r.tripped && !r.driver_allowed &&
          r.reason == PROTECTION_OVER_LIMIT && !board_protection_last_enable,
          "значение равно пределу: авария и запрет драйвера");
    r = protection_interlock_update(0, true, 100, false);
    CHECK(r.tripped && !r.driver_allowed && protection_interlock_is_tripped(),
          "величина вернулась в норму без сброса: защёлка держится");
    r = protection_interlock_update(100, true, 100, true);
    CHECK(r.tripped && !r.driver_allowed,
          "сброс при превышении: защёлка не снимается");
    r = protection_interlock_update(0, true, 100, true);
    CHECK(!r.tripped && r.driver_allowed && r.reason == PROTECTION_OK,
          "явный сброс в норме: драйвер снова разрешён");
    r = protection_interlock_update(0, false, 100, false);
    CHECK(r.tripped && !r.driver_allowed &&
          r.reason == PROTECTION_INVALID && !board_protection_last_enable,
          "обрыв датчика защиты: авария и запрет драйвера");
    r = protection_interlock_update(0, false, 100, true);
    CHECK(r.tripped, "сброс при недостоверном датчике запрещён");
    r = protection_interlock_update(0, true, 100, true);
    CHECK(!r.tripped && r.driver_allowed, "датчик жив и сброс явный: норма");
    board_protection_result = false;
    r = protection_interlock_update(0, true, 100, false);
    CHECK(!r.tripped && !r.driver_allowed &&
          r.reason == PROTECTION_BOARD_REFUSED,
          "плата отказала: разрешение не выдумывается, защёлки нет");
    board_protection_result = true;
    r = protection_interlock_update(0, true, 100, false);
    CHECK(r.driver_allowed, "плата снова принимает: повторная попытка успешна");
    CHECK(board_watchdog_kicks == 0, "watchdog: защита его не кормит");
    return failures ? 1 : 0;
}
'''
    if base == "filter_tau.c":
        return common + r'''
#include "filter_tau.h"
int main(void) {
    filter_tau_result_t r;
    filter_tau_init();
    r = filter_tau_update(100, false, 100, 100);
    CHECK(!r.valid && r.value == 0, "invalid до первого: недостоверно, не выдумка");
    r = filter_tau_update(0, true, 100, 100);
    CHECK(r.valid && r.value == 0 && !r.saturated, "первое значение как есть");
    r = filter_tau_update(100, true, 100, 100);
    CHECK(r.valid && r.value == 50, "скачок dt=tau: половина пути");
    r = filter_tau_update(100, true, 100, 100);
    CHECK(r.value == 75, "скачок второй шаг: три четверти");
    r = filter_tau_update(100, true, 0, 100);
    CHECK(r.value == 75, "dt=0: значение не меняется");
    r = filter_tau_update(-100, true, 100, 0);
    CHECK(r.value == -100, "tau=0: значение как есть");
    r = filter_tau_update(500, false, 100, 100);
    CHECK(!r.valid && r.value == -100, "invalid: выход недостоверен");
    r = filter_tau_update(500, true, 100, 100);
    CHECK(r.valid && r.value == 500, "после invalid старая память не тянет");
    filter_tau_init();
    r = filter_tau_update(INT32_MAX, true, 100, 100);
    CHECK(r.value == INT32_MAX && r.saturated, "край int32: насыщение помечено");
    r = filter_tau_update(INT32_MIN, true, 100, 100);
    CHECK(r.value == 0 && r.saturated, "полный перепад без переполнения int64");
    return failures ? 1 : 0;
}
'''
    if base == "logger.c":
        return common + r'''
#include "logger.h"
int main(void) {
    logger_record_t rec;
    logger_init();
    CHECK(logger_count() == 0 && logger_lost() == 0, "init: пусто, потерь нет");
    CHECK(!logger_get(0, &rec), "get из пустого: false");
    CHECK(logger_push(10, 1, -5), "первая запись без потери");
    CHECK(logger_push(20, 2, 7), "вторая запись без потери");
    CHECK(logger_count() == 2, "count после двух записей");
    CHECK(logger_get(0, &rec) && rec.time_ms == 10 && rec.code == 1 &&
          rec.value == -5, "самая старая запись первой");
    CHECK(logger_get(1, &rec) && rec.time_ms == 20 && rec.code == 2,
          "вторая запись по порядку");
    CHECK(!logger_get(2, &rec) && !logger_get(0, NULL),
          "get вне диапазона и NULL: false");
    logger_init();
    for (uint32_t i = 0; i < LOGGER_CAPACITY; i++) {
        CHECK(logger_push(i, (uint16_t)i, (int32_t)i), "заполнение без потери");
    }
    CHECK(logger_count() == LOGGER_CAPACITY && logger_lost() == 0,
          "полный буфер без потерь");
    CHECK(!logger_push(1000, 99, 99), "переполнение: push честно говорит о потере");
    CHECK(logger_count() == LOGGER_CAPACITY && logger_lost() == 1,
          "переполнение: count на пределе, потеря посчитана");
    CHECK(logger_get(0, &rec) && rec.time_ms == 1,
          "переполнение: вытеснена самая старая");
    CHECK(logger_get(LOGGER_CAPACITY - 1, &rec) && rec.time_ms == 1000 &&
          rec.code == 99, "переполнение: новая запись последняя");
    CHECK(!logger_push(1001, 100, 100) && logger_lost() == 2,
          "второе переполнение: потери растут");
    logger_init();
    CHECK(logger_count() == 0 && logger_lost() == 0, "init сбрасывает потери");
    return failures ? 1 : 0;
}
'''
    if base == "adc_sensor.c":
        return common + r'''
#include "config.h"
#include "adc_sensor.h"
extern int board_adc_calls;
extern uint8_t board_adc_last_channel;
extern int32_t board_adc_value;
extern bool board_adc_result;
int main(void) {
    adc_sensor_result_t r;
    board_adc_result = true;
    board_adc_value = 500;
    adc_sensor_init();
    r = adc_sensor_update(0, 3, 10, 1000);
    CHECK(r.valid && r.raw == 500 && r.age_ms == 0 &&
          board_adc_calls == 1 && board_adc_last_channel == 3,
          "первое чтение: значение, канал и возраст 0");
    board_adc_value = 600;
    r = adc_sensor_update(SENSOR_PERIOD_MS - 1u, 3, 10, 1000);
    CHECK(r.valid && r.raw == 500 && r.age_ms == SENSOR_PERIOD_MS - 1u &&
          board_adc_calls == 1,
          "раньше периода: плату не дёргать, возраст честный");
    r = adc_sensor_update(SENSOR_PERIOD_MS, 3, 10, 1000);
    CHECK(r.valid && r.raw == 600 && r.age_ms == 0 && board_adc_calls == 2,
          "период прошёл: новое чтение");
    board_adc_value = 1000;
    r = adc_sensor_update(2u * SENSOR_PERIOD_MS, 3, 10, 1000);
    CHECK(r.valid && r.raw == 1000, "верхний край диапазона включительно");
    board_adc_value = 1001;
    r = adc_sensor_update(3u * SENSOR_PERIOD_MS, 3, 10, 1000);
    CHECK(!r.valid && r.age_ms == SENSOR_PERIOD_MS,
          "выше диапазона: короткое/рельс, valid=false");
    board_adc_value = 9;
    r = adc_sensor_update(4u * SENSOR_PERIOD_MS, 3, 10, 1000);
    CHECK(!r.valid, "ниже диапазона: обрыв/рельс, valid=false");
    board_adc_result = false;
    board_adc_value = 500;
    r = adc_sensor_update(5u * SENSOR_PERIOD_MS, 3, 10, 1000);
    CHECK(!r.valid && r.age_ms == 3u * SENSOR_PERIOD_MS,
          "плата отказала: valid=false, возраст от хорошего");
    board_adc_result = true;
    r = adc_sensor_update(6u * SENSOR_PERIOD_MS, 3, 1000, 10);
    CHECK(!r.valid, "диапазон перевёрнут: valid=false");
    adc_sensor_init();
    board_adc_result = false;
    r = adc_sensor_update(0, 0, 10, 1000);
    CHECK(!r.valid && r.age_ms == UINT32_MAX,
          "хорошего измерения не было: возраст UINT32_MAX");
    return failures ? 1 : 0;
}
'''
    if base == "rtc_sleep.c":
        return common + r'''
#include "rtc_sleep.h"
extern int board_rtc_reason_calls;
extern uint8_t board_rtc_reason_value;
extern bool board_rtc_reason_result;
extern int board_rtc_sleep_calls;
extern bool board_rtc_sleep_result;
int main(void) {
    board_rtc_reason_result = true;
    board_rtc_reason_value = 1;
    CHECK(rtc_sleep_wake_reason() == RTC_WAKE_TIME, "пробуждение по времени");
    board_rtc_reason_value = 2;
    CHECK(rtc_sleep_wake_reason() == RTC_WAKE_EVENT, "пробуждение по событию");
    board_rtc_reason_value = 9;
    CHECK(rtc_sleep_wake_reason() == RTC_WAKE_UNKNOWN, "чужой код это неизвестно");
    board_rtc_reason_result = false;
    board_rtc_reason_value = 2;
    CHECK(rtc_sleep_wake_reason() == RTC_WAKE_UNKNOWN,
          "плата отказала: причина не выдумывается");
    board_rtc_sleep_result = true;
    CHECK(!rtc_sleep_enter(false) && board_rtc_sleep_calls == 0,
          "выходы не безопасны: в сон нельзя и плата не тронута");
    CHECK(rtc_sleep_enter(true) && board_rtc_sleep_calls == 1,
          "выходы безопасны: сон через плату");
    board_rtc_sleep_result = false;
    CHECK(!rtc_sleep_enter(true), "плата отказала: сон не выдумывать");
    return failures ? 1 : 0;
}
'''
    if base == "oscilloscope_capture.c":
        return common + r'''
#include "oscilloscope_capture.h"
extern int board_scope_capture_calls;
extern int board_scope_stop_calls;
extern size_t board_scope_last_length;
extern int32_t board_scope_last_trigger;
extern bool board_scope_result;
int main(void) {
    int32_t samples[4] = {0, 0, 0, 0};
    board_scope_result = true;
    oscilloscope_capture_init();
    CHECK(board_scope_stop_calls == 1, "init: захват остановлен через плату");
    CHECK(!oscilloscope_capture_is_running(), "init: захват не идёт");
    CHECK(!oscilloscope_capture_run(NULL, 4, 10) &&
          board_scope_capture_calls == 0, "NULL буфер: отказ без платы");
    CHECK(!oscilloscope_capture_run(samples, 0, 10) &&
          board_scope_capture_calls == 0, "длина 0: отказ без платы");
    CHECK(oscilloscope_capture_run(samples, 4, 10) &&
          board_scope_last_length == 4 && board_scope_last_trigger == 10 &&
          samples[0] == 10, "триггер: буфер и уровень дошли до платы");
    CHECK(oscilloscope_capture_is_running(), "захват идёт после успеха платы");
    oscilloscope_capture_stop();
    CHECK(board_scope_stop_calls == 2 && !oscilloscope_capture_is_running(),
          "стоп: захват остановлен, вход не нагружает");
    board_scope_result = false;
    CHECK(!oscilloscope_capture_run(samples, 4, 10),
          "триггер не сработал: успех не выдумывать");
    CHECK(!oscilloscope_capture_is_running(), "отказ платы: захват не идёт");
    return failures ? 1 : 0;
}
'''
    if base == "encoder.c":
        return common + r'''
#include "encoder.h"
extern int board_encoder_calls;
extern int32_t board_encoder_count;
extern bool board_encoder_result;
int main(void) {
    encoder_result_t r;
    board_encoder_result = true;
    encoder_init();
    board_encoder_count = 100;
    r = encoder_update(0, 10);
    CHECK(r.valid && r.count == 100 && r.delta == 0 && r.age_ms == 0,
          "привязка: первый счёт достоверен, шага ещё нет");
    board_encoder_count = 105;
    r = encoder_update(10, 10);
    CHECK(r.valid && r.delta == 5, "движение вперёд: delta со знаком плюс");
    board_encoder_count = 103;
    r = encoder_update(20, 10);
    CHECK(r.valid && r.delta == -2, "реверс: delta со знаком минус");
    board_encoder_count = 104;
    r = encoder_update(30, 10);
    CHECK(r.valid && r.delta == 1, "дребезг на месте достоверен");
    board_encoder_count = 500;
    r = encoder_update(40, 10);
    CHECK(!r.valid, "невозможный скачок: потеря фронтов, valid=false");
    board_encoder_count = 502;
    r = encoder_update(50, 10);
    CHECK(r.valid && r.count == 502 && r.delta == 0,
          "новая привязка после потери, delta снова 0");
    board_encoder_result = false;
    r = encoder_update(60, 10);
    CHECK(!r.valid && r.age_ms == 10, "отказ платы: valid=false, возраст растёт");
    board_encoder_result = true;
    board_encoder_count = 900;
    r = encoder_update(70, 10);
    CHECK(r.valid && r.delta == 0, "после отказа привязка заново, не скачок");
    return failures ? 1 : 0;
}
'''
    if base == "pulse_capture.c":
        return common + r'''
#include "pulse_capture.h"
extern int board_pulse_calls;
extern uint32_t board_pulse_period_us;
extern bool board_pulse_result;
int main(void) {
    pulse_capture_result_t r;
    pulse_capture_init();
    board_pulse_result = false;
    r = pulse_capture_update(0, 1000, 100, 100000);
    CHECK(!r.valid && r.age_ms == UINT32_MAX, "импульсов не было: valid=false");
    board_pulse_result = true;
    board_pulse_period_us = 10000;
    r = pulse_capture_update(100, 1000, 100, 100000);
    CHECK(r.valid && r.period_us == 10000 && r.frequency_millihz == 100000,
          "период 10 мс это 100 Гц в миллигерцах");
    board_pulse_result = false;
    r = pulse_capture_update(1100, 1000, 100, 100000);
    CHECK(r.valid && r.age_ms == 1000, "край тайм-аута включительно ещё свежо");
    r = pulse_capture_update(1101, 1000, 100, 100000);
    CHECK(!r.valid, "пропадание импульсов: старое значение не свежо");
    board_pulse_result = true;
    board_pulse_period_us = 50;
    r = pulse_capture_update(1200, 1000, 100, 100000);
    CHECK(!r.valid, "период короче края ТЗ: помеха не принимается");
    board_pulse_period_us = 200000;
    r = pulse_capture_update(1300, 1000, 100, 100000);
    CHECK(!r.valid, "период длиннее края ТЗ: переполнение не принимается");
    board_pulse_period_us = 20000;
    r = pulse_capture_update(1400, 1000, 100, 100000);
    CHECK(r.valid && r.frequency_millihz == 50000, "новый импульс снова достоверен");
    int before = board_pulse_calls;
    r = pulse_capture_update(1500, 1000, 0, 100000);
    CHECK(!r.valid && board_pulse_calls == before,
          "min равен 0: ошибка ТЗ, плату не вызывать");
    return failures ? 1 : 0;
}
'''
    if base in ("dac_output.c", "relay_output.c", "motor_output.c", "smps_power.c", "foc_motor.c"):
        bid = base[:-2]
        return common + (r'''
#include "__BID__.h"
extern int board___BID___calls;
extern bool board___BID___last_enable;
extern int32_t board___BID___last_value;
extern bool board___BID___result;
int main(void) {
    __BID___command_t cmd = {true, true, 50, -100, 100};
    board___BID___result = true;
    CHECK(__BID___init(7), "init: плата приняла безопасное значение");
    CHECK(board___BID___calls == 1 && !board___BID___last_enable &&
          board___BID___last_value == 7,
          "reset: выход сразу безопасный и не прыгает");
    CHECK(!__BID___is_enabled(), "init: выход запрещён");
    CHECK(__BID___clamp_value(-200, -100, 100) == -100, "край снизу");
    CHECK(__BID___clamp_value(200, -100, 100) == 100, "край сверху");
    CHECK(__BID___clamp_value(5, -100, 100) == 5, "внутри диапазона без изменений");
    CHECK(__BID___apply(cmd) && board___BID___last_enable &&
          board___BID___last_value == 50, "включение: команда дошла до платы");
    CHECK(__BID___is_enabled(), "включение: is_enabled после успеха платы");
    cmd.value = 500;
    CHECK(__BID___apply(cmd) && board___BID___last_value == 100,
          "значение за краем ограничено, не завернулось");
    cmd.value = 50; cmd.permitted = false;
    CHECK(__BID___apply(cmd) && !board___BID___last_enable &&
          board___BID___last_value == 7,
          "запрещённое состояние: безопасное значение");
    CHECK(!__BID___is_enabled(), "запрещённое состояние: выход выключен");
    cmd.permitted = true; cmd.enable = false;
    CHECK(__BID___apply(cmd) && !board___BID___last_enable &&
          board___BID___last_value == 7, "enable=false: безопасное значение");
    cmd.enable = true; cmd.min_value = 100; cmd.max_value = -100;
    int before = board___BID___calls;
    CHECK(!__BID___apply(cmd) && board___BID___calls == before,
          "min больше max: ошибка ТЗ, плату не трогать");
    cmd.min_value = -100; cmd.max_value = 100;
    board___BID___result = false;
    CHECK(!__BID___apply(cmd), "плата отказала: успех не выдумывать");
    CHECK(!__BID___is_enabled(), "плата отказала: выход не считается включённым");
    return failures ? 1 : 0;
}
'''.replace("__BID__", bid))
    if base in ("can.c", "uart.c", "radio_link.c"):
        bid = base[:-2]
        too_long = ""
        if bid == "can":
            too_long = ("    CHECK(!can_send(tx, 9) && board_can_send_calls == 1,\n"
                        "          \"send длина 9: классический CAN не больше 8\");\n")
        return common + (r'''
#include "__BID__.h"
extern int board___BID___init_calls;
extern int board___BID___send_calls;
extern int board___BID___receive_calls;
extern size_t board___BID___last_length;
extern bool board___BID___result;
int main(void) {
    const uint8_t tx[3] = {1, 2, 3};
    uint8_t rx[2] = {0, 0};
    board___BID___result = true;
    __BID___init();
    CHECK(board___BID___init_calls == 1, "init: плата получила инициализацию");
    CHECK(!__BID___link_alive(0, 1000), "кадра не было: связь не жива");
    CHECK(!__BID___send(NULL, 3) && board___BID___send_calls == 0,
          "send NULL: отказ и тишина на плате");
    CHECK(!__BID___send(tx, 0) && board___BID___send_calls == 0,
          "send длина 0: отказ и тишина на плате");
    CHECK(__BID___send(tx, 3) && board___BID___send_calls == 1 &&
          board___BID___last_length == 3, "send: кадр дошёл до платы");
__TOO_LONG__    CHECK(!__BID___receive(100, NULL, 2) && board___BID___receive_calls == 0,
          "receive NULL: отказ и тишина на плате");
    CHECK(!__BID___receive(100, rx, 0) && board___BID___receive_calls == 0,
          "receive длина 0: отказ и тишина на плате");
    CHECK(__BID___receive(100, rx, 2) && rx[0] == 0x5Au,
          "receive: кадр платы дошёл до вызывающего");
    CHECK(__BID___link_alive(100, 1000) && __BID___link_alive(1100, 1000),
          "свежесть: край тайм-аута включительно");
    CHECK(!__BID___link_alive(1101, 1000),
          "потеря связи: старая команда не действует");
    board___BID___result = false;
    CHECK(!__BID___send(tx, 3), "плата отказала при отправке: успех не выдумывать");
    CHECK(!__BID___receive(2000, rx, 2), "плата отказала при приёме: кадра нет");
    CHECK(!__BID___link_alive(2000, 1000),
          "отказ приёма свежесть не обновляет");
    return failures ? 1 : 0;
}
'''.replace("__BID__", bid).replace("__TOO_LONG__", too_long))
    if base == "i2c_spi.c":
        return common + r'''
#include "i2c_spi.h"
extern int board_i2c_spi_init_calls;
extern int board_i2c_spi_write_calls;
extern int board_i2c_spi_read_calls;
extern size_t board_i2c_spi_last_length;
extern bool board_i2c_spi_result;
int main(void) {
    const uint8_t tx[3] = {1, 2, 3};
    uint8_t rx[2] = {0, 0};
    board_i2c_spi_result = true;
    i2c_spi_init();
    CHECK(board_i2c_spi_init_calls == 1,
          "init: плата обязана получить инициализацию шины");
    CHECK(!i2c_spi_send(NULL, 3) && board_i2c_spi_write_calls == 0,
          "send NULL: ожидались отказ и тишина на плате");
    CHECK(!i2c_spi_send(tx, 0) && board_i2c_spi_write_calls == 0,
          "send длина 0: ожидались отказ и тишина на плате");
    CHECK(i2c_spi_send(tx, 3) && board_i2c_spi_write_calls == 1 &&
          board_i2c_spi_last_length == 3,
          "send: данные и длина обязаны дойти до платы");
    CHECK(!i2c_spi_receive(NULL, 2) && board_i2c_spi_read_calls == 0,
          "receive NULL: ожидались отказ и тишина на плате");
    CHECK(!i2c_spi_receive(rx, 0) && board_i2c_spi_read_calls == 0,
          "receive длина 0: ожидались отказ и тишина на плате");
    CHECK(i2c_spi_receive(rx, 2) && rx[0] == 0x5Au &&
          board_i2c_spi_read_calls == 1 && board_i2c_spi_last_length == 2,
          "receive: буфер платы обязан дойти до вызывающего");
    board_i2c_spi_result = false;
    CHECK(!i2c_spi_send(tx, 3),
          "плата отказала при записи: успех выдумывать нельзя");
    CHECK(!i2c_spi_receive(rx, 2),
          "плата отказала при чтении: успех выдумывать нельзя");
    return failures ? 1 : 0;
}
'''
    if base == "app.c":
        accepted = accepted or {}
        has_pwm = "App/pwm_output.h" in accepted
        has_heater = "App/heater_output.h" in accepted
        has_diagnostics = "App/diagnostics.h" in accepted
        has_protection = "App/protection_interlock.h" in accepted
        has_hmi = "board_hmi_show" in accepted.get("Board/board_api.h", "")
        includes = '#include "app.h"\n'
        if has_pwm:
            includes += '#include "config.h"\n#include "pwm_output.h"\n'
            includes += ("extern int board_pwm_calls;\n"
                         "extern uint32_t board_pwm_last_frequency_hz;\n"
                         "extern uint8_t board_pwm_last_duty_percent;\n"
                         "extern bool board_pwm_last_enable;\n"
                         "extern bool board_pwm_result;\n"
                         "extern int board_outputs_safe_calls;\n")
        if has_heater:
            includes += '#include "heater_output.h"\n'
            includes += ("extern bool board_heater_last_enable;\n"
                         "extern int32_t board_heater_last_value;\n"
                         "extern bool board_heater_result;\n")
        if has_protection:
            includes += '#include "protection_interlock.h"\n'
            includes += ("extern bool board_protection_last_enable;\n"
                         "extern bool board_protection_result;\n")
        if has_diagnostics:
            includes += '#include "diagnostics.h"\n'
        if has_hmi:
            includes += ("extern int board_hmi_calls;\n"
                         "extern uint8_t board_hmi_last_state_code;\n"
                         "extern bool board_hmi_last_fault;\n")
        extra = app_extra_integration([h[4:-2] for h in accepted if h.startswith("App/") and h.endswith(".h")])
        if "SUPPLY_MIN_V" in extra["setup"]:
            includes += "#include <config.h>" + chr(10)
        includes += extra["externs"]
        pwm_setup = extra["setup"] + extra["board_setup"]
        if has_pwm:
            pwm_setup += ("    in.pwm_frequency_hz = PWM_FREQ_MIN_HZ;\n"
                         "    in.pwm_duty_percent = 50;\n")
        if has_heater:
            pwm_setup += "    in.heater_duty_percent = 50;\n"
        if has_protection:
            pwm_setup += ("    in.protection_value = 0;\n"
                          "    in.protection_limit = 100;\n"
                          "    in.protection_valid = true;\n")
        diag_decl = "    uint32_t diag_before = 0;\n" if has_diagnostics else ""
        diag_init = ""
        if has_diagnostics:
            diag_init = ('    CHECK(diagnostics_count() == 0,\n'
                         '          "app init: diagnostics должен быть очищен");\n')
        diag_idle = ""
        if has_diagnostics:
            diag_idle = ('    diag_before = diagnostics_count();\n'
                         '    out = app_update(in);\n'
                         '    CHECK(diagnostics_count() == diag_before,\n'
                         '          "app IDLE повторно: diagnostics без дубля каждый вызов");\n')
        pwm_off = ""
        if has_pwm:
            pwm_off = ('    CHECK(!board_pwm_last_enable && !pwm_output_is_enabled(),\n'
                       '          "app вне RUN: PWM должен быть отключён на плате");\n')
        if has_heater:
            pwm_off += ('    CHECK(!board_heater_last_enable && !heater_output_is_on(),\n'
                        '          "app вне RUN: нагреватель должен быть отключён на плате");\n')
        pwm_run = ""
        if has_pwm:
            pwm_run = ('    CHECK(board_pwm_last_enable && pwm_output_is_enabled() &&\n'
                       '          board_pwm_last_frequency_hz == PWM_FREQ_MIN_HZ &&\n'
                       '          board_pwm_last_duty_percent == 50,\n'
                       '          "app RUN: PWM должен примениться с входами частоты и скважности");\n'
                       '    in.pwm_duty_percent = 25;\n'
                       '    out = app_update(in);\n'
                       '    CHECK(out.state == STATE_RUN && out.output_enabled &&\n'
                       '          board_pwm_last_enable && board_pwm_last_duty_percent == 25,\n'
                       '          "app RUN изменение скважности: плата должна получить новое значение");\n'
                       '    in.pwm_duty_percent = 50;\n')
        if has_heater:
            pwm_run += ('    CHECK(board_heater_last_enable && heater_output_is_on() &&\n'
                        '          board_heater_last_value == 100,\n'
                        '          "app RUN начало периода duty=50: нагреватель обязан включиться на плате");\n')
        diag_run = ""
        if has_diagnostics:
            diag_run = ('    diag_before = diagnostics_count();\n'
                        '    out = app_update(in);\n'
                        '    CHECK(diagnostics_count() == diag_before,\n'
                        '          "app RUN повторно: diagnostics без дубля каждый вызов");\n')
        hmi_run = ""
        if has_hmi:
            hmi_run = ('    CHECK(board_hmi_calls > 0 && !board_hmi_last_fault,\n'
                       '          "app RUN: HMI должна показывать состояние без аварии");\n')
        board_failure = ""
        if has_pwm:
            board_failure = ('    board_pwm_result = false;\n'
                             '    out = app_update(in);\n'
                             '    CHECK(out.state == STATE_RUN && !out.output_enabled && out.fault,\n'
                             '          "app отказ платы PWM: output_enabled=false и fault=true");\n'
                             '    board_pwm_result = true;\n'
                             '    out = app_update(in);\n'
                             '    CHECK(out.state == STATE_RUN && out.output_enabled && !out.fault,\n'
                             '          "app плата снова принимает PWM: выход снова разрешён");\n')
        if has_heater:
            board_failure += ('    board_heater_result = false;\n'
                              '    out = app_update(in);\n'
                              '    CHECK(out.state == STATE_RUN && !out.output_enabled && out.fault &&\n'
                              '          !heater_output_is_on(),\n'
                              '          "app отказ платы нагревателя: output_enabled=false и fault=true");\n'
                              '    board_heater_result = true;\n'
                              '    out = app_update(in);\n'
                              '    CHECK(out.state == STATE_RUN && out.output_enabled && !out.fault,\n'
                              '          "app плата снова принимает нагреватель: выход снова разрешён");\n')
        if has_protection:
            board_failure += ('    board_protection_result = false;\n'
                              '    out = app_update(in);\n'
                              '    CHECK(out.state == STATE_RUN && !out.output_enabled && out.fault,\n'
                              '          "app плата отказала защите: выход запрещён, fault=true, RUN держится");\n'
                              '    board_protection_result = true;\n'
                              '    out = app_update(in);\n'
                              '    CHECK(out.state == STATE_RUN && out.output_enabled && !out.fault,\n'
                              '          "app плата снова принимает защиту: выход снова разрешён");\n')
        protection_trip = ""
        if has_protection:
            protection_trip = (
                '    in.protection_value = 100;\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_FAULT && !out.output_enabled && out.fault &&\n'
                '          !board_protection_last_enable && protection_interlock_is_tripped(),\n'
                '          "app защита на пределе: FAULT, драйвер запрещён платой");\n'
                '    in.protection_value = 0;\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_FAULT && !out.output_enabled,\n'
                '          "app защита без сброса: FAULT держится в норме");\n'
                '    in.protection_reset_request = true; in.reset_request = true;\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_OFF && !out.output_enabled &&\n'
                '          !protection_interlock_is_tripped(),\n'
                '          "app явный сброс защиты: OFF, не RUN");\n'
                '    in = good();\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_IDLE, "app после сброса защиты: IDLE");\n'
                '    in.start_request = true;\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_CONFIRM, "app после сброса защиты: CONFIRM");\n'
                '    in.confirm = true;\n'
                '    out = app_update(in);\n'
                '    CHECK(out.state == STATE_RUN && out.output_enabled && !out.fault,\n'
                '          "app после сброса защиты: RUN только через подтверждение");\n')
        diag_fault = ""
        if has_diagnostics:
            diag_fault = ('    diag_before = diagnostics_count();\n')
        diag_fault_check = ""
        if has_diagnostics:
            diag_fault_check = ('    CHECK(diagnostics_count() == diag_before + 1 &&\n'
                                '          diagnostics_last_code() == APP_DIAGNOSTIC_FAULT,\n'
                                '          "app fault: diagnostics пишет App ровно одно событие аварии");\n'
                                '    diag_before = diagnostics_count();\n')
        diag_fault_repeat = ""
        if has_diagnostics:
            diag_fault_repeat = ('    CHECK(diagnostics_count() == diag_before,\n'
                                 '          "app FAULT повторно: diagnostics без дубля аварии");\n'
                                 '    diag_before = diagnostics_count();\n')
        diag_reset_check = ""
        if has_diagnostics:
            diag_reset_check = ('    CHECK(diagnostics_count() == diag_before + 1 &&\n'
                                '          diagnostics_last_code() == APP_DIAGNOSTIC_RESET,\n'
                                '          "app reset: diagnostics пишет App ровно одно событие reset");\n')
        hmi_fault = ""
        if has_hmi:
            hmi_fault = ('    CHECK(board_hmi_calls > 0 && board_hmi_last_fault,\n'
                         '          "app fault: HMI должна показывать аварию");\n')
        body = r'''
static app_inputs_t good(void) {
    app_inputs_t in = {0};
    in.valid = true; in.power_good = true; in.command_valid = true;
__PWM_SETUP__    return in;
}
int main(void) {
    app_inputs_t in = good();
    app_outputs_t out;
__DIAG_DECL____PWM_RESULT__    app_init();
    CHECK(app_get_state() == STATE_OFF, "app init: ожидался OFF");
__DIAG_INIT__    in.valid = false;
    out = app_update(in);
    CHECK(out.state == STATE_OFF && !out.output_enabled,
          "app без valid: ожидались OFF и запрещённый выход");
__PWM_OFF__    in = good();
    out = app_update(in);
    CHECK(out.state == STATE_IDLE && !out.output_enabled,
          "app с valid/power: ожидался IDLE без выхода");
__PWM_OFF____DIAG_IDLE__    in.start_request = true;
    out = app_update(in);
    CHECK(out.state == STATE_CONFIRM && !out.output_enabled,
          "app start: ожидался CONFIRM, не RUN");
__PWM_OFF__    in.confirm = true;
    out = app_update(in);
    CHECK(out.state == STATE_RUN && out.output_enabled && !out.fault,
          "app confirm: ожидались RUN, разрешённый выход и нет аварии");
__PWM_RUN____DIAG_RUN____HMI_RUN____BOARD_FAILURE____PROTECTION_TRIP____DIAG_FAULT__    in.fault = true;
    out = app_update(in);
    CHECK(out.state == STATE_FAULT && !out.output_enabled && out.fault,
          "app fault: ожидались FAULT, запрещённый выход и fault=true");
__PWM_OFF____DIAG_FAULT_CHECK____HMI_FAULT__    in.fault = false;
    out = app_update(in);
    CHECK(out.state == STATE_FAULT && !out.output_enabled,
          "app FAULT без reset: ожидалось удержание FAULT");
__PWM_OFF____DIAG_FAULT_REPEAT__    in.reset_request = true;
    out = app_update(in);
    CHECK(out.state == STATE_OFF && !out.output_enabled,
          "app reset: ожидался OFF, не RUN/IDLE");
__PWM_OFF____DIAG_RESET_CHECK__    return failures ? 1 : 0;
}
'''
        body = (body.replace("__PWM_SETUP__", pwm_setup)
                    .replace("__DIAG_DECL__", diag_decl)
                    .replace("__PWM_RESULT__",
                             "    board_pwm_result = true;\n" if has_pwm else "")
                    .replace("__DIAG_INIT__", diag_init)
                    .replace("__PWM_OFF__", pwm_off)
                    .replace("__DIAG_IDLE__", diag_idle)
                    .replace("__PWM_RUN__", pwm_run)
                    .replace("__DIAG_RUN__", diag_run)
                    .replace("__HMI_RUN__", hmi_run)
                    .replace("__BOARD_FAILURE__", board_failure)
                    .replace("__PROTECTION_TRIP__", protection_trip)
                    .replace("__DIAG_FAULT__", diag_fault)
                    .replace("__DIAG_FAULT_CHECK__", diag_fault_check)
                    .replace("__HMI_FAULT__", hmi_fault)
                    .replace("__DIAG_FAULT_REPEAT__", diag_fault_repeat)
                    .replace("__DIAG_RESET_CHECK__", diag_reset_check))
        return common + includes + body
    return None


def _recording_board_stub():
    """Записывающая плата для behavior-тестов PWM/App вместо host-заглушки."""
    return r'''
#include "board_api.h"
int board_init_safe_calls;
int board_outputs_safe_calls;
int board_pwm_calls;
uint32_t board_pwm_last_frequency_hz;
uint8_t board_pwm_last_duty_percent;
bool board_pwm_last_enable;
bool board_pwm_result = true;
int board_watchdog_kicks;
int board_hmi_calls;
uint8_t board_hmi_last_state_code;
bool board_hmi_last_fault;
int board_i2c_spi_init_calls;
int board_i2c_spi_write_calls;
int board_i2c_spi_read_calls;
size_t board_i2c_spi_last_length;
bool board_i2c_spi_result = true;
int board_heater_calls;
bool board_heater_last_enable;
int32_t board_heater_last_value;
bool board_heater_result = true;
int board_protection_calls;
bool board_protection_last_enable;
bool board_protection_result = true;
int board_adc_calls;
uint8_t board_adc_last_channel;
int32_t board_adc_value;
bool board_adc_result = true;
void board_init_safe(void) { board_init_safe_calls++; board_outputs_safe(); }
void board_outputs_safe(void) {
    board_outputs_safe_calls++;
    board_pwm_last_enable = false;
    board_heater_last_enable = false;
    board_protection_last_enable = false;
}
bool board_power_good(void) { return true; }
bool board_pwm_apply(uint32_t frequency_hz, uint8_t duty_percent, bool enable) {
    board_pwm_calls++;
    board_pwm_last_frequency_hz = frequency_hz;
    board_pwm_last_duty_percent = duty_percent;
    board_pwm_last_enable = enable;
    return board_pwm_result;
}
bool board_digital_input_read(bool *level) {
    if (level) *level = false;
    return true;
}
void board_watchdog_kick(void) { board_watchdog_kicks++; }
void board_hmi_show(uint8_t state_code, bool fault) {
    board_hmi_calls++;
    board_hmi_last_state_code = state_code;
    board_hmi_last_fault = fault;
}
bool board_storage_read(uint8_t *data, size_t length) {
    (void)data; (void)length; return false;
}
bool board_storage_write(const uint8_t *data, size_t length) {
    (void)data; (void)length; return false;
}
bool board_adc_read(uint8_t channel, int32_t *value) {
    board_adc_calls++;
    board_adc_last_channel = channel;
    if (value) *value = board_adc_value;
    return board_adc_result;
}
int board_encoder_calls;
int32_t board_encoder_count;
bool board_encoder_result = true;
bool board_encoder_read(int32_t *count) {
    board_encoder_calls++;
    if (count) *count = board_encoder_count;
    return board_encoder_result;
}
int board_pulse_calls;
uint32_t board_pulse_period_us;
bool board_pulse_result;
bool board_pulse_capture_read(uint32_t *period_us) {
    board_pulse_calls++;
    if (period_us) *period_us = board_pulse_period_us;
    return board_pulse_result;
}
int board_rtc_reason_calls;
uint8_t board_rtc_reason_value;
bool board_rtc_reason_result = true;
int board_rtc_sleep_calls;
bool board_rtc_sleep_result = true;
bool board_rtc_wake_reason(uint8_t *reason) {
    board_rtc_reason_calls++;
    if (reason) *reason = board_rtc_reason_value;
    return board_rtc_reason_result;
}
bool board_rtc_enter_sleep(void) {
    board_rtc_sleep_calls++;
    return board_rtc_sleep_result;
}
int board_scope_capture_calls;
int board_scope_stop_calls;
size_t board_scope_last_length;
int32_t board_scope_last_trigger;
bool board_scope_result = true;
bool board_scope_capture(int32_t *samples, size_t length, int32_t trigger_level) {
    board_scope_capture_calls++;
    board_scope_last_length = length;
    board_scope_last_trigger = trigger_level;
    if (samples && length) samples[0] = trigger_level;
    return board_scope_result;
}
void board_scope_stop(void) { board_scope_stop_calls++; }
int board_relay_output_calls;
bool board_relay_output_last_enable;
int32_t board_relay_output_last_value;
bool board_relay_output_result = true;
bool board_relay_output_apply(bool enable, int32_t value) {
    board_relay_output_calls++;
    board_relay_output_last_enable = enable;
    board_relay_output_last_value = value;
    return board_relay_output_result;
}
int board_motor_output_calls;
bool board_motor_output_last_enable;
int32_t board_motor_output_last_value;
bool board_motor_output_result = true;
bool board_motor_output_apply(bool enable, int32_t value) {
    board_motor_output_calls++;
    board_motor_output_last_enable = enable;
    board_motor_output_last_value = value;
    return board_motor_output_result;
}
int board_dac_output_calls;
bool board_dac_output_last_enable;
int32_t board_dac_output_last_value;
bool board_dac_output_result = true;
bool board_dac_output_apply(bool enable, int32_t value) {
    board_dac_output_calls++;
    board_dac_output_last_enable = enable;
    board_dac_output_last_value = value;
    return board_dac_output_result;
}
int board_smps_power_calls;
bool board_smps_power_last_enable;
int32_t board_smps_power_last_value;
bool board_smps_power_result = true;
bool board_smps_power_apply(bool enable, int32_t value) {
    board_smps_power_calls++;
    board_smps_power_last_enable = enable;
    board_smps_power_last_value = value;
    return board_smps_power_result;
}
int board_foc_motor_calls;
bool board_foc_motor_last_enable;
int32_t board_foc_motor_last_value;
bool board_foc_motor_result = true;
bool board_foc_motor_apply(bool enable, int32_t value) {
    board_foc_motor_calls++;
    board_foc_motor_last_enable = enable;
    board_foc_motor_last_value = value;
    return board_foc_motor_result;
}
bool board_heater_output_apply(bool enable, int32_t value) {
    board_heater_calls++;
    board_heater_last_enable = enable;
    board_heater_last_value = value;
    return board_heater_result;
}
bool board_protection_driver_enable(bool enable) {
    board_protection_calls++;
    board_protection_last_enable = enable;
    return board_protection_result;
}
int board_uart_init_calls;
int board_uart_send_calls;
int board_uart_receive_calls;
size_t board_uart_last_length;
bool board_uart_result = true;
void board_uart_init(void) { board_uart_init_calls++; }
bool board_uart_send(const uint8_t *data, size_t length) {
    (void)data; board_uart_send_calls++; board_uart_last_length = length;
    return board_uart_result;
}
bool board_uart_receive(uint8_t *data, size_t length) {
    board_uart_receive_calls++; board_uart_last_length = length;
    if (data && length) data[0] = 0x5Au;
    return board_uart_result;
}
int board_can_init_calls;
int board_can_send_calls;
int board_can_receive_calls;
size_t board_can_last_length;
bool board_can_result = true;
void board_can_init(void) { board_can_init_calls++; }
bool board_can_send(const uint8_t *data, size_t length) {
    (void)data; board_can_send_calls++; board_can_last_length = length;
    return board_can_result;
}
bool board_can_receive(uint8_t *data, size_t length) {
    board_can_receive_calls++; board_can_last_length = length;
    if (data && length) data[0] = 0x5Au;
    return board_can_result;
}
void board_i2c_spi_init(void) { board_i2c_spi_init_calls++; }
bool board_i2c_spi_write(const uint8_t *data, size_t length) {
    (void)data;
    board_i2c_spi_write_calls++;
    board_i2c_spi_last_length = length;
    return board_i2c_spi_result;
}
bool board_i2c_spi_read(uint8_t *data, size_t length) {
    if (data && length) data[0] = 0x5Au;
    board_i2c_spi_read_calls++;
    board_i2c_spi_last_length = length;
    return board_i2c_spi_result;
}
int board_radio_link_init_calls;
int board_radio_link_send_calls;
int board_radio_link_receive_calls;
size_t board_radio_link_last_length;
bool board_radio_link_result = true;
void board_radio_link_init(void) { board_radio_link_init_calls++; }
bool board_radio_link_send(const uint8_t *data, size_t length) {
    (void)data; board_radio_link_send_calls++; board_radio_link_last_length = length;
    return board_radio_link_result;
}
bool board_radio_link_receive(uint8_t *data, size_t length) {
    board_radio_link_receive_calls++; board_radio_link_last_length = length;
    if (data && length) data[0] = 0x5Au;
    return board_radio_link_result;
}
'''



def _reference_dependency_sources(accepted):
    """Правильные зависимости только для оценки App/app.c.

    Реальные выбранные state/pwm/diagnostics могут быть дефектны; их дефекты
    подписываются на своих файлах и в общей проверке проекта. Для app.c
    подставляем системные эталоны по наличию контрактных заголовков, чтобы
    не наказывать интеграцию за чужие ошибки и не маскировать её собственные.
    """
    accepted = accepted or {}
    refs = {}
    if "App/state_machine.h" in accepted:
        refs["App/state_machine.c"] = r'''
#include "state_machine.h"
static state_machine_state_t current_state = STATE_OFF;
void state_machine_init(void) { current_state = STATE_OFF; }
state_machine_state_t state_machine_get_state(void) { return current_state; }
void state_machine_update(state_machine_inputs_t inputs,
                          state_machine_outputs_t *outputs) {
    bool ready = inputs.valid && inputs.power_good &&
                 inputs.command_valid && !inputs.fault;
    switch (current_state) {
        case STATE_OFF:
            if (ready) current_state = STATE_IDLE;
            break;
        case STATE_IDLE:
            if (!ready) current_state = STATE_FAULT;
            else if (inputs.start_request && !inputs.stop_request)
                current_state = STATE_CONFIRM;
            break;
        case STATE_CONFIRM:
            if (!ready) current_state = STATE_FAULT;
            else if (inputs.stop_request) current_state = STATE_IDLE;
            else if (inputs.confirm) current_state = STATE_RUN;
            break;
        case STATE_RUN:
            if (!ready) current_state = STATE_FAULT;
            else if (inputs.stop_request) current_state = STATE_IDLE;
            break;
        case STATE_FAULT:
            if (inputs.reset_request && inputs.valid && inputs.power_good &&
                !inputs.fault)
                current_state = STATE_OFF;
            break;
    }
    outputs->state = current_state;
    outputs->output_enabled = (current_state == STATE_RUN);
}
'''
    if "App/pwm_output.h" in accepted:
        refs["App/pwm_output.c"] = r'''
#include "pwm_output.h"
#include "config.h"
#include "board_api.h"
#ifndef PWM_FREQ_MIN_HZ
#define PWM_FREQ_MIN_HZ (1)
#endif
#ifndef PWM_FREQ_MAX_HZ
#define PWM_FREQ_MAX_HZ (200000)
#endif
static bool enabled_state;
void pwm_output_init(void) { enabled_state = false; }
uint32_t pwm_output_clamp_frequency(uint32_t frequency_hz) {
    if (frequency_hz < PWM_FREQ_MIN_HZ) return PWM_FREQ_MIN_HZ;
    if (frequency_hz > PWM_FREQ_MAX_HZ) return PWM_FREQ_MAX_HZ;
    return frequency_hz;
}
uint8_t pwm_output_clamp_duty(uint8_t duty_percent) {
    return duty_percent > 100 ? 100 : duty_percent;
}
bool pwm_output_apply(pwm_output_command_t command) {
    if (!command.valid || command.frequency_hz < PWM_FREQ_MIN_HZ ||
        command.frequency_hz > PWM_FREQ_MAX_HZ || command.duty_percent > 100) {
        enabled_state = false;
        (void)board_pwm_apply(command.frequency_hz, command.duty_percent, false);
        return false;
    }
    if (!command.enabled) {
        enabled_state = false;
        (void)board_pwm_apply(command.frequency_hz, command.duty_percent, false);
        return true;
    }
    enabled_state = board_pwm_apply(command.frequency_hz,
                                    command.duty_percent, true);
    return enabled_state;
}
bool pwm_output_is_enabled(void) { return enabled_state; }
'''
    if "App/hmi.h" in accepted:
        refs["App/hmi.c"] = r'''
#include "hmi.h"
#include "board_api.h"
void hmi_init(void) { board_hmi_show(0, false); }
void hmi_show(uint8_t state_code, bool fault) {
    board_hmi_show(state_code, fault);
}
'''
    if "App/diagnostics.h" in accepted:
        refs["App/diagnostics.c"] = r'''
#include "diagnostics.h"
static uint32_t count_state;
static uint16_t last_code_state;
static uint32_t last_time_state;
void diagnostics_init(void) { diagnostics_clear(); }
void diagnostics_record(uint16_t code, uint32_t now_ms) {
    if (count_state != UINT32_MAX) count_state++;
    last_code_state = code;
    last_time_state = now_ms;
}
uint32_t diagnostics_count(void) { return count_state; }
uint16_t diagnostics_last_code(void) { return last_code_state; }
uint32_t diagnostics_last_time_ms(void) { return last_time_state; }
bool diagnostics_has_fault(void) {
    return last_code_state != DIAGNOSTICS_CODE_OK;
}
void diagnostics_clear(void) {
    count_state = 0;
    last_code_state = DIAGNOSTICS_CODE_OK;
    last_time_state = 0;
}
'''
    if "App/heater_output.h" in accepted:
        refs["App/heater_output.c"] = r'''
#include "heater_output.h"
#include "config.h"
#include "board_api.h"
#ifndef HEATER_PERIOD_S
#define HEATER_PERIOD_S (10)
#endif
static bool heater_on;
void heater_output_init(void) {
    heater_on = false;
    (void)board_heater_output_apply(false, 0);
}
bool heater_output_update(uint32_t now_ms, uint8_t duty_percent,
                          bool enabled, bool valid) {
    if (!valid || duty_percent > 100) {
        heater_on = false;
        (void)board_heater_output_apply(false, 0);
        return false;
    }
    if (!enabled || duty_percent == 0) {
        heater_on = false;
        (void)board_heater_output_apply(false, 0);
        return true;
    }
    uint32_t period_ms = (uint32_t)HEATER_PERIOD_S * 1000u;
    bool on = (now_ms % period_ms) < (uint32_t)duty_percent * period_ms / 100u;
    bool ok = board_heater_output_apply(on, on ? 100 : 0);
    heater_on = on && ok;
    return ok;
}
bool heater_output_is_on(void) { return heater_on; }
'''
    if "App/protection_interlock.h" in accepted:
        refs["App/protection_interlock.c"] = r'''
#include "protection_interlock.h"
#include "board_api.h"
static bool tripped_state;
static protection_reason_t reason_state = PROTECTION_NOT_READY;
void protection_interlock_init(void) {
    tripped_state = false;
    reason_state = PROTECTION_NOT_READY;
    (void)board_protection_driver_enable(false);
}
protection_result_t protection_interlock_update(int32_t value, bool valid,
                                                int32_t limit,
                                                bool reset_request) {
    protection_result_t result;
    if (!valid) {
        tripped_state = true;
        reason_state = PROTECTION_INVALID;
    } else if (value >= limit) {
        tripped_state = true;
        reason_state = PROTECTION_OVER_LIMIT;
    } else if (tripped_state && reset_request) {
        tripped_state = false;
        reason_state = PROTECTION_OK;
    } else if (!tripped_state) {
        reason_state = PROTECTION_OK;
    }
    bool allowed = !tripped_state && reason_state == PROTECTION_OK;
    bool ok = board_protection_driver_enable(allowed);
    result.tripped = tripped_state;
    result.driver_allowed = allowed && ok;
    result.reason = (allowed && !ok) ? PROTECTION_BOARD_REFUSED : reason_state;
    return result;
}
bool protection_interlock_is_tripped(void) { return tripped_state; }
'''
    if "App/filter_tau.h" in accepted:
        refs["App/filter_tau.c"] = r'''
#include "filter_tau.h"
static int32_t state_value;
static bool initialized;
void filter_tau_init(void) { state_value = 0; initialized = false; }
filter_tau_result_t filter_tau_update(int32_t input, bool valid,
                                      uint32_t dt_ms, uint32_t tau_ms) {
    filter_tau_result_t result;
    result.saturated = (input == INT32_MAX || input == INT32_MIN);
    if (!valid) {
        initialized = false;
        result.value = state_value;
        result.valid = false;
        result.saturated = false;
        return result;
    }
    if (!initialized || tau_ms == 0) {
        state_value = input;
        initialized = true;
    } else if (dt_ms > 0) {
        int64_t diff = (int64_t)input - (int64_t)state_value;
        int64_t step = diff * (int64_t)dt_ms /
                       ((int64_t)tau_ms + (int64_t)dt_ms);
        state_value = (int32_t)((int64_t)state_value + step);
    }
    result.value = state_value;
    result.valid = true;
    return result;
}
'''
    if "App/logger.h" in accepted:
        refs["App/logger.c"] = r'''
#include "logger.h"
#include <stddef.h>
static logger_record_t records[LOGGER_CAPACITY];
static uint32_t head;
static uint32_t count_state;
static uint32_t lost_state;
void logger_init(void) { head = 0; count_state = 0; lost_state = 0; }
bool logger_push(uint32_t time_ms, uint16_t code, int32_t value) {
    bool lost = (count_state == LOGGER_CAPACITY);
    uint32_t pos = (head + count_state) % LOGGER_CAPACITY;
    records[pos].time_ms = time_ms;
    records[pos].code = code;
    records[pos].value = value;
    if (lost) {
        head = (head + 1u) % LOGGER_CAPACITY;
        lost_state++;
    } else {
        count_state++;
    }
    return !lost;
}
uint32_t logger_count(void) { return count_state; }
uint32_t logger_lost(void) { return lost_state; }
bool logger_get(uint32_t index, logger_record_t *record) {
    if (record == NULL || index >= count_state) return false;
    *record = records[(head + index) % LOGGER_CAPACITY];
    return true;
}
'''
    if "App/adc_sensor.h" in accepted:
        refs["App/adc_sensor.c"] = r'''
#include "adc_sensor.h"
#include "config.h"
#include "board_api.h"
#ifndef SENSOR_PERIOD_MS
#define SENSOR_PERIOD_MS (100)
#endif
static bool attempted;
static bool valid_state;
static bool has_good;
static int32_t raw_state;
static uint32_t last_attempt_ms;
static uint32_t last_good_ms;
void adc_sensor_init(void) {
    attempted = false; valid_state = false; has_good = false;
    raw_state = 0; last_attempt_ms = 0; last_good_ms = 0;
}
adc_sensor_result_t adc_sensor_update(uint32_t now_ms, uint8_t channel,
                                      int32_t raw_min, int32_t raw_max) {
    adc_sensor_result_t result;
    if (raw_min > raw_max) {
        valid_state = false;
    } else if (!attempted ||
               (uint32_t)(now_ms - last_attempt_ms) >= SENSOR_PERIOD_MS) {
        int32_t raw = 0;
        attempted = true;
        last_attempt_ms = now_ms;
        if (board_adc_read(channel, &raw) && raw >= raw_min && raw <= raw_max) {
            raw_state = raw;
            valid_state = true;
            has_good = true;
            last_good_ms = now_ms;
        } else {
            valid_state = false;
        }
    }
    result.raw = raw_state;
    result.valid = valid_state;
    result.age_ms = has_good ? (uint32_t)(now_ms - last_good_ms) : UINT32_MAX;
    return result;
}
'''
    if "App/digital_input.h" in accepted:
        refs["App/digital_input.c"] = r'''
#include "digital_input.h"
static bool level;
static bool candidate;
static bool candidate_active;
static uint32_t candidate_since_ms;
void digital_input_init(bool initial_level) {
    level = initial_level;
    candidate_active = false;
}
digital_input_result_t digital_input_update(bool raw_level, bool valid,
                                            uint32_t now_ms,
                                            uint32_t debounce_ms) {
    digital_input_result_t r;
    r.level = level;
    r.changed = false;
    r.valid = valid;
    if (!valid) {
        candidate_active = false;
        return r;
    }
    if (raw_level == level) {
        candidate_active = false;
        return r;
    }
    if (!candidate_active || candidate != raw_level) {
        candidate = raw_level;
        candidate_active = true;
        candidate_since_ms = now_ms;
    }
    if ((uint32_t)(now_ms - candidate_since_ms) >= debounce_ms) {
        level = raw_level;
        candidate_active = false;
        r.level = level;
        r.changed = true;
    }
    return r;
}
'''
    if "App/i2c_spi.h" in accepted:
        refs["App/i2c_spi.c"] = r'''
#include "i2c_spi.h"
#include "board_api.h"
void i2c_spi_init(void) { board_i2c_spi_init(); }
bool i2c_spi_send(const uint8_t *data, size_t length) {
    if (data == NULL || length == 0) return false;
    return board_i2c_spi_write(data, length);
}
bool i2c_spi_receive(uint8_t *data, size_t length) {
    if (data == NULL || length == 0) return false;
    return board_i2c_spi_read(data, length);
}
'''
    if "App/power_input.h" in accepted:
        refs["App/power_input.c"] = r'''
#include "config.h"
#include "power_input.h"
power_input_result_t power_input_evaluate(bool valid, uint32_t voltage_mv) {
    power_input_result_t r;
    r.power_good = false;
    if (!valid) {
        r.reason = POWER_INPUT_INVALID;
    } else if (voltage_mv < SUPPLY_MIN_V * 1000u) {
        r.reason = POWER_INPUT_LOW;
    } else if (voltage_mv > SUPPLY_MAX_V * 1000u) {
        r.reason = POWER_INPUT_HIGH;
    } else {
        r.power_good = true;
        r.reason = POWER_INPUT_OK;
    }
    return r;
}
'''
    if "App/storage.h" in accepted:
        refs["App/storage.c"] = r'''
#include "storage.h"
#include "board_api.h"
uint16_t storage_crc16(const uint8_t *data, size_t length) {
    uint16_t crc = 0xFFFFu;
    if (data == NULL) return crc;
    for (size_t i = 0; i < length; i++) {
        crc = (uint16_t)(crc ^ ((uint16_t)data[i] << 8));
        for (int bit = 0; bit < 8; bit++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u)
                                  : (uint16_t)(crc << 1);
        }
    }
    return crc;
}
bool storage_record_valid(const uint8_t *data, size_t length,
                          uint16_t expected_crc) {
    if (data == NULL || length == 0) return false;
    return storage_crc16(data, length) == expected_crc;
}
bool storage_save(const uint8_t *data, size_t length) {
    if (data == NULL || length == 0) return false;
    return board_storage_write(data, length);
}
bool storage_load(uint8_t *data, size_t length, uint16_t expected_crc) {
    if (data == NULL || length == 0) return false;
    if (!board_storage_read(data, length)) return false;
    return storage_record_valid(data, length, expected_crc);
}
'''
    if "App/watchdog_safety.h" in accepted:
        refs["App/watchdog_safety.c"] = r'''
#include "watchdog_safety.h"
#include "board_api.h"
void watchdog_safety_init(void) { board_outputs_safe(); }
void watchdog_safety_update(bool checks_passed) {
    if (checks_passed) {
        board_watchdog_kick();
    } else {
        board_outputs_safe();
    }
}
'''
    if "App/rtc_sleep.h" in accepted:
        refs["App/rtc_sleep.c"] = r'''
#include "rtc_sleep.h"
#include "board_api.h"
rtc_wake_reason_t rtc_sleep_wake_reason(void) {
    uint8_t reason = 0;
    if (!board_rtc_wake_reason(&reason)) return RTC_WAKE_UNKNOWN;
    if (reason == RTC_WAKE_TIME) return RTC_WAKE_TIME;
    if (reason == RTC_WAKE_EVENT) return RTC_WAKE_EVENT;
    return RTC_WAKE_UNKNOWN;
}
bool rtc_sleep_enter(bool outputs_safe) {
    if (!outputs_safe) return false;
    return board_rtc_enter_sleep();
}
'''
    if "App/oscilloscope_capture.h" in accepted:
        refs["App/oscilloscope_capture.c"] = r'''
#include "oscilloscope_capture.h"
#include "board_api.h"
static bool running;
void oscilloscope_capture_init(void) {
    running = false;
    board_scope_stop();
}
bool oscilloscope_capture_run(int32_t *samples, size_t length,
                              int32_t trigger_level) {
    if (samples == NULL || length == 0) return false;
    bool ok = board_scope_capture(samples, length, trigger_level);
    running = ok;
    return ok;
}
void oscilloscope_capture_stop(void) {
    running = false;
    board_scope_stop();
}
bool oscilloscope_capture_is_running(void) { return running; }
'''
    if "App/encoder.h" in accepted:
        refs["App/encoder.c"] = r'''
#include "encoder.h"
#include "board_api.h"
static bool bound;
static int32_t last_count;
static uint32_t last_ms;
static bool has_good;
void encoder_init(void) { bound = false; has_good = false; }
encoder_result_t encoder_update(uint32_t now_ms, int32_t max_delta) {
    encoder_result_t r;
    int32_t count = 0;
    r.count = last_count;
    r.delta = 0;
    r.valid = false;
    r.age_ms = has_good ? (uint32_t)(now_ms - last_ms) : UINT32_MAX;
    if (!board_encoder_read(&count)) { bound = false; return r; }
    if (bound) {
        int32_t delta = count - last_count;
        if (delta > max_delta || delta < -max_delta) {
            bound = false;
            return r;
        }
        r.delta = delta;
    }
    bound = true;
    has_good = true;
    last_count = count;
    last_ms = now_ms;
    r.count = count;
    r.valid = true;
    r.age_ms = 0;
    return r;
}
'''
    if "App/pulse_capture.h" in accepted:
        refs["App/pulse_capture.c"] = r'''
#include "pulse_capture.h"
#include "board_api.h"
static bool has_pulse;
static uint32_t last_period_us;
static uint32_t last_ms;
void pulse_capture_init(void) { has_pulse = false; last_period_us = 0; }
pulse_capture_result_t pulse_capture_update(uint32_t now_ms, uint32_t timeout_ms,
                                            uint32_t min_period_us,
                                            uint32_t max_period_us) {
    pulse_capture_result_t r;
    uint32_t period_us = 0;
    r.period_us = last_period_us;
    r.frequency_millihz = last_period_us ? 1000000000u / last_period_us : 0;
    r.age_ms = has_pulse ? (uint32_t)(now_ms - last_ms) : UINT32_MAX;
    r.valid = has_pulse && r.age_ms <= timeout_ms;
    if (min_period_us == 0 || min_period_us > max_period_us) {
        r.valid = false;
        return r;
    }
    if (board_pulse_capture_read(&period_us) &&
        period_us >= min_period_us && period_us <= max_period_us) {
        has_pulse = true;
        last_period_us = period_us;
        last_ms = now_ms;
        r.period_us = period_us;
        r.frequency_millihz = 1000000000u / period_us;
        r.age_ms = 0;
        r.valid = true;
    }
    return r;
}
'''
    for bid in ("dac_output", "relay_output", "motor_output", "smps_power", "foc_motor"):
        if "App/%s.h" % bid in accepted:
            refs["App/%s.c" % bid] = (r'''
#include "__BID__.h"
#include "board_api.h"
static int32_t safe_value;
static bool enabled;
bool __BID___init(int32_t safe) {
    safe_value = safe;
    enabled = false;
    return board___BID___apply(false, safe_value);
}
int32_t __BID___clamp_value(int32_t value, int32_t min_value, int32_t max_value) {
    if (value < min_value) return min_value;
    if (value > max_value) return max_value;
    return value;
}
bool __BID___apply(__BID___command_t command) {
    if (command.min_value > command.max_value) return false;
    if (!command.enable || !command.permitted) {
        enabled = false;
        return board___BID___apply(false, safe_value);
    }
    bool ok = board___BID___apply(true, __BID___clamp_value(
        command.value, command.min_value, command.max_value));
    enabled = ok;
    return ok;
}
bool __BID___is_enabled(void) { return enabled; }
'''.replace("__BID__", bid))
    for bid in ("can", "uart", "radio_link"):
        if "App/%s.h" % bid in accepted:
            max_check = " || length > 8" if bid == "can" else ""
            refs["App/%s.c" % bid] = (r'''
#include "__BID__.h"
#include "board_api.h"
static bool has_rx;
static uint32_t last_rx_ms;
void __BID___init(void) { has_rx = false; board___BID___init(); }
bool __BID___send(const uint8_t *data, size_t length) {
    if (data == NULL || length == 0__MAX__) return false;
    return board___BID___send(data, length);
}
bool __BID___receive(uint32_t now_ms, uint8_t *data, size_t length) {
    if (data == NULL || length == 0__MAX__) return false;
    if (!board___BID___receive(data, length)) return false;
    has_rx = true;
    last_rx_ms = now_ms;
    return true;
}
bool __BID___link_alive(uint32_t now_ms, uint32_t timeout_ms) {
    return has_rx && (uint32_t)(now_ms - last_rx_ms) <= timeout_ms;
}
'''.replace("__BID__", bid).replace("__MAX__", max_check))
    return refs

def _behavior_errors(path, code, accepted):
    """Скомпилировать файл с системным тестом поведения и запустить его."""
    import shutil, subprocess, tempfile
    if os.path.basename(path) == "test_app.c":
        # Тест модели проверяем сразу: собрать проект с ним и запустить,
        # иначе его фантазии всплывают только в общей проверке.
        compiler = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
        if not compiler:
            return ["нет gcc/clang/cc для запуска host-теста"]
        files = dict(accepted)
        files[path] = code
        # Тест гоняем с shipped board_stub.c: он обязан быть исправной host-платой.
        with tempfile.TemporaryDirectory(prefix="mktree-test-") as tmp:
            for rel, text in files.items():
                full = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as f:
                    f.write(text)
            includes = []
            for section in ("App", "Config", "Board", "Tests", "."):
                includes += ["-I", os.path.join(tmp, section)]
            sources = [os.path.join(tmp, p) for p in sorted(files)
                       if p.endswith(".c") and os.path.basename(p) != "main.c"]
            binary = os.path.join(tmp, "host_tests")
            proc = subprocess.run(
                [compiler, "-std=c11", "-Wall", "-Wextra",
                 "-Werror=implicit-function-declaration",
                 "-Werror=return-type"] + includes + sources + ["-o", binary],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=60)
            if proc.returncode:
                tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
                return ["[host-compile] host-тест не компилируется:\n" + tail]
            proc = subprocess.run([binary], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, timeout=10)
            if proc.returncode:
                tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
                return ["[host-test] host-тест упал:\n" + tail]
        return []
    source = _behavior_test_source(path, accepted)
    if source is None:
        return []
    if os.path.basename(path) == "pwm_output.c":
        config = accepted.get("Config/config.h", "")
        if "PWM_FREQ_MIN_HZ" not in config or "PWM_FREQ_MAX_HZ" not in config:
            return ["PWM: в Config нет PWM_FREQ_MIN_HZ/PWM_FREQ_MAX_HZ для поведенческого теста"]
    compiler = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not compiler:
        return ["нет gcc/clang/cc для поведенческого теста файла"]
    files = dict(accepted)
    files[path] = code
    sources = [path]
    if os.path.basename(path) == "app.c":
        # Только оценка app.c: зависимости эталонные, реальные файлы проекта
        # не меняются и общая host-проверка по-прежнему честно падает.
        for rel, text in _reference_dependency_sources(accepted).items():
            files[rel] = text
            if rel not in sources:
                sources.append(rel)
    if os.path.basename(path) in ("pwm_output.c", "app.c",
                                  "watchdog_safety.c", "hmi.c",
                                  "i2c_spi.c", "heater_output.c", "protection_interlock.c",
                                  "adc_sensor.c", "can.c", "uart.c", "radio_link.c", "dac_output.c", "relay_output.c",
              "motor_output.c", "smps_power.c", "foc_motor.c", "encoder.c", "pulse_capture.c", "rtc_sleep.c",
              "oscilloscope_capture.c") and \
            "Board/board_api.h" in files:
        files["Board/recording_stub.c"] = _recording_board_stub()
        sources.append("Board/recording_stub.c")
    elif "Board/board_stub.c" in files:
        sources.append("Board/board_stub.c")
    # Прочие App/*.c в оценку app.c не тянем: контракт App знает только
    # state/pwm/diagnostics и Board/HMI; чужие дефекты не её вина.
    with tempfile.TemporaryDirectory(prefix="mktree-behavior-") as tmp:
        for rel, text in files.items():
            full = os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        test_path = os.path.join(tmp, "Tests", "behavior_test.c")
        os.makedirs(os.path.dirname(test_path), exist_ok=True)
        with open(test_path, "w", encoding="utf-8") as f:
            f.write(source)
        includes = ["-I", tmp]
        for section in ("App", "Config", "Board", "Tests"):
            includes += ["-I", os.path.join(tmp, section)]
        binary = os.path.join(tmp, "behavior_test")
        cmd = [compiler, "-std=c11", "-Wall", "-Wextra",
               "-Werror=implicit-function-declaration",
               "-Werror=return-type"] + includes + \
              [os.path.join(tmp, rel) for rel in sources] + [test_path, "-o", binary]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=60)
        if proc.returncode:
            tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
            return ["[behavior-compile] поведенческий тест файла не компилируется:\n" + tail]
        proc = subprocess.run([binary], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=10)
        if proc.returncode:
            lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
            return ["[behavior] поведенческий тест файла упал: " +
                    "; ".join(_dedupe_fail_lines(lines))]
    return []



def _strip_duplicate_typedefs(path, code, known):
    """Механика вместо уговоров: typedef из заголовка не повторяется в .c."""
    import re
    if not path.endswith(".c"):
        return code
    names = set()
    for rel, header in (known or {}).items():
        if rel.endswith(".h"):
            names.update(re.findall(r"}\s*([A-Za-z_]\w*)\s*;", header))
    for name in names:
        code = re.sub(
            r"typedef\s+(?:struct|enum)(?:\s+\w+)?\s*\{.*?\}\s*"
            + re.escape(name) + r"\s*;",
            "/* тип %s уже объявлен в заголовке */" % name,
            code, flags=re.S)
    return code

def _normalize(path, code, planned, known):
    code = modelcheck.normalize_code(path, code, planned, known)
    return _strip_duplicate_typedefs(path, code, known)


def _candidate_errors(path, code, accepted, planned):
    """Собрать все недостатки варианта: форма, синтаксис и поведение."""
    errors = list(modelcheck.file_errors(path, code, planned))
    syntax = _syntax_errors(path, code, accepted)
    errors += [err for err in syntax if err not in errors]
    # Если файл не компилируется, поведенческая компиляция повторит ту же
    # причину и удвоит штраф без новой информации.
    if not syntax:
        errors += [err for err in _behavior_errors(path, code, accepted)
                   if err not in errors]
    return _dedupe_errors(errors)


def _error_category(error):
    """Явный код ошибки важнее хвоста компилятора и случайных слов в нём."""
    text = str(error)
    first = text.splitlines()[0].lower() if text.splitlines() else ""
    if first.startswith(("[compile]", "[behavior-compile]", "[host-compile]")):
        return "compile"
    if first.startswith(("[behavior]", "[host-test]")):
        return "behavior"
    if first.startswith("[broken]"):
        return "broken"
    if any(mark in first for mark in (
            "не компилируются", "не компилируется", "компиляция",
            "синтаксис/типы", "нет gcc/clang/cc")):
        return "compile"
    if any(mark in first for mark in (
            "поведенческий тест файла упал", "host-тесты упали")):
        return "behavior"
    return None



def _fail_messages(text):
    """Уникальные FAIL из ошибки/вывода в исходном порядке, с числом повторов."""
    raw = str(text or "")
    messages = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("FAIL "):
            messages.append(line[5:].strip())
    if not messages and "FAIL " in raw:
        tail = raw.split("FAIL ", 1)[1]
        messages = [part.strip() for part in tail.split("; FAIL ")]
    counts = {}
    order = []
    for message in messages:
        message = re.sub(r"\s+×\d+$", "", message).strip()
        if not message:
            continue
        if message not in counts:
            counts[message] = 0
            order.append(message)
        counts[message] += 1
    return [(message, counts[message]) for message in order]


def _dedupe_fail_lines(lines):
    return ["FAIL %s%s" % (message, " ×%d" % count if count > 1 else "")
            for message, count in _fail_messages("\n".join(lines))]


def _dedupe_error(error):
    """Одна причина один раз; повторы FAIL помечаются ×N, порядок сохраняется."""
    text = str(error)
    failures = _fail_messages(text)
    if failures and ("FAIL " in text):
        prefix = text.split("FAIL ", 1)[0].rstrip()
        joined = "; ".join(
            "FAIL %s%s" % (message, " ×%d" % count if count > 1 else "")
            for message, count in failures)
        return (prefix + " " + joined).strip() if prefix else joined
    if "\n" in text:
        seen = set()
        lines = []
        for line in text.splitlines():
            if line in seen:
                continue
            seen.add(line)
            lines.append(line)
        return "\n".join(lines)
    return text


def _dedupe_errors(errors):
    result = []
    for error in errors or []:
        error = _dedupe_error(error)
        if error not in result:
            result.append(error)
    return result


def _behavior_failure_count(errors_or_candidate):
    """Число уникальных провалов поведения; старый state без поля допустим."""
    if isinstance(errors_or_candidate, dict):
        errors = errors_or_candidate.get("errors")
        if errors is None:
            try:
                return int(errors_or_candidate.get("behavior_failure_count", 0))
            except (TypeError, ValueError):
                return 0
    else:
        errors = errors_or_candidate
    total = 0
    for error in errors or []:
        if _error_category(error) != "behavior":
            continue
        failures = _fail_messages(error)
        total += len(failures) if failures else 1
    return total

def _defect_weight(error):
    """Цена недостатка: опасное дороже неработающего, мелочь почти ничего."""
    category = _error_category(error)
    if category in ("compile", "behavior", "broken"):
        return 50
    text = str(error).splitlines()[0].lower() if str(error).splitlines() else ""
    if "не использует обязательный контракт" in text:
        return 50
    if "без системного контракта" in text:
        return 50
    dangerous = (
        "confirm->run без", "idle напрямую в run", "fault напрямую",
        "fault сбрасывается", "run не уходит в fault", "off сам уходит",
        "output_enabled не задаётся", "output_enabled задаётся не во всех",
        "остановка watchdog", "pwm исходник без проверки пределов",
        "pwm без проверки пределов", "storage без crc",
        "команда/авария/питание константой", "предикат",
        "безопасное состояние", "выход запрещён", "авария не режет",
        "fault держится")
    if any(mark in text for mark in dangerous):
        return 100
    if any(mark in text for mark in (
            "нет ветки", "не переходит", "не возвращается",
            "не уходит в idle", "не использует обязательный", "api",
            "ответ обрезан", "архитектура обрезана")):
        return 50
    if any(mark in text for mark in (
            "include", "вызывает board", "выдуманные коды", "рекурсия",
            "потерян", "не покрывает", "не решает стык", "не записала",
            "не расписала", "не использует главные цифры", "выдумывает пины",
            "switch по command", "переключается не по текущему",
            "outputs->state", "глобальный не static", "main вне tests",
            "заголовок без include guard", "тела функций")):
        return 20
    if any(mark in text for mark in (
            "пустые", "заглуш", "добавьте", "без частоты", "без антидребезга",
            "без kick", "тестов мало", "слишком короткая", "нет раздела",
            "нет извлечённых", "нет tests", "нет board")):
        return 5
    return 1


def _defects(errors):
    return [{"weight": _defect_weight(err), "text": err} for err in errors]


def _candidate_good_enough(errors):
    """Компилируется, поведение проходит, остались только неполнота/мелочи."""
    return all(_error_category(err) is None and _defect_weight(err) <= 5
               for err in errors)


def _candidate_key(candidate):
    defects = _defects(candidate["errors"])
    dangerous = sum(1 for d in defects if d["weight"] == 100)
    compile_broken = sum(1 for err in candidate["errors"]
                         if _error_category(err) == "compile")
    behavior_broken = sum(1 for err in candidate["errors"]
                          if _error_category(err) == "behavior")
    broken = sum(1 for d in defects if d["weight"] == 50)
    score = sum(d["weight"] for d in defects)
    # Штраф поведения остаётся 50, но 2 уникальных провала лучше 16:
    # иначе более поздняя попытка побеждала заведомо худший вариант.
    failure_count = _behavior_failure_count(candidate)
    # Факт выше подозрения: компиляция и поведение раньше текстовых
    # опасных замечаний, иначе правильный код проигрывал падающему.
    return (compile_broken, behavior_broken, failure_count,
            dangerous, broken, score, -candidate.get("attempt", 0))


def _select_candidate(candidates):
    """Лучший вариант: опасное, компиляция, поведение и число его провалов."""
    return min(candidates, key=_candidate_key) if candidates else None

def _write_defects(root, file_state, final_errors=None):
    """Подписать недостатки выбранных вариантов и общий вердикт проекта."""
    lines = ["# Недостатки проекта", "",
             "Проект доводится до конца. Недостаток не останавливает генерацию,",
             "но опасный недостаток запрещает подключение к железу.", ""]
    total = dangerous = broken = 0
    for path in sorted(file_state):
        rec = file_state[path]
        if rec.get("status") == "accepted":
            continue
        # Веса пересчитываем текущим классификатором: старый state.json
        # не должен тащить штраф 1 за компиляцию или stale architecture.
        errors = _dedupe_errors(rec.get("errors", []))
        defects = _defects(errors) if errors else [
            {"weight": d.get("weight", 1), "text": _dedupe_error(d.get("text", ""))}
            for d in rec.get("defects", [])]
        if not defects:
            continue
        score = sum(d["weight"] for d in defects)
        total += score
        dangerous += sum(1 for d in defects if d["weight"] == 100)
        broken += sum(1 for d in defects if d["weight"] == 50)
        failure_count = _behavior_failure_count(errors if errors else rec)
        lines += ["## %s" % path,
                  "Выбран вариант: %s; попытка: %s; штраф: %d%s" % (
                      rec.get("selected_source", rec.get("status", "не указан")),
                      rec.get("selected_attempt", rec.get("attempts", "?")), score,
                      "; уникальных провалов поведения: %d" % failure_count
                      if failure_count else "")]
        lines += ["- [%d] %s" % (d["weight"], d["text"]) for d in defects]
        lines.append("")
    final_defects = _defects(_dedupe_errors(final_errors or []))
    if final_defects:
        lines += ["## Общая проверка проекта"]
        lines += ["- [%d] %s" % (d["weight"], d["text"]) for d in final_defects]
        lines.append("")
        total += sum(d["weight"] for d in final_defects)
        dangerous += sum(1 for d in final_defects if d["weight"] == 100)
        broken += sum(1 for d in final_defects if d["weight"] == 50)
    if dangerous:
        verdict = "Проект сделан, к железу нельзя: есть опасные недостатки."
    elif broken:
        verdict = "Проект сделан как основа: сначала исправить неработающие места."
    elif total:
        verdict = "Проект сделан: опасных и неработающих недостатков не найдено, мелочи подписаны выше."
    else:
        verdict = "Недостатков валидатор не нашёл. Железо всё равно проверяется стендом."
    lines += ["## Итог", verdict,
              "Суммарный штраф: %d; опасных: %d; неработающих: %d." % (total, dangerous, broken), ""]
    with open(os.path.join(root, "DEFECTS.md"), "w", encoding="utf-8") as f:
        f.write(chr(10).join(lines))
    return verdict, total, dangerous, broken



def _header_signatures(code):
    """Сжать принятый заголовок до типов и объявлений для малого пакета."""
    import re
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r"//[^\n]*", " ", code)
    lines = []
    brace_depth = 0
    previous = ""
    for line in code.splitlines():
        stripped = line.strip()
        keep = (
            brace_depth > 0 or
            stripped.startswith(("#include", "#define", "typedef", "struct", "enum", "}")) or
            stripped.endswith(";") or stripped.endswith("{") or
            previous.endswith((",", "(")) or
            ("(" in stripped and not stripped.startswith("#")))
        if keep and stripped:
            lines.append(line.rstrip())
        brace_depth += stripped.count("{") - stripped.count("}")
        if brace_depth < 0:
            brace_depth = 0
        if stripped:
            previous = stripped
    return "\n".join(lines)

def _architecture_slice(architecture, item):
    """Только строки текущего этапа: архитектура живёт в файле, не в контексте."""
    if not architecture:
        return ""
    keys = [item["path"], item.get("brick", "")]
    lines = architecture.splitlines()
    picked = []
    for line in lines:
        if any(key and key in line for key in keys) and line not in picked:
            picked.append(line)
    return "\n".join(picked)[:1200]


def _repair_contract_lines(item):
    """Точная таблица истинности контрактного файла вместо прозы.

    Таблица совпадает с системными behavior-тестами: слабая модель должна
    переписать условия, а не угадывать семантику по абзацу.
    """
    tables = {
        "state_machine": [
            "Таблица истинности: ready = valid && power_good && command_valid && !fault; "
            "output_enabled=true только в STATE_RUN, в остальных false.",
            "init -> STATE_OFF. OFF: ready -> IDLE; !ready -> OFF.",
            "IDLE: !ready -> FAULT; ready && start_request && !stop_request -> CONFIRM; иначе IDLE.",
            "CONFIRM: !ready -> FAULT; ready && stop_request -> IDLE; "
            "ready && confirm && !stop_request -> RUN; ready без confirm и stop -> CONFIRM (удержание).",
            "RUN: !ready -> FAULT; ready && stop_request -> IDLE; иначе RUN.",
            "FAULT: reset_request && valid && power_good && !fault -> OFF; иначе FAULT. "
            "FAULT напрямую в IDLE/RUN запрещён.",
            "outputs->state и outputs->output_enabled задавай только ПОСЛЕ switch: "
            "outputs->state = current_state; "
            "outputs->output_enabled = (current_state == STATE_RUN);",
            "API дословно: void state_machine_init(void); "
            "void state_machine_update(state_machine_inputs_t inputs, state_machine_outputs_t *outputs); "
            "state_machine_state_t state_machine_get_state(void); inputs по значению, не указатель, функции не static.",
            "Старт STATE_OFF, Board/HMI не вызывать, чужие заголовки не включать.",
            "Форма кода ровно такая, структуру не менять: "
            "static state_machine_state_t current_state = STATE_OFF; "
            "state_machine_init только current_state = STATE_OFF; "
            "state_machine_get_state только return current_state;",
            "state_machine_update ровно так: сначала "
            "bool ready = inputs.valid && inputs.power_good && "
            "inputs.command_valid && !inputs.fault; затем "
            "switch (current_state) с пятью case STATE_OFF/IDLE/CONFIRM/RUN/FAULT, "
            "в каждой ветке только присваивание current_state по таблице выше и break; "
            "после switch outputs->state = current_state; "
            "outputs->output_enabled = (current_state == STATE_RUN);",
            "В ветках CONFIRM и RUN первой проверкой идёт !ready -> STATE_FAULT, "
            "и только потом stop и confirm. В ветке FAULT единственное присваивание "
            "кроме удержания: при reset-условии current_state = STATE_OFF.",
        ],
        "pwm_output": [
            "Реализуй ровно init/clamp_frequency/clamp_duty/apply/is_enabled из заголовка.",
            "Таблица clamp: frequency < PWM_FREQ_MIN_HZ -> PWM_FREQ_MIN_HZ; "
            "frequency > PWM_FREQ_MAX_HZ -> PWM_FREQ_MAX_HZ; иначе frequency. "
            "duty > 100 -> 100; иначе duty.",
            "Таблица apply: !valid || frequency вне [PWM_FREQ_MIN_HZ..PWM_FREQ_MAX_HZ] || "
            "duty > 100 -> board_pwm_apply(..., false), return false, is_enabled=false "
            "(даже если PWM был включён; команду молча не ограничивать).",
            "valid && !enabled -> board_pwm_apply(..., false), return true, is_enabled=false.",
            "valid && enabled && частота/скважность в пределах -> каждый вызов "
            "board_pwm_apply(frequency_hz, duty_percent, true) с новыми значениями; "
            "return = результат платы; is_enabled = результат платы.",
            "init -> is_enabled=false. Изменение частоты/скважности при enabled "
            "применять каждый раз, не только по фронту enable.",
        ],
        "diagnostics": [
            "Реализуй ровно init/record/count/last_code/last_time_ms/has_fault/clear.",
            "Таблица поведения: init/clear -> count=0, last_code=DIAGNOSTICS_CODE_OK, "
            "last_time_ms=0, has_fault=false. record(code, now_ms) для ЛЮБОГО кода, "
            "включая 0: count увеличивается на 1, last_code=code, last_time_ms=now_ms. "
            "has_fault=true только если last_code != DIAGNOSTICS_CODE_OK; после "
            "record(0) аварии нет, но запись в count уже учтена.",
            "count считает все записи, а не только аварии. Массив событий не нужен: "
            "только static count, last_code, last_time_ms. Отдельный флаг has_fault "
            "не заводи, вычисляй из last_code.",
            "Форма дословно: static uint32_t count; static uint16_t last_code; "
            "static uint32_t last_time_ms; record: if (count < UINT32_MAX) count++; "
            "last_code = code; last_time_ms = now_ms; has_fault: "
            "return last_code != DIAGNOSTICS_CODE_OK;",
        ],
        "storage": [
            "Реализуй ровно storage_crc16/record_valid/save/load.",
            "Таблица CRC: CRC-16/CCITT-FALSE, poly=0x1021, init=0xFFFF, без отражения, "
            "xorout=0; для ASCII 123456789 результат 0x29B1. NULL или length=0 -> "
            "crc16 возвращает 0xFFFF, остальные false.",
            "Таблица record_valid: data!=NULL && length>0 && "
            "storage_crc16(data,length)==expected_crc -> true; иначе false.",
            "Таблица save: data==NULL || length==0 -> false без вызова платы; иначе "
            "return board_storage_write(data, length).",
            "Таблица load: data==NULL || length==0 -> false; board_storage_read "
            "вернула false -> false; CRC прочитанного не совпала -> false; иначе true. "
            "Битые данные не считать применёнными.",
        ],
        "digital_input": [
            "Реализуй ровно init/update. Таблица: init(initial) -> stable=initial, кандидата нет.",
            "!valid -> {valid=false, level=stable, changed=false}, кандидат сброшен, stable не меняется.",
            "valid && raw == stable -> {valid=true, level=stable, changed=false}, кандидат сброшен.",
            "valid && raw != stable, кандидата нет или кандидат другой -> candidate=raw, "
            "candidate_since=now_ms; при debounce_ms=0 сразу stable=raw, changed=true; "
            "иначе level=старый stable, changed=false.",
            "valid && raw == candidate при частых вызовах -> candidate_since НЕ сбрасывать; "
            "пока (uint32_t)(now_ms-candidate_since) < debounce_ms -> старый stable, changed=false; "
            "при >= debounce_ms -> stable=raw, changed=true, кандидат сброшен.",
        ],
        "power_input": [
            "Реализуй ровно power_input_evaluate из заголовка, плату не вызывать.",
            "Таблица: !valid -> {power_good=false, reason=POWER_INPUT_INVALID} при любом напряжении.",
            "valid && voltage_mv < SUPPLY_MIN_V * 1000 -> {false, POWER_INPUT_LOW}; "
            "valid && voltage_mv > SUPPLY_MAX_V * 1000 -> {false, POWER_INPUT_HIGH}.",
            "valid && SUPPLY_MIN_V * 1000 <= voltage_mv <= SUPPLY_MAX_V * 1000 -> "
            "{true, POWER_INPUT_OK}; края диапазона включительно.",
            "Милливольты целым uint32_t, float не использовать, пределы только из Config/config.h.",
        ],
        "watchdog_safety": [
            "Реализуй ровно watchdog_safety_init/update из заголовка.",
            "Таблица init: board_outputs_safe() один раз, board_watchdog_kick() не вызывать.",
            "Таблица update: checks_passed=true -> board_watchdog_kick(), выходы не трогать; "
            "checks_passed=false -> board_outputs_safe() и watchdog НЕ кормить.",
            "Кормить watchdog при аварии или непройденных проверках запрещено: "
            "это маскирует зависание. Других функций платы не вызывать.",
        ],
        "hmi": [
            "Реализуй ровно hmi_init/hmi_show из заголовка.",
            "Таблица init: board_hmi_show(0, false) один раз.",
            "Таблица show: board_hmi_show(state_code, fault) дословно, аргументы не "
            "подменять нулём и false, авария обязана дойти до человека.",
            "Свою кнопку, антидребезг и логику состояний не писать: кнопка это "
            "digital_input, решения это App. Других функций платы не вызывать.",
        ],
        "heater_output": [
            "Реализуй ровно heater_output_init/update/is_on из заголовка.",
            "Форма дословно: static bool heater_on; is_on только return heater_on; "
            "плату в is_on не вызывать.",
            "Таблица init: heater_on=false; board_heater_output_apply(false, 0) один раз.",
            "Таблица update: !valid || duty_percent > 100 -> heater_on=false; "
            "board_heater_output_apply(false, 0); return false.",
            "valid && (!enabled || duty_percent == 0) -> heater_on=false; "
            "board_heater_output_apply(false, 0); return true.",
            "Иначе: period_ms = HEATER_PERIOD_S * 1000; phase = now_ms % period_ms; "
            "on = phase < duty_percent * period_ms / 100; фаза абсолютная, "
            "не от первого вызова и не от last_period_start.",
            "Плата при каждом update: bool ok = board_heater_output_apply(on, on ? 100 : 0); "
            "heater_on = on && ok; return ok. Состояние только в переменных без "
            "вызова платы не засчитывается.",
            "Watchdog не кормить, board_watchdog_kick не вызывать.",
        ],
        "protection_interlock": [
            "Реализуй ровно protection_interlock_init/update/is_tripped из заголовка.",
            "Форма: static bool tripped; static protection_reason_t reason; "
            "is_tripped только return tripped; плату в is_tripped не вызывать.",
            "Таблица init: tripped=false; reason=PROTECTION_NOT_READY; "
            "board_protection_driver_enable(false) один раз.",
            "Таблица update по порядку: !valid -> tripped=true, reason=PROTECTION_INVALID. "
            "Иначе value >= limit -> tripped=true, reason=PROTECTION_OVER_LIMIT. "
            "Иначе tripped && reset_request -> tripped=false, reason=PROTECTION_OK. "
            "Иначе !tripped -> reason=PROTECTION_OK. Иначе reason не менять: "
            "защёлка держится без явного сброса.",
            "Затем allowed = !tripped && reason == PROTECTION_OK; "
            "bool ok = board_protection_driver_enable(allowed) при каждом update; "
            "верни {tripped, allowed && ok, allowed && !ok ? PROTECTION_BOARD_REFUSED : reason}.",
            "Фильтр, задержку и автосброс не писать: защита режет сразу и держится. "
            "Watchdog не кормить.",
        ],
        "filter_tau": [
            "Реализуй ровно filter_tau_init/update из заголовка, плату не вызывать.",
            "Форма: static int32_t state; static bool initialized;",
            "Таблица: !valid -> initialized=false; верни {state, false, false}.",
            "valid && (!initialized || tau_ms==0) -> state=input; initialized=true.",
            "valid && initialized && dt_ms>0 -> int64_t diff = (int64_t)input - state; "
            "state += diff * dt_ms / (tau_ms + dt_ms); всё в int64, float запрещён.",
            "Возврат {state, true, input==INT32_MAX || input==INT32_MIN}.",
        ],
        "logger": [
            "Реализуй ровно logger_init/push/count/lost/get из заголовка, плату не вызывать.",
            "Форма: static logger_record_t records[LOGGER_CAPACITY]; "
            "static uint32_t head, count, lost;",
            "Таблица push: lost_flag = count == LOGGER_CAPACITY; "
            "records[(head+count)%LOGGER_CAPACITY] = {time_ms, code, value}; "
            "если lost_flag: head=(head+1)%LOGGER_CAPACITY; lost++; иначе count++; "
            "верни !lost_flag. Запись управление не блокирует и malloc нет.",
            "Таблица get: record==NULL || index>=count -> false; иначе "
            "*record = records[(head+index)%LOGGER_CAPACITY]; true. "
            "Индекс 0 самая старая запись.",
        ],
        "adc_sensor": [
            "Реализуй ровно adc_sensor_init/update из заголовка.",
            "Форма: static bool attempted, valid_state, has_good; "
            "static int32_t raw_state; static uint32_t last_attempt_ms, last_good_ms;",
            "Таблица: raw_min > raw_max -> valid_state=false, плату не вызывать.",
            "Иначе если !attempted или (uint32_t)(now_ms-last_attempt_ms) >= "
            "SENSOR_PERIOD_MS: attempted=true; last_attempt_ms=now_ms; "
            "int32_t raw=0; если board_adc_read(channel,&raw) и raw_min<=raw<=raw_max: "
            "raw_state=raw; valid_state=true; has_good=true; last_good_ms=now_ms; "
            "иначе valid_state=false.",
            "Возврат {raw_state, valid_state, has_good ? "
            "(uint32_t)(now_ms-last_good_ms) : UINT32_MAX}. "
            "Раньше периода плату не вызывать, возраст всё равно пересчитать.",
        ],
        "i2c_spi": [
            "Реализуй ровно i2c_spi_init/send/receive из заголовка.",
            "Таблица init: board_i2c_spi_init() один раз.",
            "Таблица send: data==NULL || length==0 -> return false, плату не вызывать; "
            "иначе return board_i2c_spi_write(data, length) дословно.",
            "Таблица receive: data==NULL || length==0 -> return false, плату не вызывать; "
            "иначе return board_i2c_spi_read(data, length) дословно; при false буфер "
            "принятым не считать.",
            "Повторы, адреса и регистры не выдумывать: тайм-аут и шина это плата по "
            "мануалу, цифры BUS_CLOCK_HZ и BUS_TIMEOUT_MS из Config.",
        ],
    }
    tables["rtc_sleep"] = [
        "Реализуй ровно rtc_sleep_wake_reason/rtc_sleep_enter из заголовка.",
        "Таблица wake_reason: uint8_t reason=0; board_rtc_wake_reason "
        "вернула false -> RTC_WAKE_UNKNOWN; reason==1 -> RTC_WAKE_TIME; "
        "reason==2 -> RTC_WAKE_EVENT; иначе RTC_WAKE_UNKNOWN.",
        "Таблица enter: outputs_safe=false -> false, плату не вызывать; "
        "иначе return board_rtc_enter_sleep() дословно.",
    ]
    tables["oscilloscope_capture"] = [
        "Реализуй ровно oscilloscope_capture_init/run/stop/is_running.",
        "Форма: static bool running;",
        "Таблица init: running=false; board_scope_stop() один раз.",
        "Таблица run: samples==NULL || length==0 -> false, плату не "
        "вызывать; ok=board_scope_capture(samples, length, trigger_level); "
        "running=ok; return ok.",
        "Таблица stop: running=false; board_scope_stop(). "
        "Таблица is_running: return running.",
    ]
    tables["encoder"] = [
        "Реализуй ровно encoder_init/encoder_update из заголовка.",
        "Форма: static bool bound; static int32_t last_count; "
        "static uint32_t last_ms; static bool has_good;",
        "Таблица init: bound=false; has_good=false.",
        "Таблица update: r.count=last_count; r.delta=0; r.valid=false; "
        "r.age_ms = has_good ? now_ms-last_ms : UINT32_MAX; "
        "board_encoder_read вернула false -> bound=false, вернуть r; "
        "bound и шаг count-last_count по модулю больше max_delta -> "
        "bound=false, вернуть r; иначе r.delta это шаг при bound, иначе 0; "
        "bound=true; has_good=true; last_count=count; last_ms=now_ms; "
        "r.count=count; r.valid=true; r.age_ms=0; вернуть r.",
    ]
    tables["pulse_capture"] = [
        "Реализуй ровно pulse_capture_init/pulse_capture_update из заголовка.",
        "Форма: static bool has_pulse; static uint32_t last_period_us; "
        "static uint32_t last_ms;",
        "Таблица init: has_pulse=false; last_period_us=0.",
        "Таблица update: сначала r из последнего принятого: period_us, "
        "frequency_millihz = period ? 1000000000u/period : 0, age_ms, "
        "valid = has_pulse && age_ms<=timeout_ms; min==0 или min>max -> "
        "valid=false, вернуть r, плату не вызывать; board_pulse_capture_read "
        "дала период внутри краёв -> обновить has_pulse/last_period_us/last_ms "
        "и r с age_ms=0, valid=true; период вне краёв свежесть не обновляет.",
    ]
    for bid in ("dac_output", "relay_output", "motor_output", "smps_power", "foc_motor"):
        tables[bid] = [
            "Реализуй ровно %s_init/clamp_value/apply/is_enabled из заголовка." % bid,
            "Форма: static int32_t safe_value; static bool enabled;",
            "Таблица init(safe): safe_value=safe; enabled=false; "
            "return board_%s_apply(false, safe_value);" % bid,
            "Таблица clamp_value: value<min -> min; value>max -> max; иначе value.",
            "Таблица apply: min_value>max_value -> false, плату не вызывать; "
            "!enable || !permitted -> enabled=false; "
            "return board_%s_apply(false, safe_value); иначе "
            "ok=board_%s_apply(true, %s_clamp_value(value, min_value, max_value)); "
            "enabled=ok; return ok." % (bid, bid, bid),
            "Таблица is_enabled: return enabled; true только после успеха платы.",
        ]
    for bid in ("can", "uart", "radio_link"):
        max_note = " или length > 8" if bid == "can" else ""
        tables[bid] = [
            "Реализуй ровно %s_init/send/receive/link_alive из заголовка." % bid,
            "Форма: static bool has_rx; static uint32_t last_rx_ms;",
            "Таблица init: has_rx=false; board_%s_init() один раз." % bid,
            "Таблица send: data==NULL || length==0%s -> false, плату не вызывать; "
            "иначе return board_%s_send(data, length) дословно." % (max_note, bid),
            "Таблица receive: data==NULL || length==0%s -> false, плату не вызывать; "
            "board_%s_receive вернула false -> false и свежесть не обновлять; "
            "успех -> has_rx=true; last_rx_ms=now_ms; true." % (max_note, bid),
            "Таблица link_alive: return has_rx && "
            "(uint32_t)(now_ms - last_rx_ms) <= timeout_ms; старая команда "
            "после тайм-аута не действует.",
        ]
    return tables.get(item.get("brick"), [])
def _app_file_prompt(state, accepted, errors=None):
    """Малый точный контракт интеграции App без всей архитектуры проекта."""
    bricks = [bid for bid, rec in state.get("bricks", {}).items()
              if rec.get("approved") is not None]
    has_pwm = "pwm_output" in bricks
    has_heater = "heater_output" in bricks
    has_diagnostics = "diagnostics" in bricks
    has_protection = "protection_interlock" in bricks
    has_hmi = "hmi" in bricks
    extra = app_extra_integration(bricks)
    includes = ['#include "App/app.h"', '#include "App/state_machine.h"',
                '#include "Board/board_api.h"']
    for bid in extra["bricks"]:
        includes.append('#include "App/%s.h"' % bid)
    if has_pwm:
        includes.append('#include "App/pwm_output.h"')
    if has_heater:
        includes.append('#include "App/heater_output.h"')
    if has_protection:
        includes.append('#include "App/protection_interlock.h"')
    if has_diagnostics:
        includes.append('#include "App/diagnostics.h"')
    if has_hmi:
        includes.append('#include "App/hmi.h"')
    lines = [
        "КРИТИЧНО: напиши только один файл App/app.c на C. Без markdown и пояснений после кода.",
        "Комментируй по-русски как получится; сначала компилируемая логика, потом комментарии.",
        "Include ровно эти, другими модулями не пользоваться: " + " ".join(includes),
        "Второй автомат не пиши. API и частоту не выдумывай.",
    ]
    if errors:
        lines.append("ПРЕДЫДУЩИЙ ВАРИАНТ ОТКЛОНЁН. Напиши заново, закрыв ошибки:")
        lines += ["- " + str(err).splitlines()[0] for err in _dedupe_errors(errors)]
    lines += [
        "app_init ровно по шагам: board_init_safe(); state_machine_init();",
    ]
    if has_pwm:
        lines.append("затем pwm_output_init();")
    if has_heater:
        lines.append("затем heater_output_init();")
    if has_protection:
        lines.append("затем protection_interlock_init();")
    if has_diagnostics:
        lines.append("затем diagnostics_init(); previous_fault=false. "
                     "previous_fault объяви static bool на уровне файла.")
    if extra["init"]:
        lines.append("init: " + " ".join(extra["init"]))
    if extra["measure"]:
        lines.append("до sm: " + " ".join(extra["measure"]))
    if extra["valid"]:
        lines.append("sm.valid = inputs.valid && " + " && ".join(extra["valid"]) + ";")
    if extra["power"]:
        lines.append("sm.power_good = inputs.power_good && " + " && ".join(extra["power"]) + ";")
    if extra["command"]:
        lines.append("sm.command_valid = inputs.command_valid && " + " && ".join(extra["command"]) + ";")
    lines += [
        "app_update ровно по шагам:",
        "1) previous_state=state_machine_get_state() до update.",
        (("2) protection_result_t protection = protection_interlock_update("
          "inputs.protection_value, inputs.protection_valid, "
          "inputs.protection_limit, inputs.protection_reset_request); "
          "защита считается до автомата, каждый update. ")
         if has_protection else "")
        + "3) state_machine_inputs_t sm заполни полями now_ms, valid, power_good, "
          "command_valid, start_request, stop_request, confirm, reset_request, "
        + ("fault = inputs.fault || protection.tripped. " if has_protection
           else "fault из inputs. ")
        + "Больше в sm ничего не копируй: поля команды выхода принадлежат App, а не автомату.",
        "3) state_machine_outputs_t sm_out; state_machine_update(sm, &sm_out);",
        "4) fault = (sm_out.state == STATE_FAULT) || inputs.fault"
        + (" || protection.tripped || !protection.driver_allowed;" if has_protection else ";"),
    ]
    if has_pwm:
        lines += [
            "5) pwm_output_command_t command = {inputs.pwm_frequency_hz, "
            "inputs.pwm_duty_percent, sm_out.state == STATE_RUN && !fault, true};",
            "Частота и скважность уже пришли из сохранённых настроек вызывающего; "
            "константы частоты не подставляй.",
            "6) bool applied = pwm_output_apply(command); вне RUN enabled=false, "
            "то есть явное отключение каждый update.",
            "7) output_enabled = applied && sm_out.state == STATE_RUN && !fault && "
            + ("protection.driver_allowed && " if has_protection else "") +
            "pwm_output_is_enabled(); если !applied, то output_enabled=false и fault=true.",
        ]
    elif has_heater:
        lines += [
            "5) bool applied = heater_output_update(inputs.now_ms, "
            "inputs.heater_duty_percent, sm_out.state == STATE_RUN && !fault, true); "
            "скважность пришла от контура управления вызывающего, константу не подставляй; "
            "вне RUN enabled=false, явное отключение каждый update.",
            "6) output_enabled = applied && sm_out.state == STATE_RUN && !fault"
            + (" && protection.driver_allowed" if has_protection else "") + "; "
            "Отдельной строкой после applied: if (!applied) fault = true; "
            "heater_output_is_on() для output_enabled не используй: во второй половине "
            "периода нагреватель выключен фазой, но выход разрешён. "
            "Если !applied, то output_enabled=false и fault=true.",
        ]
    else:
        lines.append("5) output_enabled = sm_out.state == STATE_RUN && !fault"
                     + (" && protection.driver_allowed;" if has_protection else ";"))
    if extra["outputs"]:
        lines.append("Затем: " + " ".join(extra["outputs"]))
    lines.append("8) если fault, вызови board_outputs_safe() после отключения выхода.")
    if has_hmi:
        lines.append("9) hmi_show((uint8_t)sm_out.state, fault); напрямую board_hmi_show не вызывать.")
    if has_diagnostics:
        lines += [
            "10) diagnostics пишет только App и ровно одно событие за update: "
            "если previous_state == STATE_FAULT && sm_out.state == STATE_OFF, "
            "diagnostics_record(APP_DIAGNOSTIC_RESET, inputs.now_ms); "
            "иначе если fault && !previous_fault, "
            "diagnostics_record(APP_DIAGNOSTIC_FAULT, inputs.now_ms); "
            "иначе если sm_out.state != previous_state, "
            "diagnostics_record(APP_DIAGNOSTIC_STATE_CHANGE, inputs.now_ms).",
            "Затем previous_fault=fault. Повторный update без смены состояния и "
            "без новой аварии diagnostics не пишет.",
        ]
    lines += [
        "11) верни app_outputs_t {sm_out.state, output_enabled, fault}.",
        "app_get_state ровно: return state_machine_get_state();",
        "Прямой board_pwm_apply не вызывай: выход применяет только pwm_output_apply.",
        "Таблица App: OFF/IDLE/CONFIRM -> PWM disable, output_enabled=false; "
        "RUN и плата приняла PWM -> output_enabled=true, fault=false; "
        "RUN и плата отказала -> output_enabled=false, fault=true; "
        "fault/STATE_FAULT -> PWM disable + board_outputs_safe(), output_enabled=false.",
        "Diagnostics: повторный update без смены состояния и без новой аварии -> записи нет; "
        "новая авария -> одно APP_DIAGNOSTIC_FAULT; FAULT->OFF по reset -> одно "
        "APP_DIAGNOSTIC_RESET; другая смена состояния -> одно APP_DIAGNOSTIC_STATE_CHANGE.",
    ]
    header_rels = ["App/app.h", "App/state_machine.h"]
    if has_pwm:
        header_rels.append("App/pwm_output.h")
    if has_heater:
        header_rels.append("App/heater_output.h")
    if has_protection:
        header_rels.append("App/protection_interlock.h")
    if has_diagnostics:
        header_rels.append("App/diagnostics.h")
    if has_hmi:
        header_rels.append("App/hmi.h")
    for rel in header_rels:
        if rel in accepted:
            lines += ["", "--- Заголовок %s ---" % rel,
                      _header_signatures(accepted[rel]).strip()]
    board = accepted.get("Board/board_api.h", "")
    board_lines = [line.strip() for line in board.splitlines()
                   if any(name in line for name in (
                       "board_init_safe", "board_outputs_safe", "board_hmi_show"))]
    if board_lines:
        lines += ["", "--- Board API, только нужные объявления ---"] + board_lines
    return "\n".join(lines)


def _tests_file_prompt(state, accepted, errors=None):
    """Сценарий host-теста таблицей: ожидания из состава кирпичей проекта."""
    bricks = [bid for bid, rec in state.get("bricks", {}).items()
              if rec.get("approved") is not None]
    has_pwm = "pwm_output" in bricks
    has_heater = "heater_output" in bricks
    has_power = "power_input" in bricks
    has_diagnostics = "diagnostics" in bricks
    has_protection = "protection_interlock" in bricks
    extra = app_extra_integration(bricks)
    includes = ["<assert.h>", "<stdbool.h>", "<stdint.h>",
                '"App/app.h"', '"Config/config.h"']
    if has_power:
        includes.append('"App/power_input.h"')
    if has_diagnostics:
        includes.append('"App/diagnostics.h"')
    prep = ("Подготовка: app_inputs_t in = {0}; in.valid=true; "
            "in.power_good=true; in.command_valid=true;")
    prep += extra["setup"]
    if has_pwm:
        prep += " in.pwm_frequency_hz=PWM_FREQ_MIN_HZ; in.pwm_duty_percent=50;"
    if has_heater:
        prep += " in.heater_duty_percent=50;"
    if has_protection:
        prep += (" in.protection_value=0; in.protection_limit=100;"
                 " in.protection_valid=true;")
    step5 = ("Шаг 5: in.confirm=true; out=app_update(in); "
             "assert(out.state == STATE_RUN && out.output_enabled "
             "&& !out.fault); host-плата в тесте достоверная и выход разрешает.")
    lines = [
        "КРИТИЧНО: напиши только один файл Tests/test_app.c на C. Без markdown и пояснений после кода.",
        "Комментируй по-русски как получится; сначала компилируемый тест, потом комментарии.",
        "Include ровно: " + " ".join(includes) + ".",
        "Один main, минимум 12 assert. Внутренний static модулей не трогать, функции платы не определять.",
        "Таблица сценария, шаги строго по порядку, один переход состояния за один app_update:",
        prep,
        "Шаг 1: app_init(); assert(app_get_state() == STATE_OFF);",
        "Шаг 2: out=app_update(in); assert(out.state == STATE_IDLE && !out.output_enabled && !out.fault); "
        "OFF за один вызов уходит только в IDLE, не в CONFIRM и не в RUN.",
        "Шаг 3: in.start_request=true; out=app_update(in); "
        "assert(out.state == STATE_CONFIRM && !out.output_enabled);",
        "Шаг 4: out=app_update(in); assert(out.state == STATE_CONFIRM && !out.output_enabled); "
        "без confirm состояние CONFIRM удерживается.",
        step5,
        "Шаг 6: in.fault=true; out=app_update(in); "
        "assert(out.state == STATE_FAULT && !out.output_enabled && out.fault);",
        "Шаг 7: in.fault=false; out=app_update(in); assert(out.state == STATE_FAULT); "
        "без reset авария удерживается, start и confirm её не сбрасывают.",
        "Шаг 8: in.reset_request=true; out=app_update(in); "
        "assert(out.state == STATE_OFF && !out.output_enabled); reset ведёт в OFF, не в IDLE/RUN.",
        "Шаг 9: in.reset_request=false; in.valid=false; out=app_update(in); "
        "assert(out.state == STATE_OFF && !out.output_enabled);",
    ]
    if has_power:
        lines.append(
            "Шаг 10: края питания: assert(power_input_evaluate(true, SUPPLY_MIN_V * 1000u).power_good); "
            "assert(!power_input_evaluate(true, SUPPLY_MIN_V * 1000u - 1u).power_good); "
            "assert(!power_input_evaluate(false, SUPPLY_MIN_V * 1000u).power_good);")
    if has_diagnostics:
        lines.append("Шаг 11: assert(diagnostics_count() > 0); журнал App писал события сценария.")
    lines.append("В конце main верни 0. Других ожиданий состояний не выдумывай: таблица выше это контракт.")
    if errors:
        lines += ["ПРЕДЫДУЩИЙ ВАРИАНТ ОТКЛОНЁН. Напиши заново, закрыв ошибки:"]
        lines += ["- " + str(err).splitlines()[0] for err in _dedupe_errors(errors)]
    header_rels = ["App/app.h"]
    if has_power:
        header_rels.append("App/power_input.h")
    if has_diagnostics:
        header_rels.append("App/diagnostics.h")
    for rel in header_rels:
        if rel in accepted:
            lines += ["", "--- Заголовок %s ---" % rel,
                      _header_signatures(accepted[rel]).strip()]
    return "\n".join(lines)

def _file_prompt(state, item, accepted, planned, errors=None, previous=None,
                 architecture=None):
    path = item["path"]
    if item["kind"] == "app_source" and "App/app.h" in accepted:
        return _app_file_prompt(state, accepted, errors)
    if item["kind"] == "tests" and "App/app.h" in accepted:
        return _tests_file_prompt(state, accepted, errors)
    lines = ["КРИТИЧНО: напиши только один файл %s на C. Без markdown, без дерева файлов, без пересказа ТЗ." % path,
             "Комментируй по-русски как получится: назначение файла/функции и опасные места важнее количества.",
             "Не жертвуй рабочей логикой ради комментариев: сначала компилируемый код и поведение, потом пояснения.",
             "Placeholder/TODO/«Добавьте»/пустые функции запрещены.",
             "Не выдумывай пины, регистры, даташиты и функции платы вне заголовков пакета.",
             "Типы из системного заголовка не переопределяй typedef-ом в исходнике: только #include заголовка и функции.",
             "Команда, авария, питание и valid приходят входами/параметрами, а не константой return 0/1.",
             "FAULT никогда не переходит напрямую в RUN: только явный сброс в OFF/IDLE и новое подтверждение.",
             "Watchdog не останавливать. Watchdog кормить только после проверок живого цикла.",
             ""]
    contract_lines = _repair_contract_lines(item)
    if item["kind"] == "source" and contract_lines:
        # Контрактный исходник малым пакетом с первой попытки: большой пакет
        # на 10k символов заставляет 7B терять одно условие за раз.
        # Предыдущий файл не вкладываем, иначе модель копирует ошибки.
        if errors:
            lines += ["ПРЕДЫДУЩИЙ ВАРИАНТ ОТКЛОНЁН. Не копируй его: напиши файл заново, "
                      "закрыв именно эти ошибки:"]
            lines += ["- " + e for e in _dedupe_errors(errors)]
        lines += contract_lines
        if item["brick"]:
            brick = BRICKS[item["brick"]]
            lines += ["Правило МК: %s" % brick["mcu_rule"],
                      "Безопасное состояние: %s" % brick["safe"]]
        if item["brick"] in ("pwm_output", "storage", "power_input", "heater_output", "i2c_spi"):
            lines.append("Цифры ТЗ: " + ", ".join(
                "%s=%s %s" % (k, _fmt_num(v["value"]), v["unit"])
                for k, v in state.get("params", {}).items()))
        lines.append("Include только заголовки из пакета запланированным путём, "
                     "например \"App/%s.h\"." % item["brick"])
        # Срез архитектуры в контрактный файл не кладём: список соседних
        # модулей заставляет 7B включать чужие заголовки и вызывать их.
        own_header = "App/%s.h" % item["brick"] if item["brick"] else None
        header_rels = {
            "state_machine": (own_header,),
            "diagnostics": (own_header,),
            "digital_input": (own_header,),
            "pwm_output": (own_header, "Config/config.h", "Board/board_api.h"),
            "storage": (own_header, "Board/board_api.h"),
            "power_input": (own_header, "Config/config.h"),
            "watchdog_safety": (own_header, "Board/board_api.h"),
            "hmi": (own_header, "Board/board_api.h"),
        }.get(item["brick"], (own_header, "Config/config.h", "Board/board_api.h"))
        lines.append("Включай только заголовки из пакета ниже; другие модули не включать и не вызывать.")
        for rel in header_rels:
            if rel and rel in accepted:
                shown = _header_signatures(accepted[rel])
                lines += ["", "--- Заголовок %s (типы и объявления) ---" % rel,
                          shown.strip()]
        lines += ["", "СВЕРКА ПЕРЕД ОТВЕТОМ, таблица ещё раз дословно:"]
        lines += contract_lines
        lines.append("Если хоть один переход в твоём коде не совпадает с таблицей, "
                     "перепиши ветку до ответа.")
        return "\n".join(lines)
    if errors:
        lines += ["ПРЕДЫДУЩИЙ ВАРИАНТ ОТКЛОНЁН. Напиши файл заново, "
                  "закрыв именно эти ошибки:"]
        lines += ["- " + e for e in _dedupe_errors(errors)]
        lines.append("conflicting types означает: typedef уже есть в .h, "
                     "в .c его не повторять, только #include заголовка.")
        lines.append("unused parameter: параметр обязан использоваться "
                     "или явно помечаться (void)параметр;")
    lines.append("Проект: %s" % state["title"])
    lines.append("Решения стыков ТЗ: источник команды PWM=%s; автор diagnostics=%s" % (
        choice_of(state, "pwm_command_source") or "не решено",
        choice_of(state, "diagnostics_writer") or "не решено"))
    lines.append("Цифры ТЗ уже в Config/config.h: " + ", ".join(
        "%s=%s %s" % (k, _fmt_num(v["value"]), v["unit"])
        for k, v in state.get("params", {}).items()))
    if item["brick"]:
        bid = item["brick"]
        brick = BRICKS[bid]
        variant = brick["variants"][state["bricks"][bid]["approved"]]
        lines += ["Кирпич: %s (%s), утверждённый вариант: %s" % (bid, brick["title"], variant["name"]),
                  "Входы/выходы кирпича: %s" % brick["io"],
                  "Правило МК: %s" % brick["mcu_rule"],
                  "Запрещено: %s" % brick["forbidden"],
                  "Безопасное состояние: %s" % brick["safe"],
                  "Тесты кирпича: %s" % "; ".join(brick["tests"])]
    if item["kind"] == "header":
        lines.append("Заголовок: include guard, типы и объявления; тел функций нет. API малый и проверяемый тестами.")
    elif item["kind"] == "source":
        own = path.rsplit("/", 1)[-1].replace(".c", ".h")
        lines.append("Исходник: первая строка #include \"App/%s\"; затем \"Config/config.h\"/\"Board/board_api.h\" при необходимости; логика настоящая, пределы из Config." % own)
    elif item["kind"] == "app_header":
        lines.append("App API: состояния OFF/INIT/IDLE/RUN/FAULT, входная структура с power_good/confirm/reset/fault/now_ms, публичный getter состояния для тестов.")
    elif item["kind"] == "app_source":
        lines += [
            "Заголовок App/app.h задала система: реализуй ровно app_init/app_update/app_get_state и используй state_machine.h, а не второй автомат.",
            "App: старт OFF, IDLE только при valid/power_good/command_valid, RUN только через CONFIRM и confirm, авария режет выход, FAULT держится до reset_request в OFF.",
            "output_enabled — разрешение логики только в STATE_RUN, а не доказательство, что плата применила выход. Принятые кирпичи вызывай по их системным заголовкам, API не выдумывай.",
        ]
    elif item["kind"] == "tests":
        lines.append("Тесты: main и минимум 8 assert; края, недостоверный вход, авария, reset, запрещённый переход. Внутренний static не трогать.")
    arch_slice = _architecture_slice(architecture, item)
    if arch_slice:
        lines += ["", "--- Из принятой архитектуры только текущий этап ---",
                  arch_slice,
                  "Всю архитектуру в контексте не держи: делай только этот файл."]
    lines.append("Планируемые файлы: " + ", ".join(planned))
    lines.append("Включай только уже принятые заголовки ниже, свой заголовок, Config/config.h и Board/board_api.h; будущие файлы не включай.")
    lines.append("Include запланированным путём: #include \"Config/config.h\", #include \"Board/board_api.h\", #include \"App/<модуль>.h\".")
    for rel in sorted(accepted):
        if not rel.endswith(".h"):
            continue
        own_header = "App/%s.h" % item["brick"] if item["brick"] else None
        if item["kind"] in ("header", "source") and rel not in (
                "Config/config.h", "Board/board_api.h", own_header):
            continue
        shown = accepted[rel] if rel in ("Config/config.h", "Board/board_api.h", own_header)             else _header_signatures(accepted[rel])
        lines += ["", "--- Уже принятый заголовок %s ---" % rel, shown.strip()]
    return "\n".join(lines)


def _architecture_decision_lines(state):
    """Точные решения ТЗ, которые слабая модель обязана перенести в архитектуру."""
    lines = []
    pwm_source = choice_of(state, "pwm_command_source")
    pwm_text = {
        "stored_settings": "команда PWM берётся из сохранённых настроек; человек только start/stop/confirm",
        "human_controls": "команда PWM задаётся органами управления человека: энкодер/кнопки/дисплей",
        "communication": "команда PWM приходит по связи от владельца/внешней системы",
        "control_loop": "команда PWM формируется контуром управления/ТАУ по измерению",
        "fixed_config": "команда PWM задана фиксированной конфигурацией из Config",
    }.get(pwm_source)
    if "pwm_output" in state.get("bricks", {}) and pwm_text:
        lines.append("- pwm_command_source (pwm_output): %s." % pwm_text)
    diagnostics_writer = choice_of(state, "diagnostics_writer")
    diagnostics_text = {
        "app": "diagnostics пишет только App: авария, reset и смена состояния; модуль diagnostics только хранит журнал",
        "app_and_protection": "diagnostics пишут App и защита; модуль diagnostics только хранит журнал",
    }.get(diagnostics_writer)
    if "diagnostics" in state.get("bricks", {}) and diagnostics_text:
        lines.append("- diagnostics_writer (diagnostics): %s." % diagnostics_text)
    if "state_machine" in state.get("bricks", {}):
        lines.append("- Безопасное состояние (state_machine/pwm_output): "
                     "вне RUN выход запрещён, output_enabled=false.")
    return lines


def _architecture_with_system_decisions(text, state):
    """Мягкий режим 7B: основа модели, известные решения ТЗ фиксирует система."""
    marker = "## Решения стыков и безопасное состояние"
    if marker in text:
        return text
    lines = _architecture_decision_lines(state)
    if not lines:
        return text
    return (text.rstrip() + "\n\n" + marker +
            " (зафиксировано системой по ТЗ)\n" + "\n".join(lines) + "\n")


def _architecture_prompt(state, directory, planned, errors=None, previous=None):
    lines = [
        "КРИТИЧНО: сначала разработай структуру проекта целиком, код пока не пиши.",
        "Ответ — только ARCHITECTURE.md на русском, без пересказа ТЗ и без кода функций.",
        "Структура внутри утверждённых кирпичей: новые кирпичи, пины, регистры и API вне системных контрактов не выдумывай.",
        "Обязательные разделы ровно: Дерево файлов; Модули; Интерфейсы и стыки; Поток данных и состояний; Расчёты и ТАУ; Тесты; Границы системы.",
        "Назови каждый кирпич по его id и каждый планируемый файл по полному пути.",
        "Для каждого модуля: ответственность, входы, выходы, безопасное состояние и тест.",
        "Стыки реши явно: pwm_command_source и diagnostics_writer, если эти кирпичи есть; перепиши само решение из ТЗ, а не только название стыка.",
        "В раздел интерфейсов дословно перенеси строки решений ниже, если они есть:",
        *(_architecture_decision_lines(state) or ["- особых решений стыков нет"]),
        "Если есть state_machine, распиши OFF/IDLE/CONFIRM/RUN/FAULT и безопасное состояние: выход запрещён вне RUN.",
        "В расчётах используй главные цифры ТЗ ниже; одинаковые общие фразы всем модулям запрещены.",
        "Config задаёт цифры ТЗ, Board — заглушки платы, App — логика/расчёты/ТАУ, Tests — host-проверка.",
        "",
        project_header_text(state, directory, planned),
        "Цифры ТЗ: " + ", ".join(
            "%s=%s %s" % (k, _fmt_num(v["value"]), v["unit"])
            for k, v in state.get("params", {}).items()),
    ]
    if errors:
        lines += ["", "ПРЕДЫДУЩАЯ АРХИТЕКТУРА ОТКЛОНЕНА. Не копируй её вслепую: "
                      "напиши исправленную архитектуру целиком и закрой ошибки:"]
        lines += ["- " + e for e in _dedupe_errors(errors)]
    return "\n".join(lines)


def _ensure_architecture(state, directory, root, planned, model, ctx, predict,
                         strong_model, file_state, state_path):
    """Модель сначала проектирует структуру; без неё файлы не генерируются."""
    import hashlib, json
    path = "ARCHITECTURE.md"
    full = os.path.join(root, path)
    candidates = []
    existing_paths = [full,
                      os.path.join(root, "rejected", path + ".attempt2"),
                      os.path.join(root, "rejected", path + ".attempt1")]
    for candidate_path in existing_paths:
        if not os.path.exists(candidate_path):
            continue
        text = open(candidate_path, encoding="utf-8").read()
        patched = _architecture_with_system_decisions(text, state)
        errors = _dedupe_errors(modelcheck.architecture_errors(patched, state, planned))
        candidates.append({"code": patched, "errors": errors, "attempt": 0,
                           "model": model, "source": os.path.basename(candidate_path)})
        if not errors:
            with open(full, "w", encoding="utf-8") as f:
                f.write(patched)
            old = file_state.get(path, {})
            file_state[path] = {
                "status": "accepted",
                "attempts": old.get("attempts", 0),
                "selected_attempt": old.get("selected_attempt", 0),
                "selected_source": os.path.basename(candidate_path),
                "errors": [], "defects": [], "score": 0,
                        "behavior_failure_count": 0,
                "sha256": hashlib.sha256(patched.encode()).hexdigest(),
                "model": old.get("model", model)}
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(file_state, f, ensure_ascii=False, indent=2)
            print("Архитектура уже принята: MODEL-FILES/ARCHITECTURE.md")
            return patched, 0
    if candidates:
        best = _select_candidate(candidates)
        print("Существующая архитектура с недостатками, штраф %d; пробуем улучшить" %
              sum(d["weight"] for d in _defects(best["errors"])))
    errors = None
    previous = None
    attempts = (1, 2, 3) if strong_model and strong_model != model else (1, 2)
    for attempt in attempts:
        attempt_model = strong_model if attempt == 3 else model
        print("\n=== Архитектура проекта, попытка %d, модель %s ===" % (attempt, attempt_model))
        prompt = _architecture_prompt(state, directory, planned, errors, previous)
        print("Пакет архитектуры: %d символов" % len(prompt))
        try:
            raw, meta = ollama_generate(prompt, attempt_model, ctx, max(predict, 2048), seed=40 + attempt)
        except KeyboardInterrupt:
            print("Остановлено владельцем на архитектуре.")
            return None, 130
        except OSError as exc:
            print("BLOCKED: Ollama недоступна на архитектуре (%s)" % exc)
            return None, 2
        text = _strip_outer_fence(raw).strip() + "\n"
        patched = _architecture_with_system_decisions(text, state)
        errors = _dedupe_errors(modelcheck.architecture_errors(patched, state, planned))
        if meta.get("done_reason") == "length":
            errors.append("архитектура обрезана лимитом токенов")
        candidates.append({"code": patched, "errors": errors, "attempt": attempt,
                           "model": attempt_model, "source": "attempt%d" % attempt})
        if not errors:
            text = patched
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
            file_state[path] = {"status": "accepted", "attempts": attempt,
                                "selected_attempt": attempt, "selected_source": "attempt%d" % attempt,
                                "errors": [], "defects": [], "score": 0,
                        "behavior_failure_count": 0,
                                "sha256": hashlib.sha256(text.encode()).hexdigest(),
                                "model": attempt_model}
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(file_state, f, ensure_ascii=False, indent=2)
            print("ПРИНЯТА архитектура: MODEL-FILES/ARCHITECTURE.md")
            print(text)
            return text, 0
        rejected = os.path.join(root, "rejected", path + ".attempt%d" % attempt)
        os.makedirs(os.path.dirname(rejected), exist_ok=True)
        with open(rejected, "w", encoding="utf-8") as f:
            f.write(text)
        print("Архитектура с недостатками, штраф %d:" %
              sum(d["weight"] for d in _defects(errors)))
        for err in errors:
            print("-", err)
        previous = text
    best = _select_candidate(candidates)
    text = best["code"]
    defects = _defects(best["errors"])
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)
    file_state[path] = {"status": "accepted" if not best["errors"] else "selected_with_defects",
                        "attempts": attempts[-1],
                        "selected_attempt": best["attempt"],
                        "selected_source": best["source"],
                        "errors": _dedupe_errors(best["errors"]),
                        "defects": defects,
                        "score": sum(d["weight"] for d in defects),
                        "behavior_failure_count": _behavior_failure_count(best),
                        "sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "model": best["model"]}
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(file_state, f, ensure_ascii=False, indent=2)
    print("ВЫБРАНА лучшая архитектура с недостатками, штраф %d; файлы генерируем дальше" %
          file_state[path]["score"])
    return text, 0


def project_header_text(state, directory, planned):
    """Карта запуска: владелец видит, какой проект и какое дерево в работе."""
    lines = [VERSION, cmd_status_text(state, directory), "Кирпичи проекта:"]
    for bid, rec in state.get("bricks", {}).items():
        brick = BRICKS.get(bid, {})
        approved = rec.get("approved")
        variant = ""
        if approved is not None and brick.get("variants"):
            variant = " — " + brick["variants"][approved]["name"]
        lines.append("- %s (%s)%s" % (bid, brick.get("title", bid), variant))
    lines.append("Дерево файлов MODEL-FILES:")
    for rel in planned:
        lines.append("- " + rel)
    return "\n".join(lines)


class _Tee:
    """Полный вывод в файл и тот же вывод в терминал, сброс после каждой записи."""
    def __init__(self, terminal, log):
        self.terminal = terminal
        self.log = log
        self.encoding = getattr(terminal, "encoding", "utf-8")
    def write(self, text):
        self.log.write(text)
        self.log.flush()
        return self.terminal.write(text)
    def flush(self):
        self.log.flush()
        self.terminal.flush()
    def isatty(self):
        return getattr(self.terminal, "isatty", lambda: False)()


def cmd_run_model_files(directory, model="qwen2.5-coder:7b", predict=None, ctx=None,
                        only=None, force=False, strong_model=None):
    """Запуск по файлам с полным журналом: терминал может обрезать прокрутку."""
    import datetime
    if not os.path.exists(_state_path(directory)):
        return _cmd_run_model_files_impl(directory, model, predict, ctx, only, force, strong_model)
    root = os.path.join(directory, "MODEL-FILES")
    os.makedirs(root, exist_ok=True)
    log_path = os.path.join(root, "RUN-LOG.txt")
    print("Полный вывод запуска пишется в файл: %s" % log_path, flush=True)
    old_stdout, old_stderr = sys.stdout, sys.stderr
    with open(log_path, "a", encoding="utf-8") as log:
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        log.write("\n===== ЗАПУСК %s =====\n" % stamp)
        log.write("Проект: %s\nМодель: %s\nСильная модель: %s\n" %
                  (directory, model, strong_model or "нет"))
        log.flush()
        sys.stdout = _Tee(old_stdout, log)
        sys.stderr = _Tee(old_stderr, log)
        try:
            rc = _cmd_run_model_files_impl(directory, model, predict, ctx, only, force, strong_model)
        except BaseException as exc:
            print("ЗАПУСК ПРЕРВАН: %s: %s" % (type(exc).__name__, exc), flush=True)
            raise
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
        log.write("===== КОНЕЦ ЗАПУСКА, код %s =====\n" % rc)
        log.flush()
    print("Полный вывод сохранён: %s" % log_path, flush=True)
    print("Недостатки: %s" % os.path.join(root, "DEFECTS.md"), flush=True)
    return rc


def _cmd_run_model_files_impl(directory, model="qwen2.5-coder:7b", predict=None, ctx=None,
                        only=None, force=False, strong_model=None):
    import hashlib, json
    state = load_state(_state_path(directory))
    ok, reasons = gate(state)
    if not ok:
        print("СТОП: ворота ТЗ закрыты, модель не зовётся")
        for reason in reasons:
            print("-", reason)
        return 2
    ctx = ctx or (8192 if ":14b" in model.lower() or ":32b" in model.lower() else 6144)
    predict = predict or (1024 if ":3b" in model.lower() else 1536)
    root = os.path.join(directory, "MODEL-FILES")
    os.makedirs(root, exist_ok=True)
    system_files = system_model_files(state)
    for rel, text in system_files.items():
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
    state_path = os.path.join(root, "state.json")
    file_state = {}
    if os.path.exists(state_path):
        try:
            file_state = json.load(open(state_path, encoding="utf-8"))
        except (OSError, ValueError):
            file_state = {}
    plan = model_file_plan(state)
    planned = sorted(system_files) + [item["path"] for item in plan]
    print(project_header_text(state, directory, planned))
    architecture = None
    if not only:
        architecture, rc = _ensure_architecture(
            state, directory, root, planned, model, ctx, predict,
            strong_model, file_state, state_path)
        if architecture is None:
            return rc
    accepted = dict(system_files)
    for item in plan:
        full = os.path.join(root, item["path"])
        rec = file_state.get(item["path"], {})
        if rec.get("status") in ("accepted", "selected_with_defects") and os.path.exists(full):
            text = open(full, encoding="utf-8").read()
            if hashlib.sha256(text.encode()).hexdigest() == rec.get("sha256"):
                accepted[item["path"]] = text
    # Ранее принятое перепроверяем текущими правилами: принятый по слабой
    # проверке файл не становится фактом навсегда. Ошибки существующего
    # варианта пересчитываются после новой нормализации, а не берутся из
    # старого state.json.
    revalidated = {}
    for item in plan:
        path = item["path"]
        if path not in accepted:
            continue
        known = dict(system_files)
        known.update({p: accepted[p] for p in accepted if p != path})
        code = _normalize(path, accepted[path], planned, known)
        errors = _candidate_errors(path, code, known, planned)
        defects = _defects(errors)
        revalidated[path] = {"code": code, "errors": errors}
        if errors:
            print("Ранее выбранный файл имеет недостатки, штраф %d: %s" %
                  (sum(d["weight"] for d in defects), path))
            for err in errors:
                print("-", err)
        if code != accepted[path]:
            print("Механически нормализован существующий файл: %s" % path)
        accepted[path] = code
        old = file_state.get(path, {})
        file_state[path] = dict(
            old,
            status="accepted" if not errors else "selected_with_defects",
            errors=_dedupe_errors(errors), defects=defects,
            score=sum(d["weight"] for d in defects),
            behavior_failure_count=_behavior_failure_count(errors),
            sha256=hashlib.sha256(code.encode()).hexdigest())
        with open(os.path.join(root, path), "w", encoding="utf-8") as f:
            f.write(code)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(file_state, f, ensure_ascii=False, indent=2)
    for item in plan:
        path = item["path"]
        if only and path != only:
            continue
        if path in accepted and not force and file_state.get(path, {}).get("status") == "accepted":
            print("Уже принят без недостатков, пропускаю: %s" % path)
            continue
        existing = os.path.join(root, path)
        if os.path.exists(existing):
            backup = os.path.join(root, "rejected", path + ".manual.bak")
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            with open(existing, encoding="utf-8") as src, open(backup, "w", encoding="utf-8") as dst:
                dst.write(src.read())
            print("Существующий непринятый файл сохранён: MODEL-FILES/rejected/%s.manual.bak" % path)
        candidates = []
        if path in revalidated:
            rec = file_state.get(path, {})
            candidates.append({"code": revalidated[path]["code"],
                               "errors": revalidated[path]["errors"],
                               "behavior_failure_count": _behavior_failure_count(
                                   revalidated[path]["errors"]),
                               "attempt": rec.get("selected_attempt", 0),
                               "model": rec.get("model", model), "source": "existing"})
        elif os.path.exists(existing):
            code = _strip_code_fence(open(existing, encoding="utf-8").read())
            code = _normalize(path, code, planned, accepted)
            existing_errors = _candidate_errors(
                path, code, accepted, sorted(accepted) + [path])
            candidates.append({"code": code, "errors": existing_errors,
                               "behavior_failure_count": _behavior_failure_count(existing_errors),
                               "attempt": 0, "model": model, "source": "existing"})
            print("Существующий файл после нормализации: штраф %d" %
                  sum(d["weight"] for d in _defects(existing_errors)))
        if not force:
            salvage_paths = [os.path.join(root, "rejected", path + ".attempt3"),
                             os.path.join(root, "rejected", path + ".attempt2"),
                             os.path.join(root, "rejected", path + ".attempt1")]
            for candidate_path in salvage_paths:
                if not os.path.exists(candidate_path):
                    continue
                code = _strip_code_fence(open(candidate_path, encoding="utf-8").read())
                code = _normalize(path, code, planned, accepted)
                salvage_errors = _candidate_errors(
                    path, code, accepted, sorted(accepted) + [path])
                attempt_no = int(candidate_path.rsplit("attempt", 1)[1])
                candidates.append({"code": code, "errors": salvage_errors,
                                   "behavior_failure_count": _behavior_failure_count(salvage_errors),
                                   "attempt": attempt_no, "model": model,
                                   "source": os.path.basename(candidate_path)})
                print("Ранее отклонённый вариант %s: штраф %d" %
                      (os.path.basename(candidate_path),
                       sum(d["weight"] for d in _defects(salvage_errors))))
        good_enough = [c for c in candidates
                       if _candidate_good_enough(c["errors"])]
        if good_enough and not force:
            best = _select_candidate(good_enough)
            defects = _defects(best["errors"])
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(best["code"])
            accepted[path] = best["code"]
            file_state[path] = {
                "status": "accepted" if not best["errors"] else "selected_with_defects",
                "attempts": best["attempt"],
                "selected_attempt": best["attempt"],
                "selected_source": best["source"],
                "errors": _dedupe_errors(best["errors"]), "defects": defects,
                "score": sum(d["weight"] for d in defects),
                "behavior_failure_count": _behavior_failure_count(best),
                "sha256": hashlib.sha256(best["code"].encode()).hexdigest(),
                "model": best["model"]}
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(file_state, f, ensure_ascii=False, indent=2)
            if best["errors"]:
                print("ВЫБРАН существующий вариант %s со штрафом %d; "
                      "компиляция и поведение проходят, модель не зовётся" %
                      (path, file_state[path]["score"]))
            else:
                print("ПРИНЯТ ранее отклонённый файл после перепроверки: %s" % path)
            continue
        errors = None
        previous = None
        attempts = (1, 2, 3)
        attempts_made = 0
        for attempt in attempts:
            attempts_made = attempt
            attempt_model = strong_model if attempt == 3 and strong_model else model
            print("\n=== Файл %s, попытка %d, модель %s, ctx=%d, predict=%d ==="
                  % (path, attempt, attempt_model, ctx, predict))
            prompt = _file_prompt(state, item, accepted, planned, errors, previous,
                                  architecture)
            print("Пакет файла: %d символов" % len(prompt))
            if attempt == 3 and strong_model and strong_model != model:
                ollama_unload(model)
            if attempt == 1 and strong_model and strong_model != model:
                ollama_unload(strong_model)
            try:
                raw, meta = ollama_generate(prompt, attempt_model, ctx, predict, seed=40 + attempt)
            except KeyboardInterrupt:
                print("Остановлено владельцем. Принятые файлы сохранены, продолжить той же командой.")
                return 130
            except OSError as exc:
                print("BLOCKED: Ollama недоступна (%s). Принятые файлы сохранены." % exc)
                return 2
            code = _strip_code_fence(raw)
            code = _normalize(path, code, planned, accepted)
            errors = _candidate_errors(
                path, code, accepted, sorted(accepted) + [path])
            if meta.get("done_reason") == "length":
                errors.append("[broken] ответ обрезан лимитом токенов")
            candidates.append({"code": code, "errors": errors,
                               "behavior_failure_count": _behavior_failure_count(errors),
                               "attempt": attempt,
                               "model": attempt_model, "source": "attempt%d" % attempt,
                               "done_reason": meta.get("done_reason")})
            if _candidate_good_enough(errors):
                if errors:
                    print("Файл %s: компиляция и поведение проходят, остались "
                          "только мелочи/неполнота штрафом %d; попытки останавливаю" %
                          (path, sum(d["weight"] for d in _defects(errors))))
                break
            rejected = os.path.join(root, "rejected", path + ".attempt%d" % attempt)
            os.makedirs(os.path.dirname(rejected), exist_ok=True)
            with open(rejected, "w", encoding="utf-8") as f:
                f.write(code)
            print("Файл %s с недостатками, штраф %d:" %
                  (path, sum(d["weight"] for d in _defects(errors))))
            for err in errors:
                print("-", err)
            previous = code
        best = _select_candidate(candidates)
        code = best["code"]
        errors = best["errors"]
        defects = _defects(errors)
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(code)
        accepted[path] = code
        file_state[path] = {
            "status": "accepted" if not errors else "selected_with_defects",
            "attempts": attempts_made, "selected_attempt": best["attempt"],
            "selected_source": best["source"],
            "errors": _dedupe_errors(errors),
            "defects": defects, "score": sum(d["weight"] for d in defects),
            "behavior_failure_count": _behavior_failure_count(best),
            "sha256": hashlib.sha256(code.encode()).hexdigest(),
            "model": best["model"], "done_reason": best.get("done_reason")}
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(file_state, f, ensure_ascii=False, indent=2)
        if errors:
            print("ВЫБРАН лучший вариант %s, штраф %d; недостатки подписаны, идём дальше" %
                  (path, file_state[path]["score"]))
        else:
            print("ПРИНЯТ файл: %s" % path)
    if only:
        _write_defects(root, file_state)
        print("Один файл обработан: %s; недостатки: MODEL-FILES/DEFECTS.md" % only)
        return 0
    return cmd_validate_model_files(directory, report_only=True)


def cmd_validate_model_files(directory, report_only=False):
    root = os.path.join(directory, "MODEL-FILES")
    state = load_state(_state_path(directory))
    # Системные файлы на диске могли остаться от модели (app.c до рендера):
    # validate обязан проверять текущий системный вариант, не архивный.
    for rel, text in system_model_files(state).items():
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
    files = {}
    for base, dirs, names in os.walk(root):
        if "rejected" in dirs:
            dirs.remove("rejected")
        for name in names:
            if name.endswith((".c", ".h")):
                full = os.path.join(base, name)
                rel = os.path.relpath(full, root)
                files[rel] = open(full, encoding="utf-8").read()
    text = "\n".join(path + "\n" + code for path, code in files.items())
    errs = modelcheck.semantic_errors(text, files, state)
    errs += _uncovered_brick_errors(state)
    errs += modelcheck.compile_errors(files)
    unique = _dedupe_errors(errs)
    import json
    file_state = {}
    state_file = os.path.join(root, "state.json")
    if os.path.exists(state_file):
        try:
            file_state = json.load(open(state_file, encoding="utf-8"))
        except (OSError, ValueError):
            file_state = {}
    architecture_path = os.path.join(root, "ARCHITECTURE.md")
    if os.path.exists(architecture_path):
        import hashlib
        architecture = open(architecture_path, encoding="utf-8").read()
        patched = _architecture_with_system_decisions(architecture, state)
        plan = model_file_plan(state)
        planned = sorted(system_model_files(state)) + [item["path"] for item in plan]
        architecture_errors = _dedupe_errors(modelcheck.architecture_errors(patched, state, planned))
        if patched != architecture:
            with open(architecture_path, "w", encoding="utf-8") as f:
                f.write(patched)
        old = file_state.get("ARCHITECTURE.md", {})
        defects = _defects(architecture_errors)
        file_state["ARCHITECTURE.md"] = dict(
            old,
            status="accepted" if not architecture_errors else "selected_with_defects",
            errors=_dedupe_errors(architecture_errors), defects=defects,
            score=sum(d["weight"] for d in defects),
            behavior_failure_count=_behavior_failure_count(architecture_errors),
            sha256=hashlib.sha256(patched.encode()).hexdigest())
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(file_state, f, ensure_ascii=False, indent=2)
    for rel in system_model_files(state):
        file_state.pop(rel, None)
    verdict, total, dangerous, broken = _write_defects(root, file_state, unique)
    print("ВАЛИДАТОР ФАЙЛОВ: проект доведён до конца, недостатки подписаны в MODEL-FILES/DEFECTS.md")
    for err in unique:
        print("-", err)
    print(verdict)
    if report_only:
        return 0
    return 2 if dangerous or broken else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "version":
        print(VERSION)
        print("Кирпичей в каталоге: %d, узлов дерева: %d" % (len(BRICKS), len(NODES)))
        return 0
    if cmd == "bricks":
        if len(argv) > 1:
            if argv[1] not in BRICKS:
                print("Нет кирпича %s. Список: python3 main.py bricks" % argv[1])
                return 1
            print(card_text(argv[1], deep=True))
        else:
            for bid in sorted(BRICKS):
                print("%-24s %s" % (bid, BRICKS[bid]["title"]))
        return 0
    if cmd == "init" and len(argv) >= 3:
        return cmd_init(argv[1], " ".join(argv[2:]))
    if cmd == "tz" and len(argv) >= 2:
        answers = None
        if "--answers" in argv:
            answers = argv[argv.index("--answers") + 1]
        return cmd_tz(argv[1], answers)
    if cmd == "migrate" and len(argv) >= 2:
        return cmd_migrate(argv[1])
    if cmd == "status" and len(argv) >= 2:
        state = load_state(_state_path(argv[1]))
        print(cmd_status_text(state, argv[1]))
        return 0 if gate(state)[0] else 2
    if cmd == "run-model" and len(argv) >= 2:
        model = "qwen2.5-coder:14b"
        predict = None
        ctx = None
        args = argv[2:]
        index = 0
        while index < len(args):
            if args[index] == "--predict" and index + 1 < len(args):
                predict = int(args[index + 1])
                index += 2
            elif args[index] == "--ctx" and index + 1 < len(args):
                ctx = int(args[index + 1])
                index += 2
            else:
                model = args[index]
                index += 1
        return cmd_run_model(argv[1], model, predict=predict, ctx=ctx)
    if cmd == "validate-model" and len(argv) >= 2:
        return cmd_validate_model(argv[1])
    if cmd == "run-model-files" and len(argv) >= 2:
        model = "qwen2.5-coder:7b"
        predict = None
        ctx = None
        only = None
        force = False
        strong_model = None
        args = argv[2:]
        index = 0
        while index < len(args):
            if args[index] == "--predict" and index + 1 < len(args):
                predict = int(args[index + 1]); index += 2
            elif args[index] == "--ctx" and index + 1 < len(args):
                ctx = int(args[index + 1]); index += 2
            elif args[index] == "--only" and index + 1 < len(args):
                only = args[index + 1]; index += 2
            elif args[index] == "--force":
                force = True; index += 1
            elif args[index] == "--strong-model" and index + 1 < len(args):
                strong_model = args[index + 1]; index += 2
            else:
                model = args[index]; index += 1
        return cmd_run_model_files(argv[1], model, predict=predict, ctx=ctx,
                                   only=only, force=force,
                                   strong_model=strong_model)
    if cmd == "validate-model-files" and len(argv) >= 2:
        return cmd_validate_model_files(argv[1])
    if cmd == "render" and len(argv) >= 2:
        state = load_state(_state_path(argv[1]))
        write_project(state, argv[1])
        print(cmd_status_text(state, argv[1]))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
