const task=await taskSpace(18); const p=task.page('p1');
await p.fill('loc=css:input[placeholder="留空时从正文生成标题"]','异步索引与版本控制');
await p.fill('loc=css:textarea[placeholder="输入经过确认的正文内容"]','正式笔记保存后创建语义索引任务，由独立 Worker 生成向量。正文修改会增加 content_version，旧任务在写回前检查版本，避免过时结果覆盖当前索引。Embedding 不可用时，笔记仍可保存并通过关键词检索查找。');
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');
await q.goto('https://www.bing.com/search?q='+encodeURIComponent('"数据库系统概论（第6版）" "2023"'));
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,4500));
