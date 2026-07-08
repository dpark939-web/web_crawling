"""수집한 가게 데이터를 pandas DataFrame으로 정리해 CSV로 저장하는 모듈."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

COLUMN_ORDER = [
    "동네",
    "가게명",
    "카테고리",
    "별점",
    "방문자리뷰수",
    "블로그리뷰수",
    "주소",
    "영업상태",
    "URL",
    "is_recommended",
]


def build_dataframe(places: list[dict[str, Any]]) -> pd.DataFrame:
    """가게 딕셔너리 리스트를 지정된 컬럼 순서의 DataFrame으로 변환한다."""
    df = pd.DataFrame(places)
    for column in COLUMN_ORDER:
        if column not in df.columns:
            df[column] = None
    return df[COLUMN_ORDER]


def export_to_csv(places: list[dict[str, Any]], city: str, output_dir: str = ".") -> str:
    """가게 데이터를 "{도시명}_맛집_{YYYYMMDD}.csv" 파일로 저장한다.

    한글 깨짐 방지를 위해 UTF-8 BOM(utf-8-sig) 인코딩을 사용한다.

    Returns:
        저장된 CSV 파일의 경로 문자열.
    """
    df = build_dataframe(places)
    date_str = datetime.now().strftime("%Y%m%d")
    filename = f"{city}_맛집_{date_str}.csv"
    output_path = Path(output_dir) / filename
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    return str(output_path)
