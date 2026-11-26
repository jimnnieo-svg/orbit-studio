import {sqliteTable,text,integer,uniqueIndex} from 'drizzle-orm/sqlite-core';
export const purchaseOrders=sqliteTable('purchase_orders',{id:text().primaryKey(),order_key:text().notNull(),request_id:text().notNull(),request_hash:text().notNull(),data:text().notNull(),created:text().notNull()},t=>[uniqueIndex('purchase_order_key').on(t.order_key),uniqueIndex('purchase_request_id').on(t.request_id)]);
export const purchaseCaptures=sqliteTable('purchase_captures',{id:text().primaryKey(),order_id:text().notNull()});
export const purchaseLines=sqliteTable('purchase_lines',{id:text().primaryKey(),order_id:text().notNull(),product_id:text().notNull(),qty:integer().notNull(),data:text().notNull(),status:text().notNull(),movement_id:text().notNull(),received_at:text()});
export const purchaseRules=sqliteTable('purchase_rules',{id:text().primaryKey(),keyword:text().notNull(),supplier_id:text(),brand_id:text().notNull(),type_id:text().notNull(),updated:text().notNull()});

export const purchaseSuppliers=sqliteTable('purchase_suppliers',{id:text().primaryKey(),name:text().notNull(),data:text().notNull(),revision:integer().notNull().default(1)});

export const purchaseEvents=sqliteTable('purchase_events',{id:text().primaryKey(),data:text().notNull(),created:text().notNull()});
