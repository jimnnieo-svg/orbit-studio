"""Small synthetic procurement fixtures. No real purchases or personal data."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import io,json,zipfile,csv
from xml.sax.saxutils import escape
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'tests/fixtures/purchases'; OUT.mkdir(parents=True,exist_ok=True)
def text_doc(number='IMG-001', names=('치이카와 아크릴 키링','쿠로미 샤프'), wrong=False):
 return ['가상 사입 테스트 · 실제 거래 아님','구매처: ORBIT SAMPLE','주문번호: '+number,'구매일: 2026-11-27','통화: KRW','배송비: 2500원','공통 할인: 500원','기타 비용: 0원','총 결제금액: 11000원', '상품명: '+names[0],'옵션: 블루','수량: '+('9' if wrong else '2'),'표시 단가: 3000원','개별 할인: 0원','상품별 결제금액: 6000원','상품명: '+names[1],'옵션: 블랙','수량: 1','표시 단가: 3000원','개별 할인: 0원','상품별 결제금액: 3000원']
def image_doc(name,lines):
 im=Image.new('RGB',(1500,140+len(lines)*64),'white');d=ImageDraw.Draw(im);font=ImageFont.truetype('C:/Windows/Fonts/malgun.ttf',34)
 for i,s in enumerate(lines):d.text((65,65+i*64),s,font=font,fill='#151515')
 im.save(OUT/name);return im
def pdf(name,pages):
 objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'];ids=[]
 for page in pages:
  pid=len(objs)+1;ids.append(pid);cid=pid+1
  if isinstance(page,Image.Image):
   b=io.BytesIO();page.save(b,format='JPEG',quality=90);jpg=b.getvalue();iid=pid+2
   stream=b'q 580 0 0 780 10 10 cm /Im0 Do Q'
   objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /XObject << /Im0 {iid} 0 R >> >> /Contents {cid} 0 R >>'.encode());objs.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream');objs.append(f'<< /Type /XObject /Subtype /Image /Width {page.width} /Height {page.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jpg)} >>\nstream\n'.encode()+jpg+b'\nendstream')
  else:
   def esc(s):return s.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
   stream=('BT /F1 13 Tf 30 770 Td 25 TL '+ ' '.join(('' if i==0 else 'T* ')+f'({esc(s if isinstance(s,str) else chr(32))}) Tj' for i,s in enumerate(page))+' ET').encode()
   if page and isinstance(page[0],tuple):stream=(' '.join(f'BT /F1 13 Tf 1 0 0 1 {x} {y} Tm ({esc(t)}) Tj ET' for x,y,t in page)).encode()
   objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>'.encode());objs.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
 objs[1]=f'<< /Type /Pages /Count {len(ids)} /Kids [{" ".join(str(i)+" 0 R" for i in ids)}] >>'.encode();data=b'%PDF-1.4\n';offset=[0]
 for i,obj in enumerate(objs,1):offset.append(len(data));data+=f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
 x=len(data);data+=f'xref\n0 {len(objs)+1}\n0000000000 65535 f \n'.encode()+b''.join(f'{n:010d} 00000 n \n'.encode() for n in offset[1:])+f'trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF'.encode();(OUT/name).write_bytes(data)
def english(number,name='Sample Keyring',qty=2,amount=6000,total=8000):
 return ['SYNTHETIC PROCUREMENT TEST','Store: ORBIT SAMPLE','Order number: '+number,'Purchase date: 2026-11-27','Currency: KRW','Shipping: 2500','Order discount: 500','Other cost: 0','Total paid: '+str(total),'Product name: '+name,'Option: Blue','Quantity: '+str(qty),'Item paid: '+str(amount)]
pdf('table.pdf',[[(30,770-i*25,t) for i,t in enumerate(english('TABLE-001')[:9])]+[(30,500,'Productname'),(260,500,'Qty'),(350,500,'Amount'),(30,470,'Sample Keyring'),(260,470,'2'),(350,470,'6000')]])
img=image_doc('screenshot.png',text_doc());pdf('scanned.pdf',[img]);pdf('statement.pdf',[english('PDF-001')]);pdf('multipage.pdf',[english('MULTI-001','Sample Keyring',2,6000,11000),english('MULTI-001','Sample Pen',1,3000,11000),english('MULTI-001','Sample Pen',1,3000,11000)])
image_doc('wrong-quantity.png',text_doc('WRONG-001',wrong=True));image_doc('receipt.png',['가상 영수증','구매처: ORBIT SAMPLE','주문번호: TAX-001','구매일: 2026-11-27','통화: KRW','부가세 포함','부가세: 1000원','공급가액: 10000원','배송비: 0원','공통 할인: 1000원','기타 비용: 0원','총 결제금액: 10000원','상품명: 산리오 피규어','옵션: 핑크','수량: 1','상품별 결제금액: 11000원'])
pdf('foreign.pdf',[s.replace('Currency: KRW','Currency: USD').replace('Shipping: 2500','Shipping: 3.00').replace('Order discount: 500','Order discount: 0').replace('Total paid: 8000','Total paid: 23.00').replace('Item paid: 6000','Item paid: 20.00') for s in []]) if False else None
pdf('foreign.pdf',[[s.replace('Currency: KRW','Currency: USD').replace('Shipping: 2500','Shipping: 3.00').replace('Order discount: 500','Order discount: 0').replace('Total paid: 8000','Total paid: 23.00').replace('Item paid: 6000','Item paid: 20.00') for s in english('FX-001')]])
headers=['사입처','구매번호','구매일','상품명','상품코드','옵션','수량','상품금액','통화','배송비','공통할인','기타비용','최종결제금액']
row=['ORBIT SAMPLE','XLS-A','2026-11-27','치이카와 아크릴 키링','TEST-K','블루',2,6000,'KRW',2500,500,0,8000]
def xlsx(name,sheets):
 def col(n):
  s=''
  while n:n,k=divmod(n-1,26);s=chr(65+k)+s
  return s
 with zipfile.ZipFile(OUT/name,'w',zipfile.ZIP_DEFLATED) as z:
  z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/></Types>')
  z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'+''.join(f'<sheet name="Sheet{i}" sheetId="{i}" r:id="rId{i}"/>' for i in range(1,len(sheets)+1))+'</sheets></workbook>')
  z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(sheets)+1))+'</Relationships>')
  for i,rows in enumerate(sheets,1):z.writestr(f'xl/worksheets/sheet{i}.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(f'<row r="{r}">'+''.join(f'<c r="{col(c)}{r}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>' for c,v in enumerate(vals,1))+'</row>' for r,vals in enumerate(rows,1))+'</sheetData></worksheet>')
xlsx('supplier-a.xlsx',[[headers,row,['','','','합계','','','',6000]]]);h2=['supplier','orderno','date','productname','sku','option','qty','amount','currency','shipping','orderdiscount','othercost','totalpaid'];r2=row.copy();r2[1]='XLS-B';xlsx('supplier-b.xlsx',[[h2,r2]])
h3=['공급업체','문서번호','거래일','품명','품번','규격','구매수량','매입금액','통화','사입배송비','쿠폰','기타비용','주문총액'];r3=row.copy();r3[1]='XLS-C';r4=row.copy();r4[1]='XLS-C2';r4[3]='쿠로미 샤프';xlsx('supplier-c.xlsx',[[h3,r3],[h3,r4]])
with (OUT/'supplier.csv').open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows([headers,[*row[:1],'CSV-001',*row[2:]]])
expected={'table.pdf':[['Sample Keyring',2,6000]],'screenshot.png':[['치이카와 아크릴 키링',2,6000],['쿠로미 샤프',1,3000]],'scanned.pdf':[['치이카와 아크릴 키링',2,6000],['쿠로미 샤프',1,3000]],'statement.pdf':[['Sample Keyring',2,6000]],'multipage.pdf':[['Sample Keyring',2,6000],['Sample Pen',1,3000]],'receipt.png':[['산리오 피규어',1,11000]],'foreign.pdf':[['Sample Keyring',2,2000]],'wrong-quantity.png':[['치이카와 아크릴 키링',9,6000],['쿠로미 샤프',1,3000]],'supplier-a.xlsx':[[row[3],2,6000]],'supplier-b.xlsx':[[row[3],2,6000]],'supplier-c.xlsx':[[row[3],2,6000],['쿠로미 샤프',2,6000]],'supplier.csv':[[row[3],2,6000]]}
(OUT/'expected.json').write_text(json.dumps(expected,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'files':len(list(OUT.iterdir())),'bytes':sum(p.stat().st_size for p in OUT.iterdir())}))
