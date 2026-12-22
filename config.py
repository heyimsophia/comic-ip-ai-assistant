"""작품을 바꿀 때는 이 파일만 수정합니다."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
IMAGE_DIR = PROJECT_ROOT / "data" / "pages"      # data/pages/ep01/001.jpg
PANEL_DIR = PROJECT_ROOT / "data" / "panels"     # 분석 결과 JSON

WORK_TITLE = "Pepper & Carrot"
EPISODES = ["ep01", "ep02", "ep03", "ep04", "ep05"]
ATTRIBUTION = "Pepper&Carrot by David Revoy, CC BY 4.0 (peppercarrot.com). 생성물은 AI가 만든 2차 창작이며 공식 작품이 아닙니다."


def get_work_id(cur) -> int:
    cur.execute(
        """
        INSERT INTO works (title) VALUES (%s)
        ON CONFLICT (title) DO UPDATE SET title = EXCLUDED.title
        RETURNING id
        """,
        (WORK_TITLE,),
    )
    return cur.fetchone()[0]
