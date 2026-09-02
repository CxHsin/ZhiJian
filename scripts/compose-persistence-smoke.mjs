#!/usr/bin/env node

import { execFileSync } from "node:child_process";
import { readFile, stat } from "node:fs/promises";
import { resolve } from "node:path";

const repositoryRoot = resolve(import.meta.dirname, "..");
const apiBaseUrl = process.env.WAYFINDER_API_URL ?? "http://127.0.0.1:8000/api/v1";
const requireFreshStorage = process.env.WAYFINDER_REQUIRE_FRESH_STORAGE === "1";
const smokePassword = "T15 persistence smoke password";
const onePixelPng = Uint8Array.from([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
  0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x04, 0x00, 0x00, 0x00, 0xb5, 0x1c, 0x0c, 0x02, 0x00, 0x00, 0x00,
  0x0b, 0x49, 0x44, 0x41, 0x54, 0x08, 0xd7, 0x63, 0xf8, 0xcf, 0xc0, 0xf0,
  0x1f, 0x00, 0x05, 0x00, 0x01, 0xff, 0x89, 0x99, 0x3d, 0x1d, 0x00, 0x00,
  0x00, 0x00, 0x49, 0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82,
]);

function compose(args) {
  execFileSync("docker", ["compose", ...args], {
    cwd: repositoryRoot,
    stdio: "inherit",
  });
}

async function composePathFromEnvironment(name, fallback) {
  if (process.env[name]) return process.env[name];
  const environmentFile = await readFile(resolve(repositoryRoot, ".env"), "utf8").catch(() => "");
  const line = environmentFile
    .split(/\r?\n/)
    .find((candidate) => new RegExp(`^\\s*${name}\\s*=`).test(candidate));
  if (!line) return fallback;
  const value = line.slice(line.indexOf("=") + 1).trim();
  return value.replace(/^("|')(.*)\1$/, "$2") || fallback;
}

async function requestResponse(path, options = {}) {
  const response = await fetch(`${apiBaseUrl}${path}`, options);
  if (!response.ok) {
    throw new Error(`API request failed (${response.status}) at ${path}`);
  }
  return response;
}

async function requestJson(path, options = {}) {
  const response = await requestResponse(path, options);
  if (response.status === 204) return null;
  return response.json();
}

async function requestBytes(path, options = {}) {
  const response = await requestResponse(path, options);
  return new Uint8Array(await response.arrayBuffer());
}

async function waitForReady() {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${apiBaseUrl}/health/ready`);
      if (response.ok) {
        const readiness = await response.json();
        if (
          readiness.status === "ready" &&
          readiness.checks?.postgres?.status === "ok" &&
          readiness.checks?.pgvector?.status === "ok" &&
          readiness.checks?.migrations?.status === "ok" &&
          readiness.checks?.migrations?.version === "010_audit_events" &&
          readiness.checks?.storage?.status === "ok"
        ) {
          return readiness;
        }
      }
    } catch {
      // The containers may still be starting.
    }
    await new Promise((resolvePromise) => setTimeout(resolvePromise, 2_000));
  }
  throw new Error("API did not become ready within 90 seconds");
}

async function requireDirectory(path) {
  const metadata = await stat(path).catch(() => null);
  requireValue(metadata?.isDirectory(), `expected persistent directory: ${path}`);
}

async function requireAbsentDirectory(path) {
  const metadata = await stat(path).catch(() => null);
  requireValue(!metadata, `fresh storage directory already exists: ${path}`);
}

function bytesEqual(left, right) {
  return left.byteLength === right.byteLength && left.every((value, index) => value === right[index]);
}

function requireValue(condition, message) {
  if (!condition) throw new Error(message);
}

async function main() {
  const email = `t15-persistence-${Date.now()}@example.com`;
  const title = "T15 persistence smoke note";
  const body = "This confirmed body must survive container recreation.";
  const postgresDataDirectory = resolve(
    repositoryRoot,
    await composePathFromEnvironment("POSTGRES_DATA_DIR", "data/postgres"),
  );
  const applicationDataDirectory = resolve(
    repositoryRoot,
    await composePathFromEnvironment("APP_DATA_DIR", "data/app"),
  );

  console.log("Starting Compose services...");
  if (requireFreshStorage) {
    await requireAbsentDirectory(postgresDataDirectory);
    await requireAbsentDirectory(applicationDataDirectory);
  }
  compose(["up", "--build", "-d"]);
  await waitForReady();
  await requireDirectory(postgresDataDirectory);
  await requireDirectory(applicationDataDirectory);

  const registered = await requestJson("/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: smokePassword }),
  });
  const token = registered.access_token;
  const headers = {
    Authorization: `Bearer ${token}`,
  };

  const form = new FormData();
  form.append("file", new Blob([onePixelPng], { type: "image/png" }), "persistence-smoke.png");
  const draft = await requestJson("/note-drafts", { method: "POST", headers, body: form });
  const draftId = draft.id;
  await requestJson(`/note-drafts/${draftId}`, {
    method: "PUT",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ title, body }),
  });
  const formalized = await requestJson(`/note-drafts/${draftId}/formalize`, {
    method: "POST",
    headers,
  });
  requireValue(formalized.title === title && formalized.body === body, "draft was not formalized");
  const originalImage = await requestBytes(`/note-drafts/${draftId}/image`, { headers });
  requireValue(bytesEqual(originalImage, onePixelPng), "image was not readable");

  console.log("Recreating containers while retaining bind mounts...");
  compose(["down"]);
  compose(["up", "--build", "-d"]);
  await waitForReady();

  const loggedIn = await requestJson("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: smokePassword }),
  });
  const restoredHeaders = { Authorization: `Bearer ${loggedIn.access_token}` };
  const notes = await requestJson("/notes", { headers: restoredHeaders });
  const restoredNote = notes.items.find((note) => note.id === formalized.id);
  requireValue(restoredNote?.title === title && restoredNote?.body === body, "formal note content was not retained");
  const drafts = await requestJson("/note-drafts", { headers: restoredHeaders });
  requireValue(drafts.items.some((item) => item.id === draftId && item.status === "formalized"), "draft metadata was not retained");
  const restoredImage = await requestBytes(`/note-drafts/${draftId}/image`, {
    headers: restoredHeaders,
  });
  requireValue(bytesEqual(restoredImage, originalImage), "uploaded image content was not retained");
  console.log("Compose persistence smoke: PASS (database metadata and uploaded image survived recreation)");
}

main().catch((error) => {
  console.error(`Compose persistence smoke: FAIL — ${error.message}`);
  process.exitCode = 1;
});
