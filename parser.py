"""주소 문자열에서 동네(행정동)를 추출하고 결과를 정제/그룹핑하는 모듈."""

from __future__ import annotations

import re
from typing import Any

UNCLASSIFIED = "미분류"

_DONG_TOKEN_PATTERN = re.compile(r"^[가-힣0-9]+(동|가|읍|면)$")


def extract_district(place: dict[str, Any]) -> str:
    """가게 딕셔너리의 주소 필드들에서 동네(행정동) 이름을 추출한다.

    지번주소 -> 전체주소 -> 도로명주소 순으로 시도하며, 각 주소를 공백으로
    나눈 토큰 중 "OO동/OO가/OO읍/OO면" 형태를 찾는다. 어디서도 찾지 못하면
    "미분류"를 반환한다.
    """
    candidates = (place.get("지번주소"), place.get("전체주소"), place.get("주소"))
    for address in candidates:
        if not address:
            continue
        for token in address.split():
            if _DONG_TOKEN_PATTERN.match(token):
                return token
    return UNCLASSIFIED


def attach_districts(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """각 가게 딕셔너리에 "동네" 필드를 채워 넣는다."""
    for place in places:
        place["동네"] = extract_district(place)
    return places


def group_by_district(places: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """가게 리스트를 "동네" 필드 기준으로 그룹핑한다."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for place in places:
        district = place.get("동네", UNCLASSIFIED)
        grouped.setdefault(district, []).append(place)
    return grouped


def apply_recommendation_flag(places: list[dict[str, Any]], min_rating: float) -> list[dict[str, Any]]:
    """별점이 min_rating 이상인 가게에 is_recommended = True를 설정한다.

    별점 정보가 없는 가게는 기준을 만족하는지 확인할 수 없으므로 False로 처리한다.
    """
    for place in places:
        rating = place.get("별점")
        place["is_recommended"] = rating is not None and rating >= min_rating
    return places
