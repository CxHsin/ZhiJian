const task=await taskSpace(18);const p=task.page('p1');
console.log(await p.snapshot({scope:'full_page'}));
await p.screenshot({path:'D:/ZhiJian/docs/thesis-draft/assets/ui-chat.png',fullPage:true});
await p.click("loc=role:button[name='设置']");
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');await q.goto('https://www.cambridge.org/highereducation/books/introduction-to-information-retrieval/669D108D20F556C5C30957D63B5AB65C',{waitUntil:'domcontentloaded',timeout:20000});
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,2500));
