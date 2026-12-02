from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import json, textwrap, hashlib

ROOT=Path(__file__).parent
AS=ROOT/'assets'; AS.mkdir(exist_ok=True)
EV=ROOT/'evaluation'; EV.mkdir(exist_ok=True)
FONT='C:/Windows/Fonts/simsun.ttc'
def font(n): return ImageFont.truetype(FONT,n)
def diagram(name,boxes,edges,size=(1500,900)):
    im=Image.new('RGB',size,'white'); d=ImageDraw.Draw(im)
    for a,b,label in edges:
        if name=='er' and (a,b)==(0,7):
            d.line([(570,90),(20,90),(20,825),(570,825)],fill='black',width=3)
            d.polygon([(570,825),(552,817),(552,833)],fill='black')
            d.text((50,750),'1 : N',font=font(25),fill='black')
            continue
        x,y,w,h,_=boxes[a]; X,Y,W,H,_=boxes[b]
        sx,sy=x+w/2,y+h/2; ex,ey=X+W/2,Y+H/2
        dx,dy=ex-sx,ey-sy
        t=min((w/2)/abs(dx) if dx else 1e6,(h/2)/abs(dy) if dy else 1e6)
        u=min((W/2)/abs(dx) if dx else 1e6,(H/2)/abs(dy) if dy else 1e6)
        sx,sy=sx+dx*t,sy+dy*t; ex,ey=ex-dx*u,ey-dy*u
        d.line((sx,sy,ex,ey),fill='black',width=3)
        import math
        ang=math.atan2(ey-sy,ex-sx)
        d.polygon([(ex,ey),(ex-18*math.cos(ang-.4),ey-18*math.sin(ang-.4)),(ex-18*math.cos(ang+.4),ey-18*math.sin(ang+.4))],fill='black')
        if label and not (name=='ocr' and a==3):
            tx,ty=(sx+ex)/2,(sy+ey)/2; bb=d.textbbox((0,0),label,font=font(25)); tw=bb[2]
            d.rectangle((tx-tw/2-5,ty-18,tx+tw/2+5,ty+18),fill='white');d.text((tx,ty),label,anchor='mm',font=font(25),fill='black')
    for x,y,w,h,txt in boxes:
        d.rectangle((x,y,x+w,y+h),fill='white',outline='black',width=3)
        lines=txt.split('\n'); total=len(lines)*42
        fs=32
        while any(d.textlength(l,font=font(fs))>w-18 for l in lines):fs-=1
        for i,l in enumerate(lines):d.text((x+w/2,y+h/2-total/2+i*42+21),l,font=font(fs),anchor='mm',fill='black')
    im.save(AS/f'{name}.png',dpi=(240,240))
