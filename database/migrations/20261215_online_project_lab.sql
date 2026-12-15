-- Online Lab 1.0. Additive MySQL 8 migration. Run once on BM-sql.
USE `BM-sql`;
CREATE TABLE IF NOT EXISTS online_classes (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 course_id BIGINT UNSIGNED NOT NULL, name VARCHAR(150) NOT NULL,
 UNIQUE KEY uq_online_class (course_id,name),
 FOREIGN KEY (course_id) REFERENCES courses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_class_members (
 class_id BIGINT UNSIGNED NOT NULL, student_id BIGINT UNSIGNED NOT NULL,
 PRIMARY KEY(class_id,student_id),
 FOREIGN KEY(class_id) REFERENCES online_classes(id), FOREIGN KEY(student_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_template_versions (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 template_key VARCHAR(80) NOT NULL, version_no INT NOT NULL,
 manifest JSON NOT NULL, files JSON NOT NULL, content_hash CHAR(64) NOT NULL,
 UNIQUE KEY uq_online_template_hash(template_key,content_hash)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_publications (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, class_id BIGINT UNSIGNED NOT NULL,
 template_version_id BIGINT UNSIGNED NOT NULL, experiment_id BIGINT UNSIGNED NULL, experiment_node_map JSON NULL,
 title VARCHAR(150) NOT NULL, requirements TEXT NOT NULL, deadline DATETIME(6) NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'draft', created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 FOREIGN KEY(class_id) REFERENCES online_classes(id),
 FOREIGN KEY(template_version_id) REFERENCES online_template_versions(id),
 FOREIGN KEY(experiment_id) REFERENCES experiments(id),
 CHECK(status IN ('draft','published','closed','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_node_bindings (
 publication_id BIGINT UNSIGNED NOT NULL, node_key VARCHAR(30) NOT NULL,
 file_path VARCHAR(240) NOT NULL, config JSON NOT NULL,
 PRIMARY KEY(publication_id,node_key), UNIQUE KEY uq_online_binding_file(publication_id,file_path),
 FOREIGN KEY(publication_id) REFERENCES online_publications(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_test_cases (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, publication_id BIGINT UNSIGNED NOT NULL,
 node_key VARCHAR(30) NOT NULL, visibility VARCHAR(10) NOT NULL, input_json JSON NOT NULL,
 rule_id VARCHAR(80) NOT NULL, required_case BOOLEAN NOT NULL DEFAULT TRUE,
 FOREIGN KEY(publication_id,node_key) REFERENCES online_node_bindings(publication_id,node_key),
 CHECK(visibility IN ('public','hidden'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_projects (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, publication_id BIGINT UNSIGNED NOT NULL,
 student_id BIGINT UNSIGNED NOT NULL, version_no INT NOT NULL DEFAULT 0,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE KEY uq_online_project(publication_id,student_id),
 FOREIGN KEY(publication_id) REFERENCES online_publications(id), FOREIGN KEY(student_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_project_files (
 project_id BIGINT UNSIGNED NOT NULL, relative_path VARCHAR(240) COLLATE utf8mb4_bin NOT NULL,
 content MEDIUMTEXT NOT NULL, content_hash CHAR(64) NOT NULL,
 PRIMARY KEY(project_id,relative_path), FOREIGN KEY(project_id) REFERENCES online_projects(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_snapshots (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, project_id BIGINT UNSIGNED NOT NULL,
 version_no INT NOT NULL, node_key VARCHAR(30) NOT NULL, request_id CHAR(36) NOT NULL,
 request_hash CHAR(64) NOT NULL, parameters JSON NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE KEY uq_online_snapshot_version(project_id,version_no),
 UNIQUE KEY uq_online_snapshot_request(project_id,request_id),
 FOREIGN KEY(project_id) REFERENCES online_projects(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_snapshot_files (
 snapshot_id BIGINT UNSIGNED NOT NULL, relative_path VARCHAR(240) COLLATE utf8mb4_bin NOT NULL,
 content MEDIUMTEXT NOT NULL, content_hash CHAR(64) NOT NULL,
 PRIMARY KEY(snapshot_id,relative_path), FOREIGN KEY(snapshot_id) REFERENCES online_snapshots(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_jobs (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, project_id BIGINT UNSIGNED NOT NULL,
 snapshot_id BIGINT UNSIGNED NULL, node_key VARCHAR(30) NOT NULL,
 kind VARCHAR(10) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'queued',
 payload JSON NOT NULL, result JSON NULL, attempts INT NOT NULL DEFAULT 0,
 lease_token CHAR(36) NULL, lease_until DATETIME(6) NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 finished_at DATETIME(6) NULL, KEY idx_online_jobs_claim(status,lease_until,id),
 FOREIGN KEY(project_id) REFERENCES online_projects(id), FOREIGN KEY(snapshot_id) REFERENCES online_snapshots(id),
 CHECK(kind IN ('run','submit')), CHECK(status IN ('queued','running','passed','failed','pending','system_error'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_case_results (
 job_id BIGINT UNSIGNED NOT NULL, node_key VARCHAR(30) NOT NULL, case_no INT NOT NULL,
 passed BOOLEAN NOT NULL, detail JSON NOT NULL,
 PRIMARY KEY(job_id,node_key,case_no), FOREIGN KEY(job_id) REFERENCES online_jobs(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS online_node_progress (
 project_id BIGINT UNSIGNED NOT NULL, node_key VARCHAR(30) NOT NULL,
 status VARCHAR(24) NOT NULL DEFAULT 'not_started', latest_snapshot_id BIGINT UNSIGNED NULL,
 last_passed_snapshot_id BIGINT UNSIGNED NULL, validated_snapshot_id BIGINT UNSIGNED NULL,
 dependency_hash CHAR(64) NULL, PRIMARY KEY(project_id,node_key),
 FOREIGN KEY(project_id) REFERENCES online_projects(id),
 FOREIGN KEY(latest_snapshot_id) REFERENCES online_snapshots(id),
 FOREIGN KEY(last_passed_snapshot_id) REFERENCES online_snapshots(id),
 FOREIGN KEY(validated_snapshot_id) REFERENCES online_snapshots(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

