#!/usr/bin/env python3
"""shoot.py — превращает HTML-карточки в PNG нужного размера через headless-браузер.

Часть card-factory. Берёт .html, созданные render_card.py, открывает элемент .card
в безголовом Chromium (Playwright) и сохраняет каждый как PNG 900x1200 (формат WB).

Playwright — единственная внешняя зависимость во всей фабрике, и она ОПЦИОНАЛЬНА.
Если Playwright не установлен, скрипт не падает молча, а печатает точную инструкцию
по установке И запасной ручной способ (открыть HTML в браузере и заскриншотить).

Установка (один раз):
    pip install playwright && python3 -m playwright install chromium

Примеры:
    python3 shoot.py --in ./cards-out                  # все .html из папки → PNG рядом
    python3 shoot.py --in ./cards-out --out ./png --scale 2
    python3 shoot.py --file card-01-main.html

Коды выхода: 0 — успех; 3 — нет Playwright (напечатана инструкция); 2 — прочая ошибка.
"""
import argparse
import glob
import os
import sys

CARD_W, CARD_H = 900, 1200

INSTALL_HINT = """\
Playwright не установлен — без него автоматический рендер PNG недоступен.

ВАРИАНТ А (автоматически, рекомендуется). Установи один раз:
    pip install playwright
    python3 -m playwright install chromium
затем повтори команду.

ВАРИАНТ Б (вручную, без установки). Открой каждый .html в браузере (Chrome),
нажми F12 → выбери элемент <div class="card"> → правой кнопкой → "Capture node
screenshot". Получишь PNG ровно 900x1200. Либо просто Cmd/Ctrl+P → «Сохранить как PDF».
"""


def find_html(args):
    if args.file:
        return [os.path.abspath(args.file)]
    in_dir = args.in_dir or "./cards-out"
    files = sorted(glob.glob(os.path.join(in_dir, "*.html")))
    return files


def shoot(files, out_dir, scale, chromium_path=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(INSTALL_HINT, file=sys.stderr)
        return 3

    # Если указан путь к уже установленному Chromium (напр. в CI/облаке, где браузер
    # ставится отдельно) — используем его вместо докачивания Playwright'ом.
    chromium_path = chromium_path or os.environ.get("PLAYWRIGHT_CHROMIUM")
    launch_kwargs = {"headless": True}
    if chromium_path:
        launch_kwargs["executable_path"] = chromium_path

    os.makedirs(out_dir, exist_ok=True)
    made = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(
            viewport={"width": CARD_W, "height": CARD_H},
            device_scale_factor=scale,
        )
        for fp in files:
            page.goto("file://" + os.path.abspath(fp))
            page.wait_for_timeout(250)  # дать шрифтам догрузиться
            el = page.query_selector(".card")
            out = os.path.join(out_dir, os.path.splitext(os.path.basename(fp))[0] + ".png")
            if el:
                el.screenshot(path=out)
            else:
                page.screenshot(path=out, clip={"x": 0, "y": 0, "width": CARD_W, "height": CARD_H})
            made.append(out)
        browser.close()
    return made


def main(argv=None):
    ap = argparse.ArgumentParser(description="HTML-карточки → PNG через headless Chromium.")
    ap.add_argument("--in", dest="in_dir", help="папка с .html (по умолч. ./cards-out)")
    ap.add_argument("--file", help="один конкретный .html")
    ap.add_argument("--out", dest="out_dir", help="куда сложить PNG (по умолч. рядом с HTML)")
    ap.add_argument("--scale", type=int, default=2, help="множитель разрешения (2 = ретина, чётче)")
    ap.add_argument("--chromium", help="путь к уже установленному Chromium (или env PLAYWRIGHT_CHROMIUM)")
    ap.add_argument("--check", action="store_true", help="проверить, доступен ли Playwright, и выйти")
    args = ap.parse_args(argv)

    if args.check:
        try:
            import playwright  # noqa: F401
            print("Playwright доступен — автоматический рендер PNG включён.")
            return 0
        except ImportError:
            print(INSTALL_HINT)
            return 3

    files = find_html(args)
    if not files:
        print("Не найдено .html файлов. Сначала запусти render_card.py.", file=sys.stderr)
        return 2

    out_dir = args.out_dir or os.path.dirname(files[0]) or "."
    result = shoot(files, out_dir, args.scale, args.chromium)
    if result == 3:
        return 3
    print("Готово PNG: %d" % len(result))
    for p in result:
        print("  " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
