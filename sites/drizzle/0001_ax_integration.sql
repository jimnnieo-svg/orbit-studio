CREATE TABLE `ax_batches` (
	`id` text PRIMARY KEY NOT NULL,
	`status` text NOT NULL,
	`created_at` text NOT NULL,
	`actor` text NOT NULL,
	`approved_at` text
);
--> statement-breakpoint
CREATE TABLE `ax_clock` (
	`id` integer PRIMARY KEY NOT NULL,
	`revision` integer DEFAULT 0 NOT NULL
);
--> statement-breakpoint
CREATE TABLE `ax_events` (
	`id` text PRIMARY KEY NOT NULL,
	`batch_id` text,
	`order_id` text,
	`actor` text NOT NULL,
	`action` text NOT NULL,
	`detail` text NOT NULL,
	`created_at` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `ax_files` (
	`id` text PRIMARY KEY NOT NULL,
	`batch_id` text NOT NULL,
	`channel` text NOT NULL,
	`filename` text NOT NULL,
	`sha256` text NOT NULL,
	`error` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `ax_file_hash` ON `ax_files` (`channel`,`sha256`);--> statement-breakpoint
CREATE TABLE `ax_guards` (
	`id` text PRIMARY KEY NOT NULL,
	`valid` integer NOT NULL
);
--> statement-breakpoint
CREATE TABLE `ax_mappings` (
	`id` text PRIMARY KEY NOT NULL,
	`mapping` text NOT NULL,
	`updated_at` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `ax_orders` (
	`id` text PRIMARY KEY NOT NULL,
	`channel` text NOT NULL,
	`order_id` text NOT NULL,
	`line_id` text NOT NULL,
	`product_id` text NOT NULL,
	`sale_id` text NOT NULL,
	`data` text NOT NULL,
	`status` text NOT NULL,
	`expected_settlement` integer NOT NULL,
	`actual_settlement` integer,
	`version` integer DEFAULT 1 NOT NULL,
	`updated_at` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `ax_order_key` ON `ax_orders` (`channel`,`order_id`,`line_id`);--> statement-breakpoint
CREATE TABLE `ax_rows` (
	`id` text PRIMARY KEY NOT NULL,
	`batch_id` text NOT NULL,
	`file_id` text NOT NULL,
	`row_number` integer NOT NULL,
	`data` text NOT NULL,
	`outcome` text NOT NULL,
	`error` text NOT NULL,
	`revision` integer DEFAULT 1 NOT NULL
);
--> statement-breakpoint
CREATE TABLE `backup_jobs` (
	`id` text PRIMARY KEY NOT NULL,
	`data` text NOT NULL,
	`created` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `members` (
	`id` text PRIMARY KEY NOT NULL,
	`role` text NOT NULL,
	`name` text NOT NULL,
	`revision` integer DEFAULT 1 NOT NULL
);
--> statement-breakpoint
CREATE TABLE `restore_jobs` (
	`id` text PRIMARY KEY NOT NULL,
	`data` text NOT NULL,
	`status` text NOT NULL,
	`created` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `restore_parts` (
	`id` text PRIMARY KEY NOT NULL,
	`job_id` text NOT NULL,
	`asset_id` text NOT NULL,
	`key` text NOT NULL,
	`hash` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `restore_asset_once` ON `restore_parts` (`job_id`,`asset_id`);
--> statement-breakpoint
CREATE TRIGGER ax_guard_valid BEFORE INSERT ON ax_guards WHEN NEW.valid<>1 BEGIN SELECT RAISE(ABORT,'Concurrent update'); END;
--> statement-breakpoint
CREATE UNIQUE INDEX restore_one_active ON restore_jobs(status) WHERE status='staging';
--> statement-breakpoint
DROP TRIGGER restore_empty;
--> statement-breakpoint
CREATE TRIGGER restore_empty BEFORE INSERT ON restore_claims BEGIN SELECT CASE WHEN EXISTS(SELECT 1 FROM products) OR EXISTS(SELECT 1 FROM templates) OR EXISTS(SELECT 1 FROM assets) OR EXISTS(SELECT 1 FROM sales) OR EXISTS(SELECT 1 FROM movements) OR EXISTS(SELECT 1 FROM drafts) OR EXISTS(SELECT 1 FROM ax_mappings) OR EXISTS(SELECT 1 FROM ax_batches) OR EXISTS(SELECT 1 FROM ax_files) OR EXISTS(SELECT 1 FROM ax_rows) OR EXISTS(SELECT 1 FROM ax_orders) OR EXISTS(SELECT 1 FROM ax_events) THEN RAISE(ABORT,'Restore requires empty database') END; END;
--> statement-breakpoint
CREATE TRIGGER restore_begin_empty BEFORE INSERT ON restore_jobs BEGIN SELECT CASE WHEN EXISTS(SELECT 1 FROM products) OR EXISTS(SELECT 1 FROM templates) OR EXISTS(SELECT 1 FROM assets) OR EXISTS(SELECT 1 FROM sales) OR EXISTS(SELECT 1 FROM movements) OR EXISTS(SELECT 1 FROM drafts) OR EXISTS(SELECT 1 FROM ax_mappings) OR EXISTS(SELECT 1 FROM ax_batches) OR EXISTS(SELECT 1 FROM ax_files) OR EXISTS(SELECT 1 FROM ax_rows) OR EXISTS(SELECT 1 FROM ax_orders) OR EXISTS(SELECT 1 FROM ax_events) THEN RAISE(ABORT,'Restore requires empty database') END; END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_products_insert BEFORE INSERT ON products WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_products_update BEFORE UPDATE ON products WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_products_delete BEFORE DELETE ON products WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_templates_insert BEFORE INSERT ON templates WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_templates_update BEFORE UPDATE ON templates WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_templates_delete BEFORE DELETE ON templates WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_assets_insert BEFORE INSERT ON assets WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_assets_update BEFORE UPDATE ON assets WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_assets_delete BEFORE DELETE ON assets WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_sales_insert BEFORE INSERT ON sales WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_sales_update BEFORE UPDATE ON sales WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_sales_delete BEFORE DELETE ON sales WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_movements_insert BEFORE INSERT ON movements WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_movements_update BEFORE UPDATE ON movements WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_movements_delete BEFORE DELETE ON movements WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_drafts_insert BEFORE INSERT ON drafts WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_drafts_update BEFORE UPDATE ON drafts WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_drafts_delete BEFORE DELETE ON drafts WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_mappings_insert BEFORE INSERT ON ax_mappings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_mappings_update BEFORE UPDATE ON ax_mappings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_mappings_delete BEFORE DELETE ON ax_mappings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_batches_insert BEFORE INSERT ON ax_batches WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_batches_update BEFORE UPDATE ON ax_batches WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_batches_delete BEFORE DELETE ON ax_batches WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_files_insert BEFORE INSERT ON ax_files WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_files_update BEFORE UPDATE ON ax_files WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_files_delete BEFORE DELETE ON ax_files WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_rows_insert BEFORE INSERT ON ax_rows WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_rows_update BEFORE UPDATE ON ax_rows WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_rows_delete BEFORE DELETE ON ax_rows WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_orders_insert BEFORE INSERT ON ax_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_orders_update BEFORE UPDATE ON ax_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_orders_delete BEFORE DELETE ON ax_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_events_insert BEFORE INSERT ON ax_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_events_update BEFORE UPDATE ON ax_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
--> statement-breakpoint
CREATE TRIGGER restore_freeze_ax_events_delete BEFORE DELETE ON ax_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
