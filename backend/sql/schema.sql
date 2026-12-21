-- TestHub Delivery & Metrics Platform — MySQL 8.0 Schema (utf8mb4)
CREATE DATABASE IF NOT EXISTS `test_platform`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `test_platform`;

CREATE TABLE IF NOT EXISTS `tp_project` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_key` VARCHAR(64) NOT NULL UNIQUE,
  `name` VARCHAR(120) NOT NULL,
  `description` VARCHAR(500) NOT NULL DEFAULT '',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_version` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `name` VARCHAR(100) NOT NULL,
  `enabled` TINYINT(1) NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_version_project` (`project_id`),
  CONSTRAINT `fk_version_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_module` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `parent_id` VARCHAR(32) NULL,
  `name` VARCHAR(120) NOT NULL,
  `pos` INT NOT NULL DEFAULT 0,
  KEY `idx_module_project` (`project_id`),
  KEY `idx_module_parent` (`parent_id`),
  CONSTRAINT `fk_module_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_requirement` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `external_id` VARCHAR(100) NOT NULL DEFAULT '',
  `title` VARCHAR(255) NOT NULL,
  `source_url` VARCHAR(1000) NOT NULL DEFAULT '',
  `status` VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_req_project` (`project_id`),
  KEY `idx_req_version` (`version_id`),
  KEY `idx_req_external` (`external_id`),
  CONSTRAINT `fk_req_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_req_version` FOREIGN KEY (`version_id`) REFERENCES `tp_version` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_knowledge_doc` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `requirement_id` VARCHAR(32) NULL,
  `title` VARCHAR(255) NOT NULL,
  `doc_version` VARCHAR(32) NOT NULL DEFAULT 'v1.0',
  `markdown_content` LONGTEXT NOT NULL,
  `content_hash` VARCHAR(64) NOT NULL DEFAULT '',
  `source_url` VARCHAR(1000) NOT NULL DEFAULT '',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_kdoc_project` (`project_id`),
  KEY `idx_kdoc_req` (`requirement_id`),
  CONSTRAINT `fk_kdoc_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_kdoc_req` FOREIGN KEY (`requirement_id`) REFERENCES `tp_requirement` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_knowledge_block` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `doc_id` VARCHAR(32) NOT NULL,
  `block_key` VARCHAR(64) NOT NULL,
  `heading_path` VARCHAR(1000) NOT NULL DEFAULT '',
  `block_type` VARCHAR(32) NOT NULL DEFAULT 'PARAGRAPH',
  `content` LONGTEXT NOT NULL,
  `content_hash` VARCHAR(64) NOT NULL DEFAULT '',
  `seq_no` INT NOT NULL DEFAULT 0,
  KEY `idx_kblk_doc` (`doc_id`),
  KEY `idx_kblk_key` (`block_key`),
  CONSTRAINT `fk_kblk_doc` FOREIGN KEY (`doc_id`) REFERENCES `tp_knowledge_doc` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_delivery_batch` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `requirement_id` VARCHAR(32) NULL,
  `source_system` VARCHAR(100) NOT NULL DEFAULT 'external-agent',
  `batch_type` VARCHAR(32) NOT NULL DEFAULT 'MINDMAP',
  `external_task_id` VARCHAR(128) NOT NULL DEFAULT '',
  `model_name` VARCHAR(100) NOT NULL DEFAULT '',
  `status` VARCHAR(32) NOT NULL DEFAULT 'SUCCESS',
  `prompt_tokens` INT NOT NULL DEFAULT 0,
  `completion_tokens` INT NOT NULL DEFAULT 0,
  `duration_ms` BIGINT NOT NULL DEFAULT 0,
  `trace_id` VARCHAR(128) NOT NULL DEFAULT '',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_batch_project` (`project_id`),
  KEY `idx_batch_ext` (`external_task_id`),
  CONSTRAINT `fk_batch_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_ai_test_point` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `batch_id` VARCHAR(32) NOT NULL,
  `module_id` VARCHAR(32) NULL,
  `parent_id` VARCHAR(32) NULL,
  `name` VARCHAR(500) NOT NULL,
  `category` VARCHAR(64) NOT NULL DEFAULT '正常场景',
  `priority` VARCHAR(16) NOT NULL DEFAULT 'P1',
  `verification` TEXT NOT NULL,
  KEY `idx_tp_project` (`project_id`),
  KEY `idx_tp_batch` (`batch_id`),
  CONSTRAINT `fk_tp_batch` FOREIGN KEY (`batch_id`) REFERENCES `tp_delivery_batch` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_functional_case` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `module_id` VARCHAR(32) NULL,
  `version_id` VARCHAR(32) NULL,
  `batch_id` VARCHAR(32) NULL,
  `test_point_id` VARCHAR(32) NULL,
  `case_code` VARCHAR(64) NOT NULL DEFAULT '',
  `name` VARCHAR(300) NOT NULL,
  `priority` VARCHAR(16) NOT NULL DEFAULT 'P1',
  `precondition` TEXT NOT NULL,
  `steps` JSON NOT NULL,
  `tags` JSON NOT NULL,
  `ai_created` TINYINT(1) NOT NULL DEFAULT 1,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_fc_project` (`project_id`),
  KEY `idx_fc_batch` (`batch_id`),
  KEY `idx_fc_tp` (`test_point_id`),
  CONSTRAINT `fk_fc_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_evidence_ref` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `target_type` VARCHAR(32) NOT NULL,
  `target_id` VARCHAR(32) NOT NULL,
  `doc_id` VARCHAR(32) NOT NULL,
  `block_id` VARCHAR(32) NULL,
  `quote_text` TEXT NOT NULL,
  `quote_start` INT NOT NULL DEFAULT 0,
  `quote_end` INT NOT NULL DEFAULT 0,
  `quote_hash` VARCHAR(64) NOT NULL DEFAULT '',
  KEY `idx_evidence_target` (`target_type`, `target_id`),
  KEY `idx_evidence_doc` (`doc_id`),
  CONSTRAINT `fk_evi_doc` FOREIGN KEY (`doc_id`) REFERENCES `tp_knowledge_doc` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_ui_auto_repo` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `repo_key` VARCHAR(64) NOT NULL UNIQUE,
  `git_url` VARCHAR(500) NOT NULL DEFAULT '',
  `default_branch` VARCHAR(100) NOT NULL DEFAULT 'main',
  `gitlab_project_id` VARCHAR(64) NOT NULL DEFAULT '',
  `sdk_version` VARCHAR(32) NOT NULL DEFAULT '1.0.0',
  `lint_status` VARCHAR(16) NOT NULL DEFAULT 'PASS',
  KEY `idx_uirepo_project` (`project_id`),
  CONSTRAINT `fk_uirepo_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_ui_auto_case` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `repo_id` VARCHAR(32) NOT NULL,
  `module_id` VARCHAR(32) NULL,
  `case_key` VARCHAR(255) NOT NULL,
  `name` VARCHAR(255) NOT NULL,
  `engine_type` VARCHAR(16) NOT NULL DEFAULT 'YAML',
  `tags` JSON NOT NULL,
  `owner_name` VARCHAR(64) NOT NULL DEFAULT '',
  KEY `idx_uicase_repo` (`repo_id`),
  CONSTRAINT `fk_uicase_repo` FOREIGN KEY (`repo_id`) REFERENCES `tp_ui_auto_repo` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_ui_execution_run` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `repo_id` VARCHAR(32) NULL,
  `run_key` VARCHAR(64) NOT NULL UNIQUE,
  `pipeline_id` VARCHAR(64) NOT NULL DEFAULT '',
  `branch` VARCHAR(100) NOT NULL DEFAULT 'main',
  `plan_key` VARCHAR(100) NOT NULL DEFAULT 'default',
  `trigger_type` VARCHAR(32) NOT NULL DEFAULT 'CI',
  `env_name` VARCHAR(64) NOT NULL DEFAULT 'staging',
  `runner_node` VARCHAR(100) NOT NULL DEFAULT '',
  `status` VARCHAR(32) NOT NULL DEFAULT 'PASSED',
  `total_count` INT NOT NULL DEFAULT 0,
  `passed_count` INT NOT NULL DEFAULT 0,
  `failed_count` INT NOT NULL DEFAULT 0,
  `pass_rate` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  `duration_ms` BIGINT NOT NULL DEFAULT 0,
  `report_url` VARCHAR(1000) NOT NULL DEFAULT '',
  `summary_json` JSON NOT NULL,
  `started_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `finished_at` DATETIME NULL,
  KEY `idx_uirun_project` (`project_id`),
  CONSTRAINT `fk_uirun_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_ui_case_exec_record` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `run_id` VARCHAR(32) NOT NULL,
  `ui_case_id` VARCHAR(32) NULL,
  `case_name` VARCHAR(255) NOT NULL,
  `module_name` VARCHAR(120) NOT NULL DEFAULT '',
  `engine_type` VARCHAR(16) NOT NULL DEFAULT 'YAML',
  `status` VARCHAR(32) NOT NULL DEFAULT 'PASSED',
  `retry_count` INT NOT NULL DEFAULT 0,
  `duration_ms` BIGINT NOT NULL DEFAULT 0,
  `error_category` VARCHAR(64) NOT NULL DEFAULT '',
  `error_message` TEXT NOT NULL,
  `step_snapshots` JSON NOT NULL,
  `ai_token_usage` JSON NOT NULL,
  `replay_rel_path` VARCHAR(500) NOT NULL DEFAULT '',
  KEY `idx_uirec_run` (`run_id`),
  CONSTRAINT `fk_uirec_run` FOREIGN KEY (`run_id`) REFERENCES `tp_ui_execution_run` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_delivery_artifact` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `requirement_id` VARCHAR(32) NULL,
  `batch_id` VARCHAR(32) NULL,
  `ui_run_id` VARCHAR(32) NULL,
  `artifact_type` VARCHAR(32) NOT NULL DEFAULT 'MARKDOWN',
  `render_mode` VARCHAR(32) NOT NULL DEFAULT 'MARKDOWN',
  `title` VARCHAR(255) NOT NULL,
  `producer_name` VARCHAR(120) NOT NULL DEFAULT 'external-agent',
  `storage_key` VARCHAR(500) NOT NULL DEFAULT '',
  `entry_url` VARCHAR(1000) NOT NULL DEFAULT '',
  `content_text` LONGTEXT NOT NULL,
  `summary_json` JSON NOT NULL,
  `review_status` VARCHAR(32) NOT NULL DEFAULT 'PENDING',
  `review_note` TEXT NOT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_art_project` (`project_id`),
  KEY `idx_art_type` (`artifact_type`),
  CONSTRAINT `fk_art_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_telemetry_event` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `event_id` VARCHAR(128) NOT NULL UNIQUE,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `event_name` VARCHAR(128) NOT NULL,
  `source` VARCHAR(32) NOT NULL DEFAULT 'AGENT',
  `producer_name` VARCHAR(120) NOT NULL DEFAULT '',
  `trace_id` VARCHAR(128) NOT NULL DEFAULT '',
  `dimensions` JSON NOT NULL,
  `metrics` JSON NOT NULL,
  `occurred_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_tel_project` (`project_id`),
  KEY `idx_tel_event` (`event_name`),
  KEY `idx_tel_occurred` (`occurred_at`),
  CONSTRAINT `fk_tel_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_metric_definition` (
  `metric_code` VARCHAR(64) NOT NULL PRIMARY KEY,
  `metric_name` VARCHAR(128) NOT NULL,
  `category` VARCHAR(32) NOT NULL DEFAULT 'AI_EFFICIENCY',
  `agg_formula` VARCHAR(500) NOT NULL,
  `unit` VARCHAR(32) NOT NULL DEFAULT 'count',
  `supported_dims` JSON NOT NULL,
  `description` TEXT NOT NULL,
  `enabled` TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_metric_aggregate` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `metric_code` VARCHAR(64) NOT NULL,
  `project_id` VARCHAR(32) NOT NULL,
  `version_id` VARCHAR(32) NULL,
  `granularity` VARCHAR(16) NOT NULL DEFAULT 'DAY',
  `period_key` VARCHAR(32) NOT NULL,
  `dimensions` JSON NOT NULL,
  `metric_value` DECIMAL(16,4) NOT NULL DEFAULT 0.0000,
  `computed_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_metric_agg_lookup` (`metric_code`, `project_id`, `granularity`, `period_key`),
  CONSTRAINT `fk_magg_def` FOREIGN KEY (`metric_code`) REFERENCES `tp_metric_definition` (`metric_code`) ON DELETE CASCADE,
  CONSTRAINT `fk_magg_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_project_env_var` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `env_name` VARCHAR(32) NOT NULL DEFAULT 'staging',
  `var_key` VARCHAR(128) NOT NULL,
  `var_value` TEXT NOT NULL,
  `is_secret` TINYINT(1) NOT NULL DEFAULT 0,
  `description` VARCHAR(300) NOT NULL DEFAULT '',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY `idx_proj_env_lookup` (`project_id`, `env_name`, `var_key`),
  CONSTRAINT `fk_penv_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_process_record` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `record_uid` VARCHAR(128) NOT NULL UNIQUE,
  `project_id` VARCHAR(32) NOT NULL,
  `source_system` VARCHAR(64) NOT NULL DEFAULT 'AUTOWONDER',
  `actor_type` VARCHAR(32) NOT NULL DEFAULT 'DIGITAL_HUMAN',
  `actor_name` VARCHAR(120) NOT NULL,
  `stage` VARCHAR(64) NOT NULL,
  `action_type` VARCHAR(64) NOT NULL,
  `domain_module` VARCHAR(120) NOT NULL DEFAULT 'default',
  `status` VARCHAR(32) NOT NULL DEFAULT 'SUCCESS',
  `summary` VARCHAR(500) NOT NULL DEFAULT '',
  `duration_ms` BIGINT NOT NULL DEFAULT 0,
  `input_tokens` INT NOT NULL DEFAULT 0,
  `output_tokens` INT NOT NULL DEFAULT 0,
  `output_count` INT NOT NULL DEFAULT 0,
  `passed_count` INT NOT NULL DEFAULT 0,
  `failed_count` INT NOT NULL DEFAULT 0,
  `adopted_count` INT NOT NULL DEFAULT 0,
  `trace_id` VARCHAR(128) NOT NULL DEFAULT '',
  `external_ref_id` VARCHAR(128) NOT NULL DEFAULT '',
  `extra_dims` JSON NOT NULL,
  `extra_metrics` JSON NOT NULL,
  `raw_payload` JSON NOT NULL,
  `occurred_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `occurred_date` VARCHAR(10) NOT NULL,
  KEY `idx_proc_proj_date` (`project_id`, `occurred_date`),
  KEY `idx_proc_proj_actor_stage` (`project_id`, `actor_name`, `stage`),
  KEY `idx_proc_source` (`source_system`),
  KEY `idx_proc_status` (`status`),
  CONSTRAINT `fk_proc_project` FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 配置中心。project_id 为空表示全平台，密文为空表示待补充的必填项。
CREATE TABLE IF NOT EXISTS `tp_config_variable` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NULL,
  `var_key` VARCHAR(128) NOT NULL,
  `encrypted_value` LONGTEXT NULL,
  `visibility` VARCHAR(20) NOT NULL,
  `variable_type` VARCHAR(8) NOT NULL,
  `protected` TINYINT(1) NOT NULL,
  `expand` TINYINT(1) NOT NULL,
  `required` TINYINT(1) NOT NULL,
  `description` VARCHAR(300) NOT NULL,
  `revision` INT NOT NULL,
  `updated_at` DATETIME NOT NULL,
  KEY `ix_tp_config_variable_project_id` (`project_id`),
  FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_config_target` (
  `slot` VARCHAR(161) COLLATE utf8mb4_bin NOT NULL,
  `env_name` VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
  `variable_id` VARCHAR(32) NOT NULL,
  PRIMARY KEY (`slot`, `env_name`),
  KEY `ix_tp_config_target_variable_id` (`variable_id`),
  FOREIGN KEY (`variable_id`) REFERENCES `tp_config_variable` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_config_token` (
  `id` VARCHAR(32) NOT NULL PRIMARY KEY,
  `project_id` VARCHAR(32) NOT NULL,
  `digest` VARCHAR(64) NOT NULL UNIQUE,
  `name` VARCHAR(80) NOT NULL,
  `purpose` VARCHAR(12) NOT NULL,
  `env_name` VARCHAR(64) NOT NULL,
  `protected` TINYINT(1) NOT NULL,
  `expires_at` DATETIME NOT NULL,
  KEY `ix_tp_config_token_project_id` (`project_id`),
  FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tp_config_gitlab` (
  `gitlab_id` VARCHAR(32) NOT NULL,
  `env_name` VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
  `project_id` VARCHAR(32) NOT NULL,
  `protected_only` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`gitlab_id`, `env_name`),
  KEY `ix_tp_config_gitlab_project_id` (`project_id`),
  FOREIGN KEY (`project_id`) REFERENCES `tp_project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
