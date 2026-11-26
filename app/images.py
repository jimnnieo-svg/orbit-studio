"""Original-pixel image handling and fixed graphic poster composer.

Never uses a generative image model: transformed pixels come from uploaded originals.
"""
import hashlib
import io
import json
import math
import uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter
from .db import path_for, ROOT
from . import storage

ALLOWED = {'pink', 'cream', 'lavender', 'sky', 'mint'}
THEMES = {
    'pink': {'bg':'#fff3f8','check':'#ffdeeb','border':'#f4a9c9','hot':'#ef5289','text':'#6d3f4b'},
    'cream': {'bg':'#fff9ef','check':'#fae6d4','border':'#efbca5','hot':'#df7f6a','text':'#75483b'},
    'lavender': {'bg':'#f8f2ff','check':'#ece0fc','border':'#bfa7ed','hot':'#966ace','text':'#5d427e'},
    'sky': {'bg':'#f3faff','check':'#deeffe','border':'#92c7f4','hot':'#428ed2','text':'#3b5678'},
    'mint': {'bg':'#f2fff9','check':'#d8f7eb','border':'#8ed8c2','hot':'#359d8b','text':'#426c62'},
}
FONTS = [
    '/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf',
    '/usr/share/fonts/truetype/nanum/NanumBarunGothicBold.ttf',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    'C:/Windows/Fonts/malgunbd.ttf',
    'C:/Windows/Fonts/malgun.ttf',
]

def font(size):
    for path in FONTS:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def open_image(path):
    with Image.open(path) as inp:
        return ImageOps.exif_transpose(inp).convert('RGBA')


def save_original(data: bytes, filename: str):
    if len(data) > 15 * 1024 * 1024:
        raise ValueError('사진은 한 장당 15MB까지 업로드할 수 있어요.')
    try:
        with Image.open(io.BytesIO(data)) as src:
            src.verify()
        with Image.open(io.BytesIO(data)) as src:
            if src.width * src.height > 38_000_000:
                raise ValueError('이미지 해상도가 너무 커요.')
            fmt = (src.format or '').upper()
    except (OSError, SyntaxError) as exc:
        raise ValueError('지원되지 않는 이미지예요. JPG·PNG·WEBP를 선택해 주세요.') from exc
    if fmt not in ('JPEG','PNG','WEBP'):
        raise ValueError('JPG·PNG·WEBP만 지원해요.')
    suffix = {'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[fmt]
    digest = hashlib.sha256(data).hexdigest()
    path = path_for('originals') / f'{digest}{suffix}'
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
        raise ValueError('보관된 원본의 해시가 일치하지 않습니다.')
    if not path.exists():
        path.write_bytes(data)
    storage.publish(path)
    return path.relative_to(path_for('originals').parent).as_posix(), digest


def extract_subject(original: Image.Image, method='auto'):
    """Create an alpha mask, never hallucinate or redraw product texture.

    Transparent PNGs remain unchanged. Optional rembg runs locally with commercial
    use suitability of the particular model subject to its own licence.
    GrabCut is a heuristic and must be reviewed before publishing.
    """
    im = original.convert('RGBA')
    if im.getchannel('A').getextrema()[0] < 250:
        return im, 'existing-alpha', False
    if method in ('none','original'):
        return im, 'no-cutout', True
    if method in ('auto','rembg'):
        try:
            from rembg import remove
            cut = remove(im)
            cut = cut.convert('RGBA')
            alpha = cut.getchannel('A')
            stats = alpha.histogram()
            fraction = sum(stats[40:]) / (cut.width * cut.height)
            if .015 < fraction < .94:
                # CRITICAL: preserve RGB from original; rembg only supplies alpha mask
                original_rgb = im.copy()
                original_rgb.putalpha(alpha)
                return original_rgb, 'rembg-mask', True
        except (ImportError, Exception):
            if method == 'rembg':
                raise ValueError('rembg 기능을 사용할 수 없어요. 별도 설치 후 다시 시도해 주세요.')
    if method not in ('auto','grabcut'):
        raise ValueError('알 수 없는 누끼 처리 방식이에요.')
    try:
        import cv2
        import numpy as np
        rgba = np.array(im)
        h, w = rgba.shape[:2]
        max_dim = 850
        scale = min(1, max_dim / max(w,h))
        small = cv2.resize(rgba[:,:,:3], (max(8,int(w*scale)), max(8,int(h*scale))), interpolation=cv2.INTER_AREA)
        sh, sw = small.shape[:2]
        margin = max(2, int(min(sh,sw) * .035))
        mask = np.zeros((sh,sw),np.uint8)
        bg = np.zeros((1,65),np.float64)
        fg = np.zeros((1,65),np.float64)
        rect = (margin, margin, sw-2*margin, sh-2*margin)
        cv2.grabCut(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), mask, rect, bg, fg, 4, cv2.GC_INIT_WITH_RECT)
        fore = np.where((mask==2)|(mask==0),0,1).astype('uint8')*255
        # Keep selected, use a tiny feathered edge to avoid pixel staircases.
        fore = cv2.morphologyEx(fore, cv2.MORPH_CLOSE, np.ones((3,3),np.uint8))
        frac = float((fore>128).mean())
        if frac < .025 or frac > .92:
            return im, 'grabcut-failed-original', True
        alpha = Image.fromarray(fore,mode='L').resize(im.size,Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(.6))
        im.putalpha(alpha)
        return im, 'grabcut-mask', True
    except Exception:
        return original, 'grabcut-unavailable-original', True


