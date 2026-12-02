from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import json, hashlib

ROOT=Path(__file__).parent
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
paths=[Path('D:/qqtemp/（修改页眉）附件2：武昌工学院本科毕业论文（设计）参考格式（工科批注版）.docx'),*Path('D:/ZhiJian/docs/附件').glob('*.docx')]
for i,p in enumerate(paths):
    with ZipFile(p) as z:
        xml=E.fromstring(z.read('word/document.xml'))
        text=[''.join(n.itertext()) for n in []]
        text=[''.join(n.xpath('.//w:t/text()',namespaces=ns)) for n in xml.xpath('//w:body/w:p | //w:body/w:tbl//w:p',namespaces=ns)]
        (ROOT/f'source-{i}.txt').write_text(str(p)+'\n'+'\n'.join(text),encoding='utf-8')
        if i==0:
            inv={n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}
            (ROOT/'template-inventory.json').write_text(json.dumps(inv,indent=2),encoding='utf-8')
print('\n'.join(f'{i}: {p}' for i,p in enumerate(paths)))
