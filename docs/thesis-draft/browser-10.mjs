const task=await taskSpace(18);const p=task.page('p1');
console.log(await p.snapshot({scope:'full_page'}));
await p.screenshot({path:'D:/ZhiJian/docs/thesis-draft/assets/ui-ocr.png',fullPage:true});
await p.click("loc=role:button[name='新聊天']");
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');
await q.goto('https://www.bing.com/search?q='+encodeURIComponent('"数据库系统概论" "9787040591255"'));
console.log(await q.evaluate(()=>[...document.querySelectorAll('li.b_algo')].slice(0,4).map(x=>({text:x.innerText,url:x.querySelector('h2 a')?.href}))));
