const task=await taskSpace('知笺论文界面取证');
const page=task.page('p1');
await page.goto('http://127.0.0.1:5174');
console.log({space:task.spaceId});
console.log(await page.snapshot());
