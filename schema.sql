-- 새 시연용 Supabase 프로젝트의 SQL Editor에서 한 번 실행
create extension if not exists vector;

create table works (
    id bigint generated always as identity primary key,
    title text not null unique
);

create table pages (
    id bigint generated always as identity primary key,
    work_id bigint not null references works(id),
    volume_label text not null,
    page_number text not null,
    image_path text not null,
    unique (work_id, volume_label, page_number)
);

create table panels (
    id bigint generated always as identity primary key,
    page_id bigint not null references pages(id) on delete cascade,
    panel_no int not null,
    position_description text,
    visible_text text,
    visual_description text,
    possible_action text,
    action_confidence text,
    context_summary text,
    embedding vector(1536),
    unique (page_id, panel_no)
);

create table summaries (
    id bigint generated always as identity primary key,
    work_id bigint not null references works(id),
    volume_label text not null,
    summary_type text not null,
    summary_data jsonb not null,
    created_at timestamptz not null default now(),
    unique (work_id, summary_type, volume_label)
);

-- Supabase의 공개 API로는 접근하지 못하게 막음 (직접 DB 연결에는 영향 없음)
alter table works enable row level security;
alter table pages enable row level security;
alter table panels enable row level security;
alter table summaries enable row level security;
