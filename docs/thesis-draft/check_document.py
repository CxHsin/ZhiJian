from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
from PIL import Image,ImageOps,ImageDraw
import json,re
ROOT=Path(__file__).parent
files=sorted((ROOT/'final-render').glob('page-*.png'))
for offset in range(0,len(files),8):
    canvas=Image.new('RGB',(1800,1400),'#ddd');d=ImageDraw.Draw(canvas)
    for k,f in enumerate(files[offset:offset+8]):
        x=(k%4)*450;y=(k//4)*700
        canvas.paste(ImageOps.contain(Image.open(f),(440,660)),(x,y));d.text((x+10,y+670),f.stem,fill='black')
    canvas.save(ROOT/'final-render'/f'contact-{offset//8+1}.jpg')
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
ref=Path('D:/qqtemp/（修改页眉）附件2：武昌工学院本科毕业论文（设计）参考格式（工科批注版）.docx')
out=next(ROOT.glob('*初稿.docx'))
def semantic(x):
    t=E.fromstring(x)
    for e in t.iter():
        for a in list(e.attrib):
            if E.QName(a).localname.startswith('rsid'):e.attrib.pop(a)
    return E.tostring(t,method='c14n')
with ZipFile(ref) as a,ZipFile(out) as b:
    r={}
    for n in a.namelist():
        if n.startswith('word/header') or n.startswith('word/footer'):
            if n.endswith('.xml'):
                x=E.fromstring(a.read(n));y=E.fromstring(b.read(n))
                r[n]={'text_same':x.xpath('//w:t/text()',namespaces=ns)==y.xpath('//w:t/text()',namespaces=ns),'xml_semantic_same':semantic(a.read(n))==semantic(b.read(n))}
    body=E.fromstring(b.read('word/document.xml'));txt=''.join(body.xpath('//w:t/text()',namespaces=ns))
    r['sections']=len(body.xpath('//w:sectPr',namespaces=ns));r['placeholder_checks']={x:x in txt for x in ['XXXXX','人岗匹配','工科批注版','20XX','□']}
    r['body_chinese_chars']=len(re.findall('[\u4e00-\u9fff]',txt[txt.find('1 绪论'):]))
    r['image_count']=len([n for n in b.namelist() if n.startswith('word/media/')])
(ROOT/'qa-structural.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(r,ensure_ascii=False,indent=2))
