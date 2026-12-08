import { expect, test, type Page } from "@playwright/test";

/* Investigator workflows on real data. Requires a bootstrapped backend. */

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

test("all seven modules load real data without errors", async ({ page }) => {
  const errors = collectErrors(page);
  const checks: [string, RegExp | string][] = [
    ["/", "Risk tape"],
    ["/transactions", /\d[\d,]* transactions/],
    ["/network?center=AC9132497749", "Whole-graph structure"],
    ["/detection", "Alert queue"],
    ["/explain", "What drives the model overall"],
    ["/tracing", "Follow the money"],
    ["/accounts", /\d[\d,]* accounts/],
    ["/analytics", "Model comparison"],
  ];
  for (const [url, text] of checks) {
    await page.goto(url);
    await expect(page.getByText(text).first()).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

test("alert → explanation → trace → account → network", async ({ page }) => {
  const errors = collectErrors(page);
  // 1. open the highest-risk alert in the held-out test period
  await page.goto("/transactions?flagged=true&split=test&sort=score&order=desc");
  const firstRow = page.locator("tbody tr").first();
  await expect(firstRow).toBeVisible();
  const txId = (await firstRow.locator("td").first().innerText()).trim();
  await firstRow.click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("Model scores")).toBeVisible();
  await expect(drawer.locator("tbody tr")).toHaveCount(3);

  // 2. explanation
  await drawer.getByRole("link", { name: /Explain score/ }).click();
  await expect(page).toHaveURL(new RegExp(`/explain\\?tx=${txId}`));
  await expect(page.getByText(/Raised mainly by/)).toBeVisible();
  await expect(page.getByRole("table", { name: "SHAP contributions" })).toBeVisible();
  const sender = (await page.locator("main a[href^='/accounts/']").first().innerText()).trim();

  // 3. trace where the sender's money went
  await page.goto(`/tracing?node=${sender}&direction=forward&max_hops=3`);
  await expect(page.getByText("Reachable in time order")).toBeVisible();
  await page.locator("tbody tr").first().click();
  await expect(page.getByText(/transfers,/)).toBeVisible();

  // 4. account page, add a case note
  await page.goto(`/accounts/${sender}`);
  await expect(page.getByRole("heading", { name: sender })).toBeVisible();
  const note = `E2E review ${Date.now()}`;
  await page.getByLabel("New note").fill(note);
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByText(note)).toBeVisible();
  await page.getByRole("button", { name: "Delete note" }).first().click();
  await expect(page.getByText(note)).toHaveCount(0);

  // 5. network around the account
  await page.getByRole("link", { name: "Network", exact: true }).click();
  await expect(page.getByRole("heading", { name: `Neighbourhood of ${sender}` })).toBeVisible();
  await expect(page.getByRole("img", { name: "Transaction network graph" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("scoring sandbox returns three models with SHAP", async ({ page }) => {
  await page.goto("/detection");
  await page.getByRole("button", { name: "Structured transfer at night" }).click();
  await expect(page.getByText(/A score is a risk indicator for review/)).toBeVisible();
  await expect(page.getByRole("table", { name: "SHAP contributions" })).toBeVisible();
  await expect(page.getByText(/^threshold \d/)).toHaveCount(3);
});

test("route comparison shows the time-respecting route", async ({ page, request }) => {
  const chains = await (await request.get("/api/graph/chains?min_hops=4&limit=5")).json();
  const c = chains.chains[0];
  await page.goto(`/tracing?mode=route&source=${c.nodes[0]}&target=${c.nodes.at(-1)}`);
  await expect(page.getByText("Earliest arrival")).toBeVisible();
  await expect(page.getByText("time-respecting", { exact: true }).first()).toBeVisible();
});
