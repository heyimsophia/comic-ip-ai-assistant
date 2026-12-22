import base64
import streamlit as st
import psycopg
import os
import json
import re
from dotenv import load_dotenv
from openai import OpenAI
from PIL import Image

from config import ATTRIBUTION, IMAGE_DIR, WORK_TITLE, get_work_id

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")
client = OpenAI(api_key=OPENAI_API_KEY)

with psycopg.connect(DATABASE_URL) as conn:
    with conn.cursor() as cur:
        WORK_ID = get_work_id(cur)

st.set_page_config(page_title="Comic IP AI Assistant", layout="centered")
st.title("Comic IP AI Assistant")
st.write(f"작품: {WORK_TITLE}")
st.caption(ATTRIBUTION)


def normalize(value):
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return ", ".join(str(item) for item in parsed)
        except json.JSONDecodeError:
            pass
    return str(value)


tab1, tab2, tab3, tab4 = st.tabs(["특정 장면 검색", "작품 전체 요약", "콘텐츠 기획안", "4컷 만화 생성"])


# ============================================================
# 탭 1: 특정 장면 검색
# ============================================================

with tab1:
    st.subheader("특정 내용/장면을 질문하세요")
    prompt = st.text_input(
        "질문 입력",
        placeholder="예: 페퍼가 물약을 만드는 장면을 찾아줘",
        key="scene_search_input",
    )
    run = st.button("검색 및 생성", key="scene_search_button")

    if run and prompt:

        with st.spinner("검색 중..."):
            embed_response = client.embeddings.create(
                model="text-embedding-3-small",
                input=prompt,
            )
            query_embedding = embed_response.data[0].embedding
            query_vector = "[" + ",".join(str(v) for v in query_embedding) + "]"

            # usage 기록: query embedding
            search_embed_tokens = embed_response.usage.total_tokens

            with psycopg.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:

                    cur.execute(
                        """
                        SELECT
                            pn.id, pn.panel_no, pg.volume_label, pg.page_number,
                            pn.visible_text, pn.visual_description,
                            pg.image_path,
                            pn.possible_action, pn.action_confidence,
                            pn.context_summary,
                            1 - (pn.embedding <=> %s::vector) AS similarity
                        FROM panels pn
                        JOIN pages pg ON pg.id = pn.page_id
                        WHERE pg.work_id = %s
                            AND pn.embedding IS NOT NULL
                        ORDER BY pn.embedding <=> %s::vector
                        LIMIT 10
                        """,
                        (query_vector, WORK_ID, query_vector),
                    )

                    rows = cur.fetchall()

                    if not rows:
                        st.error("검색 결과가 없습니다.")
                        st.stop()

                    context_blocks = []
                    seen_pages = {}
                    evidence_rows = []

                    for row in rows:
                        (panel_id, panel_no, volume_label, page_number,
                         visible_text, visual_description,
                         image_path, possible_action, action_confidence,
                         context_summary, similarity) = row

                        seen_pages[(volume_label, page_number)] = image_path

                        block = f"""[{volume_label}/{page_number}/Panel {panel_no}] (similarity: {similarity:.4f})
텍스트: {normalize(visible_text)}
관찰: {normalize(visual_description)}""".strip()

                        context_blocks.append(block)
                        evidence_rows.append({
                            "위치": f"{volume_label}/{page_number}/Panel {panel_no}",
                            "유사도": round(float(similarity), 4),
                            "텍스트": normalize(visible_text),
                            "관찰": normalize(visual_description),
                            "추정 행동(검색 미사용)": normalize(possible_action),
                            "신뢰도": normalize(action_confidence),
                            "맥락(검색 미사용)": normalize(context_summary),
                        })

                    retrieved_context = "\n\n".join(context_blocks)

        with st.spinner("AI가 답변을 생성하는 중..."):

            llm_response = client.responses.create(
                model="gpt-6.1-terra",
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You answer the user's request using ONLY the "
                            "retrieved panel data provided below (visible "
                            "text and visual observations). "
                            "Do not invent information not present in the "
                            "retrieved data. "
                            "Present up to 5 candidate scenes as a numbered "
                            "list, ordered by how well they match the request. "
                            "For each candidate, state the episode/page/panel, "
                            "describe the scene, explain why it matches, and "
                            "note what cannot be confirmed from the data. "
                            "Leave out panels that are unrelated, even if "
                            "that results in fewer than 5. "
                            "Respond in Korean."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"사용자 요청:\n{prompt}\n\n"
                            f"검색된 Panel 데이터 (Top 10):\n{retrieved_context}"
                        ),
                    },
                ],
            )

            answer = llm_response.output_text

            # usage 기록: 답변 생성 (측정 목적 — 직접 접근으로 문제 시 바로 에러 발생하게)
            search_llm_input_tokens = llm_response.usage.input_tokens
            search_llm_output_tokens = llm_response.usage.output_tokens

        st.markdown("#### AI 답변")
        st.markdown(answer)

        st.caption(
            "※ 현재 DB에 적재된 Panel 중 의미 유사도 상위 10개를 검색해 "
            "답변을 생성했습니다. 페이지 단위 원본 이미지를 참고 자료로 표시합니다. "
            "(Vision의 해석 필드는 "
            "DB에 보존하되, 검색·답변 생성에는 직접 관찰 정보만 사용했습니다.)"
        )

        # # ★ usage 측정 결과 표시
        # st.info(
        #     f"📊 **Usage 측정** — Query Embedding: {search_embed_tokens} tokens | "
        #     f"답변 생성(gpt-5-mini): input {search_llm_input_tokens} / "
        #     f"output {search_llm_output_tokens} tokens "
        #     f"(총 {search_llm_input_tokens + search_llm_output_tokens} tokens)"
        # )

        with st.expander("검색 근거 보기 (상위 10개 Panel)"):
            st.dataframe(evidence_rows, width="stretch")

        st.markdown("#### 검색된 원본 페이지 (참고용, 페이지 전체 이미지)")

        unique_pages = list(seen_pages.items())
        for i, ((volume_label, page_number), image_path) in enumerate(unique_pages):
            if i % 4 == 0:
                cols = st.columns(4)

            full_path = IMAGE_DIR / image_path
            if full_path.exists():
                cols[i % 4].image(
                    Image.open(full_path),
                    caption=f"{volume_label}/{page_number}",
                    width="stretch",
                )
            else:
                cols[i % 4].write(f"이미지 없음: {image_path}")

