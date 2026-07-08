"""네이버 지도에서 "{도시명} 맛집" 검색 결과를 수집하는 Playwright 크롤러.

DOM 텍스트 대신 검색 결과 iframe에 내장된 Apollo GraphQL 캐시
(``window.__APOLLO_STATE__``)를 읽어 데이터를 추출한다. 자세한 배경은
selectors.md 참고. 이 방식은 난독화된 CSS 클래스에 의존하지 않아
네이버 지도 UI 변경에 상대적으로 안정적이다.
"""

from __future__ import annotations

import logging
import random
from pathlib import Path
from typing import Any

from playwright.sync_api import Frame, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

logger = logging.getLogger(__name__)

NAVER_MAP_HOME = "https://map.naver.com/p"
SEARCH_INPUT_SELECTOR = "input.input_search"
SCROLL_CONTAINER_SELECTOR = "#_pcmap_list_scroll_container"
LIST_ITEM_SELECTOR = f"{SCROLL_CONTAINER_SELECTOR} > ul > li"
MAX_GOTO_RETRIES = 2
MAX_SCROLL_ROUNDS = 40
STABLE_ROUNDS_TO_STOP = 2
FAILED_ITEMS_LOG = "failed_items.log"

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def _log_failed_item(reason: str, context: str) -> None:
    """실패한 항목을 failed_items.log에 한 줄로 기록한다."""
    with open(FAILED_ITEMS_LOG, "a", encoding="utf-8") as f:
        f.write(f"{reason} | {context}\n")


def _goto_with_retry(page: Page, url: str, *, max_retries: int = MAX_GOTO_RETRIES) -> None:
    """네트워크 타임아웃 시 최대 max_retries회 재시도하며 페이지를 로드한다."""
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            page.goto(url, wait_until="load", timeout=30_000)
            return
        except PlaywrightTimeoutError as exc:
            last_error = exc
            logger.warning("페이지 로드 타임아웃 (시도 %d/%d): %s", attempt + 1, max_retries + 1, url)
    raise RuntimeError(f"{url} 로드 실패: {last_error}")


def _search_and_get_result_frame(page: Page, query: str, *, poll_timeout_ms: int = 20_000) -> Frame:
    """네이버 지도 홈에서 검색어를 입력해 검색을 실행하고 결과 iframe을 반환한다."""
    page.wait_for_timeout(2_000)
    search_box = page.locator(SEARCH_INPUT_SELECTOR).first
    search_box.wait_for(state="visible", timeout=15_000)
    search_box.click()
    search_box.fill(query)
    search_box.press("Enter")

    # SPA 전환 중이라 iframe이 지연 삽입될 수 있어 selector 대기 대신 짧은 간격으로 폴링한다.
    elapsed_ms = 0
    poll_interval_ms = 1_000
    frame: Frame | None = None
    while elapsed_ms < poll_timeout_ms:
        page.wait_for_timeout(poll_interval_ms)
        elapsed_ms += poll_interval_ms
        frame = page.frame(name="searchIframe")
        if frame is not None:
            break

    if frame is None:
        raise RuntimeError(f"검색 결과 iframe(searchIframe)을 찾지 못했습니다: query={query}")

    frame.wait_for_selector(LIST_ITEM_SELECTOR, timeout=15_000)
    return frame


def _scroll_until_loaded(frame: Frame, page: Page) -> None:
    """검색 결과 리스트를 끝까지 스크롤한다 (항목 수 변화가 없으면 종료)."""
    previous_count = 0
    stable_rounds = 0

    for round_index in range(MAX_SCROLL_ROUNDS):
        count = frame.locator(LIST_ITEM_SELECTOR).count()
        if count == previous_count:
            stable_rounds += 1
            if stable_rounds >= STABLE_ROUNDS_TO_STOP:
                logger.debug("스크롤 종료: %d회 연속 항목 수 변화 없음 (총 %d개)", stable_rounds, count)
                return
        else:
            stable_rounds = 0
        previous_count = count

        frame.eval_on_selector(SCROLL_CONTAINER_SELECTOR, "el => el.scrollTo(0, el.scrollHeight)")
        page.wait_for_timeout(random.randint(1_000, 3_000))

    logger.warning("최대 스크롤 횟수(%d)에 도달해 중단했습니다.", MAX_SCROLL_ROUNDS)


