-- BM-ONLINE-002. Additive, repeatable online node recheck support for MySQL 8.
USE `BM-sql`;

SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND COLUMN_NAME='request_id')=0,
  'ALTER TABLE online_jobs ADD COLUMN request_id CHAR(36) NULL','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND COLUMN_NAME='request_hash')=0,
  'ALTER TABLE online_jobs ADD COLUMN request_hash CHAR(64) NULL','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND COLUMN_NAME='source_job_id')=0,
  'ALTER TABLE online_jobs ADD COLUMN source_job_id BIGINT UNSIGNED NULL','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND COLUMN_NAME='deadline_at')=0,
  'ALTER TABLE online_jobs ADD COLUMN deadline_at DATETIME(6) NULL','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;

-- Drop only the prior narrow kind check. New installs already declare the expanded named check.
SET @online_kind_check = (
  SELECT CONSTRAINT_NAME FROM information_schema.CHECK_CONSTRAINTS
  WHERE CONSTRAINT_SCHEMA=DATABASE()
    AND CONSTRAINT_NAME IN (SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS
      WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND CONSTRAINT_TYPE='CHECK')
    AND LOWER(CHECK_CLAUSE) LIKE '%kind%'
    AND LOWER(CHECK_CLAUSE) LIKE '%submit%'
    AND LOWER(CHECK_CLAUSE) NOT LIKE '%recheck%'
    AND LOWER(CHECK_CLAUSE) NOT LIKE '%retry%'
  LIMIT 1
);
SET @online_sql = IF(@online_kind_check IS NULL, 'SELECT 1',
  CONCAT('ALTER TABLE online_jobs DROP CHECK ', @online_kind_check));
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
  WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs'
    AND CONSTRAINT_NAME='ck_online_job_kind' AND CONSTRAINT_TYPE='CHECK')=0,
  'ALTER TABLE online_jobs ADD CONSTRAINT ck_online_job_kind CHECK (kind IN (''run'',''submit'',''recheck'',''retry''))',
  'SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;

SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND INDEX_NAME='uq_online_job_request')=0,
  'ALTER TABLE online_jobs ADD UNIQUE KEY uq_online_job_request(project_id,request_id)','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs' AND INDEX_NAME='idx_online_jobs_project_status_deadline')=0,
  'ALTER TABLE online_jobs ADD KEY idx_online_jobs_project_status_deadline(project_id,status,deadline_at)','SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;
SET @online_sql = IF((SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE
  WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='online_jobs'
    AND CONSTRAINT_NAME='fk_online_jobs_source' AND REFERENCED_TABLE_NAME='online_jobs')=0,
  'ALTER TABLE online_jobs ADD CONSTRAINT fk_online_jobs_source FOREIGN KEY(source_job_id) REFERENCES online_jobs(id) ON DELETE RESTRICT',
  'SELECT 1');
PREPARE online_stmt FROM @online_sql; EXECUTE online_stmt; DEALLOCATE PREPARE online_stmt;

CREATE TABLE IF NOT EXISTS online_job_nodes (
  job_id BIGINT UNSIGNED NOT NULL,
  node_key VARCHAR(30) NOT NULL,
  execution_order INT UNSIGNED NOT NULL,
  is_target BOOLEAN NOT NULL DEFAULT TRUE,
  status VARCHAR(24) NOT NULL DEFAULT 'queued',
  executed BOOLEAN NOT NULL DEFAULT FALSE,
  blocked_by JSON NULL,
  summary JSON NULL,
  started_at DATETIME(6) NULL,
  finished_at DATETIME(6) NULL,
  PRIMARY KEY(job_id,node_key),
  UNIQUE KEY uq_online_job_node_order(job_id,execution_order),
  KEY idx_online_job_nodes_status(job_id,status,execution_order),
  CONSTRAINT fk_online_job_nodes_job FOREIGN KEY(job_id) REFERENCES online_jobs(id) ON DELETE CASCADE,
  CHECK(status IN ('queued','running','passed','failed','blocked','system_error'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
