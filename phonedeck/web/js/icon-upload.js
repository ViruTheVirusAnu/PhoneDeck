/* Phone-side icon picker: choose a photo, crop it square, and upload a 256×256 PNG.

   The laptop stores the validated PNG under an opaque custom:<hash> reference and returns the
   same-origin preview URL. Nothing here accepts a remote image URL, and the crop never leaves
   this phone until it is a small square PNG. */
import { h, icon, toast } from "./core.js";
import { forgetLocally, token } from "./conn.js";

const ALLOWED_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
const MAX_FILE_BYTES = 25 * 1024 * 1024;
const MAX_SOURCE_DIMENSION = 8192;
const MAX_SOURCE_PIXELS = 40_000_000;
const MAX_EXPORT_BYTES = 512 * 1024;
const VIEW_SIZE = 512;
const EXPORT_SIZE = 256;
const REF_RE = /^custom:[0-9a-f]{24}$/;
const URL_RE = /^\/api\/icons\/[0-9a-f]{24}$/;
let uid = 0;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

export function createIconUpload({ refInput, initialUrl = "", idPrefix = "icon-upload" } = {}) {
  if (!refInput) throw new Error("createIconUpload needs a reference input");
  const prefix = `${idPrefix}-${++uid}`;
  const fileId = `${prefix}-file`;
  const zoomId = `${prefix}-zoom`;

  let source = null;
  let loadSeq = 0;
  let zoom = 1;
  let offX = 0;
  let offY = 0;
  let drag = null;
  let busy = false;
  let candidateRef = "";
  let candidateUrl = "";

  const preview = h("span", { class: "icon-upload-preview", "aria-hidden": "true" });
  const fileInput = h("input", { type: "file", id: fileId, accept: "image/png,image/jpeg,image/webp,image/gif", hidden: true });
  const chooseBtn = h("button", { class: "btn small", type: "button", onclick: () => fileInput.click() },
    icon("plus"), "Upload icon");
  const removeBtn = h("button", { class: "btn small", type: "button", hidden: true, onclick: () => {
    refInput.value = "";
    candidateRef = "";
    candidateUrl = "";
    refInput.dispatchEvent(new Event("input", { bubbles: true }));
    paintPreview();
    refInput.focus();
  } }, "Remove");

  const viewCanvas = h("canvas", { class: "icon-crop-canvas", width: String(VIEW_SIZE), height: String(VIEW_SIZE),
    role: "img", "aria-label": "Icon crop preview. Drag the photo to reposition it." });
  const zoomSlider = h("input", { type: "range", id: zoomId, min: "1", max: "4", step: "0.05", value: "1" });
  const useBtn = h("button", { class: "btn small primary", type: "button", onclick: () => useCrop() }, "Use this crop");
  const cancelBtn = h("button", { class: "btn small", type: "button", onclick: () => closeCrop(true) }, "Cancel");

  const crop = h("div", { class: "icon-crop", "data-icon-crop": "", hidden: true },
    viewCanvas,
    h("div", { class: "icon-crop-zoom" }, h("label", { for: zoomId }, "Zoom"), zoomSlider),
    h("p", { class: "helper-text" }, "Drag the photo to reposition it. Uploads a square 256 × 256 PNG."),
    h("div", { class: "icon-crop-actions" }, useBtn, cancelBtn));

  const el = h("div", { class: "icon-upload-wrap" },
    h("div", { class: "icon-upload" }, preview, chooseBtn, removeBtn, fileInput),
    crop);

  function paintPreview() {
    const value = refInput.value.trim();
    preview.replaceChildren();
    if (candidateUrl && candidateRef && value === candidateRef) {
      const img = h("img", { src: candidateUrl, alt: "" });
      img.addEventListener("error", () => {
        preview.replaceChildren(icon("apps"));
      });
      preview.append(img);
    } else {
      preview.append(icon("apps"));
    }
    removeBtn.hidden = !value;
  }

  function clearSource() {
    if (!source) return;
    try { source.close(); } catch { /* already released */ }
    source = null;
  }

  function metrics(size = VIEW_SIZE) {
    const w = source.w || 1;
    const hgt = source.h || 1;
    const scale = Math.max(size / w, size / hgt) * zoom;
    const sw = w * scale;
    const sh = hgt * scale;
    return { scale, sw, sh, slackX: Math.max(0, (sw - size) / 2), slackY: Math.max(0, (sh - size) / 2) };
  }

  function place(size = VIEW_SIZE) {
    const m = metrics(size);
    return {
      x: size / 2 - m.sw / 2 + offX * m.slackX,
      y: size / 2 - m.sh / 2 + offY * m.slackY,
      w: m.sw,
      h: m.sh,
    };
  }

  function drawView() {
    const c2 = viewCanvas.getContext("2d");
    if (!c2) return;
    c2.clearRect(0, 0, VIEW_SIZE, VIEW_SIZE);
    if (!source) return;
    const box = place(VIEW_SIZE);
    c2.imageSmoothingEnabled = true;
    c2.imageSmoothingQuality = "high";
    c2.drawImage(source.image, box.x, box.y, box.w, box.h);
  }

  function closeCrop(focusBack = false) {
    drag = null;
    crop.hidden = true;
    clearSource();
    zoom = 1;
    offX = 0;
    offY = 0;
    zoomSlider.value = "1";
    fileInput.value = "";
    const c2 = viewCanvas.getContext("2d");
    if (c2) c2.clearRect(0, 0, VIEW_SIZE, VIEW_SIZE);
    if (focusBack) chooseBtn.focus();
  }

  function exportCanvas() {
    const out = document.createElement("canvas");
    out.width = EXPORT_SIZE;
    out.height = EXPORT_SIZE;
    const c2 = out.getContext("2d");
    if (!c2 || !source) return null;
    const box = place(EXPORT_SIZE);
    c2.imageSmoothingEnabled = true;
    c2.imageSmoothingQuality = "high";
    c2.drawImage(source.image, box.x, box.y, box.w, box.h);
    return out;
  }

  async function useCrop() {
    if (!source || busy) return;
    busy = true;
    useBtn.disabled = true;
    useBtn.textContent = "Uploading…";
    try {
      const exported = exportCanvas();
      const blob = await new Promise((resolve) => {
        if (!exported) { resolve(null); return; }
        exported.toBlob(resolve, "image/png");
      });
      if (!blob) throw new Error("Could not encode the icon");
      if (blob.size > MAX_EXPORT_BYTES) throw new Error("Icon image must be 512 KB or smaller");
      const key = token();
      if (!key) throw new Error("Pair this phone first");
      const response = await fetch("/api/icons", {
        method: "POST",
        headers: { Authorization: `Bearer ${key}`, "Content-Type": "image/png" },
        body: blob,
      });
      if (response.status === 401) {
        forgetLocally("This phone is no longer paired");
        throw new Error("This phone is no longer paired");
      }
      let data = {};
      try { data = await response.json(); } catch { /* empty body */ }
      if (!response.ok) throw new Error(data.error || data.detail || "Icon upload failed");
      const ref = typeof data.ref === "string" ? data.ref.trim() : "";
      const url = typeof data.url === "string" ? data.url.trim() : "";
      if (!REF_RE.test(ref) || !URL_RE.test(url)) throw new Error("Laptop returned an invalid icon reference");
      candidateRef = ref;
      candidateUrl = url;
      refInput.value = ref;
      refInput.dispatchEvent(new Event("input", { bubbles: true }));
      closeCrop(false);
      paintPreview();
      toast("Icon uploaded. Save to apply it.", "success");
      chooseBtn.focus();
    } catch (e) {
      toast(e && e.message ? e.message : "Could not upload the icon", "error");
    } finally {
      busy = false;
      useBtn.disabled = false;
      useBtn.textContent = "Use this crop";
    }
  }

  /* Decode without a blob: URL: the CSP allows same-origin and data: images only.
     createImageBitmap decodes the picked File directly; old engines fall back to a data: URL. */
  async function decodeSource(file) {
    if (typeof createImageBitmap === "function") {
      try {
        const bitmap = await createImageBitmap(file);
        return { image: bitmap, w: bitmap.width, h: bitmap.height, close: () => bitmap.close && bitmap.close() };
      } catch { /* try the data: URL path below */ }
    }
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("read failed"));
      reader.readAsDataURL(file);
    });
    if (!/^data:image\/(?:png|jpeg|webp|gif);base64,/i.test(dataUrl)) throw new Error("unsupported image");
    const img = await new Promise((resolve, reject) => {
      const node = new Image();
      node.decoding = "async";
      node.onload = () => resolve(node);
      node.onerror = () => reject(new Error("decode failed"));
      node.src = dataUrl;
    });
    return { image: img, w: img.naturalWidth, h: img.naturalHeight, close: () => {} };
  }

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      toast("Choose an image smaller than 25 MB", "error");
      fileInput.value = "";
      return;
    }
    if (file.type && !ALLOWED_TYPES.has(file.type)) {
      toast("Choose a PNG, JPEG, WebP or GIF image", "error");
      fileInput.value = "";
      return;
    }
    const seq = ++loadSeq;
    let loaded;
    try {
      loaded = await decodeSource(file);
    } catch {
      if (seq !== loadSeq) return;
      fileInput.value = "";
      toast("That image could not be opened", "error");
      return;
    }
    if (seq !== loadSeq) {
      try { loaded.close(); } catch { /* already released */ }
      return;
    }
    const w = loaded.w, hgt = loaded.h;
    if (!w || !hgt || w > MAX_SOURCE_DIMENSION || hgt > MAX_SOURCE_DIMENSION || w * hgt > MAX_SOURCE_PIXELS) {
      try { loaded.close(); } catch { /* already released */ }
      fileInput.value = "";
      toast("That image is too large to crop. Choose one up to 8192 px.", "error");
      return;
    }
    clearSource();
    source = loaded;
    zoom = 1;
    offX = 0;
    offY = 0;
    zoomSlider.value = "1";
    crop.hidden = false;
    drawView();
    zoomSlider.focus();
  });

  zoomSlider.addEventListener("input", () => {
    zoom = clamp(Number(zoomSlider.value) || 1, 1, 4);
    drawView();
  });

  viewCanvas.addEventListener("pointerdown", (e) => {
    if (!source) return;
    if (e.pointerType === "mouse" && e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, offX, offY };
    try { viewCanvas.setPointerCapture(e.pointerId); } catch { /* already captured */ }
    e.preventDefault();
  });
  viewCanvas.addEventListener("pointermove", (e) => {
    if (!drag || !source) return;
    const m = metrics(VIEW_SIZE);
    const rect = viewCanvas.getBoundingClientRect();
    const ratio = VIEW_SIZE / Math.max(1, rect.width);
    const dx = (e.clientX - drag.x) * ratio;
    const dy = (e.clientY - drag.y) * ratio;
    if (m.slackX > 0.5) offX = clamp(drag.offX + dx / m.slackX, -1, 1);
    if (m.slackY > 0.5) offY = clamp(drag.offY + dy / m.slackY, -1, 1);
    drawView();
  });
  const endDrag = () => { drag = null; };
  viewCanvas.addEventListener("pointerup", endDrag);
  viewCanvas.addEventListener("pointercancel", endDrag);

  refInput.addEventListener("input", paintPreview);

  if (typeof initialUrl === "string" && URL_RE.test(initialUrl) && refInput.value.trim()) {
    candidateRef = refInput.value.trim();
    candidateUrl = initialUrl;
  }
  paintPreview();

  return { el, close: () => closeCrop(false) };
}
