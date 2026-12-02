from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import os
ROOT=Path(__file__).parent
ref=Path('D:/qqtemp/（修改页眉）附件2：武昌工学院本科毕业论文（设计）参考格式（工科批注版）.docx')
out=next(ROOT.glob('*初稿.docx'));tmp=ROOT/'furniture-preserved.docx'
with ZipFile(ref) as source,ZipFile(out) as current,ZipFile(tmp,'w',ZIP_DEFLATED) as target:
    for info in current.infolist():
        name=info.filename
        preserve=(name.startswith('word/header') or name.startswith('word/footer')) and name.endswith('.xml') and name in source.namelist()
        target.writestr(info,source.read(name) if preserve else current.read(name))
os.replace(tmp,out)
print('Restored original header/footer XML byte for byte; body, fields and TOC kept.')
