import {sqliteTable,text,integer} from 'drizzle-orm/sqlite-core';
export const catalogCategories=sqliteTable('catalog_categories',{id:text().primaryKey(),name:text().notNull(),parentId:text('parent_id'),revision:integer().notNull().default(1)});
