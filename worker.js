/* Awakenology Runtime Implementation — Full Automated Migration & Redesign Pipeline v2
 * Runtime/global implementation lives here.
 * Source migration rules: The-Master.md
 * Verification rules: AUDIT.md
 * Inventory/state: migration-manifest.json
 */
import { handleEditorRequest } from "./src/editor-runtime.js";
const EDITOR_HOST = "editor.awakenology.space";
function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
  });
}

function isVerifiedProductionHtml(response) {
  const contentType = response.headers.get("content-type") || "";
  return response.status === 200 &&
    contentType.toLowerCase().includes("text/html") &&
    response.headers.get("X-Awakenology-Build") === "production-static-v1";
}

function withoutProductionBuildMarker(response) {
  if (!response.headers.has("X-Awakenology-Build")) return response;
  const headers = new Headers(response.headers);
  headers.delete("X-Awakenology-Build");
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers
  });
}

async function handleContactSubmission(request, env) {
  const allowedHosts = new Set(["awakenology.space","www.awakenology.space","awakenology.org","www.awakenology.org","strengthofconsciousness.org"]);
  const origin = request.headers.get("Origin");
  let originUrl = null;
  try { originUrl = new URL(origin); } catch {}
  const originHost = originUrl ? originUrl.hostname.toLowerCase() : "";
  const requestHost = new URL(request.url).hostname.toLowerCase();
  if (!originUrl || originUrl.protocol !== "https:" || originHost !== requestHost || !allowedHosts.has(originHost)) {
    return jsonResponse({ error: "Invalid request origin." }, 403);
  }
  const declaredLength = Number(request.headers.get("Content-Length") || 0);
  if (declaredLength > 16 * 1024 * 1024) return jsonResponse({ error: "The maximum file size is 15 MB." }, 413);
  if (!env.CONTACT_EMAIL || !env.CONTACT_TURNSTILE_SECRET) {
    return jsonResponse({ error: "The contact service is not configured yet." }, 503);
  }
  let form;
  try { form = await request.formData(); } catch { return jsonResponse({ error: "Invalid form submission." }, 400); }
  if (String(form.get("website") || "").trim()) return jsonResponse({ ok: true });
  const token = String(form.get("cf-turnstile-response") || "");
  if (!token) return jsonResponse({ error: "Please complete the security check." }, 400);
  const verifyBody = new URLSearchParams();
  verifyBody.set("secret", env.CONTACT_TURNSTILE_SECRET);
  verifyBody.set("response", token);
  const ip = request.headers.get("CF-Connecting-IP");
  if (ip) verifyBody.set("remoteip", ip);
  let verification;
  try {
    const verifyResponse = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: verifyBody });
    verification = await verifyResponse.json();
  } catch {
    return jsonResponse({ error: "The security check could not be verified. Please try again." }, 503);
  }
  if (!verification.success || !allowedHosts.has(String(verification.hostname || "").toLowerCase())) return jsonResponse({ error: "The security check was not accepted. Please try again." }, 400);

  const type = String(form.get("submissionType") || "");
  const name = String(form.get("name") || "").trim().slice(0, 120);
  const email = String(form.get("email") || "").trim().slice(0, 254);
  const message = String(form.get("message") || "").trim().slice(0, 10000);
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return jsonResponse({ error: "Please enter a valid email address." }, 400);

  let subject, text, attachments;
  if (type === "message") {
    if (!message) return jsonResponse({ error: "Please enter a message." }, 400);
    subject = "Awakenology website message";
    text = "New message from the Awakenology Contact page.\n\nName: " + (name || "Not provided") + "\nEmail: " + (email || "Not provided") + "\n\nMessage:\n" + message;
  } else if (type === "file") {
    const file = form.get("file");
    if (!(file instanceof File) || !file.size) return jsonResponse({ error: "Please choose a file first." }, 400);
    if (!email) return jsonResponse({ error: "Please provide an email address with your file submission." }, 400);
    if (file.size > 15 * 1024 * 1024) return jsonResponse({ error: "The maximum file size is 15 MB." }, 413);
    const safeName = file.name.replace(/[\/\r\n\0]/g, "_").slice(0, 180) || "uploaded-file";
    const allowedExtensions = /\.(pdf|doc|docx|xls|xlsx|ppt|pptx|txt|md|csv|jpg|jpeg|png|gif|webp|zip)$/i;
    if (!allowedExtensions.test(safeName)) return jsonResponse({ error: "This file type is not supported. Please use a document, image, text, spreadsheet, presentation, or ZIP file." }, 415);
    subject = "Awakenology website file submission: " + safeName;
    text = "New file submitted through the Awakenology Contact page.\n\nName: " + (name || "Not provided") + "\nEmail: " + email + "\nFilename: " + safeName + "\nFile size: " + file.size + " bytes";
    attachments = [{ content: await file.arrayBuffer(), filename: safeName, type: file.type || "application/octet-stream", disposition: "attachment" }];
  } else {
    return jsonResponse({ error: "Unknown submission type." }, 400);
  }

  try {
    const result = await env.CONTACT_EMAIL.send({
      to: "contact@awakenology.org",
      from: "website@awakenology.org",
      replyTo: email || "contact@awakenology.org",
      subject,
      text,
      ...(attachments ? { attachments } : {})
    });
    return jsonResponse({ ok: true, messageId: result.messageId });
  } catch (error) {
    console.error("Awakenology contact email failed:", error && error.code, error && error.message);
    return jsonResponse({ error: "Your submission could not be sent. Please try again later or use the email link above." }, 502);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const isEditorHost = url.hostname === EDITOR_HOST;
    const isEditorPath = url.pathname === "/editor" || url.pathname.startsWith("/editor/");
    const isEditorApi = url.pathname === "/api/editor/create-draft-pr";
    const isPublishApi = url.pathname === "/api/editor/publish-page";
    if (isEditorHost) return handleEditorRequest(request, env, EDITOR_HOST);
    if (url.pathname === "/api/contact") {
      if (url.hostname === EDITOR_HOST) return new Response("Not found", { status: 404 });
      if (request.method !== "POST") return jsonResponse({ error: "Method not allowed." }, 405);
      return handleContactSubmission(request, env);
    }
    // Never expose the editor or publishing API on the public website or temporary preview hosts.
    if (isEditorPath || isEditorApi || isPublishApi) return new Response("Not found", { status: 404 });
    if (url.pathname === "/ai-search" || url.pathname === "/ai-search/") {
      return Response.redirect(new URL("/search/" + url.search, url.origin).toString(), 301);
    }
    // Let Cloudflare Assets resolve directory index files from the original URL.
    // Rewriting "/" to "/index.html" causes the asset layer's canonical redirect
    // back to "/", creating a redirect loop.
    let response = await env.ASSETS.fetch(request);
    // Only successful prebuilt public HTML may bypass the legacy HTML transform.
    // The wildcard _headers rule also marks non-HTML assets and the custom 404,
    // so remove that marker before handling either response normally.
    if (isVerifiedProductionHtml(response)) return response;
    response = withoutProductionBuildMarker(response);
    const contentType = response.headers.get("content-type") || "";
    const pathname = new URL(request.url).pathname;
    const decodedPathname = decodeURIComponent(pathname);
    const isLanguageTocPage = decodedPathname === "/English/" || decodedPathname === "/Japanese/" || decodedPathname === "/Chinese/";
    const isChinesePage = decodedPathname === "/Chinese/" || decodedPathname === "/Coach_cn/" || (/[^\x00-\x7f]/.test(decodedPathname) && /[\u3400-\u9fff]/.test(decodedPathname) && !/[\u3040-\u30ff]/.test(decodedPathname));
    const legacyDarkPages = [
      "/What-Is-Hypnosis/","/What-Is-Hypnotic-Reincarnation/","/The-History-of-Reincarnation/","/Multidimensional-Body-Complex-1-Single-Complex/","/Multidimensional-Body-Complex-3-Multi-Complex/","/What-is-The-Ultimate-Source/","/What-does-The-Ultimate-Source-like/","/What-is-Multidimensional-Space-Time/","/What-is-Zero-Energy-Space/","/Energy-Consumption-and-Transformation/","/アインシュタイン協議百年催眠実験/","/意識強度とは/","/意識強度検測点1自動意識制御領域/","/意識強度検測点2自主意識領域/","/意識強度検測点抽出検測データサンプル20190317/","/人の多次元複合体構造1-単重複合体/","/人の多次元複合体構造2-二重複合体霊-体/","/伝統修行の五段階/"
    ];
    const isLegacyDarkPage = legacyDarkPages.includes(decodedPathname);
    const seoDescriptions = {
      "/Destruction-Occurs-in-an-Instant/": "Awakenology — an account of how 3,000 Domain team members were instantaneously captured 10,000 years ago on Earth.",
      "/ai-search/": "Legacy Awakenology Search and Ask route; redirects to the dedicated Search page.",
      "/search/": "Search the Awakenology article library.",
      "/ask/": "Ask questions about Awakenology content using AI.",
      "/三十六計/": "《三十六計》：中國傳統兵法三十六計的全文整理。",
      "/人の多次元複合体構造1-単重複合体/": "人の多次元複合体構造（1）----単重複合体。肉体、霊体、霊串、霊核などの構造を整理。",
      "/人の多次元複合体構造2-二重複合体霊-体/": "人の多次元複合体構造（2）----二重複合体「霊+体」。霊と体の関係と各複合体を整理。",
      "/人の多次元複合体構造3-多重複合体/": "人の多次元複合体構造（3）----多重複合体。多次元的な複合体構造について整理。",
      "/人的多次元複合體結構6-人體18規則與章程/": "人的多次元複合體結構（6）----人體18規則與章程，整理人體資訊模組系統及其管理與技術規則。",
      "/個體現象界與集體現象界/": "個體現象界與集體現象界：介紹自由意識所創造的個體現象界與集體現象界。",
      "/多重時空是什麽/": "多重時空是什麽：介紹界、空間、時空及不同空間的時間特性。",
      "/意識強度檢測點抽樣檢測資料樣本/": "意識強度檢測點：抽樣檢測資料樣本20190317，包含第1至9區的檢測資料。",
      "/愛因斯坦協議百年催眠實驗/": "愛因斯坦協議：百年催眠實驗，2025年公開發布的信息披露內容。",
      "/摧毀只是一瞬間/": "摧毀只是一瞬間：記錄一萬年前同領地三千名隊員被瞬間捕捉的催眠偷襲事件。",
      "/時間是什麽/": "時間是什麽：從深層靈界、淺層靈界與物質界的角度介紹時間遊戲及其規則。",
      "/本源喜歡什麽/": "本源喜歡什麽：以問答形式討論本源、遊戲及自由意識。",
      "/本源是什麽/": "本源是什麽：從與本源合一的觀察，描述本源的無限性、唯一性與不可定義性。",
      "/空間是什麽/": "空間是什麽：從本源與意識的角度討論空間、界與不同層次的存在。",
      "/零能量空間是什麽/": "零能量空間是什麽：介紹零能量空間及其相關概念。"
    };
    const seoDescription = seoDescriptions[decodedPathname] || "";
    const seoNoindex = ["/ai-search/", "/search/", "/ask/"].includes(decodedPathname);
    var seoHasDescription = false;
    var seoHasCanonical = false;
    var seoCanonicalCount = 0;
    var seoHasRobots = false;
    var seoTitle = "";
    var seoTitleText = "";
    var seoDescriptionMeta = seoDescription;
    var seoHasOgTitle = false;
    var seoHasOgDescription = false;
    var seoHasOgUrl = false;
    var seoHasOgType = false;
    var seoHasOgSiteName = false;
    var seoHasOgImage = false;
    const seoDefaultOgImage = "https://images.squarespace-cdn.com/content/v1/5e46c1ddfed24d662efc3817/6e1d6965-c6b2-49d0-971e-4d42f9bcfaaa/Cosmic%2BEye.jpg";
    const seoCanonicalPath = decodedPathname === "/" || decodedPathname.endsWith("/") || decodedPathname.endsWith(".html") ? decodedPathname : decodedPathname + "/";
    var seoCanonical = "https://awakenology.space" + encodeURI(seoCanonicalPath);
    if (!contentType.toLowerCase().includes("text/html")) return response;

    const theme = `<style id="awakenology-theme-style">
/* Shared language typography; explicit article formatting remains untouched. */
html:lang(en) body{font-family:Arial,sans-serif}
html:lang(zh) body{font-family:"Microsoft YaHei",sans-serif}
html:lang(ja) body{font-family:"MS PGothic",sans-serif}
html:lang(en) .article{font-family:Arial,sans-serif}
html:lang(zh) .article{font-family:"Microsoft YaHei",sans-serif}
html:lang(ja) .article{font-family:"MS PGothic",sans-serif}
html[data-aw-theme="dark"] body,html[data-aw-theme="dark"] #wb_root,html[data-aw-theme="dark"] .wb_sbg{background-color:#0D0F12!important;color:#ffffff!important}
html[data-aw-theme="dark"] body.awakenology-toc-page .wb_content{background-color:#0D0F12!important;color:#ffffff!important}
body.awakenology-toc-page #wb_main_a188dda41444018c179704becd58d6e8,body.awakenology-toc-page #wb_main_a188dda414440213c8768efbfc4fa4d8,body.awakenology-toc-page #wb_main_a188dda4144403b540310ab683472666{padding-top:18px!important}
body.awakenology-toc-page h2.wb-stl-heading2{margin:0 0 12px!important;font-family:Georgia,"Times New Roman",serif!important;font-size:34px!important;font-weight:400!important;line-height:1.2!important}
body.awakenology-toc-page .wb-stl-heading2 + p{margin-top:0!important;margin-bottom:26px!important;color:#666!important;letter-spacing:.03em}
body.awakenology-lang-en #a1912b6e909c0001619736f255cd2f4e a[href="/English/"],body.awakenology-lang-en #a1912b6e909c0001619736f255cd2f4e a[href="/English/"] span,body.awakenology-lang-ja #a1912b6e909c0001619736f255cd2f4e a[href="/Japanese/"],body.awakenology-lang-ja #a1912b6e909c0001619736f255cd2f4e a[href="/Japanese/"] span,body.awakenology-lang-zh #a1912b6e909c0001619736f255cd2f4e a[href="/Chinese/"],body.awakenology-lang-zh #a1912b6e909c0001619736f255cd2f4e a[href="/Chinese/"] span{color:#fff!important;opacity:1!important;visibility:visible!important;text-decoration:underline!important;text-decoration-color:#fff!important;text-decoration-thickness:2px!important;text-underline-offset:5px!important}
body.awakenology-toc-page #a1912b6e909c0001619736f255cd2f4e a{margin:0 6px!important;transition:text-decoration-color .15s ease!important}
body.awakenology-toc-page #a1912b6e909c0001619736f255cd2f4e a:hover{color:#fff!important;text-decoration:underline!important;text-decoration-color:#fff!important;text-underline-offset:5px!important}
html[data-aw-theme="dark"] body.awakenology-toc-page .wb-stl-heading2 + p{color:#b8b8c3!important}
@media (max-width:700px){body.awakenology-toc-page #wb_main_a188dda41444018c179704becd58d6e8,body.awakenology-toc-page #wb_main_a188dda414440213c8768efbfc4fa4d8,body.awakenology-toc-page #wb_main_a188dda4144403b540310ab683472666{padding-top:10px!important}body.awakenology-toc-page h2.wb-stl-heading2{font-size:29px!important;margin-bottom:10px!important}body.awakenology-toc-page .wb-stl-heading2 + p{margin-bottom:20px!important}}
html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color:#333333"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color: #333333"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color:#000000"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color: #000000"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color:#272626"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color: #272626"],html[data-aw-theme="dark"] [style*="color:#1f3864"],html[data-aw-theme="dark"] [style*="color: #1f3864"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color:#1f3864"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color: #1f3864"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color:rgb(39, 38, 38)"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="color: rgb(39, 38, 38)"]{color:#ffffff!important}
html[data-aw-theme="dark"] body.awakenology-chinese-page #a19c93e79d1100245860cc6f0d48686a,html[data-aw-theme="dark"] body.awakenology-chinese-page #a19c93e79d1100245860cc6f0d48686a > .wb_content{background:#2b2514!important;background-color:#2b2514!important}
html[data-aw-theme="dark"] body.awakenology-chinese-page .wb_content{background-color:#0D0F12!important;color:#ffffff!important}
html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color:#41464b"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color: #41464b"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color:#333333"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color: #333333"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color:#000000"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color: #000000"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color:#272626"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color: #272626"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color:rgb(39, 38, 38)"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="color: rgb(39, 38, 38)"]{color:#ffffff!important}
html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background:#ffffff"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background: #ffffff"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background-color:#ffffff"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background-color: #ffffff"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background:rgb(255, 255, 255)"],html[data-aw-theme="dark"] body.awakenology-chinese-page [style*="background: rgb(255, 255, 255)"]{background:#0D0F12!important;background-color:#0D0F12!important}
html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background:#ffffff"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background: #ffffff"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background-color:#ffffff"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background-color: #ffffff"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background:rgb(255, 255, 255)"],html[data-aw-theme="dark"] body.awakenology-legacy-dark-page [style*="background: rgb(255, 255, 255)"]{background:#0D0F12!important;background-color:#0D0F12!important}
html[data-aw-theme="dark"] body.site-lang-en #a19e7e93bc1d0a3dd101e0022a644444 > .wb_content{background:#2b2514!important;background-color:#2b2514!important}
html[data-aw-theme="dark"] p,html[data-aw-theme="dark"] li,html[data-aw-theme="dark"] h1,html[data-aw-theme="dark"] h2,html[data-aw-theme="dark"] h3,html[data-aw-theme="dark"] h4,html[data-aw-theme="dark"] h5,html[data-aw-theme="dark"] h6,html[data-aw-theme="dark"] .wb-stl-normal,html[data-aw-theme="dark"] .wb-stl-footer{color:#ffffff!important}
html[data-aw-theme="dark"] body.site-lang-en #a188dda404b603086d7b3027a1d90739 span[style*="background-color:#ffffff"],html[data-aw-theme="dark"] body.site-lang-en #a188dda404b603086d7b3027a1d90739 span[style*="background-color: #ffffff"]{background-color:transparent!important;color:#ffffff!important}
html[data-aw-theme="dark"] a{color:#818cf8!important}
html[data-aw-theme="dark"] a.brand,html[data-aw-theme="dark"] a.brand span,html[data-aw-theme="dark"] a.brand .brand-symbol{color:#ffffff!important}
html:not([data-aw-theme="dark"]) a.brand,html:not([data-aw-theme="dark"]) a.brand span,html:not([data-aw-theme="dark"]) a.brand .brand-symbol{color:#0D0F12!important}
#awakenology-theme-toggle{position:fixed;top:10px;right:10px;z-index:2147483647;border:1px solid #888;border-radius:14px;width:30px;height:30px;padding:4px;font:18px/20px "Segoe UI Symbol",Arial,sans-serif;cursor:pointer;background:#fff;color:#171920;box-shadow:0 1px 4px #0004}
html[data-aw-theme="dark"] #awakenology-theme-toggle{background:#171920;color:#eee;border-color:#777}

#awakenology-return-top{position:fixed;right:10px;bottom:10px;z-index:2147483647;border:1px solid #888;border-radius:14px;width:30px;height:30px;padding:4px;font:18px/20px Arial,sans-serif;cursor:pointer;background:#fff;color:#171920;box-shadow:0 1px 4px #0004;display:none}
html[data-aw-theme="dark"] #awakenology-return-top{background:#171920;color:#eee;border-color:#777}

:root{--aw-accent:#6366c9;--aw-bg:#ffffff;--aw-text:#0D0F12;--aw-muted:#626270}
html[data-aw-theme="dark"]{--aw-accent:#818cf8;--aw-bg:#0D0F12;--aw-text:#ffffff;--aw-muted:#b8b8c3}
html[data-aw-theme="dark"] #awakenology-theme-toggle,html[data-aw-theme="dark"] #awakenology-return-top{border-color:#34343b}

/* Canonical shared header: page CSS cannot alter its structure or geometry. */
#awakenology-site-header{--ao-header-text:#0D0F12;--ao-header-muted:#626270;--ao-header-divider:rgba(98,98,112,.45);display:block!important;box-sizing:border-box!important;width:100%!important;min-height:0!important;margin:0!important;padding:0!important;border:0!important;border-bottom:1px solid var(--ao-header-divider)!important;background:transparent!important;color:var(--ao-header-text)!important;font-family:Arial,sans-serif!important;font-size:14px!important;font-weight:400!important;line-height:20px!important;text-align:left!important}
#awakenology-site-header:before,#awakenology-site-header:after{content:none!important;display:none!important}
#awakenology-site-header #awakenology-header-inner{box-sizing:border-box!important;width:100%!important;max-width:900px!important;min-height:70px!important;margin:0 auto!important;padding:20px 24px!important;display:flex!important;align-items:center!important;justify-content:space-between!important;gap:24px!important}
#awakenology-site-header #awakenology-brand{box-sizing:border-box!important;display:inline-flex!important;flex:0 0 auto!important;align-items:center!important;gap:9px!important;margin:0!important;padding:0!important;border:0!important;background:none!important;color:var(--ao-header-text)!important;font-family:Georgia,"Times New Roman",serif!important;font-size:25px!important;font-weight:700!important;line-height:29px!important;text-decoration:none!important;white-space:nowrap!important}
#awakenology-site-header #awakenology-brand .brand-symbol{display:block!important;width:29px!important;height:29px!important;flex:0 0 29px!important;color:inherit!important}
#awakenology-site-header #awakenology-nav{box-sizing:border-box!important;display:flex!important;flex:0 1 auto!important;align-items:center!important;justify-content:flex-end!important;flex-wrap:wrap!important;gap:16px!important;margin:0!important;padding:0!important;border:0!important;background:none!important;color:var(--ao-header-text)!important;font-family:Arial,sans-serif!important;font-size:14px!important;font-weight:400!important;line-height:20px!important}
#awakenology-site-header #awakenology-nav a{box-sizing:border-box!important;display:inline-block!important;margin:0!important;padding:0 0 2px!important;border:0!important;background:none!important;color:inherit!important;font-family:inherit!important;font-size:14px!important;font-weight:400!important;line-height:20px!important;text-decoration:none!important}
#awakenology-site-header #awakenology-nav a[aria-current="page"]{text-decoration:underline!important;text-decoration-thickness:2px!important;text-underline-offset:5px!important}
#awakenology-site-header #awakenology-nav a:hover{color:inherit!important;text-decoration:underline!important;text-underline-offset:5px!important}
#awakenology-site-header #awakenology-nav a.nav-icon-link{display:inline-flex!important;width:24px!important;height:26px!important;flex:0 0 24px!important;align-items:center!important;justify-content:center!important;padding:0 0 2px!important}
#awakenology-site-header #awakenology-nav a.nav-icon-link svg{display:block!important;width:19px!important;height:19px!important;fill:none!important;stroke:currentColor!important;stroke-width:1.8!important;stroke-linecap:round!important;stroke-linejoin:round!important}
#awakenology-site-header #awakenology-nav a.nav-icon-link[aria-current="page"]{border-bottom:2px solid currentColor!important;text-decoration:none!important;padding-bottom:0!important}
#awakenology-site-header #awakenology-language-nav,#awakenology-site-header #awakenology-action-nav{box-sizing:border-box!important;display:inline-flex!important;align-items:center!important;gap:18px!important;margin:0!important;padding:0!important;border:0!important;background:none!important;color:inherit!important;font:inherit!important}
#awakenology-site-header #awakenology-action-nav{gap:14px!important}
#awakenology-site-header #awakenology-nav .nav-divider{display:block!important;width:1px!important;height:22px!important;flex:0 0 1px!important;margin:0 2px!important;padding:0!important;border:0!important;background:var(--ao-header-divider)!important;user-select:none!important}
html[data-aw-theme="dark"] #awakenology-site-header{--ao-header-text:#fff;--ao-header-muted:#b8b8c3;--ao-header-divider:rgba(184,184,195,.5)}
html[data-aw-theme="dark"] #awakenology-site-header,html[data-aw-theme="dark"] #awakenology-site-header #awakenology-brand,html[data-aw-theme="dark"] #awakenology-site-header #awakenology-nav{color:var(--ao-header-text)!important}
@media(max-width:700px){#awakenology-site-header #awakenology-header-inner{display:block!important;min-height:0!important;padding:18px 18px 14px!important}#awakenology-site-header #awakenology-brand{margin:0 0 12px!important}#awakenology-site-header #awakenology-nav{justify-content:flex-start!important;gap:12px!important}#awakenology-site-header #awakenology-language-nav{gap:12px!important}#awakenology-site-header #awakenology-action-nav{gap:12px!important}#awakenology-site-header #awakenology-nav .nav-divider{height:20px!important;margin:0!important}}

/* Canonical shared footer: fixed outer spacing and typography on every page. */
#awakenology-site-footer{display:block!important;box-sizing:border-box!important;width:100%!important;margin:0!important;padding:20px 14px!important;border:0!important;border-top:1px solid var(--line,#ddd)!important;background:transparent!important;color:var(--aw-muted,#626270)!important;font-family:Arial,sans-serif!important;font-size:13px!important;font-weight:400!important;line-height:18px!important;text-align:center!important}
#awakenology-site-footer #awakenology-footer-inner{box-sizing:border-box!important;width:100%!important;max-width:760px!important;margin:0 auto!important;padding:0!important;display:flex!important;flex-direction:column!important;justify-content:center!important;align-items:center!important;gap:10px!important;color:inherit!important;font-family:Arial,sans-serif!important;font-size:13px!important;font-weight:400!important;line-height:18px!important}
#awakenology-site-footer #awakenology-footer-links{box-sizing:border-box!important;display:flex!important;align-items:center!important;justify-content:center!important;gap:12px!important;flex-wrap:wrap!important;margin:0!important;padding:0!important;font-family:Arial,sans-serif!important;font-size:13px!important;font-weight:400!important;line-height:18px!important}
#awakenology-site-footer #awakenology-footer-links a{color:inherit!important;font-family:Arial,sans-serif!important;font-size:13px!important;font-weight:400!important;line-height:18px!important;text-decoration:none!important}
#awakenology-site-footer #awakenology-footer-links a:hover{text-decoration:none!important}
#awakenology-site-footer #awakenology-footer-links a[aria-current="page"]{text-decoration:underline!important;text-decoration-thickness:2px!important;text-underline-offset:4px!important}
#awakenology-site-footer .contact-icon,#awakenology-site-footer .disclaimer-icon{display:inline-flex!important;width:24px!important;height:24px!important;flex:0 0 24px!important;align-items:center!important;justify-content:center!important;line-height:1!important}
#awakenology-site-footer .contact-icon{font-size:24px!important}
@media(min-width:701px){#awakenology-site-footer .contact-icon span{font-size:20px!important;line-height:1!important}}
#awakenology-site-footer .disclaimer-icon{font-size:20px!important}
#awakenology-site-footer .reddit-icon{display:inline-flex!important;width:24px!important;height:24px!important;flex:0 0 24px!important;align-items:center!important;justify-content:center!important;line-height:1!important}
#awakenology-site-footer .reddit-icon img{display:block!important;width:20px!important;height:20px!important;max-width:100%!important;max-height:100%!important;object-fit:contain!important}
html[data-aw-theme="dark"] #awakenology-site-footer{color:#b8b8c3!important}
</style>
<style id="awakenology-cn-style">
#awakenology-cn-toggle{position:fixed;top:10px;right:54px;z-index:2147483647;border:1px solid #888;border-radius:14px;min-width:30px;height:30px;padding:4px 7px;font:14px/20px Arial,sans-serif;cursor:pointer;background:#fff;color:#222;box-shadow:0 1px 4px #0004}
html[data-aw-theme="dark"] #awakenology-cn-toggle{background:#222;color:#eee;border-color:#777}
</style>`;

    const script = `<script>
(function(){var KEY="awakenology-theme";var saved=localStorage.getItem(KEY);var dark=saved!=="light";document.documentElement.setAttribute("data-aw-theme",dark?"dark":"light");document.addEventListener("DOMContentLoaded",function(){document.querySelectorAll("a.reddit-icon[href]").forEach(function(link){link.title=link.href});if(!document.getElementById("awakenology-theme-toggle")&&!document.getElementById("theme-toggle")&&!document.querySelector(".theme-toggle")){var button=document.createElement("button");button.id="awakenology-theme-toggle";button.type="button";button.setAttribute("aria-label","Switch background theme");button.textContent=dark?"☀︎":"☾︎";button.addEventListener("click",function(){dark=document.documentElement.getAttribute("data-aw-theme")!=="dark";document.documentElement.setAttribute("data-aw-theme",dark?"dark":"light");localStorage.setItem(KEY,dark?"dark":"light");button.textContent=dark?"☀︎":"☾︎"});document.body.appendChild(button)}if(document.getElementById("awakenology-return-top"))return;var topButton=document.createElement("button");topButton.id="awakenology-return-top";topButton.type="button";topButton.setAttribute("aria-label","Return to top");topButton.title="Return to top";topButton.textContent="↑";function updateTop(){topButton.style.display=window.scrollY>300?"block":"none"}topButton.addEventListener("click",function(){window.scrollTo({top:0,behavior:"smooth"})});window.addEventListener("scroll",updateTop,{passive:true});updateTop();document.body.appendChild(topButton)})}());
</script>`;

    const chineseScript = `<script type="module">\n(function(){function looksChinesePage(){var text=document.body?(document.body.innerText||""):"";var han=(text.match(/[\\u3400-\\u9fff]/g)||[]).length;var kana=(text.match(/[\\u3040-\\u30ff]/g)||[]).length;var signals=(text.match(/[的了是我你他她這这個个與与為为會会來来說说時时間间麼么沒没還还從从們们]/g)||[]).length;return han>=30&&kana===0&&signals>=2}\nfunction init(){if(!(document.body.classList.contains("awakenology-chinese-page")||looksChinesePage())||document.getElementById("awakenology-cn-toggle"))return;import("https://cdn.jsdelivr.net/npm/opencc-js@1.4.1/dist/esm/full.js").then(function(module){var OpenCC=module.default||module;var saved=localStorage.getItem("awakenology-cn-variant");var originalTitle=document.title;var originalText=new WeakMap();var activeVariant="tw";var target=saved==="cn"?"cn":"tw";var toSimplified=OpenCC.Converter({from:"tw",to:"cn"});var toTraditional=OpenCC.Converter({from:"cn",to:"tw"});\nfunction convertTextNodes(converter){var walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);var nodes=[];var node;while(node=walker.nextNode())nodes.push(node);nodes.forEach(function(n){if(n.parentElement&&n.parentElement.closest("#awakenology-cn-toggle, #awakenology-theme-toggle, #awakenology-return-top, script, style, textarea"))return;if(!originalText.has(n))originalText.set(n,n.nodeValue);var original=originalText.get(n);if(original&&original.trim())n.nodeValue=converter(original)});document.title=converter(originalTitle)}\nfunction applyVariant(variant){activeVariant=variant;if(variant==="cn")convertTextNodes(toSimplified);else convertTextNodes(toTraditional);document.documentElement.setAttribute("lang",variant==="cn"?"zh-CN":"zh-Hant");document.body.setAttribute("lang",variant==="cn"?"zh-CN":"zh-Hant");localStorage.setItem("awakenology-cn-variant",variant);button.textContent=variant==="tw"?"简":"繁";button.setAttribute("aria-label",variant==="tw"?"Convert to Simplified Chinese":"Convert to Traditional Chinese")}\nvar button=document.createElement("button");button.id="awakenology-cn-toggle";button.className="ignore-opencc ignore-translate";button.type="button";button.textContent=target==="tw"?"简":"繁";button.setAttribute("aria-label",target==="tw"?"Convert to Simplified Chinese":"Convert to Traditional Chinese");button.title="繁 / 简";button.addEventListener("click",function(){applyVariant(activeVariant==="tw"?"cn":"tw")});document.body.appendChild(button);if(target==="cn")applyVariant("cn")}).catch(function(error){console.error("Awakenology Chinese toggle failed:",error)})}\nif(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init);else init()}());\n</script>`;

    return new HTMLRewriter()
      .on("footer",{element(el){el.setAttribute("id","awakenology-site-footer");el.setAttribute("class","site-footer");var contactActive=decodedPathname==="/Contact/"?' aria-current="page"':"";var disclaimerActive=decodedPathname==="/Disclaimer/"?' aria-current="page"':"";el.setInnerContent('<div id="awakenology-footer-inner"><span id="awakenology-footer-links"><a class="contact-icon"'+contactActive+' href="/Contact/" aria-label="Contact Awakenology" title="Contact"><span aria-hidden="true">✉</span></a><a class="reddit-icon reddit-one" href="https://www.reddit.com/r/EscapeReincarnation/" aria-label="Reddit: Escape Reincarnation"><img src="/assets/reddit-one.svg" alt=""></a><a class="reddit-icon reddit-two" href="https://www.reddit.com/r/EscapePrisonPlanet/" aria-label="Reddit: Escape Prison Planet"><img src="/assets/reddit-two.svg" alt=""></a><a class="reddit-icon reddit-three" href="https://www.reddit.com/user/Lower-Lingonberry-40/" aria-label="Reddit: Lower-Lingonberry-40"><img src="/assets/reddit-three.svg" alt=""></a><a class="disclaimer-icon"'+disclaimerActive+' href="/Disclaimer/" aria-label="Disclaimer" title="Disclaimer"><span aria-hidden="true">ⓘ</span></a></span><span>© 2017–'+new Date().getUTCFullYear()+' Awakenology</span></div>',{html:true});}})
      .on("link",{element(el){var rel=(el.getAttribute("rel")||"").toLowerCase().split(/\\s+/);if(rel.includes("icon")||rel.includes("apple-touch-icon"))el.remove()}})
      .on("header.site-header",{element(el){const items=[["/English/","English"],["/Japanese/","日本語"],["/Chinese/","中文"]];const activePath=decodedPathname;const languageNav=items.map(item=>{const active=(activePath===item[0]||(item[0]==="/Chinese/"&&activePath==="/Coach_cn/"))?' aria-current="page"':"";return '<a href="'+item[0]+'"'+active+'>'+item[1]+'</a>';}).join("");const actionNav=[
{path:"/search/",label:"Search",icon:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"></circle><path d="m16 16 5 5"></path></svg>'},
{path:"/ask/",label:"Ask",icon:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M9.6 9a2.5 2.5 0 1 1 4.2 1.8c-1.1 1-1.8 1.3-1.8 2.7"></path><path d="M12 17.2h.01"></path></svg>'},
{path:"/links/",label:"Links",icon:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 13.5a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.7 1.7"></path><path d="M14 10.5a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.7-1.7"></path></svg>'}
].map(item=>{const active=(activePath===item.path||(item.path==="/search/"&&activePath==="/ai-search/"))?' aria-current="page"':"";return '<a class="nav-icon-link" href="'+item.path+'" aria-label="'+item.label+'" title="'+item.label+'"'+active+'>'+item.icon+'</a>';}).join("");const nav='<span id="awakenology-language-nav">'+languageNav+'</span><span class="nav-divider" aria-hidden="true"></span><span id="awakenology-action-nav">'+actionNav+'</span>';el.setAttribute("id","awakenology-site-header");el.setAttribute("class","site-header");el.setInnerContent('<div id="awakenology-header-inner"><a id="awakenology-brand" href="/" title="Home" aria-label="Awakenology home"><svg class="brand-symbol" viewBox="0 0 100 100" role="img" aria-label="Circled A" style="transform:rotate(5deg);transform-origin:center"><path d="M17 80 A44 44 0 1 1 26.7 87.3" fill="none" stroke="currentColor" stroke-width="7.5" stroke-linecap="butt"/><path d="M27 87 L50 20 L72 77 L58 59 Q52 54 46 55" fill="none" stroke="currentColor" stroke-width="7.5" stroke-linecap="round" stroke-linejoin="round"/></svg><span>Awakenology</span></a><nav id="awakenology-nav" aria-label="Site navigation">'+nav+'</nav></div>',{html:true});}})
      .on('.search-link a[href="/ai-search/"]',{element(el){el.before('<a href="/search/">Search</a> <a href="/ask/">Ask</a> <a href="/links/">Links</a>',{html:true});el.remove();}})
      .on("body",{element(el){var current=el.getAttribute("class")||"";if(isLanguageTocPage)current+=" awakenology-toc-page";if(decodedPathname==="/English/")current+=" awakenology-lang-en";if(decodedPathname==="/Japanese/")current+=" awakenology-lang-ja";if(decodedPathname==="/Chinese/")current+=" awakenology-lang-zh";if(isLegacyDarkPage)current+=" awakenology-legacy-dark-page";if(isChinesePage)current+=" awakenology-chinese-page";el.setAttribute("class",current)}})
      .on("head",{element(el){
        el.onEndTag(function(endTag){
          var title=seoTitleText.trim();
          var og=[];
          if(!seoHasOgTitle&&title)og.push("<meta property=\"og:title\" content=\""+title.replace(/&/g,"&amp;").replace(/"/g,"&quot;")+"\">");
          if(!seoHasOgDescription&&seoDescriptionMeta)og.push("<meta property=\"og:description\" content=\""+seoDescriptionMeta.replace(/&/g,"&amp;").replace(/"/g,"&quot;")+"\">");
          if(!seoHasOgImage)og.push("<meta property=\"og:image\" content=\""+seoDefaultOgImage+"\">");
          if(!seoHasOgUrl)og.push("<meta property=\"og:url\" content=\""+seoCanonical+"\">");
          if(!seoHasOgType)og.push("<meta property=\"og:type\" content=\"website\">");
          if(!seoHasOgSiteName)og.push("<meta property=\"og:site_name\" content=\"Awakenology\">");
          if(og.length)endTag.before(og.join(""),{html:true});
          if(seoDescription&&!seoHasDescription)endTag.before("<meta name=\"description\" content=\""+seoDescription.replace(/&/g,"&amp;").replace(/"/g,"&quot;")+"\">",{html:true});
          if(!seoHasCanonical&&!seoNoindex)endTag.before("<link rel=\"canonical\" href=\""+seoCanonical+"\">",{html:true});
          if(seoNoindex&&!seoHasRobots)endTag.before("<meta name=\"robots\" content=\"noindex,follow\">",{html:true});
          if(decodedPathname==="/")endTag.before("<script type=\"application/ld+json\">{\"@context\":\"https://schema.org\",\"@type\":\"WebSite\",\"name\":\"Awakenology\",\"url\":\"https://awakenology.space/\"}</script>",{html:true});
          endTag.before(theme+script+chineseScript+"<link rel=\"icon\" type=\"image/png\" href=\"/gallery/favicons/favicon.png\">",{html:true});
        });
      }})
      .on("title",{element(el){el.onEndTag(function(){seoTitle=seoTitleText.trim();});}})
      .on("title",{text(text){seoTitleText+=text.text;}})
      .on("meta",{element(el){
        var name=(el.getAttribute("name")||"").toLowerCase();
        if(name==="description"){seoHasDescription=true;var descriptionContent=el.getAttribute("content")||"";if(!descriptionContent.trim()&&seoDescription){el.setAttribute("content",seoDescription);seoDescriptionMeta=seoDescription;}else{seoDescriptionMeta=descriptionContent||seoDescriptionMeta;}}
        if(name==="robots")seoHasRobots=true;
        var prop=(el.getAttribute("property")||"").toLowerCase();
        var ogContent=(el.getAttribute("content")||"").trim();
        if(prop==="og:title"){
          if(!ogContent||seoHasOgTitle){el.remove();return;}
          seoHasOgTitle=true;
        }
        if(prop==="og:description"){
          if(!ogContent||seoHasOgDescription){el.remove();return;}
          seoHasOgDescription=true;
        }
        if(prop==="og:image"){
          if(seoHasOgImage){el.remove();return;}
          seoHasOgImage=true;
          if(!ogContent)el.setAttribute("content",seoDefaultOgImage);
        }
        if(prop==="og:url"){
          if(seoHasOgUrl){el.remove();return;}
          seoHasOgUrl=true;
          el.setAttribute("content",seoCanonical);
        }
        if(prop==="og:type"){
          if(seoHasOgType){el.remove();return;}
          seoHasOgType=true;
          if(!ogContent)el.setAttribute("content","website");
        }
        if(prop==="og:site_name"){
          if(seoHasOgSiteName){el.remove();return;}
          seoHasOgSiteName=true;
          if(!ogContent)el.setAttribute("content","Awakenology");
        }
      }})
      .on("link",{element(el){var rel=(el.getAttribute("rel")||"").toLowerCase().split(/\s+/);if(rel.includes("canonical")){seoHasCanonical=true;if(!seoNoindex){if(seoCanonicalCount===0){el.setAttribute("href",seoCanonical);seoCanonicalCount++;}else{el.remove();}}}}})
      .transform(response);
  }
};
