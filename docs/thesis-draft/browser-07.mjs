const task=await taskSpace(18);const p=task.page('p1');
console.log(await p.snapshot({scope:'full_page'}));
const q=task.page('p2');const fs=await import('node:fs/promises');
const urls=['https://arxiv.org/abs/2402.03216','https://arxiv.org/abs/2009.09941','https://arxiv.org/abs/2309.15217','https://arxiv.org/abs/2312.10997','https://arxiv.org/abs/2005.11401','https://arxiv.org/abs/2109.10282','https://arxiv.org/abs/1908.10084','https://nlp.stanford.edu/IR-book/','https://fastapi.tiangolo.com/','https://react.dev/learn','https://www.postgresql.org/docs/16/','https://github.com/pgvector/pgvector'];
let out=[];for(const url of urls){try{await q.goto(url,{timeout:20000});let text=await q.evaluate(()=>document.body.innerText);out.push({url,text:text.slice(0,18000)});console.log(url,text.slice(0,800));}catch(e){out.push({url,error:String(e)});console.log(url,String(e));}}
await fs.writeFile('D:/ZhiJian/docs/thesis-draft/reference-evidence.json',JSON.stringify(out,null,2));
