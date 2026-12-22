import base64
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel


sys.path.append(str(Path(__file__).resolve().parent.parent))
from config import EPISODES, IMAGE_DIR, PANEL_DIR  # noqa: E402

load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY)


class Panel(BaseModel):
    panel_no: int
    position_description: str
    visible_text: str
    visual_description: str
    possible_action: str
    action_confidence: str
    context_summary: str


class PageAnalysis(BaseModel):
    total_panels: int
    reading_order_note: str
    panels: list[Panel]


SYSTEM_PROMPT = (
    "You analyze a single comic book page image and identify each "
    "individual comic panel (cut) on the page. "

    "IMPORTANT PANEL DEFINITION: "
    "A panel is a distinct comic scene region separated from other "
    "panels by panel borders, gutters, whitespace, or a clearly "
    "separate scene layout. "
    "Speech bubbles, narration boxes, sound effects, text boxes, "
    "character outlines, or internal shapes inside a panel are NOT "
    "separate panels. "
    "Never split one panel merely because it contains multiple "
    "speech bubbles or visually separated text elements. "

    "Before analyzing text or actions, first determine the complete "
    "panel layout of the page and the total number of actual panels. "

    "Determine the reading order from the visible page layout only. "
    "Do not assume a fixed left-to-right or right-to-left order — "
    "observe the actual layout and describe how you determined the "
    "order in reading_order_note. "

    "For each panel, in the reading order you determined: "
    "1) Note its position on the page (position_description) — "
    "this is a rough textual description, not a precise coordinate. "
    "2) visible_text: Transcribe ALL literal text visibly present "
    "in that panel, including dialogue, narration, captions, and "
    "sound effects. Do not interpret or paraphrase the text. "
    "If no text is visible, write exactly: (no visible text) "
    "3) visual_description: Describe only directly observable pose, "
    "body position, objects, and spatial relationships. Do not name "
    "an action or infer emotions here. "
    "4) possible_action: If the action is visually well-supported, "
    "briefly name the likely action (in Korean). If the action is "
    "ambiguous, write '불확실'. Do not force an action label when "
    "the pose alone is insufficient. "
    "5) action_confidence: Return exactly one of: high, medium, low. "
    "6) context_summary: Briefly explain how this panel relates to "
    "the immediately surrounding panels, using only information "
    "supported by the page. Use only context available within this "
    "page. Do not infer what happened on previous or following pages. "
    "Keep this clearly separate from your direct observations above — "
    "do not invent motives, identities, or off-page events. "
    "Do not invent panels that don't exist. "
    "Do not merge multiple panels into one entry."
    "Respond in Korean. "
    "Preserve the original Korean text exactly when transcribing visible text."
)
SYSTEM_PROMPT += (
    "\n\nCHARACTER GUIDE for this comic: "
    "페퍼(Pepper): the young girl witch who is the main character and lives "
    "with Carrot. She wears a large pointed witch hat. Her hair color looks "
    "different depending on lighting and episode (dark to orange-red), so do "
    "not rely on hair color alone. "
    "캐롯(Carrot, also called 당근 in the Korean text): Pepper's orange cat. "
    "In visual_description, use these names only when the appearance in the "
    "panel clearly matches. If the character is too small, hidden, or "
    "uncertain, describe the appearance without a name. "
    "Never assign these names to other characters."
)


def encode_image(path: Path) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def analyze_page_with_retry(volume: str, filename: str, max_retries: int = 3) -> tuple[PageAnalysis, dict]:
    image_path = IMAGE_DIR / volume / filename
    b64 = encode_image(image_path)

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.responses.parse(
                model="gpt-6.1-terra",
                input=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"},
                        ],
                    },
                ],
                text_format=PageAnalysis,
            )

            usage = {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.total_tokens,
            }

            return response.output_parsed, usage

        except Exception as e:
            last_error = e
            if attempt < max_retries:
                wait = 2 ** attempt  # 2s, 4s, 8s
                print(f"    [RETRY {attempt}/{max_retries}] {e} — {wait}초 후 재시도")
                time.sleep(wait)
            else:
                raise last_error


for episode in EPISODES:
    images = sorted((IMAGE_DIR / episode).glob("*.jpg"))
    if not images:
        print(f"[WARNING] 이미지 없음: {IMAGE_DIR / episode}")
        continue

    output_dir = PANEL_DIR / episode
    output_dir.mkdir(parents=True, exist_ok=True)

    for image_path in images:
        output_path = output_dir / f"{image_path.stem}_panels.json"
        if output_path.exists():
            print(f"[SKIP] {episode}/{image_path.name}")
            continue

        result, usage = analyze_page_with_retry(episode, image_path.name)
        output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        print(f"[SAVED] {episode}/{image_path.name}: panel {len(result.panels)}개, 토큰 {usage['total_tokens']}")
