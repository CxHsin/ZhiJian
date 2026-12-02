#!/usr/bin/env node

import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const webUrl = process.env.WAYFINDER_WEB_URL ?? "http://127.0.0.1:5174";
const email = `t15-browser-${Date.now()}@example.com`;
const password = "T15 browser smoke password";
const noteBody = "The browser smoke citation evidence is the release acceptance phrase.";
const question = "What phrase is identified as the release acceptance phrase in the browser smoke note?";
const expectedAnswer = "release acceptance phrase";
const imagePath = process.env.WAYFINDER_SMOKE_IMAGE;
const expectedOCRText = process.env.WAYFINDER_SMOKE_EXPECTED_OCR_TEXT;
const requireRealAI = process.env.WAYFINDER_REQUIRE_REAL_AI === "1";
const capabilityLabels = { ocr: "OCR", embedding: "Embedding", llm: "大模型" };

const aiConfiguration = {
  ocr: {
    serviceType: process.env.WAYFINDER_OCR_SERVICE_TYPE ?? "json",
    endpoint: process.env.WAYFINDER_OCR_ENDPOINT,
    apiKey: process.env.WAYFINDER_OCR_API_KEY,
    model: process.env.WAYFINDER_OCR_MODEL,
  },
  embedding: {
    serviceType: process.env.WAYFINDER_EMBEDDING_SERVICE_TYPE ?? "openai_compatible",
    endpoint: process.env.WAYFINDER_EMBEDDING_ENDPOINT,
    apiKey: process.env.WAYFINDER_EMBEDDING_API_KEY,
    model: process.env.WAYFINDER_EMBEDDING_MODEL,
    dimension: process.env.WAYFINDER_EMBEDDING_DIMENSION,
  },
  llm: {
    serviceType: process.env.WAYFINDER_LLM_SERVICE_TYPE ?? "openai_compatible",
    endpoint: process.env.WAYFINDER_LLM_ENDPOINT,
    apiKey: process.env.WAYFINDER_LLM_API_KEY,
    model: process.env.WAYFINDER_LLM_MODEL,
  },
};

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

