# 디시픽 (dcpick)

커뮤니티 여론 요약 + 쿠팡 파트너스 리뷰 사이트의 **정적 템플릿**입니다.
표준 라이브러리만 쓰는 `build.py` 하나로 `docs/` 폴더에 완성된 HTML을 만듭니다.
GitHub Pages나 Cloudflare Pages에 그대로 올리면 끝이고, 고정비는 0원입니다.

---

## 1. 폴더 구조

```
dcpick-site/
├── build.py                # 빌더 (python3 build.py)
├── content/
│   ├── site.json           # 사이트 이름·카테고리·소개 문구·제휴 문구
│   └── posts/              # ★ 글 1개 = JSON 파일 1개
│       ├── cordless-vacuum-top5.json
│       ├── bluetooth-earbuds-under-5.json
│       ├── short-padding-men.json
│       └── cheap-home-items-worth-it.json
├── assets/
│   ├── style.css           # 디자인 (흰 배경 · 옅은 회색 · 다크네이비)
│   ├── app.js              # 모바일 메뉴 · 목록 검색/필터 · 목차 하이라이트
│   ├── favicon.svg
│   └── images/             # 글 썸네일·제품 이미지 (직접 넣는 폴더)
└── docs/                   # ★ 빌드 결과 = 배포 폴더 (직접 고치지 마세요)
    ├── index.html
    ├── posts/<slug>/index.html
    ├── category/<slug>/index.html
    ├── about/ · privacy/ · 404.html
    ├── sitemap.xml · robots.txt · feed.xml · _headers
    └── assets/
```

## 2. 빌드 · 미리보기

```bash
python3 build.py            # docs/ 새로 생성
python3 build.py --clean    # docs/ 지우고 새로 생성
python3 build.py --out dist # 다른 폴더에 만들기
python3 -m http.server 8000 -d docs   # http://localhost:8000 에서 미리보기
```

빌드가 끝나면 이런 것들을 검사해서 알려 줍니다.

- 깨진 내부 링크 (`href`/`src` 가 실제 파일로 이어지는지)
- 없는 카테고리를 쓴 글, slug 중복, 날짜 형식 오류
- 아직 `REPLACE_ME` 로 남아 있는 쿠팡 링크
- `_demo: true` 로 표시된 샘플 글

## 3. 새 글 추가하는 법 (여기가 핵심)

1. `content/posts/` 에 JSON 파일을 하나 만듭니다. 파일 이름은 자유지만 `slug.json` 을 권장합니다.
2. `slug` 가 곧 주소가 됩니다 → `https://.../posts/<slug>/`
3. `python3 build.py` 한 번 실행 → 메인 목록, 카테고리 페이지, 상세 페이지, sitemap, RSS가 **자동으로** 갱신됩니다.

```json
{
  "slug": "air-fryer-3man",
  "title": "2026년 최신 디시 요리갤 추천 “3인용 에어프라이어 TOP 4”",
  "category": "living",
  "date": "2026-12-20",
  "updated": "2026-12-20",
  "summary": "카드와 목록에 나오는 한 줄 요약",
  "description": "검색 결과에 나올 설명 (없으면 summary 를 씁니다)",
  "keywords": ["에어프라이어 추천", "3인용 에어프라이어"],
  "tags": ["에어프라이어", "주방가전"],
  "emoji": "🍟",
  "thumbnail": "assets/images/air-fryer.jpg",
  "blocks": [ ... ]
}
```

- `category` 는 `content/site.json` 의 `categories[].slug` 중 하나여야 합니다 (`tech` · `living` · `beauty` · `value`).
- `thumbnail` 은 없어도 됩니다. 없으면 `emoji` 가 카드 썸네일이 됩니다.
- `pinned: true` 를 넣으면 메인 상단 "이번 주 많이 본 글" 에 고정됩니다.
- `_demo: true` 는 "아직 확인 안 한 샘플" 표시입니다. 실제 발행할 글에는 넣지 마세요.

## 4. `blocks` — 본문 조립 블록

본문은 블록 배열입니다. 필요한 것만 골라 순서대로 넣으면 됩니다.
모든 텍스트에서 `**굵게**`, `*포인트색*`, `[링크](주소)` 를 쓸 수 있습니다.

| type | 쓰임 | 주요 필드 |
|---|---|---|
| `p` | 문단 | `text` |
| `lead` | 도입 문단(크게) | `text` |
| `h2` | 소제목 (**자동으로 목차에 들어감**) | `text` |
| `h3` | 소소제목 | `text` |
| `list` | 목록 | `items`, `ordered` |
| `image` | 이미지 | `src`, `alt`, `caption` |
| `note` | 팁/주의 박스 | `text`, `title`, `tone`(`tip`·`warn`·`info`) |
| `quote` | 인용 | `text`, `source`, `label` |
| `reactions` | **커뮤니티 반응 요약** (긍정/부정/갈리는 지점) | `positive`, `negative`, `neutral`, `intro`, `outro` |
| `product` | **제품 카드 + 쿠팡 CTA** | 아래 참고 |
| `table` | 일반 표 | `headers`, `rows`, `caption` |
| `proscons` | **장단점 비교표** | `items[{name, pros, cons}]`, `title` |
| `targets` | **추천 대상** | `items[{who, why}]`, `title` |
| `faq` | 자주 묻는 질문 (구조화 데이터 자동 생성) | `items[{q, a}]` |
| `summary` | 최종 정리 | `groups[{label, items}]` |
| `cta` | 중간 CTA 배너 | `title`, `text`, `url`, `label` |
| `divider` | 구분선 | — |
| `html` | 직접 HTML (최후의 수단) | `html` |

### `product` 블록

