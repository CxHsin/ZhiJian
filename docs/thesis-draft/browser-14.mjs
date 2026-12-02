const task=await taskSpace(18);const q=task.page('p2');
const links=await q.evaluate(()=>[...document.querySelectorAll('a')].filter(a=>a.innerText.includes('数据库系统概论')).map(a=>a.href));
console.log(links.slice(0,5));
const link=links.find(x=>x.includes('bing.com/ck'));
if(link){const u=new URL(link).searchParams.get('u');const actual=u?.startsWith('a1')?Buffer.from(u.slice(2),'base64').toString():link;console.log(actual);await q.goto(actual,{waitUntil:'domcontentloaded',timeout:20000});console.log((await q.evaluate(()=>document.body.innerText)).slice(0,6000));}