async function smoke() {
  if (requireRealAI) {
    assert(imagePath, "WAYFINDER_SMOKE_IMAGE is required when real AI mode is enabled");
    assert(expectedOCRText, "WAYFINDER_SMOKE_EXPECTED_OCR_TEXT is required when real AI mode is enabled");
    for (const [capability, configuration] of Object.entries(aiConfiguration)) {
      assert(configuration.endpoint, `${capability} endpoint is required for real AI mode`);
      assert(configuration.apiKey, `${capability} API key is required for real AI mode`);
      if (capability !== "ocr") assert(configuration.model, `${capability} model is required for real AI mode`);
      if (capability === "embedding") assert(configuration.dimension, "embedding dimension is required for real AI mode");
    }
  }

  let playwright;
  try {
    try {
      playwright = await import("playwright");
    } catch {
      playwright = await import(
        pathToFileURL(resolve(import.meta.dirname, "../frontend/node_modules/playwright/index.mjs"))
          .href,
      );
    }
  } catch {
    throw new Error(
      "Playwright is required for the executable browser smoke check; install it in local tooling first",
    );
  }

  const browser = await playwright.chromium.launch({
    headless: process.env.WAYFINDER_HEADFUL !== "1",
  });
  const page = await browser.newPage();
  try {
    await page.goto(webUrl, { waitUntil: "domcontentloaded" });
    await assertText(page, "知笺");
    await assertText(page, "已就绪");

    await page.getByRole("button", { name: "创建账户" }).click();
    await page.getByLabel("邮箱").fill(email);
    await page.getByLabel("密码").fill(password);
    await page.getByRole("button", { name: "注册" }).click();
    await assertText(page, email);

    await page.getByRole("button", { name: "退出登录" }).click();
    await page.getByRole("button", { name: "已有账户，登录" }).click();
    await page.getByLabel("邮箱").fill(email);
    await page.getByLabel("密码").fill(password);
    await page.getByRole("button", { name: "登录" }).click();
    await assertText(page, email);

    const navigation = page.getByRole("navigation", { name: "主导航" });
    await page.getByRole("button", { name: "设置", exact: true }).click();
    const settings = page.getByRole("dialog", { name: "设置", exact: true });
    await settings.getByRole("heading", { name: "外观", exact: true }).waitFor({ state: "visible" });
    await settings.getByRole("button", { name: "模型", exact: true }).click();

    const wizard = settings.locator('section[aria-label="AI 服务配置向导"]');
    if (requireRealAI) {
      const capabilityNames = ["ocr", "embedding", "llm"];
      for (const [index, capability] of capabilityNames.entries()) {
        await configureCapability(
          wizard,
          capability,
          aiConfiguration[capability],
          capabilityNames[index + 1],
        );
      }
    } else {
      const wizardSkip = settings.getByRole("button", { name: "跳过向导" });
      if (await wizardSkip.isVisible()) await wizardSkip.click();
    }

    await settings.getByRole("button", { name: "关闭设置" }).click();
    await navigation.getByRole("button", { name: "笔记", exact: true }).click();

    const notes = page.locator('section[aria-label="正式笔记"]');
    await page.getByRole("button", { name: "＋ 新建笔记", exact: true }).click();
    await notes.getByLabel("标题").fill("浏览器冒烟文字笔记");
    await notes.getByLabel("正文").fill(noteBody);
    await notes.getByRole("button", { name: "保存笔记" }).click();
    await assertText(notes, "正式笔记已保存");

    await page.getByRole("button", { name: "＋ 新建笔记", exact: true }).click();
    await page.waitForFunction(() => {
      const editor = document.querySelector('section[aria-label="正式笔记"] .note-editor');
      return editor?.querySelector('input')?.value === "" && editor?.querySelector('textarea')?.value === "";
    });
    assert(await notes.getByLabel("标题", { exact: true }).inputValue() === "", "Top new-note button did not clear the title");
    assert(await notes.getByLabel("正文", { exact: true }).inputValue() === "", "Top new-note button did not clear the body");

    const draft = notes;
    const file = imagePath
      ? imagePath
      : {
          name: "browser-smoke.png",
          mimeType: "image/png",
          buffer: Buffer.from(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            "base64",
          ),
        };
    await draft.locator('input[type="file"]').setInputFiles(file);
    await draft.locator(".imported-image").first().waitFor();
    const draftBody = draft.getByLabel("正文", {exact: true});
    if (requireRealAI) {
      await draftBody.waitFor({ state: "visible", timeout: 15_000 });
      assert(
        (await draftBody.inputValue()).includes(expectedOCRText),
        "OCR result did not contain the expected reference text",
      );
    }
    await draftBody.fill("browser smoke OCR correction evidence");
    await draft.getByRole("button", { name: "保存笔记" }).click();
    await assertText(draft, "正式笔记已保存");

    await navigation.getByRole("button", { name: "笔记", exact: true }).click();
    await notes.getByLabel("关键词检索").fill("browser smoke");
    await notes.getByRole("button", { name: "检索" }).click();
    await assertText(notes, "浏览器冒烟文字笔记");
    await assertText(notes, "browser smoke OCR correction evidence");

    await navigation.getByRole("button", { name: "新聊天" }).click();
    const session = page.locator('section[aria-label="笔记检索会话"]');
    await session.getByLabel("问题").fill(question);
    await session.getByRole("button", { name: "提问" }).click();
    if (requireRealAI) {
      const citation = session.locator(".session-citation").first();
      await citation.waitFor({ state: "visible", timeout: 30_000 });
      await assertText(citation, "浏览器冒烟文字笔记");
      await assertText(citation, noteBody);
      const assistant = session.locator(".session-message.assistant").last();
      await assistant.waitFor({ state: "visible", timeout: 30_000 });
      const answer = assistant.locator("p").first();
      await answer.waitFor({ state: "visible", timeout: 30_000 });
      assert(
        (await answer.innerText()).toLowerCase().includes(expectedAnswer),
        "assistant answer did not contain the expected fact",
      );
    } else {
      await assertText(session, /不可用/);
    }
    console.log("Browser smoke: PASS (register/login, text note, image correction, save, search, Q&A)");
  } finally {
    if (process.env.WAYFINDER_SMOKE_SCREENSHOT) {
      await page.screenshot({ path: process.env.WAYFINDER_SMOKE_SCREENSHOT, fullPage: true });
    }
    await browser.close();
  }
}

async function configureCapability(wizard, capability, configuration, nextCapability) {
  const card = wizard.locator(".config-card");
  await card.getByLabel("适配器", { exact: true }).selectOption(configuration.serviceType);
  await card.locator('input[type="url"]').fill(configuration.endpoint);
  await card.locator('input[type="password"]').fill(configuration.apiKey);
  const model = card.getByLabel("模型 ID", { exact: true });
  if (configuration.model) {
    if (await model.isEditable()) await model.fill(configuration.model);
    else assert(await model.inputValue() === configuration.model, "OCR model does not match the selected adapter");
  }
  if (capability === "embedding") await card.getByLabel("向量维度").fill(configuration.dimension);
  await card.getByRole("button", { name: "测试连接" }).click();
  await assertText(card, "连接测试成功");
  await card.getByRole("button", { name: "保存配置" }).click();
  if (nextCapability) {
    await wizard
      .getByRole("heading", { name: `配置 ${capabilityLabels[nextCapability]}` })
      .waitFor({ state: "visible", timeout: 15_000 });
  } else {
    await wizard.waitFor({ state: "hidden", timeout: 15_000 });
  }
}

async function assertText(locator, expected) {
  await locator.getByText(expected).first().waitFor({ state: "visible", timeout: 15_000 });
}

smoke().catch((error) => {
  console.error(`Browser smoke: FAIL — ${error.message}`);
  process.exitCode = 1;
});
