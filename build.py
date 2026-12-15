#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
디시픽(dcpick) 정적 사이트 빌더 — 표준 라이브러리만 사용합니다.

사용법:
    python3 build.py             # docs/ 에 정적 사이트를 새로 만듭니다
    python3 build.py --clean     # docs/ 를 지우고 새로 만듭니다
    python3 build.py --out dist  # 다른 폴더에 만들 때

구조:
    content/site.json     사이트 설정 (이름, 카테고리, 문구, 제휴 문구)
    content/posts/*.json  글 1개 = 파일 1개 (파일명 자유, slug 가 URL 이 됩니다)
    assets/               style.css, app.js, favicon.svg, images/
    docs/                 빌드 결과 — GitHub Pages(main /docs)나 Cloudflare Pages 가 그대로 서빙
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import shutil
import sys
from datetime import date, datetime, timezone, timedelta
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
CONTENT_DIR = ROOT / "content"
POSTS_DIR = CONTENT_DIR / "posts"
ASSETS_DIR = ROOT / "assets"
DEFAULT_OUT = "docs"
DIST_DIR = ROOT / DEFAULT_OUT

DISCLOSURE_DEFAULT = (
    "이 포스팅은 쿠팡 파트너스 활동의 일환으로, "
    "이에 따른 일정액의 수수료를 제공받습니다."
)
KST = timezone(timedelta(hours=9))

warnings: list[str] = []


def warn(msg: str) -> None:
    warnings.append(msg)
    print(f"  ! {msg}", file=sys.stderr)


# --------------------------------------------------------------------------
# 작은 도우미들
# --------------------------------------------------------------------------

def esc(value) -> str:
    return htmllib.escape(str(value if value is not None else ""), quote=True)


def rel_prefix(out_path: str) -> str:
    """dist 기준 출력 경로 -> 페이지에서 루트까지의 상대 경로 ('', '../', '../../')."""
    depth = len(Path(out_path).parts) - 1
    return "../" * max(depth, 0)


def home_href(rel: str) -> str:
    return rel if rel else "./"


def site_url(base: str, path: str) -> str:
    return base.rstrip("/") + "/" + path.lstrip("/")


def base_path(site: dict) -> str:
    """base_url 의 경로 부분 — 'https://x.github.io/Dcpick' -> '/Dcpick'. 루트 배포면 ''. """
    return urlparse(str(site.get("base_url") or "")).path.rstrip("/")


def abs_root(site: dict) -> str:
    """사이트의 루트 경로(끝에 '/' 포함). 어느 하위 주소에서 열려도 깨지지 않는 절대 경로의 접두사."""
    path = base_path(site)
    return path + "/" if path else "/"


LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
EM_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")


def url_attr(url: str, rel: str) -> str:
    """사이트 루트 기준('/xxx' 또는 'xxx') 링크를 현재 페이지 기준 상대 경로로."""
    if re.match(r"^(https?:|mailto:|tel:|#)", url):
        return esc(url)
    return esc(rel + url.lstrip("/"))


def inline(text: str, rel: str = "") -> str:
    """**굵게**, *기울임*, [링크](주소) 만 지원하는 최소 인라인 서식."""
    out = esc(text)
    out = LINK_RE.sub(lambda m: f'<a href="{url_attr(m.group(2), rel)}">{m.group(1)}</a>', out)
    out = BOLD_RE.sub(r"<strong>\1</strong>", out)
    out = EM_RE.sub(r"<em>\1</em>", out)
    return out


def fmt_date(value: str) -> str:
    """'2026-12-14' -> '2026.12.14'"""
    return value.replace("-", ".")


def fmt_date_long(value: str) -> str:
    try:
        d = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{d.year}년 {d.month}월 {d.day:02d}일"


def norm_date(value: str, where: str) -> str:
    raw = str(value).strip().replace(".", "-").replace("/", "-")
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        warn(f"{where}: 날짜 형식이 올바르지 않습니다 ('{value}') — YYYY-MM-DD 로 적어 주세요")
        return date.today().isoformat()


# --------------------------------------------------------------------------
# 불러오기
# --------------------------------------------------------------------------

def load_site() -> dict:
    path = CONTENT_DIR / "site.json"
    if not path.exists():
        sys.exit("content/site.json 이 없습니다.")
    site = json.loads(path.read_text(encoding="utf-8"))
    site.setdefault("name", "디시픽")
    site.setdefault("name_en", "dcpick")
    site.setdefault("lang", "ko")
    site.setdefault("locale", "ko_KR")
    site.setdefault("base_url", "https://dcpick.pages.dev")
    site.setdefault("description", "")
    site.setdefault("categories", [])
    site.setdefault("partner", {})
    site["partner"].setdefault("disclosure", DISCLOSURE_DEFAULT)
    if not site["base_url"].startswith("http"):
        warn("site.json base_url 이 http(s) 주소가 아닙니다 — sitemap/OG 주소가 어긋납니다")
    cats = site["categories"]
    if not cats:
        sys.exit("site.json 에 categories 가 하나도 없습니다.")
    slugs = [c["slug"] for c in cats]
    if len(set(slugs)) != len(slugs):
        warn("categories slug 가 중복됩니다")
    for c in cats:
        c.setdefault("emoji", "🛍️")
        c.setdefault("desc", "")
    return site


def load_posts(site: dict) -> list[dict]:
    cats = {c["slug"]: c for c in site["categories"]}
    posts: list[dict] = []
    seen: dict[str, str] = {}

    if not POSTS_DIR.exists():
        warn("content/posts/ 폴더가 없습니다")
        return posts

    for path in sorted(POSTS_DIR.glob("*.json")):
        name = path.name
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            warn(f"{name}: JSON 을 읽지 못했습니다 — {exc}")
            continue
        if not isinstance(raw, dict):
            warn(f"{name}: 글은 JSON 객체여야 합니다")
            continue

        missing = [k for k in ("slug", "title", "category", "date") if not raw.get(k)]
        if missing:
            warn(f"{name}: 필수 항목이 없습니다 {missing} — 이 파일은 건너뜁니다")
            continue

        slug = str(raw["slug"]).strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9\-_]*", slug):
            warn(f"{name}: slug '{slug}' 는 영소문자·숫자·-·_ 만 쓰는게 안전합니다 (URL 이 됩니다)")
        if slug in seen:
            warn(f"{name}: slug '{slug}' 가 {seen[slug]} 와 중복입니다 — 이 파일은 건너뜁니다")
            continue

        cat = cats.get(raw["category"])
        if not cat:
            warn(f"{name}: 알 수 없는 카테고리 '{raw['category']}' — site.json categories 를 확인하세요")
            continue

        posted = norm_date(raw["date"], name)
        updated = norm_date(raw.get("updated") or posted, name)
        blocks = raw.get("blocks") or []
        if not isinstance(blocks, list):
            warn(f"{name}: blocks 는 배열이어야 합니다 — 빈 글로 처리합니다")
            blocks = []
        if not blocks:
            warn(f"{name}: blocks 가 비어 있습니다")

        post = {
            "slug": slug,
            "title": str(raw["title"]).strip(),
            "category": raw["category"],
            "date": posted,
            "updated": updated,
            "summary": str(raw.get("summary") or "").strip(),
            "description": str(raw.get("description") or raw.get("summary") or "").strip(),
            "keywords": [str(k) for k in (raw.get("keywords") or [])],
            "tags": [str(t) for t in (raw.get("tags") or [])],
            "thumbnail": raw.get("thumbnail"),
            "emoji": raw.get("emoji") or cat.get("emoji") or "🛍️",
            "blocks": blocks,
            "pinned": bool(raw.get("pinned")),
            "demo": bool(raw.get("_demo") or raw.get("demo")),
            "_cat": cat,
            "_file": name,
        }
        post["_toc"] = []
        seen[slug] = name
        posts.append(post)

    posts.sort(key=lambda p: (p["date"]), reverse=True)
    # 메인 상단 고정 글이 있으면 먼저
    posts.sort(key=lambda p: (not p["pinned"],))
    posts.sort(key=lambda p: p["date"], reverse=True)
    posts.sort(key=lambda p: (not p["pinned"],))
    demo = [p["slug"] for p in posts if p.get("demo")]
    if demo:
        warn(f"샘플(_demo) 글 {len(demo)}편: {', '.join(demo)} — 실제 발행 전에 내용을 바꾸거나 지우세요")
    return posts


# --------------------------------------------------------------------------
# 블록 렌더링
# --------------------------------------------------------------------------

TOC_DEFAULT_TITLE = {
    "reactions": "커뮤니티 실제 반응 요약",
    "faq": "자주 묻는 질문",
    "summary": "한눈에 보는 최종 정리",
    "proscons": "장단점 비교표",
}


# 목차는 글 구조와 상관없이 늘 같은 4항목으로 고정한다.
TOC_FIXED_ITEMS = (
    ("check", "고르기 전 필수 체크사항"),
    ("products", "제품 추천"),
    ("faq", "자주 묻는 질문"),
    ("summary", "한눈에 정리"),
)

# 글마다 실제 소제목이 달라서, 4항목이 가리킬 섹션을 제목 앞부분으로 찾는다.
TOC_SECTION_HINTS = {
    "desk-1400-vs-1600": {"check": "1400이 맞는 경우", "products": "일반책상 — 입문"},
    "monitor-arm-guide": {"check": "사기 전 체크리스트", "products": "2만 원대"},
    "humidifier-buying-checklist": {"check": "1. 네 가지 방식", "products": "원룸·자취 가성비"},
    "chicken-breast-best3": {"check": "한눈에 — 브랜드별", "products": "BEST 1"},
    "qcy-earbuds-best3": {"check": "한눈에 비교", "products": "BEST 1"},
}

# 등록되지 않은 글이 들어와도 목차가 비지 않도록 쓰는 낱말 추측
TOC_CHECK_WORDS = ("체크", "고르", "사기 전", "구매 기준", "맞는 경우", "비교", "방식", "성격")
TOC_PRODUCT_WORDS = ("BEST", "추천", "원룸", "만 원대", "입문", "가성비", "복합식")


def pick_toc_items(post: dict) -> list[dict]:
    """글 구조와 상관없이 목차 4항목과 이동할 섹션 id 를 짝지어 돌려준다."""
    sections = post.get("_toc") or []
    hints = TOC_SECTION_HINTS.get(post["slug"], {})
    used: set[str] = set()
    items: list[dict] = []
    for key, label in TOC_FIXED_ITEMS:
        sec = None
        if key in ("faq", "summary"):
            sec = next((s for s in sections if s["type"] == key), None)
        else:
            want = hints.get(key)
            if want:
                sec = next((s for s in sections if want in s["title"]), None)
            if sec is None:
                words = TOC_CHECK_WORDS if key == "check" else TOC_PRODUCT_WORDS
                sec = next(
                    (
                        s
                        for s in sections
                        if s["type"] == "h2" and any(w in s["title"] for w in words)
                    ),
                    None,
                )
        if sec is None or sec["id"] in used:
            continue
        used.add(sec["id"])
        items.append({"id": sec["id"], "title": label})
    return items

def prepare_toc(post: dict) -> None:
    """h2 성격의 블록에 id 를 붙이고 목차 항목을 모읍니다."""
    toc = []
    n = 0
    for block in post["blocks"]:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "h2" or btype in TOC_DEFAULT_TITLE:
            if btype != "h2" and not block.get("title") and btype not in ("reactions", "faq", "summary"):
                if btype == "proscons":
                    continue  # 제목 없는 비교표는 목차에 넣지 않음
            n += 1
            block["_id"] = f"sec-{n}"
            title = block.get("title") or (block.get("text") if btype == "h2" else TOC_DEFAULT_TITLE.get(btype, ""))
            toc.append({"id": block["_id"], "title": str(title), "type": btype})
    post["_toc"] = toc


def img_src(src: str, rel: str) -> str:
    if re.match(r"^https?:", src):
        return src
    return rel + src.lstrip("/")


def cta_button(url: str, label: str, rel: str, style: str = "product") -> str:
    if not url:
        warn("CTA 버튼에 주소가 비어 있습니다")
        return '<span class="cta cta--disabled">쿠팡 링크 준비 중</span>'
    external = bool(re.match(r"^https?:", url))
    attrs = ' target="_blank" rel="nofollow sponsored noopener"' if external else ""
    return (
        f'<a class="cta cta--{style}" href="{url_attr(url, rel)}"{attrs}>'
        f'<span class="cta__label">{esc(label)}</span>'
        '<span class="cta__arrow" aria-hidden="true">→</span></a>'
    )


def render_specs(specs) -> str:
    if not specs:
        return ""
    rows = []
    for spec in specs:
        if isinstance(spec, (list, tuple)) and len(spec) >= 2:
            rows.append(
                f'<div class="spec"><dt>{inline(str(spec[0]))}</dt>'
                f"<dd>{inline(str(spec[1]))}</dd></div>"
            )
    if not rows:
        return ""
    return f'<div class="specs"><h4 class="specs__title">스펙</h4><dl class="specs__list">{"".join(rows)}</dl></div>'


def render_proscons_lists(pros, cons) -> str:
    if not pros and not cons:
        return ""
    out = ['<div class="proscons__grid">']
    if pros:
        items = "".join(f"<li>{inline(str(p))}</li>" for p in pros)
        out.append(f'<div class="pc pc--pro"><h4>장점</h4><ul>{items}</ul></div>')
    if cons:
        items = "".join(f"<li>{inline(str(c))}</li>" for c in cons)
        out.append(f'<div class="pc pc--con"><h4>아쉬운 점</h4><ul>{items}</ul></div>')
    out.append("</div>")
    return "".join(out)


def render_recommend(items) -> str:
    if not items:
        return ""
    lis = "".join(f"<li>{inline(str(i))}</li>" for i in items)
    return f'<div class="recommend"><h4>이런 사람에게 추천</h4><ul>{lis}</ul></div>'


def render_quote_block(quote) -> str:
    if not quote:
        return ""
    if isinstance(quote, str):
        quote = {"text": quote}
    text = quote.get("text", "")
    source = quote.get("source", "")
    label = quote.get("label", "커뮤니티 실제 반응")
    return (
        '<figure class="quote">'
        f'<figcaption class="quote__label">{esc(label)}</figcaption>'
        f'<blockquote>{inline(str(text))}</blockquote>'
        + (f'<cite class="quote__src">{esc(source)}</cite>' if source else "")
        + "</figure>"
    )


def render_product_media(block: dict, ctx: dict, name: str, url: str) -> str:
    """제품 카드 맨 위의 큰 사진. 사진을 누르면 해당 제품 쿠팡 직통 링크로 이동합니다."""
    rel = ctx["rel"]
    if block.get("image"):
        inner = (
            f'<img class="product__img" src="{img_src(str(block["image"]), rel)}" '
            f'alt="{esc(name)}" loading="lazy" decoding="async">'
        )
    else:
        # 사진이 없으면 이모지로 같은 자리를 채웁니다(링크는 그대로 동작).
        inner = (
            f'<div class="product__emoji" aria-hidden="true">'
            f'{esc(block.get("emoji") or ctx["post"]["emoji"])}</div>'
        )
    if url:
        hint = '<span class="product__media-hint" aria-hidden="true">쿠팡에서 보기 <span>↗</span></span>'
        return (
            f'<a class="product__media" href="{url_attr(url, rel)}" target="_blank" '
            'rel="sponsored noopener noreferrer" '
            f'aria-label="{esc(name)} — 쿠팡 상품 페이지로 이동(새 창)">'
            f'{inner}{hint}</a>'
        )
    return f'<div class="product__media product__media--static">{inner}</div>'


def render_product(block: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    name = str(block.get("name") or "제품")
    rank = block.get("rank")
    badge = str(block.get("badge") or "")
    cta = block.get("cta") or {}
    url = cta.get("url") or block.get("url") or ""
    label = cta.get("label") or "🔥 지금 쿠팡 실시간 할인가·후기 보기"
    if url and "REPLACE_ME" in url:
        warn(f"{ctx['post']['_file']}: '{name}' CTA 주소가 아직 자리표시자입니다")

    parts: list[str] = ['<section class="product">']

    # 1) 큰 제품 사진 — 사진 자체가 쿠팡 직통 링크입니다.
    parts.append(render_product_media(block, ctx, name, url))

    head = ['<div class="product__titles">']
    if rank or badge:
        label = badge or f"TOP {rank}"
        head.append(f'<span class="product__rank">{esc(label)}</span>')
    head.append(f'<h3 class="product__name">{inline(name)}</h3>')
    meta_bits = []
    if block.get("brand"):
        meta_bits.append(esc(block["brand"]))
    if block.get("price"):
        meta_bits.append(f'<span class="product__price">{esc(block["price"])}</span>')
    if meta_bits:
        head.append('<p class="product__meta">' + " · ".join(meta_bits) + "</p>")
    head.append("</div>")
    parts.extend(head)

    if block.get("tagline"):
        parts.append(f'<p class="product__tagline">{inline(str(block["tagline"]))}</p>')
    if block.get("desc"):
        parts.append(f'<p>{inline(str(block["desc"]))}</p>')
    parts.append(render_specs(block.get("specs")))
    parts.append(render_proscons_lists(block.get("pros"), block.get("cons")))
    parts.append(render_recommend(block.get("recommend")))
    parts.append(render_quote_block(block.get("quote")))

    parts.append('<div class="product__cta">' + cta_button(url, label, rel) + "</div>")
    if cta.get("note"):
        parts.append(f'<p class="cta__note">{esc(cta["note"])}</p>')
    else:
        parts.append('<p class="cta__note">쿠팡 파트너스 링크 · 새 창에서 열립니다</p>')

    parts.append("</section>")
    return "".join(parts)


def render_reactions(block: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    title = block.get("title") or TOC_DEFAULT_TITLE["reactions"]
    bid = block.get("_id", "")
    out = [f'<section class="reactions" id="{bid}">']
    out.append(f'<h2>{inline(str(title), rel)}</h2>')
    if block.get("intro"):
        out.append(f'<p class="reactions__intro">{inline(str(block["intro"]), rel)}</p>')
    groups = [
        ("positive", "긍정 반응", "pos"),
        ("negative", "부정 반응", "neg"),
        ("neutral", "갈리는 지점", "neu"),
    ]
    cols = []
    for key, label, cls in groups:
        quotes = block.get(key) or []
        if not quotes:
            continue
        lis = []
        for q in quotes:
            if isinstance(q, str):
                q = {"text": q}
            source = q.get("source", "")
            lis.append(
                "<li>"
                f'<p>{inline(str(q.get("text", "")), rel)}</p>'
                + (f'<span class="reaction__src">{esc(source)}</span>' if source else "")
                + "</li>"
            )
        cols.append(
            f'<div class="reaction reaction--{cls}">'
            f'<h3><span class="reaction__dot" aria-hidden="true"></span>{label}'
            f'<span class="reaction__count">{len(quotes)}</span></h3>'
            f'<ul>{"".join(lis)}</ul></div>'
        )
    if cols:
        out.append(f'<div class="reactions__grid" data-cols="{len(cols)}">{"".join(cols)}</div>')
    if block.get("outro"):
        out.append(f'<p class="reactions__outro">{inline(str(block["outro"]), rel)}</p>')
    out.append("</section>")
    return "".join(out)


def render_table(block: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    headers = block.get("headers") or []
    rows = block.get("rows") or []
    if not headers and not rows:
        return ""
    out = ['<div class="tablewrap">', '<table class="table">']
    if block.get("caption"):
        out.append(f"<caption>{esc(block['caption'])}</caption>")
    if headers:
        out.append("<thead><tr>" + "".join(f"<th scope=\"col\">{inline(str(h), rel)}</th>" for h in headers) + "</tr></thead>")
    out.append("<tbody>")
    for row in rows:
        cells = []
        for idx, cell in enumerate(row):
            tag = "th" if idx == 0 and block.get("row_header", True) else "td"
            scope = ' scope="row"' if tag == "th" else ""
            cells.append(f"<{tag}{scope}>{inline(str(cell), rel)}</{tag}>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def render_proscons_table(block: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    items = block.get("items") or []
    if not items:
        return ""
    title = block.get("title") or TOC_DEFAULT_TITLE["proscons"]
    bid = block.get("_id", "")
    out = [f'<section class="proscons" id="{bid}">', f'<h2>{inline(str(title), rel)}</h2>']
    if block.get("intro"):
        out.append(f'<p>{inline(str(block["intro"]), rel)}</p>')
    out.append('<div class="tablewrap"><table class="table table--pc">')
    cols = block.get("columns") or ["제품", "장점", "아쉬운 점"]
    out.append("<thead><tr>" + "".join(f'<th scope="col">{esc(c)}</th>' for c in cols) + "</tr></thead><tbody>")
    for item in items:
        if not isinstance(item, dict):
            continue
        cells = [
            f'<th scope="row">{inline(str(item.get("name", "")))}</th>',
            f'<td class="cell--pro">{inline(str(item.get("pros", "")))}</td>',
            f'<td class="cell--con">{inline(str(item.get("cons", "")))}</td>',
        ]
        if len(cols) > 3:
            cells.append(f'<td>{inline(str(item.get("note", "")))}</td>')
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</tbody></table></div></section>")
    return "".join(out)


def render_targets(block: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    items = block.get("items") or []
    if not items:
        return ""
    title = block.get("title") or "이런 사람에게 추천"
    lis = []
    for item in items:
        if isinstance(item, dict):
            who = inline(str(item.get("who", "")), rel)
            why = item.get("why")
            body = f"<strong>{who}</strong>" + (f"<span>{inline(str(why), rel)}</span>" if why else "")
            lis.append(f"<li>{body}</li>")
        else:
            lis.append(f"<li><strong>{inline(str(item), rel)}</strong></li>")
    return (
        f'<section class="targets"><h2>{esc(title)}</h2>'
        f'<ul class="targets__list">{"".join(lis)}</ul></section>'
    )


def render_quickpick(block: dict, ctx: dict) -> str:
    """상단 30초 요약 + 1픽 바로가기 카드."""
    rel = ctx["rel"]
    title = block.get("title") or "30초 요약 — 결론부터"
    badge = block.get("badge") or "바쁜 사람 30초 요약"
    out = ['<section class="quickpick">']
    out.append(f'<p class="quickpick__badge">{esc(badge)}</p>')
    out.append(f'<h2 class="quickpick__title">{inline(str(title), rel)}</h2>')
    if block.get("intro"):
        out.append(f'<p class="quickpick__intro">{inline(str(block["intro"]), rel)}</p>')
    items = block.get("items") or []
    if items:
        lis = []
        for item in items:
            if isinstance(item, dict):
                lab = item.get("label")
                txt = item.get("text", "")
                lis.append(
                    "<li>"
                    + (f'<strong>{inline(str(lab), rel)}</strong>' if lab else "")
                    + f'<span>{inline(str(txt), rel)}</span></li>'
                )
            else:
                lis.append(f"<li><span>{inline(str(item), rel)}</span></li>")
        out.append(f'<ul class="quickpick__list">{"".join(lis)}</ul>')
    pick = block.get("pick") or {}
    if pick:
        out.append('<div class="quickpick__pick">')
        out.append('<p class="quickpick__picklabel">이 글의 1픽</p>')
        out.append(f'<p class="quickpick__pickname">{inline(str(pick.get("name", "")), rel)}</p>')
        meta = []
        if pick.get("price"):
            meta.append(f'<span class="quickpick__price">{esc(pick["price"])}</span>')
        if pick.get("reason"):
            meta.append(f'<span>{inline(str(pick["reason"]), rel)}</span>')
        if meta:
            out.append('<p class="quickpick__pickmeta">' + " · ".join(meta) + "</p>")
        if pick.get("url"):
            out.append(
                '<div class="quickpick__cta">'
                + cta_button(
                    str(pick["url"]),
                    str(pick.get("label") or "이 제품 가격 보기"),
                    rel,
                )
                + "</div>"
            )
        out.append("</div>")
    if block.get("note"):
        out.append(f'<p class="quickpick__note">{esc(block["note"])}</p>')
    out.append("</section>")
    return "".join(out)


def render_blocks(post: dict, ctx: dict) -> str:
    rel = ctx["rel"]
    out: list[str] = []
    for block in post["blocks"]:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")

        if btype == "p":
            out.append(f'<p>{inline(str(block.get("text", "")), rel)}</p>')
        elif btype == "lead":
            out.append(f'<p class="lead">{inline(str(block.get("text", "")), rel)}</p>')
        elif btype == "h2":
            out.append(f'<h2 id="{block.get("_id", "")}">{inline(str(block.get("text", "")), rel)}</h2>')
        elif btype == "h3":
            out.append(f'<h3 id="{block.get("_id", "")}">{inline(str(block.get("text", "")), rel)}</h3>')
        elif btype == "list":
            tag = "ol" if block.get("ordered") else "ul"
            cls = f' class="{esc(block["class"])}"' if block.get("class") else ""
            lis = "".join(f"<li>{inline(str(i), rel)}</li>" for i in (block.get("items") or []))
            out.append(f"<{tag}{cls}>{lis}</{tag}>")
        elif btype == "image":
            src = img_src(str(block.get("src", "")), rel)
            cap = block.get("caption")
            fig = (
                '<figure class="figure">'
                f'<img src="{esc(src)}" alt="{esc(block.get("alt", ""))}" loading="lazy" decoding="async">'
                + (f"<figcaption>{inline(str(cap), rel)}</figcaption>" if cap else "")
                + "</figure>"
            )
            out.append(fig)
        elif btype == "note":
            tone = block.get("tone") or "tip"
            title = block.get("title") or {"tip": "실전 팁", "warn": "주의", "info": "참고"}.get(tone, "참고")
            out.append(
                f'<aside class="note note--{esc(tone)}">'
                f'<p class="note__title">{esc(title)}</p>'
                f'<p class="note__body">{inline(str(block.get("text", "")), rel)}</p></aside>'
            )
        elif btype == "quote":
            out.append(render_quote_block(block))
        elif btype == "quickpick":
            continue  # 목차 위에서 따로 렌더링합니다(build_post)
        elif btype == "reactions":
            out.append(render_reactions(block, ctx))
        elif btype == "product":
            out.append(render_product(block, ctx))
        elif btype == "table":
            out.append(render_table(block, ctx))
        elif btype == "proscons":
            out.append(render_proscons_table(block, ctx))
        elif btype == "targets":
            out.append(render_targets(block, ctx))
        elif btype == "faq":
            items = block.get("items") or []
            if items:
                title = block.get("title") or TOC_DEFAULT_TITLE["faq"]
                lis = "".join(
                    f'<details class="faq__item"><summary><span>{inline(str(i.get("q", "")), rel)}</span></summary>'
                    f'<div class="faq__a">{inline(str(i.get("a", "")), rel)}</div></details>'
                    for i in items if isinstance(i, dict)
                )
                out.append(f'<section class="faq" id="{block.get("_id", "")}"><h2>{esc(title)}</h2>{lis}</section>')
        elif btype == "summary":
            groups = block.get("groups") or []
            if groups:
                title = block.get("title") or TOC_DEFAULT_TITLE["summary"]
                rows = []
                for group in groups:
                    if not isinstance(group, dict):
                        continue
                    lis = "".join(f"<li>{inline(str(i), rel)}</li>" for i in group.get("items") or [])
                    rows.append(f'<div class="summary__group"><p class="summary__label">{esc(group.get("label", ""))}</p><ul>{lis}</ul></div>')
                out.append(f'<section class="summary" id="{block.get("_id", "")}"><h2>{esc(title)}</h2>{"".join(rows)}</section>')
        elif btype == "cta":
            label = block.get("label") or "⚡ 로켓배송 가격·재고 확인하기"
            text = block.get("text") or ""
            sub = block.get("sub") or "가격은 수시로 바뀌니 링크에서 확인하세요"
            out.append(
                '<section class="ctaband">'
                f'<p class="ctaband__title">{inline(str(block.get("title") or "지금 확인해 보세요"), rel)}</p>'
                + (f'<p class="ctaband__text">{inline(str(text), rel)}</p>' if text else "")
                + cta_button(str(block.get("url", "")), label, rel, style="band")
                + f'<p class="ctaband__sub">{esc(sub)}</p></section>'
            )
        elif btype == "divider":
            out.append('<hr class="hr">')
        elif btype == "html":
            out.append(str(block.get("html", "")))
        else:
            warn(f"{post['_file']}: 알 수 없는 블록 type '{btype}' — 건너뜁니다")
    return "\n".join(out)


# --------------------------------------------------------------------------
# 페이지 뼈대
# --------------------------------------------------------------------------

def logo_html(rel: str, site: dict, big: bool = False) -> str:
    return (
        f'<a class="logo{" logo--big" if big else ""}" href="{home_href(rel)}" aria-label="{esc(site["name"])} 홈">'
        '<span class="logo__mark" aria-hidden="true">DC</span>'
        f'<span class="logo__name">{esc(site["name"])}</span>'
        f'<span class="logo__en">{esc(site["name_en"])}</span></a>'
    )


def header_html(rel: str, site: dict, active: str | None) -> str:
    links = [f'<a class="nav__link{" is-active" if active is None else ""}" href="{home_href(rel)}">전체</a>']
    for cat in site["categories"]:
        cls = "nav__link" + (" is-active" if active == cat["slug"] else "")
        links.append(f'<a class="{cls}" href="{rel}category/{cat["slug"]}/">{esc(cat["name"])}</a>')
    mlinks = "".join(f'<a href="{rel}category/{cat["slug"]}/">{esc(cat["name"])}</a>' for cat in site["categories"])
    search_icon = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
        '<circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/>'
        '<path d="m16.5 16.5 4 4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
    )
    return f"""<header class="site-header">
  <div class="wrap header__inner">
    {logo_html(rel, site)}
    <nav class="nav" aria-label="카테고리">{''.join(links)}</nav>
    <form class="hsearch" role="search" action="{home_href(rel)}" method="get">
      <label class="sr-only" for="q-head">글 검색</label>
      <input id="q-head" type="search" name="q" placeholder="제품·키워드 검색" autocomplete="off">
      <button type="submit" aria-label="검색">{search_icon}</button>
    </form>
    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="mobile-menu" aria-label="메뉴 열기">
      <span></span><span></span><span></span>
    </button>
  </div>
  <div class="mobile-menu" id="mobile-menu">
    <div class="wrap">
      <form class="hsearch hsearch--mobile" role="search" action="{home_href(rel)}" method="get">
        <label class="sr-only" for="q-mobile">글 검색</label>
        <input id="q-mobile" type="search" name="q" placeholder="제품·키워드 검색" autocomplete="off">
        <button type="submit" aria-label="검색">{search_icon}</button>
      </form>
      <nav class="mobile-menu__nav" aria-label="모바일 카테고리">
        <a href="{home_href(rel)}">전체</a>{mlinks}
      </nav>
      <div class="mobile-menu__foot">
        <a href="{rel}about/">소개</a><a href="{rel}privacy/">개인정보처리방침</a>
      </div>
    </div>
  </div>
</header>"""


def footer_html(rel: str, site: dict) -> str:
    cats = "".join(
        f'<li><a href="{rel}category/{c["slug"]}/">{esc(c["name"])}</a></li>' for c in site["categories"]
    )
    contact = site.get("contact_email")
    contact_li = f'<li><a href="mailto:{esc(contact)}">문의</a></li>' if contact else ""
    year = datetime.now(KST).year
    return f"""<footer class="site-footer">
  <div class="wrap footer__grid">
    <div class="footer__brand">
      {logo_html(rel, site)}
      <p class="footer__desc">{esc(site.get("description", ""))}</p>
    </div>
    <nav class="footer__col" aria-label="카테고리">
      <h2>카테고리</h2>
      <ul>{cats}</ul>
    </nav>
    <nav class="footer__col" aria-label="사이트">
      <h2>사이트</h2>
      <ul>
        <li><a href="{rel}about/">소개</a></li>
        <li><a href="{rel}privacy/">개인정보처리방침</a></li>
        {contact_li}
        <li><a href="{rel}feed.xml">RSS</a></li>
      </ul>
    </nav>
  </div>
  <div class="wrap footer__bottom">
    <p class="footer__disclosure">{esc(site["partner"]["disclosure"])}</p>
    <p class="footer__copy">© {year} {esc(site["name"])} ({esc(site["name_en"])}). 커뮤니티에 공개된 글과 댓글을 읽고 정리한 구매 가이드입니다.</p>
  </div>
</footer>"""


def page_html(
    site: dict,
    *,
    out_path: str,
    title: str,
    description: str,
    body: str,
    canonical_path: str,
    og_type: str = "website",
    og_image: str | None = None,
    jsonld: list[dict] | None = None,
    active: str | None = None,
    noindex: bool = False,
    extra_head: str = "",
    body_class: str = "",
    root: str | None = None,
    head_prefix: str = "",
) -> str:
    # root 를 주면 사이트 루트 기준 절대 경로('/Dcpick/...')로 링크를 만든다.
    # 404.html 처럼 임의의 하위 주소에서 그대로 렌더되는 페이지는 이 방식이어야 에셋이 깨지지 않는다.
    rel = root if root is not None else rel_prefix(out_path)
    canonical = site_url(site["base_url"], canonical_path)
    head = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(title)}</title>",
        f'<meta name="description" content="{esc(description)}">',
        '<meta name="robots" content="' + ("noindex,follow" if noindex else "index,follow,max-image-preview:large,max-snippet:-1") + '">',
        f'<link rel="canonical" href="{esc(canonical)}">',
        f'<meta property="og:type" content="{esc(og_type)}">',
        f'<meta property="og:site_name" content="{esc(site["name"])}">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:url" content="{esc(canonical)}">',
        f'<meta property="og:locale" content="{esc(site["locale"])}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="theme-color" content="#1f2a63">',
        f'<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">',
        f'<link rel="stylesheet" href="{rel}assets/style.css">',
        '<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>',
        '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">',
    ]
    if og_image:
        head.append(f'<meta property="og:image" content="{esc(og_image)}">')
    if site.get("naver_site_verification"):
        head.append(f'<meta name="naver-site-verification" content="{esc(site["naver_site_verification"])}">')
    if site.get("google_site_verification"):
        head.append(f'<meta name="google-site-verification" content="{esc(site["google_site_verification"])}">')
    if site.get("adsense_client"):
        head.append(
            f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc(site["adsense_client"])}" crossorigin="anonymous"></script>'
        )
    for obj in jsonld or []:
        head.append('<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False) + "</script>")
    head.append(extra_head)
    if head_prefix:
        head.insert(0, head_prefix)

    return f"""<!doctype html>
<html lang="{esc(site["lang"])}">
<head>
{chr(10).join('  ' + line for line in head)}
</head>
<body class="{body_class}">
<a class="skip-link" href="#main">본문으로 건너뛰기</a>
{header_html(rel, site, active)}
<main id="main">
{body}
</main>
{footer_html(rel, site)}
<script src="{rel}assets/app.js" defer></script>
</body>
</html>
"""


def org_jsonld(site: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": site["name"],
        "alternateName": site["name_en"],
        "url": site["base_url"],
        "description": site.get("description", ""),
    }


def website_jsonld(site: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site["name"],
        "alternateName": site["name_en"],
        "url": site["base_url"],
        "inLanguage": "ko-KR",
        "potentialAction": {
            "@type": "SearchAction",
            "target": site_url(site["base_url"], "?q={search_term_string}"),
            "query-input": "required name=search_term_string",
        },
    }


# --------------------------------------------------------------------------
# 카드 · 목록
# --------------------------------------------------------------------------

def post_card(post: dict, rel: str) -> str:
    cat = post["_cat"]
    thumb = (
        f'<img class="card__img" src="{img_src(str(post["thumbnail"]), rel)}" alt="" loading="lazy" decoding="async">'
        if post.get("thumbnail")
        else f'<span class="card__emoji" aria-hidden="true">{esc(post["emoji"])}</span>'
    )
    search_blob = " ".join(
        [post["title"], post["summary"], cat["name"], " ".join(post["keywords"]), " ".join(post["tags"])]
    )
    thumb_attr = str(post["thumbnail"]) if post.get("thumbnail") else ""
    thumb_url = esc(img_src(thumb_attr, rel)) if thumb_attr else ""
    return f"""<a class="card" href="{rel}posts/{post["slug"]}/" data-cat="{esc(post["category"])}" data-search="{esc(search_blob)}" data-title="{esc(post["title"])}" data-summary="{esc(post["summary"])}" data-cat-name="{esc(cat["name"])}" data-emoji="{esc(post["emoji"])}" data-thumb="{thumb_url}">
  <span class="card__thumb card__thumb--{esc(post["category"])}">{thumb}</span>
  <span class="card__body">
    <span class="pill pill--{esc(post["category"])}">{esc(cat["name"])}</span>
    <span class="card__title">{esc(post["title"])}</span>
    <span class="card__summary">{esc(post["summary"])}</span>
    <span class="card__meta"><time datetime="{esc(post["date"])}">{fmt_date(post["date"])}</time></span>
  </span>
</a>"""


def category_chips(site: dict, rel: str, with_all: bool = True) -> str:
    chips = []
    if with_all:
        chips.append(
            '<a class="chip" href="' + home_href(rel) + '"><span class="chip__icon" aria-hidden="true">🧭</span>'
            '<span class="chip__label">전체보기</span></a>'
        )
    for cat in site["categories"]:
        chips.append(
            f'<a class="chip" href="{rel}category/{cat["slug"]}/">'
            f'<span class="chip__icon chip__icon--{esc(cat["slug"])}" aria-hidden="true">{esc(cat["emoji"])}</span>'
            f'<span class="chip__label">{esc(cat["name"])}</span></a>'
        )
    return f'<div class="chips">{"".join(chips)}</div>'


# --------------------------------------------------------------------------
# 페이지 생성
# --------------------------------------------------------------------------

def find_post(posts: list[dict], slug: str) -> dict | None:
    return next((p for p in posts if p["slug"] == slug), None)


def related_posts(post: dict, posts: list[dict], limit: int = 3) -> list[dict]:
    others = [p for p in posts if p["slug"] != post["slug"]]
    same = [p for p in others if p["category"] == post["category"]]
    rest = [p for p in others if p["category"] != post["category"]]
    return (same + rest)[:limit]


def build_home(site: dict, posts: list[dict]) -> str:
    out_path = "index.html"
    rel = rel_prefix(out_path)
    hero = site.get("hero") or {}
    badge = hero.get("badge") or "디시픽 · 커뮤니티 추천템 저장소"
    h1 = hero.get("title_html") or "디시픽 — 커뮤니티<br><em>찐 추천템</em>만 정리했습니다"
    sub = hero.get("subtitle") or site.get("description", "")
    cards = "\n".join(post_card(p, rel) for p in posts)
    total = len(posts)

    if posts:
        pinned = [p for p in posts if p.get("pinned")]
        top = pinned[0] if pinned else posts[0]
        top_block = f"""<a class="feature" href="{rel}posts/{top["slug"]}/">
  <span class="feature__label">이번 주 많이 본 글</span>
  <span class="feature__head">
    <span class="pill pill--{esc(top["category"])}">{esc(top["_cat"]["name"])}</span>
    <span class="feature__title">{esc(top["title"])}</span>
  </span>
  <span class="feature__summary">{esc(top["summary"])}</span>
  <span class="feature__meta">{fmt_date(top["date"])} · {esc(top["_cat"]["name"])}</span>
</a>"""
    else:
        top_block = ""

    how = site.get("how_it_works") or []
    how_html = ""
    if how:
        items = "".join(
            f'<li class="how__item"><span class="how__step">{esc(h.get("step", ""))}</span>'
            f'<strong>{esc(h.get("title", ""))}</strong><p>{esc(h.get("desc", ""))}</p></li>'
            for h in how
        )
        how_html = f"""<section class="section section--soft">
  <div class="wrap">
    <div class="section__head">
      <h2>디시픽이 고르는 기준</h2>
      <p>광고·협찬 글은 걷어내고, 실제 반응 좋은 제품만 남깁니다</p>
    </div>
    <ol class="how">{items}</ol>
  </div>
</section>"""

    body = f"""<div class="hero">
  <div class="wrap hero__inner">
    <p class="hero__badge">{esc(badge)}</p>
    <h1 class="hero__title">{h1}</h1>
    <p class="hero__sub">{esc(sub)}</p>
    <div class="hero__searchwrap">
      <form class="hero__search" role="search" action="{home_href(rel)}" method="get" data-hero-form>
        <label class="sr-only" for="q-hero">글 검색</label>
        <input id="q-hero" type="search" name="q" placeholder="예: 책상 1400, 모니터암, 가습기, 닭가슴살" autocomplete="off" aria-controls="hero-results" aria-expanded="false" data-hero-input>
        <button type="submit" aria-label="검색">검색</button>
      </form>
      <div class="heroresults" id="hero-results" data-hero-results role="region" aria-label="검색 결과" hidden></div>
    </div>
    <p class="hero__hint">지금까지 정리한 글 <strong>{total}</strong>편 · 카테고리 {len(site["categories"])}개</p>
  </div>
</div>

<section class="section">
  <div class="wrap">
    <div class="section__head">
      <h2>카테고리로 골라보기</h2>
      <p>찾는 물건 종류부터 고르면 빠릅니다</p>
    </div>
    {category_chips(site, rel)}
    {top_block}
  </div>
</section>

<section class="section section--list" id="list">
  <div class="wrap">
    <div class="section__head section__head--row">
      <div>
        <h2>새로 올라온 글</h2>
        <p>이번 주 새로 정리한 추천템</p>
      </div>
    </div>
    <div class="filterbar" data-filterbar>
      <div class="filterbar__chips" role="group" aria-label="카테고리 필터">
        <button type="button" class="fchip is-active" data-filter="all">전체 <span class="fchip__n">{total}</span></button>
        {"".join(
            f'<button type="button" class="fchip" data-filter="{esc(c["slug"])}">{esc(c["name"])} '
            f'<span class="fchip__n">{sum(1 for p in posts if p["category"] == c["slug"])}</span></button>'
            for c in site["categories"]
        )}
      </div>
      <p class="filterbar__search">
          <label class="sr-only" for="q-list">목록에서 검색</label>
          <input id="q-list" type="search" placeholder="목록에서 검색" autocomplete="off" data-search-input>
      </p>
    </div>
    <div class="grid" data-list>
      {cards}
    </div>
    <p class="empty" data-empty hidden>조건에 맞는 글이 없습니다. 다른 키워드로 찾아보세요.</p>
    <p class="listcount" data-count>{total}편의 글</p>
  </div>
</section>

{how_html}"""

    jsonld = [website_jsonld(site), org_jsonld(site)]
    if posts:
        jsonld.append(
            {
                "@context": "https://schema.org",
                "@type": "ItemList",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": i + 1,
                        "url": site_url(site["base_url"], f'posts/{p["slug"]}/'),
                        "name": p["title"],
                    }
                    for i, p in enumerate(posts[:10])
                ],
            }
        )
    return page_html(
        site,
        out_path=out_path,
        title=f'{site["name"]} · {site["name_en"]} — {site.get("tagline") or site.get("description", "")}',
        description=site.get("description", ""),
        body=body,
        canonical_path="/",
        jsonld=jsonld,
        active=None,
        body_class="is-home",
    )


def build_post(site: dict, post: dict, posts: list[dict]) -> str:
    slug = post["slug"]
    out_path = f"posts/{slug}/index.html"
    rel = rel_prefix(out_path)
    cat = post["_cat"]
    prepare_toc(post)
    ctx = {"rel": rel, "post": post, "site": site}

    toc_html = ""
    toc_items = pick_toc_items(post)
    if toc_items:
        items = "".join(
            f'<li><a class="toc__link" href="#{t["id"]}">'
            f'<span class="toc__num" aria-hidden="true">{i}</span>'
            f'<span class="toc__label">{esc(t["title"])}</span>'
            f'<span class="toc__arrow" aria-hidden="true">→</span>'
            f'</a></li>'
            for i, t in enumerate(toc_items, 1)
        )
        toc_html = f"""<nav class="toc" aria-label="목차">
  <p class="toc__title">목차</p>
  <p class="toc__hint">원하는 항목을 누르면 해당 구간으로 바로 이동합니다</p>
  <ol class="toc__list">{items}</ol>
</nav>"""

    content = render_blocks(post, ctx)

    # 상단 30초 요약·1픽 카드는 목차보다 위에 둔다
    quickpick_html = ""
    for block in post["blocks"]:
        if isinstance(block, dict) and block.get("type") == "quickpick":
            quickpick_html = render_quickpick(block, ctx)
            break

    disclosure = esc(site["partner"]["disclosure"])

    tags_html = ""
    if post["tags"]:
        tags_html = '<ul class="tags">' + "".join(f"<li>#{esc(t)}</li>" for t in post["tags"]) + "</ul>"

    related = related_posts(post, posts)
    related_html = ""
    if related:
        cards = "".join(post_card(p, rel) for p in related)
        related_html = f"""<section class="related">
  <h2>같이 보면 좋은 글</h2>
  <div class="grid grid--related">{cards}</div>
</section>"""

    updated_html = ""
    if post["updated"] != post["date"]:
        updated_html = f'<span class="dot" aria-hidden="true">·</span><span>수정 {fmt_date(post["updated"])}</span>'

    body = f"""<div class="post-wrap">
  <nav class="breadcrumb" aria-label="위치">
    <a href="{home_href(rel)}">홈</a>
    <span aria-hidden="true">›</span>
    <a href="{rel}category/{cat["slug"]}/">{esc(cat["name"])}</a>
    <span aria-hidden="true">›</span>
    <span class="breadcrumb__current">{esc(post["title"])}</span>
  </nav>

  <article class="post">
    <p class="post__disclosure post__disclosure--top">{disclosure}</p>
    <header class="post__head">
      <a class="pill pill--{esc(post["category"])}" href="{rel}category/{cat["slug"]}/">{esc(cat["name"])}</a>
      <h1 class="post__title">{esc(post["title"])}</h1>
      <div class="post__meta">
        <time datetime="{esc(post["date"])}">{fmt_date_long(post["date"])}</time>{updated_html}
      </div>
      {('<p class="demo-note"><strong>샘플 글</strong> — 제품·문구는 형식 예시입니다. 실제 발행 전에 확인한 정보로 바꿔 주세요.</p>' if post.get("demo") else '')}
    </header>

    {quickpick_html}
    {toc_html}

    <div class="post__body">
      {content}
    </div>

    {tags_html}

    <div class="post__footer">
      <p class="post__disclosure">{disclosure}</p>
      <p class="post__notice">가격·재고·옵션은 판매처 사정에 따라 달라질 수 있습니다. 구매 전 상품 페이지에서 확인해 주세요.</p>
    </div>
  </article>

  {related_html}
</div>"""

    jsonld = [
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": post["title"],
            "description": post["description"],
            "inLanguage": "ko-KR",
            "datePublished": post["date"],
            "dateModified": post["updated"],
            "author": {"@type": "Organization", "name": site.get("author_name") or site["name"]},
            "publisher": {"@type": "Organization", "name": site["name"], "url": site["base_url"]},
            "mainEntityOfPage": site_url(site["base_url"], f"posts/{slug}/"),
            "keywords": ", ".join(post["keywords"] + post["tags"]),
            "articleSection": cat["name"],
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "홈", "item": site_url(site["base_url"], "/")},
                {"@type": "ListItem", "position": 2, "name": cat["name"], "item": site_url(site["base_url"], f'category/{cat["slug"]}/')},
                {"@type": "ListItem", "position": 3, "name": post["title"], "item": site_url(site["base_url"], f"posts/{slug}/")},
            ],
        },
    ]
    if post.get("thumbnail"):
        jsonld[0]["image"] = site_url(site["base_url"], str(post["thumbnail"]))
    for block in post["blocks"]:
        if isinstance(block, dict) and block.get("type") == "faq" and block.get("items"):
            jsonld.append(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": i.get("q", ""),
                            "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"\*\*|\*", "", str(i.get("a", "")))},
                        }
                        for i in block["items"]
                        if isinstance(i, dict)
                    ],
                }
            )

    og_image = site_url(site["base_url"], str(post["thumbnail"])) if post.get("thumbnail") else None
    return page_html(
        site,
        out_path=out_path,
        title=f'{post["title"]} · {site["name"]}',
        description=post["description"],
        body=body,
        canonical_path=f"posts/{slug}/",
        og_type="article",
        og_image=og_image,
        jsonld=jsonld,
        active=post["category"],
        body_class="is-post",
    )


def build_category(site: dict, cat: dict, cat_posts: list[dict], posts: list[dict]) -> str:
    out_path = f'category/{cat["slug"]}/index.html'
    rel = rel_prefix(out_path)
    cards = "\n".join(post_card(p, rel) for p in cat_posts)
    empty = '<p class="empty">아직 이 카테고리에는 글이 없습니다. 곧 정리해 올릴게요.</p>' if not cat_posts else ""
    body = f"""<div class="post-wrap">
  <nav class="breadcrumb" aria-label="위치">
    <a href="{home_href(rel)}">홈</a>
    <span aria-hidden="true">›</span>
    <span class="breadcrumb__current">{esc(cat["name"])}</span>
  </nav>
  <header class="cathead">
    <span class="cathead__icon cathead__icon--{esc(cat["slug"])}" aria-hidden="true">{esc(cat["emoji"])}</span>
    <div>
      <h1>{esc(cat["name"])}</h1>
      <p>{esc(cat["desc"])}</p>
      <p class="cathead__count">글 {len(cat_posts)}편</p>
    </div>
  </header>
  <div class="grid">{cards}</div>
  {empty}
</div>
{'' if not posts else ''}"""
    return page_html(
        site,
        out_path=out_path,
        title=f'{cat["name"]} 글 모음 · {site["name"]}',
        description=cat["desc"] or f'{site["name"]}의 {cat["name"]} 카테고리 글 모음',
        body=body,
        canonical_path=f'category/{cat["slug"]}/',
        active=cat["slug"],
        body_class="is-category",
    )


def build_static_page(site: dict, page_key: str, title: str, blocks: list[dict]) -> str:
    out_path = f"{page_key}/index.html"
    rel = rel_prefix(out_path)
    post_stub = {"emoji": "🛍️", "_file": f"{page_key}", "blocks": blocks}
    ctx = {"rel": rel, "post": post_stub, "site": site}
    content = render_blocks(post_stub, ctx)
    body = f"""<div class="post-wrap">
  <nav class="breadcrumb" aria-label="위치">
    <a href="{home_href(rel)}">홈</a><span aria-hidden="true">›</span><span class="breadcrumb__current">{esc(title)}</span>
  </nav>
  <article class="post post--page">
    <header class="post__head"><h1 class="post__title">{esc(title)}</h1></header>
    <div class="post__body">{content}</div>
  </article>
</div>"""
    return page_html(
        site,
        out_path=out_path,
        title=f'{title} · {site["name"]}',
        description=f'{site["name"]}({site["name_en"]}) {title}',
        body=body,
        canonical_path=f"{page_key}/",
        body_class="is-page",
    )


def build_404(site: dict) -> str:
    rel = abs_root(site)
    body = f"""<div class="post-wrap">
  <div class="notfound">
    <p class="notfound__code">404</p>
    <h1>페이지를 찾지 못했습니다</h1>
    <p>주소가 바뀌었거나 글이 내려갔을 수 있습니다.</p>
    <a class="cta cta--band" href="{home_href(rel)}"><span class="cta__label">홈으로 가기</span><span class="cta__arrow" aria-hidden="true">→</span></a>
  </div>
</div>"""
    return page_html(
        site,
        out_path="404.html",
        title=f'페이지를 찾을 수 없습니다 · {site["name"]}',
        description="요청하신 페이지를 찾지 못했습니다.",
        body=body,
        canonical_path="404.html",
        noindex=True,
        root=rel,
        head_prefix=build_404_redirect(site),
    )


def build_404_redirect(site: dict) -> str:
    """소문자로 잘못 들어온 주소(예: /dcpick/posts/...)를 정식 대소문자(/Dcpick/...)로 돌려보내는 작은 스크립트.

    GitHub Pages 경로는 대소문자를 가리기 때문에 /dcpick/... 은 404 로 떨어지고 이 페이지가 뜬다.
    정식 주소(BASE)로 시작하는 경우는 건드리지 않으므로 리다이렉트가 반복되지 않는다.
    """
    base = base_path(site)
    if not base:
        return ""
    return (
        "<script>\n"
        "/* 소문자로 잘못 들어온 주소를 정식 주소로 되돌립니다 */\n"
        "(function () {\n"
        f"  var BASE = {json.dumps(base, ensure_ascii=False)};\n"
        "  var path = location.pathname;\n"
        "  var low = BASE.toLowerCase();\n"
        "  var head = path.slice(0, low.length);\n"
        "  if (head !== BASE && head.toLowerCase() === low &&\n"
        "      (path.length === low.length || path.charAt(low.length) === \"/\")) {\n"
        "    location.replace(BASE + path.slice(low.length) + location.search + location.hash);\n"
        "  }\n"
        "})();\n"
        "</script>"
    )