def trim_alpha(im, pad=6):
    im = im.convert('RGBA')
    bbox = im.getchannel('A').getbbox()
    if not bbox:
        return im
    l,t,r,b = bbox
    return im.crop((max(0,l-pad),max(0,t-pad),min(im.width,r+pad),min(im.height,b+pad)))


def photo_from_path(path, method='auto'):
    im = open_image(path)
    if method == 'no-cutout' or method == 'none':
        return im, 'no-cutout', True
    return extract_subject(im, method)


def make_cutout(original_path, method='auto'):
    im, mode, review = photo_from_path(original_path,method)
    output = path_for('cutouts') / f'{uuid.uuid4().hex}.png'
    im.save(output)
    storage.publish(output)
    return output.relative_to(path_for('cutouts').parent).as_posix(), mode, review


def crop_photo(original_path, x, y, w, h, method='auto'):
    im = open_image(original_path)
    if w < 6 or h < 6 or x < 0 or y < 0 or x+w > im.width or y+h > im.height:
        raise ValueError('선택한 영역이 이미지 범위를 벗어났어요.')
    cropped = im.crop((x,y,x+w,y+h))
    original_buf = io.BytesIO()
    cropped.save(original_buf,format='PNG')
    new_orig, digest = save_original(original_buf.getvalue(),'crop.png')
    cut_path, mode, review = make_cutout(path_for('originals').parent / new_orig, method)
    return new_orig, digest, cut_path, mode, review


def hexrgb(s):
    return tuple(bytes.fromhex(s.lstrip('#')))


def centered(draw, center_x, y, value, fnt, fill):
    bbox = draw.textbbox((0,0), value,font=fnt)
    tw = bbox[2]-bbox[0]
    draw.text((center_x-tw/2,y), value,font=fnt,fill=fill,stroke_width=0)


def paste_fit(canvas, im, rect, limit_alpha=False):
    """Pastes actual source RGBA with transparent/background mask; no content changes."""
    x,y,w,h = map(int,rect)
    if w<1 or h<1: return
    img = trim_alpha(im)
    img.thumbnail((w,h), Image.Resampling.LANCZOS)
    pos = (int(x+(w-img.width)/2),int(y+(h-img.height)/2))
    canvas.alpha_composite(img,pos)


def draw_heart(draw, x,y,r,color):
    draw.ellipse((x-r,y-r,x,y),fill=color)
    draw.ellipse((x,y-r,x+r,y),fill=color)
    draw.polygon([(x-r,y),(x+r,y),(x,y+r*1.55)],fill=color)


