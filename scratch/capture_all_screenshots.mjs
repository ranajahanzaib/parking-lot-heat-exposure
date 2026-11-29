import { createRequire } from "node:module";
import { resolve } from "node:path";

const require = createRequire(resolve("apps/web/package.json"));
const { chromium } = require("playwright");

const BASE_URL = "http://127.0.0.1:3050";
const OUT_DIR = resolve("docs/screenshots");

async function run() {
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });

  const context = await browser.newContext({
    viewport: { width: 1440, height: 920 },
    deviceScaleFactor: 2,
  });

  const page = await context.newPage();

  console.log("Navigating to Thermal Atlas...");
  await page.goto(BASE_URL, { waitUntil: "networkidle" });
  await page.waitForFunction(() =>
    document.querySelector(".status-pill")?.textContent.includes("ready"),
  );
  await page.waitForTimeout(1500);

  // Discover Landsat scenes for a fully populated research state
  console.log("Querying Landsat catalog...");
  const discoverBtn = await page.$(
    'button:has-text("DISCOVER LANDSAT SCENES")',
  );
  if (discoverBtn) {
    await discoverBtn.click();
    await page.waitForFunction(
      () =>
        !document
          .querySelector(".stats-row .stat:nth-child(3) small")
          ?.textContent.includes("Not yet queried"),
      { timeout: 15000 },
    );
  }

  // 1. Overview with Lot Inspector open showing temperature
  console.log("Capturing overview.png...");
  await page.evaluate(() => {
    if (typeof window.__selectLot === "function") {
      window.__selectLot("920ab1bab5c28bd0e960");
    }
  });
  await page.waitForSelector(".inspector", { state: "visible", timeout: 5000 });
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${OUT_DIR}/overview.png` });

  // Close inspector for layer views so the full map canvas is unobstructed
  const closeInspector = await page.$(".inspector button");
  if (closeInspector) await closeInspector.click();
  await page.waitForTimeout(500);

  // 2. Surface Temperature Layer
  console.log("Capturing thermal-exposure.png...");
  const tempBtn = await page.$('button:has-text("Surface temperature")');
  await tempBtn.click();
  await page.waitForSelector(".map-legend", { state: "visible" });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT_DIR}/thermal-exposure.png` });

  // 3. Tree Canopy Layer
  console.log("Capturing tree-canopy.png...");
  await tempBtn.click(); // turn off thermal
  await page.waitForTimeout(500);
  const canopyBtn = await page.$('button:has-text("Tree canopy")');
  await canopyBtn.click();
  await page.waitForSelector(".map-legend", { state: "visible" });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT_DIR}/tree-canopy.png` });

  // 4. Sentinel-2 True Color Satellite Imagery
  console.log("Capturing satellite-truecolor.png...");
  await canopyBtn.click(); // turn off canopy
  await page.waitForTimeout(500);
  const trueColorBtn = await page.$('button:has-text("Sentinel-2 true color")');
  await trueColorBtn.click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT_DIR}/satellite-truecolor.png` });

  // 5. Sentinel-2 NDVI
  console.log("Capturing vegetation-ndvi.png...");
  await trueColorBtn.click(); // turn off true color
  await page.waitForTimeout(500);
  const ndviBtn = await page.$('button:has-text("Vegetation index")');
  await ndviBtn.click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT_DIR}/vegetation-ndvi.png` });

  // 6. Lot Density Grid
  console.log("Capturing lot-density.png...");
  await ndviBtn.click(); // turn off ndvi
  await page.waitForTimeout(500);
  const densityModeBtn = await page.$('button:has-text("Lot density")');
  await densityModeBtn.click();
  await page.waitForTimeout(2000);
  await page.screenshot({ path: `${OUT_DIR}/lot-density.png` });

  // 7. Multi-City Exploration (Chicago)
  console.log("Capturing multicity-chicago.png...");
  const extentModeBtn = await page.$('button:has-text("Parking extent")');
  await extentModeBtn.click();
  await page.selectOption("#city", "Chicago");
  await page.waitForFunction(
    () =>
      document.querySelector(".stats-row .stat strong")?.textContent ===
      "14,575",
  );
  await page.waitForTimeout(2000);
  await page.screenshot({ path: `${OUT_DIR}/multicity-chicago.png` });

  await browser.close();
  console.log(
    "All screenshots successfully captured and saved to docs/screenshots/!",
  );
}

run().catch((err) => {
  console.error("Screenshot capture failed:", err);
  process.exit(1);
});
