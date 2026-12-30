export class ConnectionError extends Error {
  constructor() {
    super("無法連線到織圖服務。請在專案目錄啟用虛擬環境並執行 python app.py，再點選處理模式重試。你的圖片與設定仍保留在此頁。");
    this.name = "ConnectionError";
  }
}

export async function fetchResponse(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ConnectionError();
  }
  if (!response.ok) {
    let message;
    try { message = (await response.json()).error; } catch { /* Non-JSON error page. */ }
    throw new Error(message || "服務暫時無法完成請求（" + response.status + "），請稍後重試。");
  }
  return response;
}

export async function fetchJSON(url, options = {}) {
  const response = await fetchResponse(url, options);
  try {
    return await response.json();
  } catch (error) {
    if (error.name === "AbortError") throw error;
    if (error instanceof TypeError) throw new ConnectionError();
    throw new Error("服務回傳的資料不完整，請重新嘗試。");
  }
}
