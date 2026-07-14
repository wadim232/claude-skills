#!/usr/bin/env python3
"""text_lint.py — проверяет SEO-текст карточки под правила Wildberries / Ozon.

Часть card-factory. Берёт JSON с текстом карточки (title / description / keywords /
characteristics — то, что генерирует ИИ по промпту 01-text-seo.md) и детерминированно
проверяет: лимиты длины полей, количество ключевых слов, реально ли ключи встречаются
в заголовке и описании, и типовые нарушения (CAPS, спам эмодзи, повторы).

ВАЖНО: лимиты площадок меняются. Значения ниже — разумные значения по умолчанию, а НЕ
истина в последней инстанции. Проверяй актуальные требования кабинета продавца и при
необходимости переопредели через --config limits.json.

Примеры:
    python3 text_lint.py --sample
    python3 text_lint.py --file card_text.json --platform wildberries
    python3 text_lint.py --file card_text.json --platform ozon --strict --json

Коды выхода: 0 — ок; 1 — есть ошибки (или warnings при --strict); 2 — ошибка входа.
"""
import argparse
import json
import re
import sys

# Лимиты по умолчанию (символы). ПЕРЕПРОВЕРЯЙ в кабинете — правила меняются.
PLATFORM_LIMITS = {
    "wildberries": {
        "title": {"min": 20, "max": 100},        # поле «Наименование»
        "description": {"min": 400, "max": 5000},
        "keywords": {"min": 8, "max": 60},        # рекомендуемое кол-во ключей
    },
    "ozon": {
        "title": {"min": 20, "max": 200},
        "description": {"min": 400, "max": 6000},
        "keywords": {"min": 8, "max": 60},
    },
}

SAMPLE_TEXT = {
    "title": "Ароматическая свеча соевая Ваниль и сандал 200 г, 45 часов горения, подарок",
    "description": (
        "Ароматическая свеча из 100% соевого воска наполнит дом тёплым ароматом ванили "
        "и сандала. Горит до 45 часов ровным пламенем, без копоти и токсичного запаха, "
        "благодаря хлопковому фитилю. Идеальный подарок на любой праздник: свеча упакована "
        "в крафтовую коробку. Соевый воск безопаснее парафина, а стеклянный стакан можно "
        "использовать повторно после того, как свеча догорит. Создайте атмосферу уюта дома, "
        "в спальне или в ванной — аромат мягко раскрывается за 15 минут в комнате до 20 м². "
    ) * 2,
    "keywords": [
        "свеча ароматическая", "соевая свеча", "свеча ваниль", "свеча сандал",
        "свеча в подарок", "ароматизатор для дома", "свеча ручной работы",
        "натуральная свеча", "свеча без парафина", "подарок женщине",
    ],
    "characteristics": {"Материал": "Соевый воск", "Вес": "200 г", "Аромат": "Ваниль, сандал"},
}

WORD_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F0FF]"
)


def norm(s):
    return WORD_RE.findall((s or "").lower())


def check(text, limits):
    errors, warnings, notes = [], [], []
    title = (text.get("title") or "").strip()
    desc = (text.get("description") or "").strip()
    kws = text.get("keywords") or []

    # --- длины ---
    lt = limits["title"]
    if len(title) < lt["min"]:
        errors.append("Заголовок слишком короткий: %d симв. (мин %d)" % (len(title), lt["min"]))
    if len(title) > lt["max"]:
        errors.append("Заголовок превышает лимит: %d симв. (макс %d)" % (len(title), lt["max"]))

    ld = limits["description"]
    if len(desc) < ld["min"]:
        warnings.append("Описание короткое: %d симв. (рекоменд. мин %d)" % (len(desc), ld["min"]))
    if len(desc) > ld["max"]:
        errors.append("Описание превышает лимит: %d симв. (макс %d)" % (len(desc), ld["max"]))

    lk = limits["keywords"]
    if len(kws) < lk["min"]:
        warnings.append("Мало ключевых слов: %d (рекоменд. мин %d)" % (len(kws), lk["min"]))
    if len(kws) > lk["max"]:
        warnings.append("Слишком много ключей: %d (рекоменд. макс %d)" % (len(kws), lk["max"]))

    # --- вхождение ключей в текст ---
    haystack = set(norm(title)) | set(norm(desc))
    missing = []
    for kw in kws:
        toks = norm(kw)
        if toks and not all(t in haystack for t in toks):
            missing.append(kw)
    if missing:
        warnings.append("Ключи не встречаются в заголовке/описании (%d): %s"
                        % (len(missing), ", ".join(missing[:6]) + ("…" if len(missing) > 6 else "")))
    else:
        notes.append("Все ключевые слова присутствуют в тексте.")

    # --- типовые нарушения ---
    letters = [c for c in title if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.6:
        warnings.append("Заголовок почти весь КАПСОМ — многие площадки это режут.")
    if len(EMOJI_RE.findall(title)) > 0:
        warnings.append("Эмодзи в заголовке — WB/Ozon часто запрещают их в наименовании.")

    words = norm(title)
    dupes = {w for w in words if words.count(w) > 2 and len(w) > 3}
    if dupes:
        warnings.append("Переспам в заголовке (повтор > 2): %s" % ", ".join(sorted(dupes)))

    return {
        "title_len": len(title), "desc_len": len(desc), "keywords": len(kws),
        "errors": errors, "warnings": warnings, "notes": notes,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Линтер SEO-текста карточки под WB/Ozon.")
    ap.add_argument("--file", help="путь к JSON с текстом карточки")
    ap.add_argument("--platform", choices=sorted(PLATFORM_LIMITS), default="wildberries")
    ap.add_argument("--config", help="JSON с переопределением лимитов")
    ap.add_argument("--sample", action="store_true", help="проверить встроенный образец")
    ap.add_argument("--strict", action="store_true", help="считать warnings за ошибку (exit 1)")
    ap.add_argument("--json", action="store_true", help="машиночитаемый вывод")
    args = ap.parse_args(argv)

    try:
        if args.sample:
            text = SAMPLE_TEXT
        elif args.file:
            with open(args.file, encoding="utf-8") as f:
                text = json.load(f)
        else:
            ap.error("нужен --file ПУТЬ (или --sample)")

        limits = dict(PLATFORM_LIMITS[args.platform])
        if args.config:
            with open(args.config, encoding="utf-8") as f:
                override = json.load(f)
            for k, v in override.items():
                limits[k] = {**limits.get(k, {}), **v}
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print("Ошибка: %s" % e, file=sys.stderr)
        return 2

    r = check(text, limits)
    fail = bool(r["errors"]) or (args.strict and bool(r["warnings"]))

    if args.json:
        r["platform"] = args.platform
        r["passed"] = not fail
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("Площадка: %s | заголовок %d симв. | описание %d симв. | ключей %d"
              % (args.platform, r["title_len"], r["desc_len"], r["keywords"]))
        for e in r["errors"]:
            print("  ✗ ОШИБКА: " + e)
        for w in r["warnings"]:
            print("  ⚠ warning: " + w)
        for n in r["notes"]:
            print("  ✓ " + n)
        print("\nИТОГ: " + ("НЕ ПРОШЛО" if fail else "ОК — можно грузить"))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
