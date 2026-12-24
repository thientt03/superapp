-- Kênh Zalo cá nhân: số Zalo chung của công ty, kết nối qua zalo-bridge (zca-js).
ALTER TABLE inbox_conversations DROP CONSTRAINT inbox_conversations_channel_check;
ALTER TABLE inbox_conversations ADD CONSTRAINT inbox_conversations_channel_check
  CHECK (channel IN ('zalo', 'facebook', 'zalo_personal'));
-- Chat nhóm: một hội thoại là một nhóm, nhiều người gửi
ALTER TABLE inbox_conversations ADD COLUMN is_group boolean NOT NULL DEFAULT false;
-- Tên người gửi trong nhóm; với tin đi là tin công ty gửi thẳng từ điện thoại (không qua ERP)
ALTER TABLE inbox_messages ADD COLUMN sender_name text CHECK (char_length(sender_name) <= 200);
