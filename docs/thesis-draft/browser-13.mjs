const task=await taskSpace(18);const p=task.page('p1');
await p.screenshot({path:'D:/ZhiJian/docs/thesis-draft/assets/ui-settings.png',fullPage:true});
console.log('Captured actual unconfigured OCR settings.');
const q=task.page('p2');await q.goto('https://www.bing.com/search?q='+encodeURIComponent('数据库系统概论 第6版 王珊 杜小勇 陈红 高等教育出版社'),{waitUntil:'domcontentloaded'});
console.log(await q.snapshot());
