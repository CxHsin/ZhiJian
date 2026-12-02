from zipfile import ZipFile
from pathlib import Path
from lxml import etree as E
for p in [Path('D:/qqtemp/（修改页眉）附件2：武昌工学院本科毕业论文（设计）参考格式（工科批注版）.docx'),next(Path(__file__).parent.glob('*初稿.docx'))]:
 print(p)
 with ZipFile(p) as z:
  for n in z.namelist():
   if n.endswith('.xml'):
    raw=z.read(n)
    if b"qu'x" in raw or b'qu&apos;x' in raw:
     print(n)
     x=E.fromstring(raw)
     for e in x.iter():
      if e.text and ('qu\'x' in e.text):print(E.tostring(e.getparent(),encoding='unicode'))
