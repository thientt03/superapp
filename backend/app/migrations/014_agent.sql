-- Agent CSKH: cấu hình, hàng đợi job, nháp chờ duyệt.
CREATE TABLE agent_settings (
  id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),       -- chỉ 1 dòng
  enabled boolean NOT NULL DEFAULT true,
  -- Chủ đề được tự gửi. Mặc định rỗng = giai đoạn "chạy ngầm": mọi nháp đều phải duyệt
  auto_topics text[] NOT NULL DEFAULT '{}',
  review_minutes int NOT NULL DEFAULT 15 CHECK (review_minutes BETWEEN 1 AND 1440),
  hold_text text NOT NULL DEFAULT 'Dạ em đã nhận được tin nhắn, em kiểm tra và phản hồi anh/chị ngay ạ.',
  pause_minutes int NOT NULL DEFAULT 120 CHECK (pause_minutes BETWEEN 0 AND 10080),  -- nhân viên tự trả lời thì agent nghỉ
  max_auto_per_hour int NOT NULL DEFAULT 5 CHECK (max_auto_per_hour >= 0)
);
INSERT INTO agent_settings DEFAULT VALUES;

-- Mỗi hội thoại 1 dòng. seq tăng mỗi tin mới: worker chỉ đóng job nếu không có tin mới trong lúc nó soạn
CREATE TABLE agent_jobs (
  conversation_id bigint PRIMARY KEY REFERENCES inbox_conversations(id) ON DELETE CASCADE,
  status text NOT NULL CHECK (status IN ('queued','running','done','failed','skipped')),
  run_at timestamptz NOT NULL,
  seq bigint NOT NULL DEFAULT 1,
  taken_seq bigint,
  attempts int NOT NULL DEFAULT 0,
  locked_until timestamptz,
  last_error text NOT NULL DEFAULT '',
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_jobs_due_idx ON agent_jobs (run_at) WHERE status IN ('queued','running');

CREATE TABLE inbox_drafts (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id bigint NOT NULL REFERENCES inbox_conversations(id) ON DELETE CASCADE,
  answers_message_id bigint NOT NULL REFERENCES inbox_messages(id) ON DELETE CASCADE,  -- tin khách mà nháp này trả lời
  reply text NOT NULL,
  topic text NOT NULL,
  risk text NOT NULL CHECK (risk IN ('low','medium','high')),
  reason text NOT NULL DEFAULT '',
  review_reason text NOT NULL DEFAULT '',   -- vì sao policy bắt duyệt
  facts_used jsonb NOT NULL DEFAULT '[]',
  status text NOT NULL CHECK (status IN ('pending','sending','auto_sent','approved','edited','rejected','superseded','discarded','expired')),
  final_text text,
  decided_by text REFERENCES employees(id),
  created_at timestamptz NOT NULL,
  expires_at timestamptz,
  decided_at timestamptz
);
CREATE UNIQUE INDEX inbox_drafts_one_open ON inbox_drafts (conversation_id) WHERE status IN ('pending','sending');
CREATE INDEX inbox_drafts_expiry_idx ON inbox_drafts (expires_at) WHERE status = 'pending';

ALTER TABLE inbox_conversations
  ADD COLUMN agent_enabled boolean NOT NULL DEFAULT true,
  ADD COLUMN agent_paused_until timestamptz;
ALTER TABLE inbox_messages
  ADD COLUMN by_agent boolean NOT NULL DEFAULT false,
  ADD COLUMN draft_id bigint REFERENCES inbox_drafts(id);
