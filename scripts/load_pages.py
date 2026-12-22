import json
import os
import re
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI


sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import EPISODES, IMAGE_DIR, PANEL_DIR, get_work_id  # noqa: E402

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")

client = OpenAI(api_key=OPENAI_API_KEY)

def normalize(value):
    if value is None:
        return ""
    return str(value)


def build_embedding_text(panel: dict) -> str:
    return f"""
보이는 텍스트: {normalize(panel.get('visible_text'))}
보이는 장면: {normalize(panel.get('visual_description'))}
""".strip()


def discover_pages(volume: str) -> list[dict]:
    """volume 폴더의 *_panels.json을 자동으로 찾아 로드 목록 생성"""
    volume_json_dir = PANEL_DIR / volume
    volume_image_dir = IMAGE_DIR / volume

    if not volume_json_dir.exists():
        raise FileNotFoundError(f"panel JSON 폴더 없음: {volume_json_dir}")

    pages = []
    for json_path in sorted(volume_json_dir.glob("*_panels.json")):
        match = re.match(r"(\d{3})_panels\.json", json_path.name)
        if not match:
            print(f"[SKIP] 파일명 패턴 불일치: {json_path.name}")
            continue

        page_number = match.group(1)
        image_file = volume_image_dir / f"{page_number}.jpg"

        if not image_file.exists():
            print(f"[WARNING] JSON은 있으나 이미지 없음: {volume}/{page_number}.jpg — 건너뜀")
            continue

        pages.append({
            "page_number": page_number,
            "json_file": f"{volume}/{page_number}_panels.json",
        })

    return pages


def load_volume(volume: str):
    pages_to_load = discover_pages(volume)
    print(f"\n{'#'*60}")
    print(f"[{volume}] 로드 대상 페이지 수: {len(pages_to_load)}개")
    print(f"{'#'*60}")

    loaded_count = 0
    panel_count_total = 0
    error_pages = []

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            work_id = get_work_id(cur)
            conn.commit()

            for page_info in pages_to_load:

                page_number = page_info["page_number"]
                json_path = PANEL_DIR / page_info["json_file"]

                try:
                    page_analysis = json.loads(json_path.read_text(encoding="utf-8"))

                    # 기존 DB 형식과 맞춤: ep01/001.jpg (IMAGE_DIR 기준 상대 경로)
                    relative_image_path = f"{volume}/{page_number}.jpg"

                    cur.execute(
                        """
                        INSERT INTO pages (work_id, volume_label, page_number, image_path)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (work_id, volume_label, page_number) DO UPDATE
                            SET image_path = EXCLUDED.image_path
                        RETURNING id
                        """,
                        (work_id, volume, page_number, relative_image_path),
                    )
                    page_id = cur.fetchone()[0]

                    panels = page_analysis["panels"]

                    # 페이지 단위로 embedding 한 번에 요청 (API 호출 횟수 절감)
                    embedding_texts = [build_embedding_text(panel) for panel in panels]

                    embed_response = client.embeddings.create(
                        model="text-embedding-3-small",
                        input=embedding_texts,
                    )
                    embeddings = [item.embedding for item in embed_response.data]

                    panel_count = 0
                    for panel, embedding in zip(panels, embeddings):
                        cur.execute(
                            """
                            INSERT INTO panels (
                                page_id, panel_no, position_description,
                                visible_text, visual_description,
                                possible_action, action_confidence,
                                context_summary, embedding
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (page_id, panel_no) DO UPDATE
                                SET position_description = EXCLUDED.position_description,
                                    visible_text = EXCLUDED.visible_text,
                                    visual_description = EXCLUDED.visual_description,
                                    possible_action = EXCLUDED.possible_action,
                                    action_confidence = EXCLUDED.action_confidence,
                                    context_summary = EXCLUDED.context_summary,
                                    embedding = EXCLUDED.embedding
                            """,
                            (
                                page_id,
                                panel["panel_no"],
                                panel.get("position_description"),
                                panel.get("visible_text"),
                                panel.get("visual_description"),
                                panel.get("possible_action"),
                                panel.get("action_confidence"),
                                panel.get("context_summary"),
                                embedding,
                            ),
                        )
                        panel_count += 1

                    conn.commit()
                    loaded_count += 1
                    panel_count_total += panel_count
                    print(f"[{loaded_count}/{len(pages_to_load)}] {volume}/{page_number} "
                          f"-> page_id {page_id}, panel {panel_count}개")

                except Exception as e:
                    conn.rollback()
                    print(f"[ERROR] {volume}/{page_number}: {e}")
                    error_pages.append(f"{volume}/{page_number}: {e}")

    print(f"\n{'='*60}")
    print(f"[{volume}] 적재 완료: {loaded_count}/{len(pages_to_load)} 페이지, "
          f"총 {panel_count_total} panel")
    if error_pages:
        print("\n실패한 페이지:")
        for e in error_pages:
            print(f"  - {e}")
    else:
        print("실패한 페이지 없음")
    print(f"{'='*60}")

    return loaded_count, panel_count_total, error_pages


for episode in EPISODES:
    load_volume(episode)
