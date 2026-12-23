-- Một hội thoại có thể giao cho nhiều nhân viên cùng phụ trách.
CREATE TABLE inbox_assignees (
  conversation_id bigint NOT NULL REFERENCES inbox_conversations(id) ON DELETE CASCADE,
  employee_id text NOT NULL REFERENCES employees(id),
  PRIMARY KEY (conversation_id, employee_id)
);
CREATE INDEX inbox_assignees_employee_idx ON inbox_assignees (employee_id);
INSERT INTO inbox_assignees (conversation_id, employee_id)
  SELECT id, assignee_id FROM inbox_conversations WHERE assignee_id IS NOT NULL;
ALTER TABLE inbox_conversations DROP COLUMN assignee_id;
