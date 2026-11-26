CREATE TABLE `purchase_captures` (
	`id` text PRIMARY KEY NOT NULL,
	`order_id` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `purchase_lines` (
	`id` text PRIMARY KEY NOT NULL,
	`order_id` text NOT NULL,
	`product_id` text NOT NULL,
	`qty` integer NOT NULL,
	`data` text NOT NULL,
	`status` text NOT NULL,
	`movement_id` text NOT NULL,
	`received_at` text
);
--> statement-breakpoint
CREATE TABLE `purchase_orders` (
	`id` text PRIMARY KEY NOT NULL,
	`order_key` text NOT NULL,
	`request_id` text NOT NULL,
	`request_hash` text NOT NULL,
	`data` text NOT NULL,
	`created` text NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `purchase_order_key` ON `purchase_orders` (`order_key`);--> statement-breakpoint
CREATE UNIQUE INDEX `purchase_request_id` ON `purchase_orders` (`request_id`);--> statement-breakpoint
CREATE TABLE `purchase_rules` (
	`id` text PRIMARY KEY NOT NULL,
	`keyword` text NOT NULL,
	`brand_id` text NOT NULL,
	`type_id` text NOT NULL,
	`updated` text NOT NULL
);
