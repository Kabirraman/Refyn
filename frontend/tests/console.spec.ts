import { expect, test } from "@playwright/test";

test.use({channel: process.env.BROWSER_CHANNEL || "chromium"});
for (const width of [375, 1280]) {
  test("keyboard and run history at " + width, async ({ page }, info) => {
    await page.setViewportSize({width, height:800});
    await page.goto(process.env.TEST_UI_URL || "http://127.0.0.1:3000");
    const field = page.getByLabel("Access token");
    await page.keyboard.press("Tab");
    await expect(field).toBeFocused();
    await field.fill("local-browser-fixture-testing-only");
    await field.press("Enter");
    await expect(page.getByRole("navigation",{name:"Workspace navigation"})).toBeVisible();
    await page.getByRole("link",{name:/fixture\/browser-check/}).click();
    await expect(page.getByRole("heading",{name:"fixture/browser-check"})).toBeVisible();
    for (const status of ["Running","Failed","Cancelled","Completed"]) {
      await expect(page.locator(".badge").filter({hasText:status})).toBeVisible();
    }
    await page.screenshot({path:info.outputPath("repository-"+width+".png"),fullPage:true});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.getByLabel("Operator menu").click();
    await page.getByRole("button",{name:"Disconnect"}).click();
    await expect(field).toBeVisible();
    await field.fill("incorrect-browser-fixture-testing-only");
    await field.press("Enter");
    await expect(page.getByRole("main").getByRole("alert")).toContainText("Token rejected");
  });
}

