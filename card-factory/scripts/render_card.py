#!/usr/bin/env python3
"""render_card.py — детерминированный рендерер карточек товара в самодостаточный HTML.

Часть card-factory. Берёт данные товара (product.json) + палитру бренда (brand.json)
+ HTML-шаблон и собирает по одному самодостаточному .html на каждое изображение
карточки (главное фото, плашки выгод, характеристики, гарантия и т.д.). Файлы затем
превращаются в PNG через shoot.py.

Библиотек не требует (только стандартная библиотека Python). Никаких вызовов ИИ — это
детерминированный «клей», которым управляет Claude Code: ИИ генерирует product.json,
скрипт превращает его в картинки.

Примеры:
    python3 render_card.py --sample                 # отрендерить встроенный образец
    python3 render_card.py --product p.json --brand brand.json --out ./out
    python3 render_card.py --sample --print-vars     # показать выведенную палитру

Коды выхода: 0 — успех; 2 — ошибка входных данных/файла.
"""
import argparse
import base64
import html
import json
import mimetypes
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_TEMPLATE = os.path.join(ROOT, "template", "card.html.template")

CARD_W, CARD_H = 900, 1200  # формат Wildberries 3:4

# ---- Встроенный образец (для --sample и как эталон схемы product.json) --------
SAMPLE_BRAND = {
    "brand_name": "AromaHome",
    "primary": "#6C4AB6",
    "accent": "#F5A623",
    "bg": "#FFFFFF",
    "text": "#1B1F27",
    "heading_font": "Montserrat",
    "body_font": "Inter",
    "logo": None,
}

SAMPLE_PRODUCT = {
    "product": {
        "name": "Ароматическая свеча соевая «Ваниль и сандал», 200 г",
        "photo": None,
    },
    "images": [
        {
            "type": "main",
            "headline": "Свеча, что <span class=\"hl\">создаёт уют</span>",
            "subheadline": "100% соевый воск • 45 часов горения • без копоти",
            "badge": "ХИТ\nПРОДАЖ",
            "benefits": [
                {"icon": "🌿", "title": "Натуральный воск", "text": "Соя без парафина и токсинов"},
                {"icon": "⏱", "title": "45 часов", "text": "Долго горит, ровное пламя"},
                {"icon": "🎁", "title": "Готов к подарку", "text": "Крафтовая упаковка в комплекте"},
            ],
        },
        {
            "type": "benefits",
            "headline": "Почему её выбирают",
            "benefits": [
                {"icon": "✓", "title": "Не коптит", "text": "Хлопковый фитиль, чистое горение"},
                {"icon": "✓", "title": "Стойкий аромат", "text": "Наполняет комнату 20 м² за 15 минут"},
                {"icon": "✓", "title": "Экологично", "text": "Стакан можно использовать повторно"},
                {"icon": "✓", "title": "Ручная заливка", "text": "Небольшими партиями, контроль качества"},
            ],
        },
        {
            "type": "specs",
            "headline": "Характеристики",
            "specs": [
                {"label": "Материал", "value": "Соевый воск"},
                {"label": "Вес", "value": "200 г"},
                {"label": "Время горения", "value": "до 45 часов"},
                {"label": "Аромат", "value": "Ваниль, сандал"},
                {"label": "Фитиль", "value": "Хлопок"},
            ],
            "cta": "Дарите уют — заказывайте сейчас",
        },
    ],
}