def render_poster(*, settings, product, photo_items, comparison_photo=None,
                  filename=None, draft=False, source_note=None):
    """Poster exported as PNG; RGB pixels are sourced from originals via alpha compositing.

    """
    W=1440; H=1440
    theme = THEMES.get(settings.get('preset','pink'), THEMES['pink'])
    bg=hexrgb(theme['bg']); check=hexrgb(theme['check'])
    border=hexrgb(theme['border']); hot=hexrgb(theme['hot']); ink=hexrgb(theme['text'])
    img = Image.new('RGBA',(W,H),bg+(255,))
    custom_background=settings.get('background_path')
    if custom_background:
        try:
            source=storage.local_file(custom_background)
            # Store paths only as server-generated media references; never accept arbitrary disk paths.
            if source.resolve().is_relative_to(path_for('originals').resolve()) and source.is_file():
                back = ImageOps.fit(open_image(source),(W,H),method=Image.Resampling.LANCZOS)
                img.alpha_composite(back)
            else:
                raise ValueError('배경 파일을 찾을 수 없습니다.')
        except (OSError,ValueError) as exc:
            raise ValueError('저장된 디자인 배경을 읽을 수 없습니다. 원본 또는 백업을 확인해 주세요.') from exc
    d=ImageDraw.Draw(img)
    if not custom_background:
        for col in range(0,W,44):
            for row in range(0,H,44):
                if ((col//44)+(row//44))%2:
                    d.rectangle((col,row,col+43,row+43),fill=check+(118,))
    d.rounded_rectangle((22,20,1417,1417), radius=85, fill=bg+(235,),outline=border,width=10)
    d.rounded_rectangle((66,34,1370,202),radius=74,fill=(255,255,255,240),outline=border,width=5)
    title=product.get('name') or settings.get('title') or '상품 모음'
    title=title if len(title)<=23 else title[:22]+'…'
    ftitle=font(72 if len(title)<=16 else 57)
    centered(d, 720,49,title,ftitle,ink)
    centered(d,720,155,settings.get('subtitle','')[:45],font(26),ink)
    if settings.get('decorations',True):
        for x,y,r in [(74,72,18),(1335,82,18),(88,280,15),(1338,1220,20),(1160,250,12)]:
            draw_heart(d,x,y,r,hot+(230,))
    d.rounded_rectangle((40,245,1020,1315),radius=53,fill=(255,255,255,214),outline=border,width=6)
    n=len(photo_items)
    if n < 1: raise ValueError('포스터에 넣을 상품 사진을 선택해 주세요.')
    explicit=(settings.get('layout') or 'auto').strip()
    if explicit=='auto':
        if n<=2: rowcounts=[n]
        elif n<=4: rowcounts=[2,n-2]
        elif n<=6: rowcounts=[3,n-3]
        elif n==9: rowcounts=[4,5]
        elif n<=8: rowcounts=[4,n-4]
        else: rowcounts=[5] * (n//5) + ([n%5] if n%5 else [])
    else:
        try: rowcounts=[int(t.strip()) for t in explicit.split(',')]
        except ValueError: raise ValueError('배치 행을 4,5 같은 형식으로 입력해 주세요.')
        if not rowcounts or any(i<1 or i>8 for i in rowcounts) or sum(rowcounts)!=n:
            raise ValueError(f'배치 숫자의 합은 상품 사진 수({n})와 같아야 해요.')
    gx0=62; gx1=995; gy0=293; gy1=1284
    height=(gy1-gy0)/len(rowcounts)
    i=0
    for row_idx, count in enumerate(rowcounts):
        slot_width=(gx1-gx0)/count
        for col_idx in range(count):
            x=gx0+col_idx*slot_width+7; y=gy0+row_idx*height+3
            w=slot_width-14; h=height-9
            d.rounded_rectangle((int(x),int(y),int(x+w),int(y+h)),radius=28,
                                fill=(255,255,255,244),outline=border,width=2)
            label_x=x+36; label_y=y+30
            d.ellipse((int(label_x-27),int(label_y-27),int(label_x+27),int(label_y+27)),fill=hot)
            centered(d,label_x,label_y-23,str(i+1),font(34),(255,255,255))
            p=photo_items[i]
            source=storage.local_file(p.get('cutout_path') or p['original_path'])
            photo=open_image(source)
            paste_fit(img,photo,(x+14,y+66,w-28,h-80))
            i+=1
    d=ImageDraw.Draw(img)
    d.rounded_rectangle((1040,245,1408,555),radius=46,fill=(255,255,255,247),outline=border,width=6)
    centered(d,1224,275,'1개',font(49),ink)
    centered(d,1224,355,f"{product['sale_price']:,}원",font(68),hot)
    d.rounded_rectangle((1040,580,1408,1315),radius=46,fill=(255,255,255,246),outline=border,width=6)
    centered(d,1224,608,'크기 비교' if comparison_photo else '상품 안내',font(43),ink)
    if comparison_photo:
        source=storage.local_file(comparison_photo.get('cutout_path') or comparison_photo['original_path'])
        compare_im=open_image(source)
        paste_fit(img,compare_im,(1060,687,324,440))
        d=ImageDraw.Draw(img)
        centered(d,1224,1180,'실물 비교 사진',font(29),ink)
    else:
        # No invented size metrics; explicitly instruct to upload real reference photo.
        import textwrap
        details=product.get('measurements') or '옵션과 상품 상태는 판매글을 확인해 주세요.'
        for line_no,line in enumerate(textwrap.wrap(details,width=13)[:8]):
            centered(d,1224,760+line_no*43,line,font(28),ink)
    if settings.get('decorations',True):
        draw_heart(d,1224,1230,16,hot)
    d.rounded_rectangle((65,1334,1374,1396),radius=27,fill=(255,255,255,238),outline=border,width=4)
    note='구매 전 상품 정보와 사진을 확인해 주세요.'
    if source_note: note=source_note[:80]
    centered(d,720,1348,note,font(25),ink)
    if draft:
        # Preview indicator, not approval of a changed locked template.
        d.rounded_rectangle((460,705,965,792), radius=30, fill=(255,255,255,215))
        centered(d,710,718,'미확정 템플릿 · 시안',font(48),hot)
    out=path_for('renders')/(filename or f'{uuid.uuid4().hex}.png')
    img.convert('RGB').save(out,format='PNG',optimize=True)
    storage.publish(out)
    return out
