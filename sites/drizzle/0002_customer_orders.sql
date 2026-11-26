CREATE TABLE `shop_events` (
	`id` text PRIMARY KEY NOT NULL,
	`order_id` text NOT NULL,
	`action` text NOT NULL,
	`actor` text NOT NULL,
	`created` text NOT NULL,
	FOREIGN KEY (`order_id`) REFERENCES `shop_orders`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE TABLE `shop_lines` (
	`id` text PRIMARY KEY NOT NULL,
	`order_id` text NOT NULL,
	`product_id` text NOT NULL,
	`qty` integer NOT NULL,
	`data` text NOT NULL,
	`sale_id` text NOT NULL,
	FOREIGN KEY (`order_id`) REFERENCES `shop_orders`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action,
	CONSTRAINT "shop_line_qty" CHECK("shop_lines"."qty">0)
);
--> statement-breakpoint
CREATE UNIQUE INDEX `shop_lines_sale_id_unique` ON `shop_lines` (`sale_id`);--> statement-breakpoint
CREATE UNIQUE INDEX `shop_order_product` ON `shop_lines` (`order_id`,`product_id`);--> statement-breakpoint
CREATE TABLE `shop_listings` (
	`id` text PRIMARY KEY NOT NULL,
	`asset_id` text,
	`enabled` integer DEFAULT 0 NOT NULL,
	FOREIGN KEY (`id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`asset_id`) REFERENCES `assets`(`id`) ON UPDATE no action ON DELETE no action,
	CONSTRAINT "shop_enabled" CHECK("shop_listings"."enabled" IN (0,1))
);
--> statement-breakpoint
CREATE TABLE `shop_orders` (
	`id` text PRIMARY KEY NOT NULL,
	`customer_id` text NOT NULL,
	`request_key` text NOT NULL,
	`request_hash` text NOT NULL,
	`status` text NOT NULL,
	`delivery` text NOT NULL,
	`shipping_method` text NOT NULL,
	`shipping_charged` integer NOT NULL,
	`shipping_actual` integer DEFAULT 0 NOT NULL,
	`payment_reference` text,
	`carrier` text,
	`tracking` text,
	`actual_settlement` integer,
	`expires_at` text NOT NULL,
	`created` text NOT NULL,
	`version` integer DEFAULT 1 NOT NULL,
	CONSTRAINT "shop_status" CHECK("shop_orders"."status" IN ('awaiting_payment','paid','preparing','shipped','completed','cancelled','returned','expired'))
);
--> statement-breakpoint
CREATE UNIQUE INDEX `shop_request_key` ON `shop_orders` (`customer_id`,`request_key`);--> statement-breakpoint
CREATE INDEX `shop_customer_orders` ON `shop_orders` (`customer_id`,`created`);--> statement-breakpoint
CREATE INDEX `shop_expiry` ON `shop_orders` (`status`,`expires_at`);--> statement-breakpoint
CREATE TABLE `shop_rate` (
	`id` text PRIMARY KEY NOT NULL,
	`window` integer NOT NULL,
	`count` integer NOT NULL
);
--> statement-breakpoint
CREATE TABLE `shop_reservations` (
	`id` text PRIMARY KEY NOT NULL,
	`product_id` text NOT NULL,
	`order_id` text NOT NULL,
	`qty` integer NOT NULL,
	FOREIGN KEY (`id`) REFERENCES `shop_lines`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`product_id`) REFERENCES `products`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`order_id`) REFERENCES `shop_orders`(`id`) ON UPDATE no action ON DELETE no action,
	CONSTRAINT "shop_reservation_qty" CHECK("shop_reservations"."qty">0)
);
--> statement-breakpoint
CREATE INDEX `shop_reserved_product` ON `shop_reservations` (`product_id`);
--> statement-breakpoint
CREATE TRIGGER shop_reserve_guard BEFORE INSERT ON shop_reservations WHEN NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN
 SELECT CASE WHEN NEW.qty>(SELECT stock FROM products WHERE id=NEW.product_id)-COALESCE((SELECT SUM(qty) FROM shop_reservations WHERE product_id=NEW.product_id),0) THEN RAISE(ABORT,'Reserved stock unavailable') END;
END;
--> statement-breakpoint
CREATE TRIGGER shop_stock_guard BEFORE UPDATE OF stock ON products WHEN NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN
 SELECT CASE WHEN NEW.stock<COALESCE((SELECT SUM(qty) FROM shop_reservations WHERE product_id=NEW.id),0) THEN RAISE(ABORT,'Reserved stock protected') END;
END;
--> statement-breakpoint
CREATE TRIGGER shop_release AFTER UPDATE OF status ON shop_orders WHEN OLD.status='awaiting_payment' AND NEW.status<>'awaiting_payment' BEGIN DELETE FROM shop_reservations WHERE order_id=NEW.id; END;
--> statement-breakpoint
CREATE TRIGGER shop_expiry_event AFTER UPDATE OF status ON shop_orders WHEN NEW.status='expired' AND OLD.status='awaiting_payment' BEGIN INSERT INTO shop_events(id,order_id,action,actor,created) VALUES(lower(hex(randomblob(16))),NEW.id,'expired','system',strftime('%Y-%m-%dT%H:%M:%fZ','now')); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_listings_INSERT BEFORE INSERT ON shop_listings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_listings_UPDATE BEFORE UPDATE ON shop_listings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_listings_DELETE BEFORE DELETE ON shop_listings WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_orders_INSERT BEFORE INSERT ON shop_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_orders_UPDATE BEFORE UPDATE ON shop_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_orders_DELETE BEFORE DELETE ON shop_orders WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_lines_INSERT BEFORE INSERT ON shop_lines WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_lines_UPDATE BEFORE UPDATE ON shop_lines WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_lines_DELETE BEFORE DELETE ON shop_lines WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_reservations_INSERT BEFORE INSERT ON shop_reservations WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_reservations_UPDATE BEFORE UPDATE ON shop_reservations WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_reservations_DELETE BEFORE DELETE ON shop_reservations WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_events_INSERT BEFORE INSERT ON shop_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_events_UPDATE BEFORE UPDATE ON shop_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;

--> statement-breakpoint
CREATE TRIGGER freeze_shop_events_DELETE BEFORE DELETE ON shop_events WHEN EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging') AND NOT EXISTS(SELECT 1 FROM restore_claims) BEGIN SELECT RAISE(ABORT,'Restore in progress'); END;
