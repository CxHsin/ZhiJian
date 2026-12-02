from pathlib import Path
import re,shutil
from docx import Document
from docx.shared import Pt,Cm
from docx.oxml.ns import qn
ROOT=Path(__file__).parent
path=ROOT/'基于OCR与语义检索的笔记管理系统设计与实现-陈鑫-初稿.docx'
backup=ROOT/'原初稿-排版修改前.docx'
if not backup.exists() or backup.stat().st_size<10000:shutil.copy2(path,backup)
d=Document(path)
source=Document('D:/ZhiJian/docs/附件/附件3：本科毕业论文（设计）开题报告-陈鑫 .docx')
refs=[t.strip() for t in (ROOT/'source-4.txt').read_text(encoding='utf8').splitlines() if re.match(r'^\[\d+\]',t.strip())]
assert len(refs)==15
ps=list(d.paragraphs)
refstart=next(i for i,p in enumerate(ps) if p.text=='参考文献')
refend=next(i for i,p in enumerate(ps[refstart+1:],refstart+1) if p.text=='致谢')
old=[p for p in ps[refstart+1:refend] if re.match(r'^\[\d+\]',p.text)]
assert len(old)==15
for p,txt in zip(old,refs):
    p.runs[0].text=txt
    for r in p.runs[1:]:r.text=''
# Existing foreign author claims must not inherit unrelated opening-report citations.
replace={
'OCR技术的发展使图片资料转为可处理文本成为可能。':'OCR技术的发展使图片资料转为可处理文本成为可能。',
}
rewrites={
'OCR技术的发展使图片资料转为可处理文本成为可能。':'OCR技术的发展使图片资料转为可处理文本成为可能。开题报告列出的文献涉及OCR综述、档案信息化、记事本应用及企业管理等方向[5-8,14-15]。这些选题为本课题确定图片录入与校对流程提供了相关研究线索。识别结果仍受到图像清晰度、排版、语言和字符形态影响。对于个人笔记，即使服务返回成功，也应允许人工校对，不能仅凭接口成功状态认定文字完全准确。',
'语义检索通过连续向量表示文本':'语义检索通过连续向量表示文本，使语义相近的内容在表示空间中接近。开题报告所列个人笔记与文本相似度研究，为将内容管理和相似内容查找结合提供了研究线索[1-4]。与词项匹配相比，向量方法能够覆盖部分表达差异，但相关性与模型、领域和查询形式有关。关键词方法在专有名词、编号和精确短语场景下仍有价值，因此将两路信号组合是一种值得验证的工程选择。本文采用固定权重融合，具体收益需要通过相同语料上的对比实验判断。',
'检索增强生成将外部文档检索与语言模型生成相结合':'检索增强生成将外部文档检索与语言模型生成相结合。开题报告所列相关研究包括检索式问答综述、大语言模型问答综述以及法律、铁路和高校知识问答等应用方向[9-13]。在个人笔记应用中，检索片段可以帮助模型回答用户记录过的内容，并为界面展示相关来源提供依据。然而，获得检索片段并不能保证生成的每句话都受片段支持，候选来源与逐句证据验证也存在区别。因此，功能完成之外还应独立评价回答和上下文质量。'
}
for i,p in enumerate(d.paragraphs):
    t=p.text
    if i<refstart:
        new=re.sub(r'\[[\d,\-]+\]','',t)
        for prefix,content in rewrites.items():
            if t.startswith(prefix):new=content;break
        new=new.replace('React文档强调组件与状态的组织方式，本系统据此将','前端将').replace('FastAPI的类型声明与依赖注入机制便于复用认证和配置对象','FastAPI的类型声明与依赖注入机制用于复用认证和配置对象')
        if new!=t:
            p.runs[0].text=new
            for r in p.runs[1:]:r.text=''
    if re.match(r'^[2-7] ',t):p.paragraph_format.page_break_before=False
    # Avoid inherited chains forcing all rows to move as one block.
    if p._p.xpath('.//w:drawing'):
        p.paragraph_format.keep_with_next=True
        for inline in p._p.xpath('.//wp:inline'):
            extent=inline.find(qn('wp:extent'))
            if extent is not None:
                cx,cy=int(extent.get('cx')),int(extent.get('cy'))
                target=int(Cm(13.8 if cx/cy>1.3 else 11.8))
                scale=min(1,target/cx)
                for el in inline.xpath('.//wp:extent | .//a:xfrm/a:ext'):
                    el.set('cx',str(int(cx*scale)));el.set('cy',str(int(cy*scale)))
for table in d.tables[2:]:
    for row in table.rows:
        for cell in row.cells:
            for p in cell.paragraphs:p.paragraph_format.keep_with_next=False
d.save(ROOT/'基于OCR与语义检索的笔记管理系统设计与实现-陈鑫-初稿修订版.docx')
(ROOT/'references-from-opening.txt').write_text('\n'.join(refs),encoding='utf8')
print('Replaced 15 references verbatim, revised related prose/citations, relaxed chapter breaks and table chains, resized figures.')
