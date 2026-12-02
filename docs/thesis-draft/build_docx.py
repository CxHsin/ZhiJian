from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile
from hashlib import sha256
import json,re
from docx import Document
from docx.shared import Pt,Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.style import WD_STYLE_TYPE

ROOT=Path(__file__).parent
REF=Path('D:/qqtemp/（修改页眉）附件2：武昌工学院本科毕业论文（设计）参考格式（工科批注版）.docx')
OUT=ROOT/'基于OCR与语义检索的笔记管理系统设计与实现-陈鑫-初稿.docx'
doc=Document(REF)
before=sha256(REF.read_bytes()).hexdigest()
ps=list(doc.paragraphs)
boundaries=[deepcopy(ps[i]._p) for i in [30,35,57]]
final=deepcopy(doc._element.body.sectPr)
start=doc._element.body.index(ps[23]._p)
for el in list(doc._element.body)[start:]:doc._element.body.remove(el)
doc._element.body.append(final)

def fnt(r,size=12,bold=False,east='宋体'):
    r.font.name='Times New Roman';r.font.size=Pt(size);r.font.bold=bold;r.font.color.rgb=__import__('docx').shared.RGBColor(0,0,0)
    rpr=r._r.get_or_add_rPr(); fonts=rpr.find(qn('w:rFonts'))
    if fonts is None:fonts=OxmlElement('w:rFonts');rpr.insert(0,fonts)
    for a,v in [('eastAsia',east),('ascii','Times New Roman'),('hAnsi','Times New Roman')]:fonts.set(qn('w:'+a),v)
    for attr in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:fonts.attrib.pop(qn('w:'+attr),None)
