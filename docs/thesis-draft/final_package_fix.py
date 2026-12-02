from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E
import os
ROOT=Path(__file__).parent;out=next(ROOT.glob('*初稿.docx'));tmp=ROOT/'final-patched.docx'
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
W='{'+ns['w']+'}'
with ZipFile(out) as z:
    body=E.fromstring(z.read('word/document.xml'));rels=E.fromstring(z.read('word/_rels/document.xml.rels'))
    relmap={r.get('Id'):r.get('Target') for r in rels}
    order=['usecases','architecture','ocr','indexing','rag','er','ui-notes','ui-ocr','ui-chat','ui-settings']
    blips=body.xpath('//a:blip/@r:embed',namespaces=ns)
    replacements={('word/'+relmap[rid]):(ROOT/'assets'/f'{name}.png').read_bytes() for rid,name in zip(blips,order)}
    settings=E.fromstring(z.read('word/settings.xml'))
    for el in settings.findall(W+'evenAndOddHeaders'):settings.remove(el)
    # Word renamed the source style id; set border explicitly so source furniture remains visible.
    h=E.fromstring(z.read('word/header1.xml'))
    p=h.find(W+'p');pr=p.find(W+'pPr')
    if pr is None:pr=E.Element(W+'pPr');p.insert(0,pr)
    border=pr.find(W+'pBdr')
    if border is None:border=E.SubElement(pr,W+'pBdr')
    bottom=E.SubElement(border,W+'bottom');bottom.set(W+'val','single');bottom.set(W+'sz','6');bottom.set(W+'space','1');bottom.set(W+'color','000000')
    replacements['word/header1.xml']=E.tostring(h,xml_declaration=True,encoding='UTF-8',standalone=True)
    replacements['word/settings.xml']=E.tostring(settings,xml_declaration=True,encoding='UTF-8',standalone=True)
    header_id=next(r.get('Id') for r in rels if r.get('Target')=='header1.xml')
    for sect in body.findall('.//'+W+'sectPr'):
        for typ in ['default','even']:
            ref=next((e for e in sect.findall(W+'headerReference') if e.get(W+'type')==typ),None)
            if ref is None:ref=E.Element(W+'headerReference');sect.insert(0,ref)
            ref.set(W+'type',typ);ref.set('{'+ns['r']+'}id',header_id)
    replacements['word/document.xml']=E.tostring(body,xml_declaration=True,encoding='UTF-8',standalone=True)
    with ZipFile(tmp,'w',ZIP_DEFLATED) as target:
        for info in z.infolist():target.writestr(info,replacements.get(info.filename,z.read(info.filename)))
os.replace(tmp,out)
print('Corrected diagram labels and relationship routing; explicit header border; same header on both page parities.')
