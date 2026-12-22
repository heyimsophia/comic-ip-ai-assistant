# Comic IP AI Assistant

A local Streamlit proof of concept for finding scenes in comics and turning them into new story ideas. Ask a question in Korean, inspect the source pages behind the answer, and use a written plan to generate a four-panel comic.

**Example query:** 페퍼가 물약을 만드는 장면을 찾아줘.

*Find the scene where Pepper makes a potion.*

The demo uses the Korean edition of *Pepper & Carrot*. One analysis run produced **82 panel records from 25 pages across five episodes**. Panel counts are model outputs and may vary between runs.

## What you can do

| Tab | Workflow |
| --- | --- |
| 특정 장면 검색 · Scene search | Retrieve the 10 closest panel descriptions by cosine distance. The model can suggest up to five scenes. Check the evidence table and full source pages. |
| 작품 전체 요약 · Story summary | Read the stored work summary built from episode summaries. |
| 콘텐츠 기획안 · Content planning | Enter a creative brief. The app uses the story summary and up to eight retrieved panels to draft a plan. Download it as a text file. |
| 4컷 만화 생성 · Four-panel generation | Upload a UTF-8 plan file and optionally a reference image. Generate a draft for review. This feature is experimental. |

## How retrieval works

```mermaid
flowchart TD
    A[Local JPEG pages] --> B[Vision analysis per page]
    B --> C[JSON with one record per panel]
    C --> D[Embed visible text and visual description]
    D --> E[(PostgreSQL + pgvector)]
    E --> F[Episode summaries]
    F --> G[Work summary]
    G --> E
    H[User question] --> I[Embed question]
    I --> J[Rank panels by cosine distance]
    E --> J
    J --> K[Generate answer with panel references]
    K --> L[Streamlit results]
    A --> L
```

The app searches **text embeddings**. Each panel vector represents two fields: `visible_text` and `visual_description`. The database also stores inferred actions, confidence labels and context summaries for inspection. These fields stay out of the scene search embedding and answer prompt.

Each result links back to an episode, page and panel number. The app groups matching panels by page and displays the original page once. It does not crop panels or embed image pixels directly.

## Project files

| Path | Purpose |
| --- | --- |
| `app.py` | Streamlit interface, retrieval and generation |
| `config.py` | Work title, episode selection, paths and attribution |
| `schema.sql` | Vector extension and tables for works, pages, panels and summaries |
| `scripts/analyze_pages.py` | Analyze JPEGs and validate structured output with Pydantic |
| `scripts/load_pages.py` | Embed panel text in page batches and write records with Psycopg |
| `scripts/summarize.py` | Generate and store episode and work summaries |
| `requirements.txt` | Python dependencies |
| `.env.example` | Local configuration template |

## Run locally

Use Python 3.11 as a starting point, a fresh PostgreSQL database with pgvector support (e.g. Supabase), and an OpenAI API account with access to the configured models. The examples use **Git Bash on Windows**.

### 1. Install dependencies

```bash
git clone https://github.com/heyimsophia/comic-ip-ai-assistant.git
cd comic-ip-ai-assistant
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
```

On macOS or Linux, activate the environment with `source .venv/bin/activate`.

### 2. Configure the database and API

Run [schema.sql](schema.sql) once in the SQL editor of an empty database. It creates the vector extension and four tables. Copy the template if you do not already have a local configuration:

```bash
cp -n .env.example .env
```

Set these values in the local `.env` file:

| Variable | Value |
| --- | --- |
| `OPENAI_API_KEY` | API key for analysis, embeddings, summaries and generation |
| `DATABASE_URL` | PostgreSQL connection string for the initialized database |

Keep credentials out of Git. API calls can incur charges. Pages and text are sent to the configured API for processing. Use material you have permission to process.

The embedding column expects 1,536 dimensions. Both ingestion and retrieval use `text-embedding-3-small`. If you change embedding spaces, update both paths and rebuild the stored vectors. Check the column dimension before loading.

### 3. Prepare the demo pages

The repository excludes `data/`. For a small first run, set `EPISODES = ["ep01"]` in `config.py`. Download the three Korean JPEGs below and save them under `data/pages/ep01/` as `001.jpg`, `002.jpg` and `003.jpg`, respectively.

[001.jpg](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P01.jpg) · [002.jpg](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P02.jpg) · [003.jpg](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P03.jpg)

For the full demo, restore the five episode IDs in the original configuration. Download the pages in each row from left to right and number them locally starting at `001.jpg` in each folder. The episode links include contributor credits.

