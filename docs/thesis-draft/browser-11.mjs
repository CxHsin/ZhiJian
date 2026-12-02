const task=await taskSpace(18);const p=task.page('p1');
await p.fill('loc=css:textarea[placeholder="发消息，或询问你的笔记…"]','怎样防止旧的索引任务覆盖最新笔记？');
await p.click('loc=css:button[aria-label="提问"]');
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');
await q.goto('https://www.bing.com/search?q='+encodeURIComponent('site:hep.com.cn 数据库系统概论 第6版 王珊'));
console.log(await q.evaluate(()=>[...document.querySelectorAll('li.b_algo')].slice(0,3).map(x=>({text:x.innerText,url:x.querySelector('h2 a')?.href}))));
