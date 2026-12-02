const task=await taskSpace(18);const q=task.page('p2');
await q.goto('https://product.dangdang.com/29567906.html',{waitUntil:'domcontentloaded',timeout:20000});
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,10000));
