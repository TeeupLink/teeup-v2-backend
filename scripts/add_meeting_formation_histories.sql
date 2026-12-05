-- 팀 편성 히스토리. 앱 시작 시 create_all 로도 생긴다 (운영 AUTO_CREATE_TABLES=true).
CREATE TABLE IF NOT EXISTS meeting_formation_histories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  meeting_id INT NOT NULL,
  title VARCHAR(100) NOT NULL,
  teams JSON NOT NULL,
  created_by INT NULL,
  created_at DATETIME NOT NULL,
  CONSTRAINT fk_formation_history_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
  CONSTRAINT fk_formation_history_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
  INDEX ix_meeting_formation_histories_meeting_id (meeting_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