test("Monaco renders both revision sides using local assets", async ({ page }) => {
  // Persisted comparison responses are covered separately by the backend integration suite.
  await page.route("**/api/v1/projects/*/jobs", route => route.fulfill({json: [{
    id: "monaco-fixture", status: "VERIFICATION_PENDING", stage: "VERIFYING",
    created_at: "2026-01-01T00:00:00Z", attempts: 1, error_code: null, modernization: true,
  }]}));
  await page.route("**/api/v1/jobs/monaco-fixture/**", route => {
    const url = new URL(route.request().url());
    const action = url.pathname.split("/").at(-1);
    if (action === "workflow") return route.fulfill({json: {status: "VERIFICATION_PENDING", checkpoints: [], metrics: {}, provider_calls: []}});
    if (action === "events") return route.fulfill({json: []});
    if (action === "verification") return route.fulfill({json: {revision_id: "test-revision", verification_status: "PENDING", diff: "+candidate_marker = 2"}});
    if (action === "comparison") return route.fulfill({json: url.searchParams.has("path")
      ? {original: "original_marker = 1\n", candidate: "candidate_marker = 2\n", added: 1, removed: 1}
      : {files: ["module.py"]}});
    return route.abort();
  });
  await page.setViewportSize({width: 1440, height: 1000});
  await page.goto(process.env.TEST_UI_URL || "http://127.0.0.1:3000");
  await page.getByLabel("Access token").fill("local-browser-fixture-testing-only");
  await page.getByRole("button", {name: "Connect", exact: true}).click();
  await page.getByRole("link", {name:/fixture\/browser-check/}).click();
  await page.getByRole("button", {name: "Open run"}).click();
  await page.getByRole("button", {name: "Diff", exact: true}).click();
  await expect(page.getByLabel("Changed file")).toHaveValue("module.py");
  await expect(page.locator(".monaco-diff-editor .view-lines").filter({hasText: "original_marker"})).toBeVisible({timeout: 20000});
  await expect(page.locator(".monaco-diff-editor .view-lines").filter({hasText: "candidate_marker"})).toBeVisible();
  await page.getByRole("button",{name:"Inline view",exact:true}).click();
  await expect(page.getByRole("button",{name:"Side-by-side",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Report",exact:true}).click();
  await expect(page.getByRole("button",{name:"Download approved ZIP"})).toBeDisabled();
});

test("workspace sections, theme persistence and import consent", async ({page}, info) => {
  await page.setViewportSize({width:1440,height:960});
  await page.goto(process.env.TEST_UI_URL || "http://127.0.0.1:3000");
  await page.getByLabel("Access token").fill("local-browser-fixture-testing-only");
  await page.getByRole("button",{name:"Connect",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Workspace overview"})).toBeVisible();
  await expect(page.getByRole("link",{name:/fixture\/browser-check/})).toBeVisible();
  await page.screenshot({path:info.outputPath("overview-dark.png"),fullPage:true});
  await page.getByRole("button",{name:"Switch to light theme"}).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  await page.reload();
  await expect(page.getByRole("heading",{name:"Workspace overview"})).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  const nav=page.getByRole("navigation",{name:"Workspace navigation"});
  for (const section of ["Repositories","Modernization Runs","Reports","Benchmarks","Settings"]) {
    await nav.getByRole("link",{name:section,exact:true}).click();
    await expect(page.getByRole("heading",{name:new RegExp("^"+section+"$","i")}).first()).toBeVisible();
    await page.screenshot({path:info.outputPath(section.replaceAll(" ","-").toLowerCase()+".png"),fullPage:true});
  }
  await nav.getByRole("link",{name:"Repositories",exact:true}).click();
  await page.getByRole("button",{name:"Import repository"}).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("checkbox",{name:/Approve this repository/})).not.toBeChecked();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await page.setViewportSize({width:390,height:844});
  for (const section of ["Overview","Repositories","Modernization Runs","Reports","Benchmarks","Settings"]) {
    await nav.getByRole("link",{name:section,exact:true}).click();
    const heading=section==="Overview"?"Workspace overview":section;
    await expect(page.getByRole("heading",{name:new RegExp("^"+heading+"$","i")})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await page.screenshot({path:info.outputPath("mobile-"+section.replaceAll(" ","-").toLowerCase()+".png"),fullPage:true});
  }
});

test("approval consent queues a repository using the real import API", async ({page}) => {
  await page.goto(process.env.TEST_UI_URL || "http://127.0.0.1:3000");
  await page.getByLabel("Access token").fill("local-browser-fixture-testing-only");
  await page.getByRole("button",{name:"Connect",exact:true}).click();
  await page.getByRole("button",{name:"Import repository",exact:true}).click();
  const dialog=page.getByRole("dialog");
  await dialog.getByLabel("Public GitHub repository URL").fill("https://github.com/pypa/sampleproject");
  await dialog.getByRole("button",{name:"Check repository"}).click();
  await expect(dialog.getByRole("status")).toContainText("Counts are measured during import.");
  await dialog.getByRole("button",{name:"Import repository",exact:true}).click();
  await expect(dialog.getByRole("alert")).toContainText("Approve this public repository");
  await dialog.getByRole("checkbox",{name:/Approve this repository/}).check();
  await dialog.getByRole("button",{name:"Import repository",exact:true}).click();
  await expect(page.getByRole("heading",{name:"pypa/sampleproject"})).toBeVisible({timeout:15000});
  await expect(page.locator(".repository-meta").getByText("Queued")).toBeVisible();
});

test("file search opens a source snapshot in Monaco", async ({page}, info) => {
  await page.route("**/api/v1/projects/*/files*", route => {
    const selected = new URL(route.request().url()).searchParams.get("path");
    return route.fulfill({json:selected ? {path:selected,language:"python",source:"source_snapshot = 42\n"} : [
      {path:"src/example.py",language:"python"}, {path:"src/other.py",language:"python"},
    ]});
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto(process.env.TEST_UI_URL || "http://127.0.0.1:3000");
  await page.getByLabel("Access token").fill("local-browser-fixture-testing-only");
  await page.getByRole("button",{name:"Connect",exact:true}).click();
  await page.getByRole("link",{name:/fixture\/browser-check/}).click();
  await page.getByRole("button",{name:"Files",exact:true}).click();
  await page.getByLabel("Find a file").fill("example");
  await expect(page.getByRole("button",{name:"other.py",exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"example.py",exact:true}).click();
  await expect(page.locator(".monaco-editor .view-lines").filter({hasText:"source_snapshot"})).toBeVisible({timeout:20000});
  await page.screenshot({path:info.outputPath("files-mobile.png"),fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("pending runtime still shows static cleanup and bundle evidence", async ({page}) => {
  await page.route("**/api/v1/**", async route => {
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith("/session")) return route.fulfill({json:{authenticated:true}});
    if(path.endsWith("/workspace")) return route.fulfill({json:{repositories:[],activity:[],counts:{repositories:0,runs:0,verified:0,review:0}}});
    if(path.endsWith("/status")) return route.fulfill({json:{available:true}});
    if(path.endsWith("/ready")) return route.fulfill({json:{status:"ready"}});
    if(path.endsWith("/settings")) return route.fulfill({json:{execution_backend:"pending"}});
    if(path.endsWith("/workflow")) return route.fulfill({json:{status:"VERIFICATION_PENDING",metrics:{},checkpoints:[],provider_calls:[]}});
    if(path.endsWith("/verification")) return route.fulfill({json:{
      verification_status:"PENDING", runtime_pending:"runtime_backend_unavailable", revision_id:null, baseline:null,
      candidate:{
        execution:null, static_summary:{available:true,original:8,resolved:8,introduced:0,remaining:0,candidate:0,net_reduction:8},
        syntax:{"legacy_utils.py":{ast:true,compiled:true,runtime:"3.13.3"}},
        test_bundle_integrity:{verified:true,generated_file_count:4,sha256:"a".repeat(64)},
        cleanup:{"legacy_utils.py":{passes:1,findings_before:5,findings_after:0,resolved_by_cleanup:[{rule:"F401"}]}},
      },
    }});
    return route.fulfill({status:404,json:{}});
  });
  await page.goto((process.env.TEST_UI_URL||"http://127.0.0.1:3000")+"/#reports/cleanup-test");
  await expect(page.getByRole("heading",{name:"Static verification"})).toBeVisible();
  await expect(page.getByText("Python 3.12 container compilation:").getByText("Not run")).toBeVisible();
  await expect(page.getByText("Frozen bundle integrity:").getByText("Matched")).toBeVisible();
  await page.getByText("Local syntax and compilation",{exact:true}).click();
  await expect(page.getByText("3.13.3",{exact:true})).toBeVisible();
  await page.getByText("Deterministic Ruff cleanup",{exact:true}).click();
  await expect(page.getByText("F401",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Download approved ZIP"})).toBeDisabled();
});

test("benchmark dashboard charts recorded evidence and downloads the same artifact", async ({page}) => {
  const response=page.waitForResponse(value=>value.url().endsWith("/api/v1/benchmarks") && value.ok());
  await page.goto((process.env.TEST_UI_URL||"http://127.0.0.1:3000")+"/#benchmarks");
  await page.getByLabel("Access token").fill("local-browser-fixture-testing-only");
  await page.getByRole("button",{name:"Connect", exact:true}).click();
  await expect(page.getByRole("heading",{name:"Benchmarks"})).toBeVisible();
  await expect(page.getByText("Language detection 5/5", {exact:false})).toBeVisible();
  await expect(page.locator(".recharts-surface")).toBeVisible();
  const ruff=page.getByRole("row").filter({has:page.getByRole("rowheader",{name:"Ruff-only",exact:true})});
  const evidence=await (await response).json();
  await expect(ruff).toContainText(evidence.arms.ruff.candidate_scans+"/"+evidence.arms.ruff.fixtures);
  await page.getByLabel("Chart metric").selectOption("verified");
  if (Object.values(evidence.arms).every(arm=>(arm as {verified:number|null}).verified===null)) {
    await expect(page.getByText("No measured values for this metric.")).toBeVisible();
  }
  const download=page.waitForEvent("download");
  await page.getByRole("button",{name:"Download raw JSON"}).click();
  expect((await download).suggestedFilename()).toBe("refyn-benchmark.json");
});