# ============================================================
# 탭 2: 작품 전체 요약 (DB 조회 방식)
# ============================================================

with tab2:
    st.subheader("작품/편 전체 내용 요약")

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT volume_label, summary_type, summary_data
                FROM summaries
                WHERE work_id = %s
                ORDER BY
                    CASE summary_type WHEN 'work' THEN 0 ELSE 1 END,
                    volume_label
                """,
                (WORK_ID,),
            )
            summary_rows = cur.fetchall()

    if not summary_rows:
        st.warning("아직 생성된 요약이 없습니다.")
    else:
        summary_options = {}
        for volume_label, summary_type, summary_data in summary_rows:
            if summary_type == "work":
                label = f"{WORK_TITLE} (전체 통합)"
            else:
                label = f"{WORK_TITLE} {volume_label}"
            summary_options[label] = summary_data

        selected_label = st.selectbox("범위 선택", list(summary_options.keys()))
        data = summary_options[selected_label]

        if "work_summary" in data:
            st.markdown(
                f"**{data['work']} 전체** — 전체 원본 범위 "
                f"{data['total_pages']}페이지 / {data['total_panels']}개 Panel "
                f"({len(data['volumes'])}개 에피소드)"
            )
            st.markdown("#### 전체 요약")
            st.markdown(data["work_summary"])
            st.caption(
                "※ 에피소드별 요약을 기반으로 "
                "Work-level 통합 요약을 생성한 결과입니다. (DB 조회)"
            )
        else:
            st.markdown(
                f"**{data['work']} {data['volume']}** "
                f"— {data['page_count']}페이지, {data['panel_count']}개 Panel 기준"
            )
            st.markdown("#### 전체 요약")
            st.markdown(data["final_summary"])
            st.caption("※ 원작 페이지 순서대로 에피소드 단위로 요약한 결과입니다. (DB 조회)")

# ============================================================
# 탭 3: 콘텐츠 기획안 (실험적 기능)
# ============================================================

with tab3:
    st.subheader("원작 근거 기반 콘텐츠 기획안 생성")
    plan_prompt = st.text_area(
    "기획 요청 사항을 입력하세요",
    height=150,
    max_chars=2000,
    placeholder="원하는 콘텐츠의 주제, 대상, 분위기 등을 입력해주세요.",
    key="plan_prompt"
    )
    plan_run = st.button("기획안 생성", key="plan_button")

    if plan_run and plan_prompt:

        with st.spinner("원작 근거 검색 중..."):
            embed_response = client.embeddings.create(
                model="text-embedding-3-small",
                input=plan_prompt,
            )
            query_embedding = embed_response.data[0].embedding
            query_vector = "[" + ",".join(str(v) for v in query_embedding) + "]"

            # usage 기록: query embedding
            plan_embed_tokens = embed_response.usage.total_tokens

            with psycopg.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT
                            pn.panel_no, pg.volume_label, pg.page_number,
                            pn.visible_text, pn.visual_description,
                            1 - (pn.embedding <=> %s::vector) AS similarity
                        FROM panels pn
                        JOIN pages pg ON pg.id = pn.page_id
                        WHERE pg.work_id = %s
                            AND pn.embedding IS NOT NULL
                        ORDER BY pn.embedding <=> %s::vector
                        LIMIT 8
                        """,
                        (query_vector, WORK_ID, query_vector),
                    )
                    rows = cur.fetchall()

            evidence_blocks = []
            for panel_no, volume_label, page_number, visible_text, visual_description, similarity in rows:
                evidence_blocks.append(
                    f"[{volume_label}/{page_number}/Panel {panel_no}] "
                    f"텍스트: {normalize(visible_text)} | 관찰: {normalize(visual_description)}"
                )
            evidence_text = "\n".join(evidence_blocks)

        work_context = ""
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT summary_data
                    FROM summaries
                    WHERE work_id = %s AND summary_type = 'work'
                    LIMIT 1
                    """,
                    (WORK_ID,),
                )
                row = cur.fetchone()
                if row:
                    work_context = row[0]["work_summary"]

        with st.spinner("기획안 생성 중..."):
            plan_response = client.responses.create(
                model="gpt-6.1-terra",
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You create a content planning proposal based "
                            "on original IP material. First list confirmed "
                            "elements from the original work, citing "
                            "volume/page/panel evidence. Then propose new "
                            "content ideas clearly separated as AI-generated "
                            "creative suggestions, not facts from the "
                            "original. Structure your response in Korean as:\n"
                            "[원작에서 확인된 요소] (with evidence citations)\n"
                            "[신규 콘텐츠 기획안] (제목/기획의도/타깃/핵심 콘셉트)\n"
                            "[4컷 구성]\n"
                            "1컷: (설명)\n"
                            "2컷: (설명)\n"
                            "3컷: (설명)\n"
                            "4컷: (설명)\n"
                            "IMPORTANT FORMATTING RULE: Each numbered item "
                            "(1컷, 2컷, 3컷, 4컷) MUST start on its own new "
                            "line, with a blank line before it. Do not put "
                            "multiple 컷 items on the same line or run them "
                            "together as one paragraph. "
                            "Finally add a note: '※ 신규 콘텐츠 기획은 원작 DB에서 "
                            "조회된 사실이 아니라, 검색된 원작 근거를 바탕으로 AI가 "
                            "새롭게 제안한 결과입니다.'"
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"기획 요청:\n{plan_prompt}\n\n"
                            f"작품 전체 맥락:\n{work_context}\n\n"
                            f"검색된 원작 근거 (Top 8):\n{evidence_text}"
                        ),
                    },
                ],
            )
            plan_text = plan_response.output_text

            # usage 기록: 기획안 생성 (측정 목적 — 직접 접근으로 문제 시 바로 에러 발생하게)
            plan_llm_input_tokens = plan_response.usage.input_tokens
            plan_llm_output_tokens = plan_response.usage.output_tokens

            # 안전장치: 프롬프트 지시가 안 먹혔을 경우를 대비한 후처리
            plan_text = re.sub(r'\s*(\d컷:\s*)', r'\n\n\1', plan_text)
            plan_text = re.sub(r'\s*\(참고:', r'\n(참고:', plan_text)

        st.markdown("#### 기획안")
        st.markdown(plan_text)

        # # ★ usage 측정 결과 표시
        # st.info(
        #     f"📊 **Usage 측정** — Query Embedding: {plan_embed_tokens} tokens | "
        #     f"기획안 생성(gpt-5-mini): input {plan_llm_input_tokens} / "
        #     f"output {plan_llm_output_tokens} tokens "
        #     f"(총 {plan_llm_input_tokens + plan_llm_output_tokens} tokens)"
        # )

        st.download_button(
            label="기획안 다운로드 (.txt)",
            data=plan_text,
            file_name="content_plan.txt",
            mime="text/plain",
        )

# ============================================================
# 탭 4: 4컷 이미지 생성 (실험적 기능)
# ============================================================

with tab4:
    st.subheader("기획안 기반 4컷 이미지 생성")

    uploaded_plan = st.file_uploader(
        "기획안 파일 업로드 (.txt)",
        type=["txt"],
        key="plan_file_uploader",
    )

    plan_content = None
    if uploaded_plan is not None:
        plan_content = uploaded_plan.read().decode("utf-8")
        with st.expander("업로드된 기획안 미리보기"):
            st.text(plan_content)

    use_reference = st.checkbox(
        "원작 Reference 이미지 사용",
        key="use_reference_checkbox",
    )

    reference_file = None
    reference_mode = None
    if use_reference:
        reference_file = st.file_uploader(
            "Reference 이미지 업로드 (원작 페이지 JPG)",
            type=["jpg", "jpeg", "png"],
            key="reference_file_uploader",
        )
        reference_mode = st.radio(
            "Reference 방식 선택",
            ["B: 캐릭터 외형만 참고", "C: 캐릭터 + 화풍 특성 참고"],
            key="reference_mode_radio",
        )

    generate_image_btn = st.button("4컷 이미지 생성", key="generate_image_button")

    if generate_image_btn:

        if plan_content is None:
            st.error("기획안 .txt 파일을 먼저 업로드해주세요.")
            st.stop()

        if use_reference and reference_file is None:
            st.error("Reference 사용을 체크했다면 Reference 이미지도 업로드해주세요.")
            st.stop()

        image_gen_instruction = (
            "Create one 2x2 four-panel comic image based on the following "
            "content plan. Extract the four panel descriptions from the "
            "[4컷 구성] section and render them as four distinct panels "
            "in a single image, reading order: top-left -> top-right -> "
            "bottom-left -> bottom-right. Maintain the same main "
            "character's appearance consistently across all four panels. "
            "Include the Korean captions/dialogue shown for each panel "
            "as text within that panel if feasible.\n\n"
            "CONTENT PLAN:\n" + plan_content
        )

        try:
            if use_reference:

                if reference_mode == "C: 캐릭터 + 화풍 특성 참고":
                    reference_instruction = (
                        "\n\nUse the attached reference image to preserve the "
                        "observable visual characteristics of the source material "
                        "in addition to the main character's appearance.\n\n"
                        "Pay close attention to characteristics visible in the "
                        "reference, such as line treatment, shading approach, "
                        "facial construction, character proportions, contrast, "
                        "and overall comic rendering.\n\n"
                        "Keep these visual characteristics consistent across all "
                        "four newly generated panels.\n\n"
                        "Create new scenes described in the content plan. "
                        "Do not reproduce the reference image's original scene, "
                        "dialogue, or composition."
                    )
                    mode_label = "C: Character + Visual Characteristics Reference"
                    download_filename = "4panel_C_visual_reference.png"
                else:  # B
                    reference_instruction = (
                        "\n\nUse the attached image as visual reference for "
                        "the main character's observable appearance, "
                        "including facial features, clothing, and any "
                        "visible identifying symbols. Keep the same "
                        "character recognizable and visually consistent "
                        "across the newly generated four panels. Create "
                        "entirely new scenes and compositions as described "
                        "above. Do not reproduce the reference image's "
                        "existing scene, dialogue, panel layout, or "
                        "composition."
                    )
                    mode_label = "B: Character Reference"
                    download_filename = "4panel_B_character_reference.png"

                full_prompt = image_gen_instruction + reference_instruction

                st.info(f"Reference 이미지를 사용하여 생성 중입니다 ({mode_label})...")

                with st.spinner("이미지 생성 중 (Reference 포함)..."):
                    image_response = client.images.edit(
                        model="gpt-image-2",
                        image=reference_file,
                        prompt=full_prompt,
                        size="1024x1024",
                        quality="medium",
                    )

            else:
                mode_label = "A: No Reference"
                download_filename = "4panel_A_no_reference.png"

                st.info("Reference 없이 생성 중입니다 (image generate)...")

                with st.spinner("이미지 생성 중..."):
                    image_response = client.images.generate(
                        model="gpt-image-2",
                        prompt=image_gen_instruction,
                        size="1024x1024",
                        quality="medium",
                    )

            image_base64_result = image_response.data[0].b64_json
            image_bytes = base64.b64decode(image_base64_result)

            st.markdown("#### 생성된 4컷 이미지")
            st.image(image_bytes, caption=mode_label, width="stretch")

            st.download_button(
                label=f"이미지 다운로드 (.png) — {mode_label}",
                data=image_bytes,
                file_name=download_filename,
                mime="image/png",
            )

            usage = getattr(image_response, "usage", None)
            if usage is not None:
                try:
                    usage_dict = usage.model_dump() if hasattr(usage, "model_dump") else vars(usage)
                    st.info(f"📊 **Usage** — {json.dumps(usage_dict, ensure_ascii=False)}")
                except Exception:
                    st.info(f"📊 **Usage** (raw) — {usage}")
            else:
                st.caption(
                    "※ 이 응답에는 usage 정보가 포함되어 있지 않습니다. "
                    "정확한 비용은 OpenAI Images usage API에서 별도 확인이 필요합니다."
                )

            st.caption(
                f"조건: Model=gpt-image-2, Mode={mode_label}, "
                f"Size=1024x1024, Quality=medium"
            )

            if use_reference:
                st.caption(
                    "※ Reference는 특정 Panel의 crop이 아니라 해당 panel이 "
                    "포함된 원본 페이지 전체 이미지입니다. 여러 컷의 시각 정보가 "
                    "섞여 있을 수 있어, 결과 해석 시 이 조건을 고려해야 합니다."
                )

        except Exception as e:
            st.error(f"이미지 생성 중 오류가 발생했습니다: {e}")