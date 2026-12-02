from pathlib import Path
from docx import Document
import re

root = Path(__file__).parent
path = root / '基于OCR与语义检索的笔记管理系统设计与实现-陈鑫-初稿修订版.docx'
doc = Document(path)
replacements = {
    '开题报告列出的文献涉及OCR综述、档案信息化、记事本应用及企业管理等方向[5-8,14-15]。这些选题为本课题确定图片录入与校对流程提供了相关研究线索。':
    '现有研究涵盖光学字符识别技术综述，以及OCR在档案信息化、记事本、保险产品识别和企业管理中的应用[5-8,14-15]。这些研究体现了OCR在纸质资料数字化和图像文字录入中的应用价值。',
    '开题报告所列个人笔记与文本相似度研究，为将内容管理和相似内容查找结合提供了研究线索[1-4]。':
    '个人笔记管理相关研究涉及云笔记系统、基于文本相似度的笔记管理、微服务架构和个人知识管理等方向[1-4]。其中，基于文本相似度的笔记管理研究将相似内容查找引入笔记管理，为改进笔记检索提供了参考[2]。',
    '开题报告所列相关研究包括检索式问答综述、大语言模型问答综述以及法律、铁路和高校知识问答等应用方向[9-13]。':
    '相关研究涵盖检索式自动问答、大语言模型智能问答，以及法律、铁路和高校知识库等领域的检索增强问答应用[9-13]。这些研究为将文档检索与问答功能结合提供了参考。',
}
counts = {s: 0 for s in replacements}
for p in doc.paragraphs:
    text = p.text
    for old, new in replacements.items():
        if old in text:
            text = text.replace(old, new)
            counts[old] += 1
    if text != p.text:
        p.runs[0].text = text
        for run in p.runs[1:]:
            run.text = ''
assert all(n == 1 for n in counts.values()), counts
assert not any('开题报告' in p.text for p in doc.paragraphs)
refs = [p.text for p in doc.paragraphs if re.match(r'^\[\d+\]', p.text)]
assert refs == (root / 'references-from-opening.txt').read_text(encoding='utf8').splitlines()
doc.save(path)
print('Corrected three literature paragraphs; all 15 references preserved.')
