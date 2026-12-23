-- Chủ đề được tự gửi chuyển vào code (app/agent/policy.py: AUTO_TOPICS), không còn cấu hình trong DB.
ALTER TABLE agent_settings DROP COLUMN auto_topics;
