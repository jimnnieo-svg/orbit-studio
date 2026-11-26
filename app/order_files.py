"""Bounded CSV/XLSX transport. No macros, formula evaluation or external links.
Application-level writer uses Python's standard OOXML/ZIP support, so exporting never
requires a paid API, desktop Excel or an extra hosting dependency.
"""
import csv
import io
import re
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAX_FILE = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLS = 60
NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def safe_cell(value):
    value = '' if value is None else str(value)
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else value


def _xml(data):
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
        raise ValueError('외부 참조가 포함된 XML은 허용하지 않습니다.')
    return ET.fromstring(data)


def read_table(filename, content):
    if not content or len(content) > MAX_FILE:
        raise ValueError('파일은 5MB 이하로 선택해 주세요.')
    if filename.lower().endswith('.csv'):
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = content.decode('cp949')
        table = []
        for row in csv.reader(io.StringIO(text)):
            if len(table) > MAX_ROWS or len(row) > MAX_COLS:
                raise ValueError('파일당 최대 2,000행, 60열입니다.')
            table.append(row)
    elif filename.lower().endswith('.xlsx'):
        table = read_xlsx(content)
    else:
        raise ValueError('CSV 또는 XLSX 파일만 지원합니다.')
    if len(table) < 2:
        raise ValueError('헤더와 주문 행이 필요합니다.')
    headers = [str(v).strip() for v in table[0]]
    if len(headers) != len(set(headers)) or not all(headers):
        raise ValueError('열 이름이 비어 있거나 중복되어 있습니다.')
    rows = []
    for number, row in enumerate(table[1:], 2):
        if not any(str(x).strip() for x in row):
            continue
        if len(row) > len(headers):
            raise ValueError(f'{number}행에 헤더보다 많은 값이 있습니다.')
        values = dict(zip(headers, row + [''] * (len(headers) - len(row))))
        if any(len(str(v)) > 2000 for v in values.values()):
            raise ValueError(f'{number}행의 값이 너무 깁니다.')
        rows.append((number, values))
    return headers, rows


def read_xlsx(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        infos = z.infolist()
        if len(infos) > 100 or sum(i.file_size for i in infos) > 20 * 1024 * 1024:
            raise ValueError('압축 해제 용량 또는 파일 수가 너무 큽니다.')
        if any('externalLinks/' in i.filename or 'vbaProject' in i.filename for i in infos):
            raise ValueError('매크로와 외부 연결은 지원하지 않습니다.')
        workbook = _xml(z.read('xl/workbook.xml'))
        sheets = workbook.findall('s:sheets/s:sheet', NS)
        if len(sheets) != 1:
            raise ValueError('주문 시트 1개인 파일로 업로드해 주세요.')
        rels = _xml(z.read('xl/_rels/workbook.xml.rels'))
        rid = sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rel = next((r for r in rels if r.get('Id') == rid), None)
        if rel is None or rel.get('TargetMode') == 'External':
            raise ValueError('잘못된 워크시트 참조입니다.')
        target = rel.get('Target', '')
        path = target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl') / target)
        if '..' in PurePosixPath(path).parts:
            raise ValueError('잘못된 워크시트 경로입니다.')
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            for item in _xml(z.read('xl/sharedStrings.xml')).findall('s:si', NS):
                shared.append(''.join(t.text or '' for t in item.findall('.//s:t', NS)))
        root = _xml(z.read(path)); table = []
        for row in root.findall('s:sheetData/s:row', NS):
            if len(table) > MAX_ROWS:
                raise ValueError('파일당 최대 2,000행입니다.')
            values = []
            for cell in row.findall('s:c', NS):
                address = cell.get('r', '')
                letters = re.match(r'^([A-Z]+)[0-9]+$', address)
                if not letters:
                    raise ValueError('셀 주소가 잘못되었습니다.')
                col = 0
                for char in letters[1]: col = col * 26 + ord(char) - 64
                if col > MAX_COLS: raise ValueError('파일당 최대 60열입니다.')
                while len(values) < col: values.append('')
                value = cell.findtext('s:v', '', NS)
                if cell.find('s:f', NS) is not None: value = '#FORMULA_NOT_ALLOWED'
                elif cell.get('t') == 's': value = shared[int(value)]
                elif cell.get('t') == 'inlineStr': value = ''.join(t.text or '' for t in cell.findall('.//s:t', NS))
                elif cell.get('t') == 'e': value = '#EXCEL_ERROR'
                values[col-1] = value
            table.append(values)
        return table


def export_csv(headers, rows):
    f = io.StringIO(); writer = csv.writer(f); writer.writerow(headers)
    writer.writerows([[safe_cell(x) for x in row] for row in rows])
    return f.getvalue().encode('utf-8-sig')


def export_xlsx(headers, rows):
    def col(n):
        out = ''
        while n: n, rem = divmod(n-1, 26); out = chr(65+rem) + out
        return out
    xml_rows = []
    for i, row in enumerate([headers, *rows], 1):
        cells = []
        for j, value in enumerate(row, 1):
            ref = f'{col(j)}{i}'
            if isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(value if value is not None else ''))
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>')
        xml_rows.append(f'<row r="{i}">{"".join(cells)}</row>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="처리 결과" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="30" width="20" customWidth="1"/></cols><sheetData>' + ''.join(xml_rows) + '</sheetData><autoFilter ref="A1:' + col(len(headers)) + str(len(rows)+1) + '"/></worksheet>')
    return out.getvalue()
