export const YARN_STORAGE_KEY = "crochet.yarns.v1";
export const MAX_YARNS = 64;

export function normalizeHex(value) {
  if (typeof value !== "string") throw new Error("請輸入有效的 HEX 色碼，例如 #345c49。");
  let hex = value.trim().replace(/^#/, "").toLowerCase();
  if (/^[0-9a-f]{3}$/.test(hex)) hex = [...hex].map(c=>c+c).join("");
  if (!/^[0-9a-f]{6}$/.test(hex)) throw new Error("請輸入有效的 HEX 色碼，例如 #345c49。");
  return "#"+hex;
}

export function selectedColors(library) {
  return library.colors.filter(color=>color.enabled).map(color=>color.hex);
}

export function readYarns(storage) {
  const empty = {version:1, active:false, colors:[]};
  try {
    const raw = storage.getItem(YARN_STORAGE_KEY);
    if (raw === null) return {library:empty, warning:""};
    if (raw.length > 30000) throw new Error("oversize");
    const data = JSON.parse(raw);
    if (data?.version !== 1 || typeof data.active !== "boolean" || !Array.isArray(data.colors) || data.colors.length > MAX_YARNS) throw new Error("schema");
    const colors = data.colors.map(color=>{
      if (typeof color?.name !== "string" || color.name.length > 40 || typeof color.enabled !== "boolean") throw new Error("color");
      return {hex:normalizeHex(color.hex),name:color.name,enabled:color.enabled};
    });
    if (new Set(colors.map(c=>c.hex)).size !== colors.length) throw new Error("duplicate");
    return {library:{version:1,active:data.active,colors}, warning:""};
  } catch {
    return {library:empty, warning:"無法讀取已儲存的線色。仍可新增並使用；若瀏覽器禁止儲存，重開頁面後需重新輸入。"};
  }
}

export function saveYarns(storage, library) {
  try { storage.setItem(YARN_STORAGE_KEY, JSON.stringify(library)); return true; }
  catch { return false; }
}

export function colorBudgets(limit) {
  return [...new Set([2,3,4,6].map(n=>Math.min(n,limit)))].filter(n=>n>=2);
}
