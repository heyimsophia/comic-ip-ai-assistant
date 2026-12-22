import json
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI

sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import EPISODES, WORK_TITLE, get_work_id  # noqa: E402

load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def ask(instruction: str, content: str) -> str:
    response = client.responses.create(
        model="gpt-6.1-terra",
        input=[
            {"role": "system", "content": instruction},
            {"role": "user", "content": content},
        ],
    )
    return response.output_text


def save(cur, work_id, label, summary_type, data):
    cur.execute(
        """
        INSERT INTO summaries (work_id, volume_label, summary_type, summary_data)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (work_id, summary_type, volume_label) DO UPDATE
            SET summary_data = EXCLUDED.summary_data, created_at = now()
        """,
        (work_id, label, summary_type, json.dumps(data, ensure_ascii=False)),
    )


with psycopg.connect(os.getenv("DATABASE_URL")) as conn:
    with conn.cursor() as cur:
        work_id = get_work_id(cur)
        episode_summaries = []
        total_pages = total_panels = 0

        for episode in EPISODES:
            cur.execute(
                """
                SELECT pg.page_number, pn.panel_no, pn.visible_text, pn.visual_description
                FROM panels pn
                JOIN pages pg ON pg.id = pn.page_id
                WHERE pg.work_id = %s AND pg.volume_label = %s
                ORDER BY pg.page_number, pn.panel_no
                """,
                (work_id, episode),
            )
            rows = cur.fetchall()
            if not rows:
                raise ValueError(f"{episode}에 적재된 panel이 없습니다.")

            panel_text = "\n".join(
                f"[{page}/panel{no}] 텍스트: {text or ''} | 관찰: {visual or ''}"
                for page, no, text, visual in rows
            )
            summary = ask(
                "You summarize one comic episode in reading order. Use only the "
                "provided panel data (visible text and visual observations). "
                "Do not invent events. Respond in Korean.",
                panel_text,
            )
            page_count = len({row[0] for row in rows})
            save(cur, work_id, episode, "volume", {
                "work": WORK_TITLE, "volume": episode,
                "page_count": page_count, "panel_count": len(rows),
                "final_summary": summary,
            })
            episode_summaries.append(f"[{episode}]\n{summary}")
            total_pages += page_count
            total_panels += len(rows)
            print(f"[{episode}] 요약 저장")

        work_summary = ask(
            "You synthesize a work-level summary from episode summaries. Use only "
            "the provided summaries. Do not invent events. Describe major events "
            "in episode order and the main characters' traits. Respond in Korean.",
            "\n\n".join(episode_summaries),
        )
        save(cur, work_id, "all", "work", {
            "work": WORK_TITLE, "volumes": EPISODES,
            "total_pages": total_pages, "total_panels": total_panels,
            "work_summary": work_summary,
        })
        print("전체 요약 저장")
