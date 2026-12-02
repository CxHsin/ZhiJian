const task=await taskSpace(18); const p=task.page('p1');
await p.click("loc=role:button[name='创建账户']");
console.log(await p.snapshot());
const q=await task.newPage();
await q.goto('https://www.bing.com/search?q=信息检索导论+王斌+李航+统计学习方法+周志华+机器学习+出版社');
console.log(await q.snapshot());