diagram('architecture',[(450,40,600,100,'React / TypeScript 浏览器界面'),(450,260,600,110,'FastAPI 认证与业务接口'),(40,540,410,130,'PostgreSQL / pgvector\n业务记录与向量'),(550,540,400,130,'本地持久化目录\n原图与应用文件'),(1080,260,360,110,'独立 Worker'),(1050,540,400,150,'外部 AI 服务\nOCR / Embedding / LLM')],[(0,1,'HTTP / SSE'),(1,2,'事务与查询'),(1,3,'文件读写'),(4,2,'领取 / 写回'),(1,5,'服务适配'),(4,5,'生成向量')],(1500,760))
diagram('usecases',[(40,260,240,150,'普通用户'),(480,40,550,140,'账户认证与服务配置'),(480,260,550,140,'笔记管理与图片校对'),(480,480,550,140,'检索与智能问答'),(1200,260,240,150,'管理员'),(1030,690,410,130,'账户管理 / 内容查看\n运行指标 / 审计')],[(0,1,''),(0,2,''),(0,3,''),(4,5,'管理权限')],(1500,870))
diagram('ocr',[(70,90,340,120,'上传并验证图片'),(570,90,340,120,'保存原图与草稿'),(1070,90,340,120,'调用 OCR 服务'),(1070,350,340,130,'保存识别状态\n成功填入空校对稿'),(570,350,340,130,'人工校对或手工录入'),(70,350,340,130,'确认生成正式笔记'),(70,650,340,100,'草稿标记已确认'),(570,650,340,100,'异步建立语义索引')],[(0,1,''),(1,2,''),(2,3,'成功 / 失败均记录'),(3,4,'保留已有人工修改'),(4,5,'用户确认'),(5,6,''),(5,7,'')],(1500,820))
diagram('indexing',[(50,80,350,120,'保存正文并增加版本'),(570,80,350,120,'创建 pending 任务'),(1090,80,350,120,'Worker 领取任务'),(1090,360,350,130,'检查当前版本\n旧任务丢弃'),(570,360,350,130,'分块与 Embedding\n校验向量与维度'),(50,360,350,130,'写回前再次检查版本'),(50,660,350,100,'一致则保存 ready'),(570,660,350,100,'失败记录原因并可重试')],[(0,1,''),(1,2,''),(2,3,''),(3,4,'版本一致'),(4,5,'调用成功'),(5,6,''),(4,7,'调用异常')],(1500,820))
diagram('rag',[(40,80,350,120,'问题与用户筛选范围'),(560,80,350,120,'关键词与语义检索'),(1080,80,350,120,'归一化融合与排序'),(1080,360,350,130,'前 5 篇相关笔记\n最多 10 个证据片段'),(560,360,350,130,'最近 8 条历史消息\n证据与受控工具'),(40,360,350,130,'调用 LLM\n不足时可补充模型知识'),(40,650,350,110,'保存回答与来源'),(560,650,350,110,'SSE 返回状态与结果')],[(0,1,''),(1,2,''),(2,3,''),(3,4,''),(4,5,''),(5,6,'失败保存安全错误'),(6,7,'')],(1500,820))
diagram('er',[(570,40,350,100,'用户 app_users'),(40,260,350,120,'会话 app_sessions'),(570,260,350,120,'正式笔记 formal_notes'),(1090,260,350,120,'草稿 note_drafts'),(40,530,350,120,'分类 / 标签\ncategories / tags'),(570,530,350,120,'索引 / 任务 / 片段\nindexes / jobs / chunks'),(1090,530,350,120,'识别记录 ocr_results'),(570,770,350,120,'聊天会话与消息')],[(0,1,'1 : N'),(0,2,'1 : N'),(0,3,'1 : N'),(2,4,'分类 N:1 / 标签 M:N'),(2,5,'1 : N'),(3,6,'1 : N'),(0,7,'1 : N')],(1500,950))

