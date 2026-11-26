import { sqliteTable, text, integer, check } from 'drizzle-orm/sqlite-core';
import { sql } from 'drizzle-orm';
export const products = sqliteTable('products', {
 id: text().primaryKey(), data: text().notNull(), stock: integer().notNull(), revision: integer().notNull().default(1), created: text().notNull()
}, t=>[check('stock_nonnegative',sql`${t.stock} >= 0`)]);
export const templates = sqliteTable('templates', {
 id: text().primaryKey(), data: text().notNull(), locked: integer().notNull().default(0), version: integer().notNull().default(1)
});
export const assets = sqliteTable('assets', {
 id: text().primaryKey(), productId: text('product_id').notNull().references(()=>products.id), kind: text().notNull(),
 key: text().notNull().unique(), hash: text().notNull(), mime: text().notNull(), size: integer().notNull(), data: text().notNull(), created: text().notNull()
});
export const sales = sqliteTable('sales', {
 id: text().primaryKey(), productId: text('product_id').notNull().references(()=>products.id), qty: integer().notNull(),
 data: text().notNull(), status: text().notNull(), created: text().notNull()
}, t=>[check('sale_qty',sql`${t.qty}>0`),check('sale_status',sql`${t.status} IN ('complete','cancelled')`)]);
export const movements = sqliteTable('movements', {
 id: text().primaryKey(), productId: text('product_id').notNull().references(()=>products.id), qty: integer().notNull(), reason: text().notNull(), created: text().notNull()
});
export const drafts = sqliteTable('drafts', {
 id: text().primaryKey(), productId: text('product_id').notNull().references(()=>products.id), channel: text().notNull(), body: text().notNull(), created: text().notNull()
});
export const restoreClaims = sqliteTable('restore_claims', {id:text().primaryKey()});

export * from './ax-schema';

export * from './shop-schema';

export * from './catalog-schema';

export * from './purchase-schema';