# ---- Работа с цветом (stdlib, HSL/яркость) ----------------------------------
def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError("Некорректный HEX-цвет: %r" % h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def mix(rgb_a, rgb_b, t):
    """Смешать два цвета, t=0 → a, t=1 → b."""
    return tuple(a + (b - a) * t for a, b in zip(rgb_a, rgb_b))


def rel_luminance(rgb):
    def chan(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_text(rgb):
    """Вернуть #FFFFFF или #1B1F27 — что читаемее на данном фоне."""
    return "#FFFFFF" if rel_luminance(rgb) < 0.45 else "#1B1F27"


WHITE = (255, 255, 255)


def derive_palette(brand):
    """brand(primary/accent/bg/text) → полный набор CSS-токенов."""
    primary = hex_to_rgb(brand.get("primary", "#6C4AB6"))
    accent = hex_to_rgb(brand.get("accent", "#F5A623"))
    bg = hex_to_rgb(brand.get("bg", "#FFFFFF"))
    text = hex_to_rgb(brand.get("text", "#1B1F27"))
    surface = mix(bg, primary, 0.03)
    border = mix(bg, text, 0.14)
    text_muted = mix(text, bg, 0.42)
    tokens = {
        "primary": rgb_to_hex(primary),
        "primary-soft": rgb_to_hex(mix(WHITE, primary, 0.16)),
        "primary-contrast": contrast_text(primary),
        "accent": rgb_to_hex(accent),
        "accent-soft": rgb_to_hex(mix(WHITE, accent, 0.18)),
        "accent-contrast": contrast_text(accent),
        "bg": rgb_to_hex(bg),
        "surface": rgb_to_hex(surface),
        "border": rgb_to_hex(border),
        "text": rgb_to_hex(text),
        "text-muted": rgb_to_hex(text_muted),
        "heading-font": "'%s', sans-serif" % brand.get("heading_font", "Montserrat"),
        "body-font": "'%s', sans-serif" % brand.get("body_font", "Inter"),
    }
    return tokens


def font_link(brand):
    fonts = {brand.get("heading_font", "Montserrat"), brand.get("body_font", "Inter")}
    fams = "&".join(
        "family=%s:wght@400;500;700;800" % f.replace(" ", "+") for f in sorted(fonts)
    )
    return ('<link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="https://fonts.googleapis.com/css2?%s&display=swap" rel="stylesheet">' % fams)


# ---- Встраивание фото --------------------------------------------------------
def photo_tag(src, base_dir):
    """Вернуть <img> с картинкой. Локальный путь → base64 (файл самодостаточен),
    http(s) → как есть, пусто/None → плейсхолдер."""
    if not src:
        return '<div class="photo-placeholder">Фото товара<br>(добавьте позже)</div>'
    if src.startswith(("http://", "https://", "data:")):
        return '<img src="%s" alt="">' % html.escape(src, quote=True)
    path = src if os.path.isabs(src) else os.path.join(base_dir, src)
    if not os.path.exists(path):
        return '<div class="photo-placeholder">Фото не найдено:<br>%s</div>' % html.escape(os.path.basename(path))
    mime = mimetypes.guess_type(path)[0] or "image/png"
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    return '<img src="data:%s;base64,%s" alt="">' % (mime, data)


# ---- Сборка тела слайда ------------------------------------------------------
def esc(s):
    return html.escape(str(s)) if s is not None else ""


def _raw(s):
    """Заголовки допускают <span class="hl">…</span> — не экранируем их целиком,
    но экранируем всё, кроме разрешённого тега."""
    if s is None:
        return ""
    s = str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = s.replace('&lt;span class="hl"&gt;', '<span class="hl">').replace("&lt;/span&gt;", "</span>")
    s = s.replace("\n", "<br>")
    return s


def build_brandbar(brand, img, base_dir):
    parts = ['<div class="brandbar">']
    logo = brand.get("logo")
    if logo:
        parts.append(photo_tag(logo, base_dir).replace('alt=""', 'alt="logo"'))
    name = brand.get("brand_name")
    if name:
        parts.append('<div class="brand-name">%s</div>' % esc(name))
    badge = img.get("badge")
    if badge:
        parts.append('<div class="badge">%s</div>' % _raw(badge))
    parts.append("</div>")
    return "".join(parts)


def build_benefits(benefits):
    rows = []
    for b in benefits or []:
        rows.append(
            '<div class="benefit"><div class="ic">%s</div><div>'
            '<div class="bt">%s</div><div class="bx">%s</div></div></div>'
            % (esc(b.get("icon", "✓")), esc(b.get("title", "")), esc(b.get("text", "")))
        )
    return '<div class="benefits">%s</div>' % "".join(rows)


def build_specs(specs):
    rows = []
    for s in specs or []:
        rows.append('<div class="spec-row"><span class="k">%s</span><span class="v">%s</span></div>'
                    % (esc(s.get("label", "")), esc(s.get("value", ""))))
    return '<div class="specs">%s</div>' % "".join(rows)


def render_slide(img, product, brand, base_dir):
    """Собрать HTML-тело одного слайда по его type."""
    t = img.get("type", "main")
    out = [build_brandbar(brand, img, base_dir)]
    if img.get("headline"):
        out.append('<div class="headline">%s</div>' % _raw(img["headline"]))
    if img.get("subheadline"):
        out.append('<div class="subheadline">%s</div>' % _raw(img["subheadline"]))

    if t == "main":
        photo = img.get("photo") or product.get("photo")
        out.append('<div class="photo-wrap">%s</div>' % photo_tag(photo, base_dir))
        if img.get("benefits"):
            out.append(build_benefits(img["benefits"]))
    elif t == "benefits":
        out.append(build_benefits(img.get("benefits")))
    elif t == "specs":
        out.append(build_specs(img.get("specs")))
    elif t == "photo":
        photo = img.get("photo") or product.get("photo")
        out.append('<div class="photo-wrap">%s</div>' % photo_tag(photo, base_dir))
    else:
        if img.get("benefits"):
            out.append(build_benefits(img["benefits"]))
        if img.get("specs"):
            out.append(build_specs(img["specs"]))

    if img.get("cta"):
        out.append('<div class="footer-cta">%s</div>' % esc(img["cta"]))
    return "\n".join(out)


def style_vars_block(tokens):
    return "\n".join("    --%s: %s;" % (k, v) for k, v in tokens.items())


def slugify(name, i):
    base = "".join(c if c.isalnum() else "-" for c in name.lower())
    base = "-".join(p for p in base.split("-") if p)[:40] or "card"
    return "card-%02d-%s" % (i, base)


def render(product_doc, brand, template, out_dir, base_dir):
    tokens = derive_palette(brand)
    vars_block = style_vars_block(tokens)
    flink = font_link(brand)
    product = product_doc.get("product", {})
    images = product_doc.get("images", [])
    if not images:
        raise ValueError("В product.json нет ни одного изображения (ключ 'images').")
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for i, img in enumerate(images, 1):
        content = render_slide(img, product, brand, base_dir)
        page = (template
                .replace("{{STYLE_VARS}}", vars_block)
                .replace("{{FONT_LINK}}", flink)
                .replace("{{CONTENT}}", content)
                .replace("{{CARD_W}}", str(CARD_W))
                .replace("{{CARD_H}}", str(CARD_H)))
        fname = slugify(img.get("type", "card"), i) + ".html"
        fpath = os.path.join(out_dir, fname)
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(page)
        written.append(fpath)
    return written, tokens


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Рендер карточек товара в самодостаточный HTML.")
    ap.add_argument("--product", help="путь к product.json")
    ap.add_argument("--brand", help="путь к brand.json (палитра/шрифты/логотип)")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE, help="путь к HTML-шаблону")
    ap.add_argument("--out", default="./cards-out", help="куда сложить .html (по умолч. ./cards-out)")
    ap.add_argument("--sample", action="store_true", help="отрендерить встроенный образец")
    ap.add_argument("--print-vars", action="store_true", help="показать выведенную палитру и выйти")
    ap.add_argument("--json", action="store_true", help="вывести результат машиночитаемо (JSON)")
    args = ap.parse_args(argv)

    try:
        if args.sample:
            product_doc = SAMPLE_PRODUCT
            brand = dict(SAMPLE_BRAND)
            base_dir = ROOT
        else:
            if not args.product:
                ap.error("нужен --product ПУТЬ (или используйте --sample)")
            product_doc = load_json(args.product)
            base_dir = os.path.dirname(os.path.abspath(args.product))
            brand = load_json(args.brand) if args.brand else dict(SAMPLE_BRAND)

        if args.print_vars:
            tokens = derive_palette(brand)
            print(json.dumps(tokens, ensure_ascii=False, indent=2))
            return 0

        with open(args.template, encoding="utf-8") as f:
            template = f.read()

        written, tokens = render(product_doc, brand, template, args.out, base_dir)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print("Ошибка: %s" % e, file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"written": written, "count": len(written)}, ensure_ascii=False, indent=2))
    else:
        print("Отрендерено файлов: %d" % len(written))
        for p in written:
            print("  " + p)
        print("\nДальше: python3 scripts/shoot.py --in %s   # HTML → PNG 900x1200" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
