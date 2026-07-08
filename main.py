"""네이버 지도 맛집 크롤러 CLI 진입점.

실행 예시:
    python main.py --city "부산" --min-rating 4.0 --headless
"""

from __future__ import annotations

import argparse
import logging

import crawler
import exporter
import parser as place_parser


def parse_args() -> argparse.Namespace:
    """CLI 인자를 파싱한다."""
    p = argparse.ArgumentParser(description="네이버 지도에서 지역별 맛집을 크롤링해 CSV로 저장합니다.")
    p.add_argument("--city", required=True, help="검색할 지역명 (예: 부산, 광주)")
    p.add_argument("--min-rating", type=float, default=4.0, help="맛집으로 판정할 최소 별점 (기본 4.0)")
    p.add_argument(
        "--headless",
        action="store_true",
        default=False,
        help="헤드리스 모드로 브라우저를 실행합니다 (기본값: 창을 띄움)",
    )
    return p.parse_args()


def configure_logging() -> None:
    """진행 상황을 콘솔에 출력하는 기본 logging 설정."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    """crawler -> parser -> exporter 순서로 전체 파이프라인을 실행한다."""
    configure_logging()
    logger = logging.getLogger(__name__)
    args = parse_args()

    logger.info(
        "=== 네이버 맛집 크롤러 시작: city=%s, min_rating=%.1f, headless=%s ===",
        args.city,
        args.min_rating,
        args.headless,
    )

    places = crawler.crawl_city(args.city, headless=args.headless)
    if not places:
        logger.warning("수집된 데이터가 없습니다. 종료합니다.")
        return

    place_parser.attach_districts(places)
    grouped = place_parser.group_by_district(places)
    total_districts = len(grouped)
    for index, (district, items) in enumerate(sorted(grouped.items()), start=1):
        logger.info("[%d/%d] %s 처리 중... %d개 수집", index, total_districts, district, len(items))

    place_parser.apply_recommendation_flag(places, args.min_rating)

    csv_path = exporter.export_to_csv(places, args.city)
    recommended_count = sum(1 for p in places if p["is_recommended"])
    logger.info(
        "CSV 저장 완료: %s (총 %d개, 동네 %d곳, 추천 맛집 %d개)",
        csv_path,
        len(places),
        total_districts,
        recommended_count,
    )


if __name__ == "__main__":
    main()
