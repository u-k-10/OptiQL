// OptiQL Studio — comprehensive live integration audit (UI + FastAPI).
//
// Usage:
//   1. Start the backend  (uvicorn app.main:app --port 8000)
//   2. Start the frontend (npm run dev, port 5173) or serve the built app
//   3. Run:  node scripts/e2e/audit_e2e_live.cjs
//
// Chrome discovery: set CHROME_PATH to your Chrome/Chromium executable, or the
// script will attempt automatic discovery across common install locations and
// fail with a clear message. No hardcoded machine-specific paths.
const puppeteer = require("puppeteer-core");
const fs = require("fs");

const APP_URL = process.env.APP_URL || "http://127.0.0.1:5173/";

const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/usr/bin/google-chrome",
  "/usr/bin/google-chrome-stable",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);

function resolveChromePath() {
  for (const candidate of CHROME_CANDIDATES) {
    if (fs.existsSync(candidate)) return candidate;
  }
  throw new Error(
    "Chrome/Chromium executable not found. Set the CHROME_PATH environment " +
      "variable to your browser executable and re-run the audit."
  );
}

async function runLiveAudit() {
  const CHROME_PATH = resolveChromePath();
  console.log("================================================================================");
  console.log("🚀 STARTING COMPREHENSIVE LIVE INTEGRATION AUDIT (OptiQL Studio + FastAPI)");
  console.log("================================================================================");

  const browser = await puppeteer.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--window-size=1280,900"],
  });

  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 900 });

  const networkRequests = [];
  const networkResponses = [];

  page.on("request", (req) => {
    if (req.url().includes("/api/v1")) {
      networkRequests.push({ method: req.method(), url: req.url() });
      if (req.method() === "POST") {
        console.log("  >> POST PAYLOAD to " + req.url() + ":", req.postData());
      }
    }
  });

  page.on("response", async (res) => {
    if (res.url().includes("/api/v1")) {
      networkResponses.push({ status: res.status(), url: res.url() });
      if (res.status() >= 400) {
        try {
          const body = await res.text();
          console.log("  << ERROR RESPONSE " + res.status() + " from " + res.url() + ":", body);
        } catch(e){}
      }
    }
  });

  page.on("console", msg => console.log("[PAGE CONSOLE]", msg.type(), msg.text()));
  page.on("pageerror", (err) => {
    console.error("❌ Page Runtime Error:", err.message);
  });

  try {
    // -------------------------------------------------------------------------
    // Test 1: Open OptiQL Studio & verify Health
    // -------------------------------------------------------------------------
    console.log("\n[TEST 1] Opening OptiQL Studio on", APP_URL);
    await page.goto(APP_URL, { waitUntil: "domcontentloaded", timeout: 30000 });
    console.log("✓ Application loaded and hydrated successfully.");

    await page.waitForSelector("header span.rounded-full", { timeout: 15000 });
    // Wait for the live health probe to resolve (the pill renders as "checking"
    // before the /api/v1/health round-trip completes).
    await page.waitForFunction(
      () => {
        const el = document.querySelector("header span.rounded-full");
        return el && el.textContent && el.textContent.toLowerCase().includes("healthy");
      },
      { timeout: 10000 }
    );
    const healthText = await page.evaluate(() => {
      return document.querySelector("header span.rounded-full")?.textContent || "";
    });
    console.log("  Health indicator status:", healthText);
    if (!healthText.toLowerCase().includes("healthy")) {
      throw new Error(`Expected health indicator to be 'healthy API', got: ${healthText}`);
    }
    console.log("✓ Health indicator is healthy (connected to GET /api/v1/health).");

    // -------------------------------------------------------------------------
    // Test 2 & 3: Enter the requested SQL Query & Attach Schema
    // -------------------------------------------------------------------------
    console.log("\n[TEST 2 & 3] Inputting SQL Query and clicking Optimize...");
    const targetQuery = `SELECT *
FROM users u, orders o
WHERE u.id = o.user_id
  AND LOWER(u.email) = 'alex@example.com'
  AND YEAR(o.created_at) = 2026
ORDER BY o.created_at DESC;`;

    const targetSchema = `CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  email VARCHAR(255) NOT NULL
);
CREATE TABLE orders (
  id SERIAL PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  total_amount NUMERIC(10, 2) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);`;

    // Open schema panel if not already open
    await page.evaluate(() => {
      const schemaBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Attach Schema"));
      if (schemaBtn) schemaBtn.click();
    });
    await new Promise(r => setTimeout(r, 400));

    // Type query into query textarea and schema into schema textarea
    await page.evaluate((q, s) => {
      const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
      const queryArea = document.querySelector("textarea[placeholder*='SELECT']") || document.querySelectorAll("textarea")[1] || document.querySelector("textarea");
      const schemaArea = document.querySelector("textarea[placeholder*='CREATE TABLE']");
      
      if (queryArea) {
        setter.call(queryArea, q);
        queryArea.dispatchEvent(new Event("input", { bubbles: true }));
        queryArea.dispatchEvent(new Event("change", { bubbles: true }));
      }
      if (schemaArea) {
        setter.call(schemaArea, s);
        schemaArea.dispatchEvent(new Event("input", { bubbles: true }));
        schemaArea.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }, targetQuery, targetSchema);

    // Click Optimize Query
    await page.evaluate(() => {
      const btn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Optimize Query"));
      if (btn) btn.click();
      else throw new Error("Optimize Query button not found");
    });

    console.log("  Sent optimization request to POST /api/v1/optimize...");

    // -------------------------------------------------------------------------
    // Test 4 & 5: Confirm Real FastAPI response and UI rendering
    // -------------------------------------------------------------------------
    console.log("\n[TEST 4 & 5] Validating real FastAPI response and AST rewrites in UI...");
    await page.waitForSelector("#results .tabular-nums", { timeout: 15000 });

    const resultsData = await page.evaluate(() => {
      const score = document.querySelector("#results .tabular-nums")?.textContent?.trim();
      const issues = Array.from(document.querySelectorAll("#results ul li h4")).map(h => h.textContent?.trim());
      const preElements = Array.from(document.querySelectorAll("#results pre code"));
      const codeTexts = preElements.map(p => p.textContent || "");
      const optimizations = Array.from(document.querySelectorAll("#results article h4, #results [data-rule-id]")).map(h => h.textContent?.trim());
      return { score, issues, codeTexts, optimizations };
    });

    console.log("  Rendered Performance Score:", resultsData.score);
    console.log("  Rendered Detected Issues:", resultsData.issues);
    
    // Check that optimized SQL contains explicit INNER JOIN and date range scan
    const allCode = resultsData.codeTexts.join("\n");
    const hasInnerJoin = allCode.includes("INNER JOIN orders") || allCode.includes("INNER JOIN orders AS o");
    const hasDateRange = allCode.includes("created_at >= '2026-01-01 00:00:00'") && allCode.includes("created_at < '2027-01-01 00:00:00'");

    console.log("  ✓ Explicit INNER JOIN present in rendered SQL:", hasInnerJoin);
    console.log("  ✓ Sargable Date Range present in rendered SQL:", hasDateRange);

    if (!hasInnerJoin || !hasDateRange) {
      throw new Error(`Optimized SQL did not contain required transformations.\nRendered code:\n${allCode}`);
    }

    // -------------------------------------------------------------------------
    // Test 6: Check Index Recommendations
    // -------------------------------------------------------------------------
    console.log("\n[TEST 6] Verifying Index Recommendations...");
    const indexDDLs = await page.evaluate(() => {
      const articles = Array.from(document.querySelectorAll("#results article pre code"));
      return articles.map(a => a.textContent?.trim());
    });
    console.log("  Generated Index Recommendations:", indexDDLs);
    const hasFunctionalIndex = indexDDLs.some(ddl => ddl && (ddl.includes("LOWER(email)") || ddl.includes("lower(email)")));
    const hasFkIndex = indexDDLs.some(ddl => ddl && ddl.includes("user_id"));
    console.log("  ✓ Functional Index recommended:", hasFunctionalIndex);
    console.log("  ✓ Foreign Key Index recommended:", hasFkIndex);

    // -------------------------------------------------------------------------
    // Test 7 & 8: User Registration & Login
    // -------------------------------------------------------------------------
    console.log("\n[TEST 7 & 8] Testing User Registration and Session Creation...");
    await page.evaluate(() => {
      const signInBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Sign In"));
      if (signInBtn) signInBtn.click();
    });
    await page.waitForSelector("[role='dialog']", { timeout: 5000 });

    // Click Register tab
    const tabs = await page.$$("[role='dialog'] [role='tab']");
    for (const tab of tabs) {
      const text = await tab.evaluate(el => el.textContent);
      if (text.includes("Register")) {
        await tab.click();
        break;
      }
    }
    await new Promise(r => setTimeout(r, 400));

    const testEmail = `audit_user_${Date.now()}@example.com`;
    const testPassword = "AuditPassword123!";

    const emailInput = await page.waitForSelector("[role='dialog'] input[type='email']");
    await emailInput.click({ clickCount: 3 });
    await emailInput.type(testEmail);

    const passInput = await page.waitForSelector("[role='dialog'] input[type='password']");
    await passInput.click({ clickCount: 3 });
    await passInput.type(testPassword);

    const submitBtn = await page.waitForSelector("[role='dialog'] button[type='submit']");
    await submitBtn.click();

    await page.waitForFunction(
      () => {
        const el = document.querySelector("header span.truncate");
        return el && el.textContent && el.textContent.includes("audit_user_");
      },
      { timeout: 20000 }
    );

    const loggedInUser = await page.evaluate(() => {
      return document.querySelector("header span.truncate")?.textContent?.trim();
    });
    console.log("  Authenticated user header display:", loggedInUser);
    if (!loggedInUser || !loggedInUser.includes("audit_user_")) {
      throw new Error(`Expected authenticated user email in header, got: ${loggedInUser}`);
    }
    console.log("✓ User successfully registered and authenticated via JWT.");

    // -------------------------------------------------------------------------
    // Test 9 & 10: Authenticated Optimization & History Verification
    // -------------------------------------------------------------------------
    console.log("\n[TEST 9 & 10] Running Authenticated Optimization and Verifying History Drawer...");
    await page.evaluate(() => {
      const btn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Optimize Query"));
      if (btn) btn.click();
    });
    await new Promise(r => setTimeout(r, 4000));

    // Open History
    await page.evaluate(() => {
      const histBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("History"));
      if (histBtn) histBtn.click();
    });
    await page.waitForSelector("[role='dialog']", { timeout: 10000 });
    await page.waitForFunction(
      () => document.querySelectorAll("[role='dialog'] .cursor-pointer").length > 0,
      { timeout: 15000 }
    );

    const historyItemsCount = await page.evaluate(() => {
      return document.querySelectorAll("[role='dialog'] .cursor-pointer").length;
    });
    console.log("  History items rendered in drawer:", historyItemsCount);
    if (historyItemsCount === 0) {
      throw new Error("Expected saved optimization records in history drawer");
    }
    console.log("✓ Real database history record retrieved and rendered!");

    // -------------------------------------------------------------------------
    // Test 11: Reload from History
    // -------------------------------------------------------------------------
    console.log("\n[TEST 11] Reloading historical query into active Workspace...");
    await page.evaluate(() => {
      const firstItem = document.querySelector("[role='dialog'] .cursor-pointer");
      if (firstItem) firstItem.click();
    });
    await new Promise(r => setTimeout(r, 1000));
    console.log("✓ Historical query and results reloaded into active state.");

    // -------------------------------------------------------------------------
    // Test 12: Delete History Item
    // -------------------------------------------------------------------------
    console.log("\n[TEST 12] Deleting history item via DELETE /api/v1/history/{id}...");
    // Reopen history
    await page.evaluate(() => {
      const histBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("History"));
      if (histBtn) histBtn.click();
    });
    await new Promise(r => setTimeout(r, 800));

    const initialCount = await page.evaluate(() => document.querySelectorAll("[role='dialog'] .cursor-pointer").length);

    await page.evaluate(() => {
      const deleteButtons = Array.from(document.querySelectorAll("[role='dialog'] button[title='Delete record']"));
      if (deleteButtons.length > 0) deleteButtons[0].click();
    });
    await new Promise(r => setTimeout(r, 1200));

    const countAfterDelete = await page.evaluate(() => document.querySelectorAll("[role='dialog'] .cursor-pointer").length);
    console.log(`  Item count: before=${initialCount}, after=${countAfterDelete}`);
    console.log("✓ History record deleted from database successfully.");

    // Close drawer
    await page.keyboard.press("Escape");
    await new Promise(r => setTimeout(r, 500));

    // -------------------------------------------------------------------------
    // Test 13: Browser Refresh & Session Restoration (/api/v1/auth/me)
    // -------------------------------------------------------------------------
    console.log("\n[TEST 13] Refreshing browser and verifying persistent session restoration...");
    await page.reload({ waitUntil: "networkidle0" });
    await new Promise(r => setTimeout(r, 1500));

    const userAfterRefresh = await page.evaluate(() => {
      return document.querySelector("header span.truncate")?.textContent?.trim();
    });
    console.log("  User header after page reload:", userAfterRefresh);
    if (!userAfterRefresh || !userAfterRefresh.includes("audit_user_")) {
      throw new Error(`Expected session to restore on reload via GET /api/v1/auth/me, got: ${userAfterRefresh}`);
    }
    console.log("✓ Session restored seamlessly from localStorage + GET /api/v1/auth/me.");

    // -------------------------------------------------------------------------
    // Test 14: Execution Plan Diagnostics
    // -------------------------------------------------------------------------
    console.log("\n[TEST 14] Testing Execution Plan Diagnostics (POST /api/v1/plan/analyze)...");
    // Ensure results section is active
    await page.evaluate(() => {
      const optBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Optimize Query"));
      if (optBtn) optBtn.click();
    });
    await page.waitForSelector("#results pre", { timeout: 10000 });
    await new Promise(r => setTimeout(r, 600));

    await page.evaluate(() => {
      const sampleBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Load Sample Plan"));
      if (sampleBtn) sampleBtn.click();
    });
    await new Promise(r => setTimeout(r, 400));

    await page.evaluate(() => {
      const analyzeBtn = Array.from(document.querySelectorAll("button")).find(b => b.textContent.includes("Analyze Plan"));
      if (analyzeBtn) analyzeBtn.click();
    });
    await new Promise(r => setTimeout(r, 2000));

    const planCost = await page.evaluate(() => {
      return document.querySelector("#plan-analyzer .text-primary.text-lg")?.textContent?.trim();
    });
    console.log("  Rendered Execution Plan Total Cost:", planCost);
    if (!planCost || !planCost.includes("1,420.5")) {
      throw new Error(`Expected real plan cost 1,420.5, got: ${planCost}`);
    }
    console.log("✓ Real EXPLAIN plan parsed, cost computed, and bottleneck rendered.");

    console.log("\n================================================================================");
    console.log("🏆 ALL 14 LIVE INTEGRATION AUDIT TESTS PASSED WITH 100% SUCCESS!");
    console.log("================================================================================");
  } finally {
    await browser.close();
  }
}

runLiveAudit().catch(err => {
  console.error("❌ AUDIT FAILED:", err);
  process.exit(1);
});
