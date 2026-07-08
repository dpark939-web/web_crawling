# 네이버 지도 검색 결과 DOM 조사 (Step 0)

조사 대상: `https://map.naver.com/p` 에서 "{도시명} 맛집" 검색 후 결과.
조사일: 2026-07-08 (네이버 지도 UI는 자주 바뀌므로 실행 시점에 재검증 권장).

## 1. 검색 진입

- `https://map.naver.com/p` 로 이동.
- 검색창 selector: `input.input_search` — 페이지에 **동일 selector로 2개 요소**가 존재하므로
  반드시 `.first`로 지정해서 사용해야 함 (strict mode violation 주의).
- `.fill(query)` 후 `.press("Enter")`.
- 직접 URL(`https://map.naver.com/p/search/{query}`)로 바로 진입하면 자동화 탐지로 보이는
  "검색 결과가 없습니다" 빈 결과가 반환되는 케이스를 확인함 → **반드시 검색창 입력 플로우를 사용**.

## 2. 결과 iframe

- 결과는 `name="searchIframe"` iframe 안에 렌더링됨: `page.frame(name="searchIframe")`.
- iframe 내부 URL 예: `https://pcmap.place.naver.com/restaurant/list?query=...&display=70&...`

## 3. 리스트 컨테이너 / 무한스크롤

- 스크롤 컨테이너: `#_pcmap_list_scroll_container` (해시되지 않은 안정적인 id — CSS 클래스는
  전부 난독화(`UEzoS`, `CHC5F` 등)되어 배포마다 바뀌므로 사용하지 말 것).
- 개별 항목: `#_pcmap_list_scroll_container > ul > li`.
- 무한스크롤 트리거: `el.scrollTo(0, el.scrollHeight)` 를 컨테이너에 실행 → 로딩 대기(약 1~1.5초)
  → li 개수 확인을 반복.
- 로딩 완료 판단: li 개수가 **연속 2회** 변화 없으면 종료. 안전장치로 최대 스크롤 횟수(예: 40회) 상한.
- 실측: 초기 10개 → 스크롤 1회 후 57개로 증가 → 이후 변화 없음(해당 쿼리 기준, 지역/쿼리에 따라 다름).

## 4. 상세 데이터 추출 방식 (중요 — DOM 텍스트 파싱 대신 채택)

개별 `<li>`의 텍스트는 CSS 클래스가 전부 난독화되어 있어 하드코딩 selector가 매우 쉽게 깨짐.
대신 iframe 페이지에 인라인 스크립트로 삽입되는 **Apollo GraphQL 캐시**
(`window.__APOLLO_STATE__`)에 리스트의 모든 데이터가 구조화된 JSON으로 이미 들어있음을 확인함.
이 방식은 DOM 클래스명 변경에 영향을 받지 않아 훨씬 안정적이므로 채택.

- 조회 방법: `frame.evaluate("() => window.__APOLLO_STATE__")`
- `__typename == "PlaceListBusinessesItem"` 인 엔트리가 검색 결과 각 가게에 해당.
- 스크롤로 새 항목이 로드될 때마다 이 캐시에 항목이 계속 누적되므로, 스크롤 종료 후 한 번만
  읽으면 로드된 전체 목록을 얻을 수 있음 (상세페이지 개별 방문 불필요 → 차단 위험 대폭 감소).

### 필드 매핑

| 수집 항목 | Apollo 필드 | 비고 |
|---|---|---|
| 가게명 | `name` | |
| 카테고리 | `category` | 예: "이자카야", "일식,초밥뷔페" |
| 별점 | `visitorReviewScore` | **문자열이며 null인 경우가 많음**(실측: 70건 중 60건 null). 없으면 None 처리 |
| 방문자 리뷰 수 | `visitorReviewCount` | 문자열, 쉼표 포함 가능(예: "2,597") → 정수 변환 필요 |
| 블로그 리뷰 수 | `blogCafeReviewCount` | 문자열, 쉼표 포함 가능 |
| 주소(도로명) | `roadAddress` | |
| 주소(지번, 보조) | `address` | roadAddress 없을 때 fallback |
| 전체주소(시/도 포함) | `fullAddress` | 동네/구 파싱에 사용 (Step 5) |
| 영업상태 | `newBusinessHours.status` | 예: "영업 중". 필드 자체가 null일 수 있음 |
| 상세페이지 URL | `id` 로 구성 | `https://pcmap.place.naver.com/restaurant/{id}/home` |
| 업종 대분류 | `businessCategory` | 코드성 문자열(예: "bar"), 참고용 |

### 별점/리뷰수가 없는 업체

- DOM에서 별도 "표시 없음" 마크업이 있는 게 아니라, Apollo 데이터에서 해당 필드가 JSON `null`
  로 내려옴. 파싱 시 `None`/빈 문자열/`"0"`을 모두 결측으로 간주해 `None` 처리하고 로그에 남길 것.

## 5. 안티봇 관련 관찰

- 헤드리스+직접 URL 진입 조합에서 빈 결과가 나온 사례가 있었음 → 실제 브라우저처럼
  홈에서 검색창을 사용하는 플로우 사용, `headless=False` 기본값 유지(스펙 요구사항과 일치),
  User-Agent를 일반 Chrome 데스크톱 값으로 지정.
- 상세페이지 개별 방문을 하지 않는 구조로 설계했기 때문에 스펙의 "상세페이지 접근 시 랜덤 딜레이"
  요구사항은 검색어 간(도시/지역 간) 요청 딜레이로 대체 적용.