| Folder under `data/pages/` | Korean source pages | Panels in the demo run |
| --- | --- | ---: |
| [ep01](https://www.peppercarrot.com/kr/webcomic-sources/ep01_Potion-of-Flight.html) | [01](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P01.jpg) · [02](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P02.jpg) · [03](https://www.peppercarrot.com/0_sources/ep01_Potion-of-Flight/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E01P03.jpg) | 7 |
| [ep02](https://www.peppercarrot.com/kr/webcomic-sources/ep02_Rainbow-potions.html) | [01](https://www.peppercarrot.com/0_sources/ep02_Rainbow-potions/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E02P01.jpg) · [02](https://www.peppercarrot.com/0_sources/ep02_Rainbow-potions/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E02P02.jpg) · [03](https://www.peppercarrot.com/0_sources/ep02_Rainbow-potions/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E02P03.jpg) · [04](https://www.peppercarrot.com/0_sources/ep02_Rainbow-potions/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E02P04.jpg) · [05](https://www.peppercarrot.com/0_sources/ep02_Rainbow-potions/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E02P05.jpg) | 13 |
| [ep03](https://www.peppercarrot.com/kr/webcomic-sources/ep03_The-secret-ingredients.html) | [01](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P01.jpg) · [02](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P02.jpg) · [03](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P03.jpg) · [04](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P04.jpg) · [05](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P05.jpg) · [06](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P06.jpg) · [07](https://www.peppercarrot.com/0_sources/ep03_The-secret-ingredients/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E03P07.jpg) | 23 |
| [ep04](https://www.peppercarrot.com/kr/webcomic-sources/ep04_Stroke-of-genius.html) | [01](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P01.jpg) · [02](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P02.jpg) · [03](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P03.jpg) · [04](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P04.jpg) · [06](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P06.jpg) · [07](https://www.peppercarrot.com/0_sources/ep04_Stroke-of-genius/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E04P07.jpg) | 26 |
| [ep05](https://www.peppercarrot.com/kr/webcomic-sources/ep05_Special-holiday-episode.html) | [01](https://www.peppercarrot.com/0_sources/ep05_Special-holiday-episode/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E05P01.jpg) · [02](https://www.peppercarrot.com/0_sources/ep05_Special-holiday-episode/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E05P02.jpg) · [03](https://www.peppercarrot.com/0_sources/ep05_Special-holiday-episode/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E05P03.jpg) · [04](https://www.peppercarrot.com/0_sources/ep05_Special-holiday-episode/hi-res/kr_Pepper-and-Carrot_by-David-Revoy_E05P04.jpg) | 13 |

In the demo manifest, episode 4 maps source pages 06 and 07 to local files `ep04/005.jpg` and `ep04/006.jpg`. Page references in the app follow the local numbering.

### 4. Build the index and launch the app

Run these commands from the repository root in order. Check each step for errors before continuing.

```bash
python scripts/analyze_pages.py
python scripts/load_pages.py
python scripts/summarize.py
python -m streamlit run app.py
```

The first script writes files such as `data/panels/ep01/001_panels.json`. Keep the JPEGs available after loading because the app reads them from disk. For later sessions with unchanged data, run only the last command.

**Smoke test:** Open the scene search tab, enter the example question and click **검색 및 생성**. Compare the returned references against the evidence table and the first episode's source pages. In the demo run, the first page contains three panels showing Pepper working at a cauldron. Check the story summary tab separately to confirm the summary was saved.

## Limitations and next steps

- **Cache invalidation:** Analysis skips any page with an existing JSON file. After changing an image or analysis prompt, move affected JSON files to a backup folder before rerunning analysis.
- **Repeated API calls:** The loader re-embeds every configured panel. The summary script regenerates every selected episode and builds the work summary from that selection. Keep all intended episodes selected when refreshing the full summary.
- **Retrieval quality:** The output depends on transcription and character identification. A useful next test is to label relevant panels for a fixed set of queries and measure how often the top 10 contain a match.
- **Deployment:** This is a local prototype. Before shared deployment, plan for access control, usage limits and reliable access to the page images.

## Demo credits

[**Pepper & Carrot**](https://www.peppercarrot.com/kr/) by David Revoy and contributors, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the episode links above for Korean translation and contributor credits. The demo selects and renumbers source pages and produces AI-generated descriptions, summaries and derivative comics. Generated content is unofficial.
