const task=await taskSpace(18); const p=task.page('p1');
console.log(await p.snapshot());
const q=task.page('p2');
for(const query of ['周志华 机器学习 清华大学出版社 2016','软件工程 导论 第6版 张海藩 牟永敏 清华大学出版社','数据库系统概论 第6版 王珊 杜小勇 陈红 高等教育出版社']){
await q.goto('https://www.bing.com/search?q='+encodeURIComponent(query));
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,6500));
}
