const task=await taskSpace(18); const p=task.page('p1');
await p.fill('loc=css:input[type=email]','thesis.review.20261122@example.com');
await p.fill('loc=css:input[type=password]','ThesisReview_2026!Demo');
await p.click("loc=role:button[name='注册']");
console.log(await p.snapshot());
const q=task.page('p2');
await q.goto('https://www.tup.tsinghua.edu.cn/booksCenter/book_08132901.html');
console.log((await q.evaluate(()=>document.body.innerText)).slice(0,9000));