def _to_int(value: Any) -> int | None:
    """"2,597" 같은 리뷰 수 문자열을 정수로 변환한다. 없거나 0이면 None."""
    if value is None:
        return None
    text = str(value).replace(",", "").strip()
    if not text or not text.lstrip("-").isdigit():
        return None
    number = int(text)
    return number if number > 0 else None


def _to_float(value: Any) -> float | None:
    """별점 문자열을 실수로 변환한다. 없으면 None."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize_place(raw: dict[str, Any]) -> dict[str, Any]:
    """Apollo 캐시의 PlaceListBusinessesItem 항목을 표준 필드 딕셔너리로 변환한다."""
    place_id = raw.get("id")
    business_hours = raw.get("newBusinessHours") or {}

    return {
        "가게명": raw.get("name"),
        "카테고리": raw.get("category"),
        "별점": _to_float(raw.get("visitorReviewScore")),
        "방문자리뷰수": _to_int(raw.get("visitorReviewCount")),
        "블로그리뷰수": _to_int(raw.get("blogCafeReviewCount")),
        "주소": raw.get("roadAddress") or raw.get("address"),
        "지번주소": raw.get("address"),
        "전체주소": raw.get("fullAddress"),
        "영업상태": business_hours.get("status"),
        "URL": f"https://pcmap.place.naver.com/restaurant/{place_id}/home" if place_id else None,
    }


def _extract_places_from_apollo_state(state: dict[str, Any]) -> list[dict[str, Any]]:
    """window.__APOLLO_STATE__ 캐시에서 가게 목록을 추출한다. 개별 실패는 건너뛰고 로그에 남긴다."""
    places: list[dict[str, Any]] = []
    for key, value in state.items():
        if not isinstance(value, dict) or value.get("__typename") != "PlaceListBusinessesItem":
            continue
        try:
            places.append(_normalize_place(value))
        except Exception as exc:  # noqa: BLE001 - 개별 항목 실패가 전체를 죽이면 안 됨
            logger.error("항목 파싱 실패: %s (%s)", key, exc)
            _log_failed_item("파싱 실패", f"key={key} error={exc}")

    for place in places:
        if place["별점"] is None:
            logger.info("별점 없음: %s", place.get("가게명"))
        if place["방문자리뷰수"] is None and place["블로그리뷰수"] is None:
            logger.info("리뷰 수 없음: %s", place.get("가게명"))

    return places


def crawl_city(city: str, *, headless: bool = False) -> list[dict[str, Any]]:
    """"{city} 맛집"을 네이버 지도에서 검색해 가게 정보 리스트를 반환한다.

    Args:
        city: 검색할 지역명 (예: "부산", "광주").
        headless: True면 브라우저 창을 띄우지 않는다. 기본값 False.

    Returns:
        _normalize_place가 반환하는 형태의 딕셔너리 리스트.
    """
    query = f"{city} 맛집"
    Path(FAILED_ITEMS_LOG).touch(exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            viewport={"width": 1400, "height": 1000},
            locale="ko-KR",
            user_agent=_USER_AGENT,
        )
        page = context.new_page()
        try:
            logger.info("네이버 지도 접속 중...")
            _goto_with_retry(page, NAVER_MAP_HOME)

            logger.info("'%s' 검색 중...", query)
            frame = _search_and_get_result_frame(page, query)

            logger.info("검색 결과 스크롤 로딩 중...")
            _scroll_until_loaded(frame, page)

            logger.info("데이터 추출 중...")
            state = frame.evaluate("() => window.__APOLLO_STATE__") or {}
            places = _extract_places_from_apollo_state(state)
            logger.info("총 %d개 가게 수집 완료", len(places))
            return places
        finally:
            browser.close()