topics=[('事务','事务通过原子性、一致性、隔离性和持久性组织数据库操作。提交成功后修改成为持久记录，回滚撤销尚未完成的修改。','数据库操作失败时怎样撤销修改？'),('索引','数据库索引提供辅助访问路径，减少定位记录时需要扫描的数据。索引也增加写入和存储开销。','怎样减少数据库查询扫描的数据？'),('主键','主键唯一标识表中的记录，不允许为空；外键引用关联记录，帮助维护实体之间的约束。','怎样唯一标识一条数据库记录？'),('会话','用户登录后取得随机令牌，服务器保存令牌摘要与过期时间，退出时撤销会话。','登录凭据失效以后怎样阻止访问？'),('密码','密码使用随机盐与scrypt散列后保存，不保存明文，登录时重新计算并比较散列。','用户密码怎样保存比较合适？'),('权限','普通接口使用资源标识和用户标识共同查询，管理员接口另行检查角色，避免跨用户访问。','如何避免读取其他账户的笔记？'),('OCR','OCR把图片中的文字转成候选文本，识别成功仍可能存在错字，入库前需要人工校对。','截图中的文字怎样转成笔记？'),('草稿','图片草稿保存原图、识别结果和校对正文，确认后生成正式笔记，重复确认应被拒绝。','图片笔记确认之前保存在哪里？'),('校对','重识别结果仅在校对正文为空时自动填入，已有人工修改应当保留。','重新识别图片会覆盖手工修改吗？'),('向量','Embedding将文字编码为数值向量，查询与文档必须使用可兼容模型和相同维度。','语义检索为什么要求向量长度一致？'),('余弦','余弦相似度使用向量点积除以模长乘积，反映方向相近程度，不等于答案正确概率。','文本向量相似程度怎样比较？'),('融合','关键词与语义分数分别归一化，两路都有候选时各占一半；单路可用则使用单路结果。','精确匹配和语义匹配怎样一起排序？'),('分块','正文按最多2000字符切块，保留原文字段的起止偏移，当前没有重叠窗口。','长笔记怎样拆成可编码片段？'),('版本','正文修改增加content_version，Worker写回前检查当前版本，旧任务不能覆盖新正文索引。','怎样防止旧索引覆盖新笔记？'),('队列','独立Worker从数据库领取任务，API保存正文后返回，耗时向量生成在后台进行。','保存笔记为什么不用等待向量生成？'),('降级','Embedding失败时保留关键词检索，返回降级和可能不完整提示，不阻止正式笔记保存。','向量服务断开以后还能查找笔记吗？'),('分类','每篇笔记可以选择一个分类，删除分类时清空关联但不删除正文。','删除分类会不会连带删除笔记？'),('标签','笔记与标签是多对多关系，多标签筛选要求全部满足，关联表限制相同用户归属。','按多个标签过滤时采用什么关系？'),('引用','问答展示检索候选来源，引用存在不保证每句话都由片段支持，仍需核对原文。','回答有来源就一定完全可信吗？'),('历史','问答保留会话，构造请求时选取最近8条历史消息，避免无限增长的上下文。','连续聊天怎样控制历史消息长度？'),('工具','模型工具可以读取创建和更新本人笔记，更新前先读并检查正文版本。','模型修改笔记以前需要做什么检查？'),('SSE','服务器发送事件传递处理状态、工具事件与完成结果，网络中断后可以查看已保存消息。','聊天处理中怎样向页面传递状态？'),('密钥','API Key使用AES-GCM加密，附加认证数据绑定用户和能力，页面只展示遮蔽状态。','服务密钥怎样加密存储？'),('审计','管理员查看用户正文等动作记录操作者、对象和结果，便于追查管理访问。','怎样追查管理员查看正文的动作？'),('指标','运行指标按能力聚合请求数成功数失败数及延迟，不提供完整账户历史统计。','系统运行次数可以直接归到每个用户吗？'),('持久化','数据库和原图通过本地挂载目录持久保存，容器重建不应清除目录中的业务数据。','容器重建后如何保留笔记和原图？'),('导入','PDF导入抽取已有文本层，扫描PDF需要转图片OCR，DOCX内图片不属于文字导入范围。','扫描PDF能直接抽取文字吗？'),('重试','外部接口错误按鉴权额度网络超时等类型分类，修复配置后可以对失败索引重新处理。','接口鉴权失败以后应该如何恢复？'),('CER','字符错误率用替换删除插入之和除以参考字符数，整体统计按总字符加权。','OCR文字识别错误怎样计算？'),('MRR','平均倒数排名统计每个问题首个相关结果排名的倒数，未命中记为零。','检索首条相关结果的排序如何评价？')]
notes=[{'id':f'N{i:02}','title':a,'body':b} for i,(a,b,c) in enumerate(topics,1)]
queries=[{'id':f'Q{i:02}','text':c,'relevant':[f'N{i:02}'],'type':'paraphrase'} for i,(a,b,c) in enumerate(topics,1)]
for i in range(0,30,5):queries[i]['text']=topics[i][0];queries[i]['type']='literal'
(EV/'notes.json').write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding='utf8')
(EV/'queries.json').write_text(json.dumps(queries,ensure_ascii=False,indent=2),encoding='utf8')
qa=[{'id':f'A{i+1:02}','question':queries[j]['text'],'expected_points':notes[j]['body'],'relevant':queries[j]['relevant'],'correctness':None,'citation_support':None} for i,j in enumerate([0,6,8,10,13,15,18,20,25,26])]
qa[-2]={'id':'A09','question':'我的笔记有没有记录下次会议的时间？','expected_points':'语料没有会议时间，不得捏造个人记录','relevant':[],'correctness':None,'citation_support':None}
qa[-1]={'id':'A10','question':'请用一个生活例子解释什么是缓存。','expected_points':'允许模型知识补充，不应伪造笔记引用','relevant':[],'correctness':None,'citation_support':None}
(EV/'qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf8')
samples=[]
for i in range(12):
    lang=i//3
    txt=topics[i][1] if lang==0 else ('A note is saved before semantic indexing. The worker checks the content version before writing vectors. Human review protects the original meaning.' if lang==1 else 'OCR produces candidate text. 用户确认后生成正式笔记。Embedding unavailable: keyword search remains available. content_version = 3。')
    im=Image.new('RGB',(1400,800),'white');d=ImageDraw.Draw(im)
    width=30 if lang!=1 else 64
    for k,line in enumerate(textwrap.wrap(txt,width=width)):d.text((90,90+k*65),line,font=font(34-i%3*3),fill='black')
    if i%3==2:im=im.filter(ImageFilter.GaussianBlur(0.7))
    fn=f'ocr-{i+1:02}.png';im.save(EV/fn)
    samples.append({'id':f'O{i+1:02}','image':fn,'reference':txt,'condition':['清晰','小字号','轻度模糊'][i%3],'language':['中文','英文','混排','混排'][lang],'prediction':None})
(EV/'ocr.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf8')
print('Prepared 6 diagrams, 12 OCR images, 30 notes, 30 retrieval queries and 10 QA cases')
