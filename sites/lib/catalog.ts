import {z} from 'zod';
import {Fault} from './commerce';
import {allow,boundedJSON,reply,Actor} from './access';
export async function validateCatalogProduct(db:D1Database,p:any,id?:string){
 if(p.brand_id){const c=await db.prepare('SELECT * FROM catalog_categories WHERE id=? AND parent_id IS NULL').bind(p.brand_id).first();if(!c)throw new Fault(400,'대분류 브랜드를 확인해 주세요.');}
 if(p.type_id){const c=await db.prepare('SELECT * FROM catalog_categories WHERE id=? AND parent_id=?').bind(p.type_id,p.brand_id).first();if(!c)throw new Fault(400,'선택한 브랜드의 중분류를 선택하세요.');}
 if(p.primary_photo&&!p.photo_ids?.includes(p.primary_photo))throw new Fault(400,'대표 사진은 등록한 사진 중에서 선택하세요.');
 for(const aid of p.photo_ids||[]){if(!id||!await db.prepare("SELECT 1 FROM assets WHERE id=? AND product_id=? AND kind='original'").bind(aid,id).first())throw new Fault(400,'해당 상품의 원본 사진만 연결할 수 있습니다.');}
}
export async function categoriesAPI(request:Request,db:D1Database,actor:Actor){
 allow(actor,'admin','md');const b=z.object({id:z.string().uuid().optional(),name:z.string().trim().min(1).max(60),parent_id:z.string().uuid().nullable(),revision:z.number().int().nonnegative()}).strict().parse(await boundedJSON(request));
 if(b.parent_id&&!await db.prepare('SELECT 1 FROM catalog_categories WHERE id=? AND parent_id IS NULL').bind(b.parent_id).first())throw new Fault(400,'상위 브랜드를 선택하세요.');
 if(b.id){const old=await db.prepare('SELECT * FROM catalog_categories WHERE id=?').bind(b.id).first<any>();if(!old||old.parent_id!==b.parent_id)throw new Fault(400,'분류의 상위 관계는 변경할 수 없습니다.');}
 const duplicate=await db.prepare("SELECT 1 FROM catalog_categories WHERE name=? COLLATE NOCASE AND COALESCE(parent_id,'')=COALESCE(?,'') AND id<>?").bind(b.name,b.parent_id,b.id||'').first();if(duplicate)throw new Fault(409,'같은 이름의 분류가 있습니다.');
 const id=b.id||crypto.randomUUID();const result=b.id?await db.prepare('UPDATE catalog_categories SET name=?,revision=revision+1 WHERE id=? AND revision=? AND NOT EXISTS(SELECT 1 FROM catalog_categories WHERE name=? COLLATE NOCASE AND COALESCE(parent_id,?)=COALESCE(?,?) AND id<>?)').bind(b.name,id,b.revision,b.name,'',b.parent_id,'',id).run():await db.prepare('INSERT INTO catalog_categories(id,name,parent_id) SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM catalog_categories WHERE name=? COLLATE NOCASE AND COALESCE(parent_id,?)=COALESCE(?,?))').bind(id,b.name,b.parent_id,b.name,'',b.parent_id,'').run();
 if(!result.meta.changes)throw new Fault(409,'분류가 변경됐습니다. 다시 불러오세요.');return reply(await db.prepare('SELECT * FROM catalog_categories WHERE id=?').bind(id).first());
}
