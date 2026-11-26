CREATE TABLE `assets` (
	`id` text PRIMARY KEY NOT NULL,
	`product_id` text NOT NULL,
	`kind` text NOT NULL,
	`key` text NOT NULL,
	`hash` text NOT NULL,
	`mime` text NOT NULL,
	`size` integer NOT NULL,
	`data` text NOT NULL,
	`created` text NOT NULL,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE UNIQUE INDEX `assets_key_unique` ON `assets` (`key`);--> statement-breakpoint
CREATE TABLE `drafts` (
	`id` text PRIMARY KEY NOT NULL,
	`product_id` text NOT NULL,
	`channel` text NOT NULL,
	`body` text NOT NULL,
	`created` text NOT NULL,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE TABLE `movements` (
	`id` text PRIMARY KEY NOT NULL,
	`product_id` text NOT NULL,
	`qty` integer NOT NULL,
	`reason` text NOT NULL,
	`created` text NOT NULL,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE TABLE `products` (
	`id` text PRIMARY KEY NOT NULL,
	`data` text NOT NULL,
	`stock` integer NOT NULL,
	`revision` integer DEFAULT 1 NOT NULL,
	`created` text NOT NULL,
	CONSTRAINT "stock_nonnegative" CHECK("products"."stock" >= 0)
);
--> statement-breakpoint
CREATE TABLE `restore_claims` (
	`id` text PRIMARY KEY NOT NULL
);
--> statement-breakpoint
CREATE TABLE `sales` (
	`id` text PRIMARY KEY NOT NULL,
	`product_id` text NOT NULL,
	`qty` integer NOT NULL,
	`data` text NOT NULL,
	`status` text NOT NULL,
	`created` text NOT NULL,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action,
	CONSTRAINT "sale_qty" CHECK("sales"."qty">0),
	CONSTRAINT "sale_status" CHECK("sales"."status" IN ('complete','cancelled'))
);
--> statement-breakpoint
CREATE TABLE `templates` (
	`id` text PRIMARY KEY NOT NULL,
	`data` text NOT NULL,
	`locked` integer DEFAULT 0 NOT NULL,
	`version` integer DEFAULT 1 NOT NULL
);
--> statement-breakpoint
CREATE TRIGGER restore_empty BEFORE INSERT ON restore_claims BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM products) OR EXISTS(SELECT 1 FROM templates) OR EXISTS(SELECT 1 FROM assets) OR EXISTS(SELECT 1 FROM sales) OR EXISTS(SELECT 1 FROM movements) OR EXISTS(SELECT 1 FROM drafts) THEN RAISE(ABORT,'Restore requires empty database') END;
END;
--> statement-breakpoint
CREATE TRIGGER sale_stock AFTER INSERT ON sales WHEN NEW.status='complete' AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN
 UPDATE products SET stock=stock-NEW.qty,revision=revision+1 WHERE id=NEW.product_id;
END;
--> statement-breakpoint
CREATE TRIGGER cancel_stock AFTER UPDATE OF status ON sales WHEN OLD.status='complete' AND NEW.status='cancelled' AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN
 UPDATE products SET stock=stock+NEW.qty,revision=revision+1 WHERE id=NEW.product_id;
END;
--> statement-breakpoint
CREATE TRIGGER receive_stock AFTER INSERT ON movements WHEN NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN
 UPDATE products SET stock=stock+NEW.qty,revision=revision+1 WHERE id=NEW.product_id;
END;
