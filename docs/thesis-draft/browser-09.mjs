const task=await taskSpace(18);const p=task.page('p1');
console.log(await p.evaluate(()=>[...document.querySelectorAll('input[type=file]')].map(x=>({label:x.getAttribute('aria-label'),accept:x.accept,multiple:x.multiple}))));
await p.setInputFiles('input[type=file]:not([aria-label])',['D:/ZhiJian/docs/thesis-draft/evaluation/ocr-01.png']);
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');await q.goto('https://fastapi.tiangolo.com/',{waitUntil:'domcontentloaded',timeout:20000});
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,1800));