def build_sitemap(site: dict, posts: list[dict]) -> str:
    base = site["base_url"].rstrip("/")
    today = date.today().isoformat()
    entries: list[tuple[str, str, str]] = [("/", today, "1.0")]
    for cat in site["categories"]:
        cat_posts = [p for p in posts if p["category"] == cat["slug"]]
        last = max((p["updated"] for p in cat_posts), default=today)
        entries.append((f'category/{cat["slug"]}/', last, "0.7"))
    for p in posts:
        entries.append((f'posts/{p["slug"]}/', p["updated"], "0.9"))
    for key in ("about", "privacy"):
        entries.append((f"{key}/", today, "0.3"))
    rows = "\n".join(
        f"  <url><loc>{esc(site_url(base, path))}</loc><lastmod>{modified}</lastmod>"
        f"<changefreq>{'daily' if path == '/' else 'weekly'}</changefreq><priority>{prio}</priority></url>"
        for path, modified, prio in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{rows}\n</urlset>\n"
    )


def build_robots(site: dict) -> str:
    base = site["base_url"].rstrip("/")
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /assets/images/private/\n"
        "\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


def build_feed(site: dict, posts: list[dict]) -> str:
    base = site["base_url"].rstrip("/")
    now = datetime.now(KST)
    items = []
    for p in posts[:20]:
        try:
            dt = datetime.fromisoformat(p["date"]).replace(tzinfo=KST)
        except ValueError:
            dt = now
        items.append(
            "    <item>\n"
            f"      <title>{esc(p['title'])}</title>\n"
            f"      <link>{esc(site_url(base, f'posts/{p['slug']}/'))}</link>\n"
            f"      <guid isPermaLink=\"true\">{esc(site_url(base, f'posts/{p['slug']}/'))}</guid>\n"
            f"      <pubDate>{format_datetime(dt)}</pubDate>\n"
            f"      <category>{esc(p['_cat']['name'])}</category>\n"
            f"      <description>{esc(p['summary'])}</description>\n"
            "    </item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{esc(site['name'])} · {esc(site['name_en'])}</title>\n"
        f"    <link>{esc(base)}/</link>\n"
        f"    <description>{esc(site.get('description', ''))}</description>\n"
        f"    <language>ko</language>\n"
        f"    <lastBuildDate>{format_datetime(now)}</lastBuildDate>\n"
        f"    <atom:link href=\"{esc(base)}/feed.xml\" rel=\"self\" type=\"application/rss+xml\"/>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def build_headers() -> str:
    return (
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n"
        "  X-Frame-Options: SAMEORIGIN\n"
        "\n"
        "/assets/*\n"
        "  Cache-Control: public, max-age=86400\n"
        "\n"
        "/*.html\n"
        "  Cache-Control: public, max-age=0, must-revalidate\n"
    )


# --------------------------------------------------------------------------
# 검증 (내부 링크 · 이미지 경로)
# --------------------------------------------------------------------------

HREF_RE = re.compile(r'(?:href|src)="([^"]+)"')


def verify_output(out_dir: Path, base: str = "") -> list[str]:
    problems: list[str] = []
    for html_file in out_dir.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8")
        base_dir = html_file.parent
        for target in HREF_RE.findall(text):
            if re.match(r"^(https?:|mailto:|tel:|#|data:)", target):
                continue
            clean = target.split("#", 1)[0].split("?", 1)[0]
            if not clean:
                continue
            if clean.startswith("/"):
                # 사이트 루트 기준 절대 경로는 배포 경로(base)를 떼고 출력 폴더에서 찾는다.
                if not base or not (clean == base or clean.startswith(base + "/")):
                    continue  # 이 사이트 밖의 루트 경로
                clean = clean[len(base):] or "/"
            resolved = (base_dir / clean.lstrip("/")).resolve()
            if clean.endswith("/"):
                resolved = resolved / "index.html"
            if not resolved.exists():
                problems.append(f"{html_file.relative_to(out_dir)} → {target}")
    return problems


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="디시픽 정적 사이트 빌더")
    parser.add_argument("--clean", action="store_true", help="출력 폴더를 지우고 새로 빌드")
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"출력 폴더 (기본: {DEFAULT_OUT})")
    parser.add_argument("--quiet", action="store_true", help="진행 메시지 숨기기")
    args = parser.parse_args()

    global DIST_DIR
    DIST_DIR = (ROOT / args.out).resolve()

    site = load_site()
    posts = load_posts(site)
    for post in posts:
        prepare_toc(post)

    if args.clean and DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    if ASSETS_DIR.exists():
        shutil.copytree(ASSETS_DIR, DIST_DIR / "assets", dirs_exist_ok=True)
    else:
        warn("assets/ 폴더가 없습니다 — 스타일이 빠집니다")

    def write(rel_path: str, text: str) -> None:
        path = DIST_DIR / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if not args.quiet:
            print(f"  + {rel_path}")

    write("index.html", build_home(site, posts))

    for post in posts:
        write(f'posts/{post["slug"]}/index.html', build_post(site, post, posts))

    for cat in site["categories"]:
        cat_posts = [p for p in posts if p["category"] == cat["slug"]]
        write(f'category/{cat["slug"]}/index.html', build_category(site, cat, cat_posts, posts))

    pages = site.get("pages") or {}
    about_blocks = pages.get("about") or [
        {"type": "p", "text": f'{site["name"]}({site["name_en"]})는 커뮤니티에 공개된 글과 댓글을 읽고, 살 만한 물건만 골라 정리하는 구매 가이드입니다.'},
        {"type": "p", "text": "이 사이트의 글에는 쿠팡 파트너스 제휴 링크가 포함되어 있으며, 링크를 통해 구매가 이루어지면 일정액의 수수료를 받습니다. 수수료가 어떤 제품을 고르는지에 영향을 주지 않습니다."},
    ]
    privacy_blocks = pages.get("privacy") or [
        {"type": "p", "text": f'{site["name"]}는 이용자의 개인정보를 소중히 다룹니다. 이 페이지는 사이트가 어떤 정보를 다루는지 정리한 것입니다.'},
        {"type": "h2", "text": "수집하는 정보"},
        {"type": "list", "items": ["회원가입 없이 이용할 수 있으며, 이름·전화번호 같은 개인정보를 직접 받지 않습니다.", "접속 기록, 브라우저 정보, 방문 페이지 같은 통계 정보가 호스팅·분석 도구를 통해 자동으로 남을 수 있습니다."]},
        {"type": "h2", "text": "쿠키와 제휴 링크"},
        {"type": "list", "items": ["쿠팡 파트너스 등 제휴 링크를 통해 이동하면 제휴사가 쿠키를 저장해 구매 실적을 확인합니다.", "브라우저 설정에서 쿠키 저장을 거부할 수 있으며, 이 경우 일부 기능이 제한될 수 있습니다."]},
        {"type": "h2", "text": "제3자 제공"},
        {"type": "p", "text": "사이트는 개인정보를 판매하거나 임의로 제3자에게 제공하지 않습니다. 제휴 링크를 통한 구매 정보는 해당 제휴사의 정책을 따릅니다."},
        {"type": "h2", "text": "문의"},
        {"type": "p", "text": "개인정보 관련 문의는 사이트 하단의 문의처로 연락해 주세요."},
    ]
    write("about/index.html", build_static_page(site, "about", "디시픽 소개", about_blocks))
    write("privacy/index.html", build_static_page(site, "privacy", "개인정보처리방침", privacy_blocks))

    write("404.html", build_404(site))
    write("sitemap.xml", build_sitemap(site, posts))
    write("robots.txt", build_robots(site))
    write("feed.xml", build_feed(site, posts))
    write("_headers", build_headers())
    write(".nojekyll", "")

    problems = verify_output(DIST_DIR, base_path(site))
    print()
    if problems:
        print(f"깨진 내부 링크 {len(problems)}건:", file=sys.stderr)
        for problem in problems:
            print("  - " + problem, file=sys.stderr)
    if warnings:
        print(f"경고 {len(warnings)}건 (위 목록 참고)", file=sys.stderr)

    print(f'빌드 완료: {DIST_DIR} · 글 {len(posts)}편 · 카테고리 {len(site["categories"])}개')
    print(f"미리보기:  python3 -m http.server 8000 -d {args.out}  →  http://localhost:8000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