def pformat(p,indent=True,size=12,bold=False,align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    p.alignment=align;pf=p.paragraph_format;pf.line_spacing=1.25;pf.space_before=Pt(0);pf.space_after=Pt(0);pf.first_line_indent=Pt(24 if indent else 0);pf.widow_control=True
    pr=p._p.get_or_add_pPr();ind=pr.find(qn('w:ind'))
    if ind is not None:
        for a in ['leftChars','rightChars','hangingChars','hanging','firstLineChars']:ind.attrib.pop(qn('w:'+a),None)
        if indent:ind.set(qn('w:firstLineChars'),'200')
    for r in p.runs:fnt(r,size,bold)
    return p
def add(text='',**kw):return pformat(doc.add_paragraph(text),**kw)
def boundary(i):
    el=deepcopy(boundaries[i]);
    for n in list(el):
        if n.tag!=qn('w:pPr'):el.remove(n)
    doc._element.body.insert(len(doc._element.body)-1,el)
def heading(text,level=1,special=False):
    p=doc.add_paragraph(text,style=f'Heading {level}')
    pformat(p,False,18 if special else (14 if level==1 else 12),True,WD_ALIGN_PARAGRAPH.CENTER if special else WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.keep_with_next=True
    if special:p.paragraph_format.space_before=Pt(22.5);p.paragraph_format.space_after=Pt(22.5)
    elif level==1:p.paragraph_format.space_before=Pt(12);p.paragraph_format.space_after=Pt(6)
    else:p.paragraph_format.space_before=Pt(6)
    ppr=p._p.get_or_add_pPr(); num=ppr.find(qn('w:numPr'))
    if num is not None:ppr.remove(num)
    return p

# Keep the source cover and statement layout, fill only their explicit slots.
for el in list(doc._element.body.iter()):
    if el.tag==qn('w:txbxContent'):
        parent=el
        while parent.getparent() is not None and parent.tag not in ['{urn:schemas-microsoft-com:vml}shape',qn('w:drawing')]:parent=parent.getparent()
        if parent.getparent() is not None:parent.getparent().remove(parent)
for p in doc.paragraphs:
    if '工科批注版' in p.text:p.clear()
    for t in p._p.xpath('.//w:t'):
        if '20XX' in (t.text or ''):t.text=''
cover=doc.tables[0]
values=['基于OCR与语义检索的笔记管理系统设计与实现','陈鑫','23401040425','计科2304 班','2023级','计算机科学与技术','信息工程学院','蔡静　讲师','','']
for row,value in zip(cover.rows,values):
    c=row.cells[2];p=c.paragraphs[0];p.clear();r=p.add_run(value);fnt(r,14,True,'仿宋_GB2312')
    for pp in c.paragraphs[1:]:pp._p.getparent().remove(pp._p)
    trpr=row._tr.get_or_add_trPr()
    for ht in list(trpr.findall(qn('w:trHeight'))):trpr.remove(ht)
    for cell in row.cells:
        for pp in cell.paragraphs:
            for rr in pp.runs:fnt(rr,14,True,'仿宋_GB2312')
blankrow=cover.rows[8]._tr;blankrow.getparent().remove(blankrow)
statement=doc.tables[1]
for i,txt in [(0,'计算机科学与技术'),(1,'23401040425')]:
    p=statement.rows[i].cells[2].paragraphs[0];p.clear();fnt(p.add_run(txt),14,True,'仿宋_GB2312')
for c in statement.rows[-1].cells:
    for p in c.paragraphs:p.clear()

# Match the template's heading hierarchy and make the generated TOC deterministic.
for name in ['Heading 1','Heading 2','Heading 3']:
    if name not in doc.styles:doc.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    style=doc.styles[name];style.font.name='Times New Roman';style.font.color.rgb=__import__('docx').shared.RGBColor(0,0,0)
    style.font.size=Pt(14 if name=='Heading 1' else 12);style.font.bold=name!='Heading 3'
    style._element.get_or_add_rPr().append(OxmlElement('w:rFonts'))
    style._element.rPr[-1].set(qn('w:eastAsia'),'宋体')
    pr=style._element.get_or_add_pPr()
    ol=OxmlElement('w:outlineLvl');ol.set(qn('w:val'),str(int(name[-1])-1));pr.append(ol)
    num=pr.find(qn('w:numPr'))
    if num is not None:pr.remove(num)

tables={
'entities':(['数据表','核心字段','职责'],[
['app_users / app_sessions','email、role、status、token_hash','身份与会话'],['app_formal_notes','title、body、content_version','正式内容'],['app_note_drafts / app_ocr_results','review_body、raw_text、status','草稿与识别历史'],['app_categories / app_tags','user_id、name','内容组织'],['app_semantic_indexes / jobs','note_id、version、status','派生索引状态与任务'],['app_semantic_chunks','offset、text、embedding','可检索片段'],['app_note_search_messages','content、citations、retrieval','对话与来源'],['app_audit_events / metrics','action、outcome / counters','审计与聚合状态']]),
'constraints':(['对象','约束','业务含义'],[['用户邮箱','lower(email) 唯一','避免重复账户'],['用户能力配置','user_id + capability 唯一','每能力一份配置'],['笔记与标签','复合外键包含 user_id','关联对象归属一致'],['片段','笔记版本内序号唯一','保留明确分块顺序'],['删除分类','分类引用置空','保留正文'],['删除笔记','派生索引级联清理','避免残留检索片段']]),
'environment':(['层次','环境或工具','证据范围'],[['业务部署','Docker / PostgreSQL16 / pgvector','运行与健康检查'],['接口','Python3.12 / FastAPI / pytest','确定性功能验证'],['前端','React19 / TypeScript / Vite6','类型检查与构建'],['浏览器','Ego Lite / 专用演示账户','真实页面及降级流程'],['模型质量','固定样本 / 人工参考标注','真实服务结果待取得']]),
'cases':(['编号','输入或操作','预期结果'],[['T01','注册、登录与退出','建立与撤销有效会话'],['T02','账户A读取账户B资源','拒绝跨用户访问'],['T03','停用账户后继续请求','原会话不能继续使用'],['T04','新增编辑删除正式笔记','正文与版本正确变化'],['T05','分类标签关联与删除','归属约束及保留正文'],['T06','OCR失败及再次识别','保留草稿、不覆盖校对'],['T07','草稿确认后再次确认','拒绝重复正式入库'],['T08','正文变化时旧任务写回','丢弃过时索引结果'],['T09','Embedding维度或服务异常','状态明确且可降级'],['T10','无证据问答与LLM错误','不伪造引用或离线答案'],['T11','模型更新笔记','先读并检查版本'],['T12','普通用户访问管理员接口','拒绝权限不足请求'],['T13','管理员查看正文','允许且记录审计']]),
'evaluation':(['项目','当前状态','结果解释'],[['OCR / 12张印刷图片','样本已建立，真实输出未取得','不填写CER目标值冒充结果'],['关键词 / 30问题','已运行实际关键词函数','仅描述人工构造样本表现'],['语义与混合检索','等待真实Embedding输出','暂不能计算对比提升'],['问答 / 10问题','问题与评分依据已建立','等待真实回答及人工核对']])}
def addtable(key,caption):
    cp=add(caption,indent=False,size=10.5,bold=True,align=WD_ALIGN_PARAGRAPH.CENTER);cp.paragraph_format.keep_with_next=True;cp.paragraph_format.space_before=Pt(6)
    heads,rows=tables[key];t=doc.add_table(rows=1,cols=len(heads));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    widths=([4.2,4.8,6.5] if key!='cases' else [1.4,6.6,7.5])
    for col,w in zip(t.columns,widths):col.width=Cm(w)
    pr=t._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:
        b=OxmlElement('w:'+edge);b.set(qn('w:val'),'single');b.set(qn('w:sz'),'4');b.set(qn('w:color'),'808080');borders.append(b)
    pr.append(borders)
    for i,row in enumerate([heads,*rows]):
        cells=t.rows[0].cells if i==0 else t.add_row().cells
        for cell,txt,w in zip(cells,row,widths):
            cell.width=Cm(w);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p=cell.paragraphs[0];p.text=txt;pformat(p,False,9,i==0,WD_ALIGN_PARAGRAPH.CENTER if i==0 or key=='cases' and cell==cells[0] else WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.space_before=Pt(3);p.paragraph_format.space_after=Pt(3);p.paragraph_format.keep_with_next=True
        tr=t.rows[i]._tr.get_or_add_trPr();tr.append(OxmlElement('w:cantSplit'))
        if i==0:tr.append(OxmlElement('w:tblHeader'))
    # Keep each table as a block, but allow the following prose to flow.
    for c in t.rows[-1].cells:c.paragraphs[-1].paragraph_format.keep_with_next=False
    add('',indent=False).paragraph_format.space_after=Pt(3)

refs=[
'李航. 统计学习方法[M]. 2版. 北京: 清华大学出版社, 2019.',
'王珊, 杜小勇, 陈红. 数据库系统概论[M]. 6版. 北京: 高等教育出版社, 2023.',
'张海藩, 牟永敏. 软件工程导论[M]. 6版. 北京: 清华大学出版社, 2013.',
'CHEN J, XIAO S, ZHANG P, et al. M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation[EB/OL]. (2024-02-05)[2026-11-22]. https://arxiv.org/abs/2402.03216.',
'DU Y, LI C, GUO R, et al. PP-OCR: A Practical Ultra Lightweight OCR System[EB/OL]. (2020-09-21)[2026-11-22]. https://arxiv.org/abs/2009.09941.',
'ES S, JAMES J, ESPINOSA-ANKE L, et al. Ragas: Automated Evaluation of Retrieval Augmented Generation[EB/OL]. (2023-09-26)[2026-11-22]. https://arxiv.org/abs/2309.15217.',
'FASTAPI. FastAPI documentation[EB/OL]. [2026-11-22]. https://fastapi.tiangolo.com/.',
'GAO Y, XIONG Y, GAO X, et al. Retrieval-Augmented Generation for Large Language Models: A Survey[EB/OL]. (2023-12-18)[2026-11-22]. https://arxiv.org/abs/2312.10997.',
'LEWIS P, PEREZ E, PIKTUS A, et al. Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks[EB/OL]. (2020-05-22)[2026-11-22]. https://arxiv.org/abs/2005.11401.',
'LI M, LV T, CHEN J, et al. TrOCR: Transformer-based Optical Character Recognition with Pre-trained Models[EB/OL]. (2021-09-21)[2026-11-22]. https://arxiv.org/abs/2109.10282.',
'MANNING C D, RAGHAVAN P, SCHÜTZE H. Introduction to Information Retrieval[M]. Cambridge: Cambridge University Press, 2008.',
'PGVECTOR. pgvector: Open-source vector similarity search for Postgres[EB/OL]. [2026-11-22]. https://github.com/pgvector/pgvector.',
'POSTGRESQL GLOBAL DEVELOPMENT GROUP. PostgreSQL 16 documentation[EB/OL]. [2026-11-22]. https://www.postgresql.org/docs/16/.',
'REACT. Quick start[EB/OL]. [2026-11-22]. https://react.dev/learn.',
'REIMERS N, GUREVYCH I. Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks[EB/OL]. (2019-08-27)[2026-11-22]. https://arxiv.org/abs/1908.10084.'
]
mapping={1:1,2:2,3:3,4:11,7:6,8:4,9:5,10:10,11:8,12:9,13:15,14:7,15:14,16:13,17:12}
text=(ROOT/'manuscript.md').read_text(encoding='utf8')
text=text.replace('评价采用字符错误率CER','评价遵循固定样本与可复核指标的原则[1]，采用字符错误率CER')
text=re.sub(r'\[([\d,]+)\]',lambda m:'['+','.join(str(mapping[int(x)]) for x in m[1].split(','))+']',text)
front=True; toc=False; current=''
for line in text.splitlines():
    if not line.strip():continue
    if line.startswith('# '):
        title=line[2:];current=title
        if title=='摘要':
            p=heading('摘　　要',special=True);p.style=doc.styles['Normal']
        elif title=='关键词':pass
        elif title=='Abstract':
            boundary(0);p=heading('Abstract',special=True);p.style=doc.styles['Normal']
        elif title=='Key words':pass
        elif title=='1 绪论':
            boundary(1);p=heading('目　　录',special=True);p.style=doc.styles['Normal']
            p=add('',indent=False);r=p.add_run();begin=OxmlElement('w:fldChar');begin.set(qn('w:fldCharType'),'begin');r._r.append(begin)
            ins=OxmlElement('w:instrText');ins.set(qn('xml:space'),'preserve');ins.text=' TOC \\o "1-2" \\h \\z \\u ';r._r.append(ins)
            sep=OxmlElement('w:fldChar');sep.set(qn('w:fldCharType'),'separate');r._r.append(sep);r.add_text('目录将在 Word 中更新');end=OxmlElement('w:fldChar');end.set(qn('w:fldCharType'),'end');r._r.append(end)
            boundary(2);heading(title,special=True);front=False
        else:
            p=heading(title,special=title in ['7 结语','参考文献','致谢']);p.paragraph_format.page_break_before=True
        continue
    if line.startswith('## '):heading(line[3:],2);continue
    if line.startswith('@figure '):
        key,caption=line[8:].split('|');path=ROOT/'assets'/f'{key}.png'
        if not path.exists():raise FileNotFoundError(path)
        from PIL import Image
        im=Image.open(path);w,h=im.size;width=min(15.5,11.5*w/h)
        p=add('',indent=False,align=WD_ALIGN_PARAGRAPH.CENTER);p.paragraph_format.keep_with_next=True;p.paragraph_format.space_before=Pt(6)
        p.add_run().add_picture(str(path),width=Cm(width))
        p=add(caption,indent=False,size=10.5,bold=True,align=WD_ALIGN_PARAGRAPH.CENTER);p.paragraph_format.space_after=Pt(6)
    elif line.startswith('@table '):key,caption=line[7:].split('|');addtable(key,caption)
    elif line.startswith('@equation '):
        p=add(line[10:],indent=False,align=WD_ALIGN_PARAGRAPH.CENTER);p.paragraph_format.space_before=Pt(6);p.paragraph_format.space_after=Pt(6)
    elif line=='@results':
        add('本轮后端自动化测试共164项，全部通过，运行用时40.18秒；前端TypeScript类型检查与Vite生产构建通过，静态契约检查通过。以上结果针对当前工作区代码，测试通过不等同于真实模型效果达标。')
        results=json.loads((ROOT/'evaluation/results.json').read_text(encoding='utf8'))['keyword']
        add(f'在人工构造的30篇技术笔记与30条问题上，直接运行现有关键词检索函数，Recall@3为{results["recall3"]:.4f}，MRR为{results["mrr"]:.4f}。每条问题当前标注1篇相关笔记，题型包括6条原文词语与24条改写问题。该结果受样本和完整子串匹配规则影响较大，提示需进一步比较语义与混合检索，不能单独证明后两者优于关键词检索。该实验在内存调用实际检索函数，不包含HTTP、数据库和网络延迟。')
    elif line=='@references':
        for i,ref in enumerate(refs,1):
            p=add(f'[{i}] {ref}',indent=False,size=10.5,align=WD_ALIGN_PARAGRAPH.LEFT);p.paragraph_format.left_indent=Pt(23.1);p.paragraph_format.first_line_indent=Pt(-23.1);p.paragraph_format.space_after=Pt(3)
    elif current in ['关键词','Key words']:
        p=add('',indent=False);p.paragraph_format.space_before=Pt(15)
        fnt(p.add_run(('关键词：' if current=='关键词' else 'Key words: ')),12,True)
        fnt(p.add_run(line),12)
    else:add(line)

settings=doc.settings._element;uf=settings.find(qn('w:updateFields'))
if uf is None:uf=OxmlElement('w:updateFields');settings.append(uf)
uf.set(qn('w:val'),'true')
for i,s in enumerate(doc.sections):
    s.page_width=Cm(21);s.page_height=Cm(29.7);s.top_margin=Cm(3);s.bottom_margin=Cm(2.5);s.left_margin=Cm(2.5);s.right_margin=Cm(2);s.header_distance=Cm(1.5);s.footer_distance=Cm(1.75)
    if i==len(doc.sections)-1:
        s.different_first_page_header_footer=False
        pg=s._sectPr.find(qn('w:pgNumType'))
        if pg is None:pg=OxmlElement('w:pgNumType');s._sectPr.append(pg)
        pg.set(qn('w:start'),'1');pg.set(qn('w:fmt'),'decimal')
# TOC styles match explicit annotations; remove inherited distributed alignment.
for n in ['TOC 1','TOC 2']:
    if n in doc.styles:
        st=doc.styles[n];st.font.name='Times New Roman';st.font.size=Pt(14 if n=='TOC 1' else 12);st.font.bold=n=='TOC 1';st.paragraph_format.line_spacing=1.25;st.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.LEFT
        st.paragraph_format.left_indent=Pt(0 if n=='TOC 1' else 24);st.paragraph_format.first_line_indent=Pt(0)
        pr=st._element.get_or_add_rPr();ff=pr.find(qn('w:rFonts'))
        if ff is None:ff=OxmlElement('w:rFonts');pr.insert(0,ff)
        ff.set(qn('w:eastAsia'),'宋体')
doc.core_properties.title='基于OCR与语义检索的笔记管理系统设计与实现';doc.core_properties.author='陈鑫';doc.core_properties.subject='本科毕业论文初稿'
doc.save(OUT)
assert sha256(REF.read_bytes()).hexdigest()==before
with ZipFile(OUT) as z:
    finalinv={n:sha256(z.read(n)).hexdigest() for n in z.namelist()}
old=json.loads((ROOT/'template-inventory.json').read_text(encoding='utf8'))
preserve=['word/header1.xml','word/footer1.xml','word/footer2.xml','word/footer3.xml','word/footer4.xml','word/footer5.xml']
check={n:old.get(n)==finalinv.get(n) for n in preserve if n in old}
(ROOT/'build-report.json').write_text(json.dumps({'template_sha256':before,'sections':len(doc.sections),'paragraphs':len(doc.paragraphs),'tables':len(doc.tables),'inline_images':len(doc.inline_shapes),'preserved_parts':check,'output':str(OUT)},ensure_ascii=False,indent=2),encoding='utf8')
print(str(OUT));print(json.dumps(check))