```json
{
  "type": "product",
  "rank": 1,
  "name": "에어픽 A1 라이트 스틱",
  "brand": "에어픽",
  "price": "19만 원대",
  "emoji": "🌬️",
  "image": "assets/images/airpick-a1.jpg",
  "tagline": "한 줄 소개",
  "desc": "본문 설명 문단",
  "specs": [["무게", "1.4kg"], ["사용 시간", "최대 40분"]],
  "pros": ["장점1", "장점2"],
  "cons": ["아쉬운 점1"],
  "recommend": ["이런 사람에게", "저런 사람에게"],
  "quote": { "text": "갤러리 실제 반응", "source": "ㅇㅇ · 자취갤 · 2026.12" },
  "cta": {
    "label": "쿠팡에서 최저가 확인하기",
    "url": "https://link.coupang.com/a/실제파트너링크"
  }
}
```

CTA 버튼은 자동으로 `target="_blank" rel="nofollow sponsored noopener"` 가 붙습니다.
`url` 이 비어 있거나 `REPLACE_ME` 가 들어 있으면 빌드할 때 경고가 나옵니다.

### `reactions` 블록 (사이트의 핵심 섹션)

```json
{
  "type": "reactions",
  "intro": "이 글에서 반복되는 반응만 골랐습니다.",
  "positive": [{ "text": "무게가 진짜 반이었다", "source": "ㅇㅇ · 자취갤 · 2026.11" }],
  "negative": [{ "text": "표기 시간은 최저 출력 기준임", "source": "ㅇㅇ · 자취갤 · 2026.10" }],
  "neutral":  [{ "text": "헤드는 직접 돌려 보는 게 낫다", "source": "ㅇㅇ · 자취갤 · 2026.10" }]
}
```

`neutral` 은 "갈리는 지점" 이라는 이름으로 표시됩니다. 필요 없으면 빼면 됩니다.

## 5. 이미지

`assets/images/` 에 파일을 넣고 `"image": "assets/images/파일명.jpg"` 처럼 적습니다.
빌드할 때 `docs/assets/images/` 로 함께 복사되고, `loading="lazy"` 가 붙습니다.

> `thumbnail` 을 넣으면 그 이미지가 OG(공유 미리보기) 이미지로도 쓰입니다.
> 1200×630 정도가 가장 안전합니다.

## 6. 쿠팡 파트너스 링크

1. 쿠팡 파트너스에서 상품 링크를 만듭니다 (`https://link.coupang.com/a/xxxxx`).
2. 글 JSON 의 `cta.url` 에 붙여 넣습니다.
3. `python3 build.py` → 버튼에 `rel="nofollow sponsored"` 가 자동으로 붙습니다.

공정위 문구(`이 포스팅은 쿠팡 파트너스 활동의 일환으로…`)는 `content/site.json` 의
`partner.disclosure` 를 고치면 글 상단·하단·사이트 푸터에 한 번에 반영됩니다.

## 7. 배포

### GitHub Pages

```bash
git add -A && git commit -m "글 추가" && git push
```

저장소 → Settings → Pages → Source: **Deploy from a branch** → Branch: `main` / **`/docs`** → Save.
`docs/` 에 이미 빌드된 파일이 들어 있으므로 Actions 없이 바로 뜹니다.

### Cloudflare Pages

| 항목 | 값 |
|---|---|
| Framework preset | None |
| Build command | `python3 build.py` |
| Build output directory | `docs` |
| Root directory | (저장소 루트) |

빌드 없이 올리려면 output directory 를 `docs` 로 두고 build command 를 비워도 됩니다.

### 배포 후 한 번만 바꿀 것

`content/site.json` 의 `base_url` 을 실제 주소로 바꾸고 다시 빌드하세요.
이 값이 canonical · OG · sitemap · RSS 주소에 쓰입니다.

```json
"base_url": "https://내아이디.github.io/dcpick"
```

## 8. 검색 노출 (선택)

- `content/site.json` 에 `naver_site_verification` / `google_site_verification` 값을 넣으면
  해당 메타태그가 자동으로 들어갑니다.
- `sitemap.xml`, `robots.txt`, `feed.xml` 은 자동 생성됩니다.
  네이버 서치어드바이저·구글 서치콘솔에 `sitemap.xml` 주소를 제출하면 됩니다.
- `adsense_client` 에 애드센스 승인 후 발급되는 `ca-pub-...` 를 넣으면 스크립트가 삽입됩니다.

## 9. 지금 들어 있는 샘플 글에 대해

`content/posts/` 의 4편은 **형식 예시**입니다.

- 제품명·브랜드는 실제 브랜드가 아닌 **가상의 예시**입니다.
- 커뮤니티 인용도 예시 문장입니다.
- 그래서 각 글에 `_demo: true` 가 붙어 있고, 사이트에도 "샘플 글" 안내가 표시됩니다.
  실제 글을 쓸 때는 `_demo` 를 지우고, 확인한 정보로 내용을 바꾸거나 해당 파일을 삭제하세요.

## 10. 자주 고치는 곳

| 바꾸고 싶은 것 | 파일 |
|---|---|
| 사이트 이름·소개·히어로 문구 | `content/site.json` (`name`, `description`, `hero`) |
| 카테고리 이름·이모지·설명 | `content/site.json` (`categories`) |
| "디시픽은 이렇게 고릅니다" 3단계 | `content/site.json` (`how_it_works`) |
| 소개 / 개인정보처리방침 | `content/site.json` (`pages`) |
| 색·글꼴·여백·버튼 모양 | `assets/style.css` 상단 `:root` 변수 |
| 카드에 나오는 정보 | `build.py` 의 `post_card()` |
| 구조화 데이터(JSON-LD) | `build.py` 의 `build_post()` |
