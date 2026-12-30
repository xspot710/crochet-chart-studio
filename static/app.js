"use strict";
import { fetchJSON, fetchResponse } from "./network.mjs";
import { backgroundEditor } from "./background.mjs";
import { yarnLibrary } from "./yarns.mjs";
import { yarnPicker } from "./yarn-picker.mjs";
import { colorBudgets } from "./yarn-state.mjs";
const $ = (id) => document.getElementById(id);
const state = {file:null, data:null, mode:"simplified", palette:null, crop:null, backgroundMarks:[], view:"chart", version:0, committed:-1, timer:null, controller:null, geometry:null};
const names = {faithful:"忠實還原", simplified:"色塊簡化", outline:"黑白輪廓"};
const outlineMethods = [
  {id:"legacy",name:"原有方法",hint:"雙邊平滑與色塊合併，作為比較基準。"},
  {id:"rolling",name:"尺度簡化 · Rolling Guidance",hint:"依細節大小省略紋理，嘗試保留較大的形狀；小特徵也可能消失。"},
  {id:"texture",name:"紋理分離 · Bilateral Texture",hint:"抑制重複紋理，適合試看毛髮、布料與背景；窄小輪廓可能被抹掉。"},
  {id:"l0",name:"明暗簡化 · L0",hint:"減少細碎明暗變化，留下較明確的區塊邊界；陰影也可能變成線條。"}
];
let outlineResults = [], outlineController = null;
let comparisonController = null;
let cropImage = new Image(), cropRect = [0,0,1,1], cropStart = null;

function options() {
  const result = {mode:state.mode, palette:state.palette, crop:state.crop, palette_mode:$("paletteMode").value};
  for (const key of ["width","height","colors","strength","min_region","sensitivity","line_width","horizontal_stitches","horizontal_cm","vertical_stitches","vertical_cm"]) result[key] = Number($(key).value);
  for (const key of ["protect_details","gauge_enabled","remove_background"]) result[key] = $(key).checked;
  result.background_method = $("background_method").value;
  result.background_tolerance = Number($("background_tolerance").value);
  result.background_marks = state.backgroundMarks;
  result.fit = $("fit").value;
  result.background = $("background").value;
  result.outline_method = $("outline_method").value;
  if (yarns.active) {
    result.available_colors = yarns.colors;
    result.palette_mode = "replace";
  }
  return result;
}
function displayControls() {
  const owned = yarns.active, limit = owned ? Math.max(2, Math.min(24, yarns.colors.length)) : 24;
  $("colors").max = limit;
  if (Number($("colors").value)>limit) $("colors").value=limit;
  $("colorsMax").textContent = limit+" 色";
  $("colorsHeading").textContent = owned ? "最多使用幾色" : "顏色數量";
  $("autoPalette").hidden = owned && !state.palette; $("editUsedYarns").hidden = !owned;
  $("autoPalette").textContent = owned ? "↺ 恢復自動挑選" : "↺ 恢復自動選色";
  $("paletteMode").hidden = owned;
  document.querySelector('label[for="paletteMode"]').hidden = owned;
  $("paletteHeading").textContent = owned ? "這張織圖選用的線色" : "挑一組喜歡的線色";
  $("paletteDescription").textContent = owned ? "點「從我的線色選」可替換單一色塊，保持圖案位置。" : "點色票自行選色，或從已保存的線色選擇；織圖會自動更新。";
  $("compareColorsButton").textContent = "比較 "+(owned ? colorBudgets(limit) : [2,3,4,6]).join("／")+" 色 ↗";
  const removing = $("remove_background").checked;
  $("backgroundControls").hidden = !removing;
  $("cutoutTab").hidden = !removing;
  $("cutoutActions").hidden = !removing;
  $("background_toleranceValue").textContent = $("background_tolerance").value;
  if (!removing && state.view === "cutout") state.view = "chart";
  for (const key of ["strength","sensitivity"]) $(key+"Value").textContent = $(key).value;
  $("min_regionValue").textContent = $("min_region").value+" 針";
  $("colorsValue").textContent = (state.mode === "outline" ? "2" : $("colors").value)+" 色";
  $("colors").disabled = state.mode === "outline";
  $("colorHint").textContent = state.mode === "outline" ? "輪廓固定為兩色，預設白底黑線；生成後也能替換線色。" : "自動從圖片選色。生成後可點選下方色票，換成手邊的線色。";
  if(state.mode === "simplified") $("colorHint").textContent = "優先把色數用在照片內容；留白會使用最接近的線色。色數越少，越重視主要明暗形狀。";
  if(owned) $("colorHint").textContent = state.mode === "outline"
    ? "輪廓會從勾選線色挑出對比較明顯的兩色。線稿預覽維持黑白，織圖使用你的線色。"
    : "依圖片從勾選線色中挑選，最多使用設定色數。留白與去背處也會映射至你的線色；不一定用完所有顏色。";
  $("colorSimplifyHint").hidden = state.mode !== "simplified";
  $("compareColorsButton").hidden = state.mode !== "simplified";
  $("simplifyControls").hidden = state.mode === "faithful";
  $("outlineControls").hidden = state.mode !== "outline";
  $("protectLabel").hidden = state.mode === "outline";
  $("cleanupLabel").textContent = state.mode === "outline" ? "省略短線門檻" : "小色塊門檻";
  $("min_regionValue").textContent = $("min_region").value + (state.mode === "outline" ? " 針長（約）" : " 針");
  $("methodHint").textContent = outlineMethods.find(method=>method.id===$("outline_method").value).hint;
  $("simplifiedTab").hidden = state.mode === "faithful";
  $("processedTab").textContent = state.mode === "outline" ? "黑白線稿" : state.mode === "simplified" ? "少色色塊" : "簡化過程";
  if (state.mode === "faithful" && state.view === "simplified") state.view = "processed";
  $("cleanupHint").textContent = state.mode === "outline" ? "過濾短小的零碎邊緣；門檻越高，保留的輪廓越少。" : "嘗試合併小於門檻的相鄰色塊；0 表示關閉。";
  $("gaugeControls").hidden = !$("gauge_enabled").checked;
  for (const id of ["horizontal_stitches","horizontal_cm","vertical_stitches","vertical_cm"]) $(id).disabled = !$("gauge_enabled").checked;
  $("clearCrop").hidden = !state.crop;
  document.querySelectorAll("[data-mode]").forEach(button => {
    const active = button.dataset.mode === state.mode;
    button.classList.toggle("active",active);
    button.setAttribute("aria-pressed",String(active));
  });
}
function setBusy(busy) {
  $("editBackground").disabled = $("downloadCutout").disabled = busy || !state.data?.cutout_image || state.committed !== state.version;
  document.querySelectorAll("#swatches input").forEach(input => { input.disabled = busy || yarns.active || state.committed !== state.version; });
  document.querySelectorAll("#swatches button").forEach(button => { button.disabled = busy || state.committed !== state.version; });
  $("loading").hidden = !busy;
  $("statusDot").classList.toggle("busy",busy);
  $("downloadButton").disabled = busy || !state.data || state.committed !== state.version;
  $("cropButton").disabled = busy || !state.data || state.committed !== state.version;
  $("compareButton").disabled = busy || !state.file || state.committed !== state.version;
  $("outlineCompareButton").disabled = busy || !state.file || state.committed !== state.version;
  $("compareColorsButton").disabled = busy || !state.file || state.committed !== state.version;
}
function showError(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}
function showFailure(error) {
  showError(error.message || "處理失敗，請重試。");
}
function schedule() {
  clearTimeout(state.timer);
  state.version += 1;
  if (state.controller) state.controller.abort();
  if (comparisonController) comparisonController.abort();
  if (outlineController) outlineController.abort();
  $("outlineDialog").close();
  picker.close();
  $("comparison").hidden = true;
  $("comparisonNote").hidden = true;
  displayControls();
  if ($("remove_background").checked) $("backgroundStatus").textContent = "正在估計背景…";
  setBusy(true);
  state.timer = setTimeout(() => generate(state.version), 300);
}
async function requestChart(file, config, signal) {
  const form = new FormData();
  form.append("image",file,"source.png");
  form.append("options",JSON.stringify(config));
  return fetchJSON("/api/generate",{method:"POST",body:form,signal});
}
async function generate(version) {
  const controller = new AbortController();
  state.controller = controller;
  try {
    if (!$("settings").checkValidity()) throw new Error("請檢查輸入：針數需為 4–200 的整數，測量值需大於零。");
    if (!state.file) throw new Error("請先選擇圖片。");
    if (yarns.active && yarns.colors.length<2) throw new Error("請在「我的線色」至少新增並勾選 2 個不同的顏色，再生成織圖。");
    showError("");
    const data = await requestChart(state.file,options(),controller.signal);
    if (version !== state.version) return;
    state.data = data;
    state.committed = version;
    render();
  } catch(error) {
    if (error.name !== "AbortError" && version === state.version) {
      showFailure(error);
      if ($("remove_background").checked) $("backgroundStatus").textContent = "尚未完成去背，請查看預覽下方的錯誤說明。";
    }
  } finally {
    if (version === state.version) setBusy(false);
  }
}
function selectMode(mode) {
  state.mode = mode;
  state.palette = null;
  schedule();
}
function render() {
  const data = state.data;
  $("backgroundStatus").textContent = data.background_removal
    ? (data.background_removal.warning || "去背預覽已更新，請確認主體是否完整。") + " 透明區域約 " + data.background_removal.removed_percent + "%。"
    : "";
  $("dimensionLabel").textContent = data.width+" × "+data.height;
  $("statStitches").textContent = data.stats.stitches.toLocaleString();
  $("statColors").textContent = data.stats.used_colors;
  $("statChanges").textContent = data.stats.row_color_changes.toLocaleString();
  $("statRegions").textContent = data.stats.tiny_regions.toLocaleString();
  $("paletteNote").textContent = data.options.available_colors ? (state.palette ? "已替換線色 · " : "")+"僅使用我的線色 · "+data.stats.used_colors+" 色實際用於織圖" : state.palette ? "使用自訂線色" : "目前使用自動選色";
  $("physicalInfo").textContent = data.physical
    ? "預估 "+data.physical.width_cm+" × "+data.physical.height_cm+" cm · 每針寬高比 "+data.cell_ratio.toFixed(3)
    : "下載含色號、格線與用色統計的織圖。";
  renderPalette();
  renderPreview();
}
function renderPalette() {
  const root = $("swatches");
  root.replaceChildren();
  state.data.palette.forEach((color,index) => {
    const item = document.createElement("div"); item.className = "swatch";
    const top = document.createElement("label"); top.className = "swatch-top"; top.style.background = color.hex;
    const symbol = document.createElement("span"); symbol.className = "swatch-symbol"; symbol.textContent = color.symbol;
    const input = document.createElement("input"); input.type = "color"; input.value = color.hex;
    input.disabled = yarns.active || state.committed !== state.version;
    input.setAttribute("aria-label","線色 "+color.symbol);
    const info = document.createElement("div"); info.className = "swatch-info";
    const code = document.createElement("code"); code.textContent = color.hex.toUpperCase();
    const count = document.createElement("span"); count.textContent = color.count.toLocaleString()+" 針";
    input.addEventListener("input",()=>{top.style.background=input.value;code.textContent=input.value.toUpperCase();});
    input.addEventListener("change",()=>replaceColor(index,input.value));
    top.append(symbol,input); info.append(code,count); item.append(top,info);
    if(state.data.options.available_colors || yarns.name(color.hex)) {
      const name=document.createElement("div");name.className="yarn-used-name";name.textContent=yarns.name(color.hex) || "未命名線色";name.title=name.textContent;item.append(name);
    }
    const choose=document.createElement("button");choose.type="button";choose.className="quiet swatch-yarn-button";
    choose.textContent="從我的線色選";choose.setAttribute("aria-label",`替換線色 ${color.symbol}：從我的線色選`);
    choose.disabled=state.committed!==state.version;
    choose.addEventListener("click",()=>{
      if(state.committed===state.version)picker.open(color,index,$("paletteMode").value);
    });
    item.append(choose);
    root.append(item);
  });
}
function replaceColor(index, hex) {
  if(!state.data || state.committed!==state.version || !state.data.palette[index])return;
  if(yarns.active && !yarns.colors.includes(hex))return;
  if (!state.palette) state.palette = state.data.palette.map(color=>color.hex);
  state.palette[index] = hex;
  schedule();
}
function renderPreview() {
  if (!state.data) return;
  const data = state.data, view = state.view === "cutout" && !state.data.cutout_image ? "source" : state.view;
  document.querySelectorAll("[data-view]").forEach(button=>{
    const active = button.dataset.view===view;
    button.classList.toggle("active",active); button.setAttribute("aria-pressed",String(active));
  });
  const isCanvas = view==="chart" || view==="physical";
  $("chart").hidden = !isCanvas; $("imagePreview").hidden = isCanvas;
  $("imagePreview").classList.toggle("color-regions", view==="processed" && data.options.mode==="simplified");
  $("imagePreview").classList.toggle("transparent-preview", view==="cutout");
  document.querySelector(".display-options").style.visibility = isCanvas ? "visible" : "hidden";
  const captions = {
    chart:"每一格是一針，粗線每 5 格標示。左上為第 1 列、第 1 針。",
    physical:data.physical ? "依試織密度預估的成品比例；不模擬實際線材紋理。" : "尚未啟用密度校正，目前每一針視為正方形。",
    source:"原始圖片（已校正照片方向，透明區域以背景色填底）。",
    cutout:"去背後原圖（裁切前），棋盤格代表透明。下載透明 PNG 可保留原圖尺寸；織圖使用背景色填底。",
    simplified:"選色或取輪廓前的照片簡化結果。先確認整張照片的主要物件、背景結構與細小物件是否仍被保留。",
    processed:data.options.mode==="outline" ? "輪廓偵測結果，再合併成針目格。" : data.options.mode==="simplified" ? "使用目前線色形成的色塊；接著依每格覆蓋比例合併為針目，並清理零碎區域。" : "裁切與比例校正後的影像。"
  };
  $("viewCaption").textContent = captions[view];
  if (!isCanvas) {
    $("imagePreview").src = view==="source" ? data.source_image : view==="cutout" ? data.cutout_image : view==="simplified" ? data.simplified_image : data.processed_image;
    $("imagePreview").alt = view==="source" ? "原始圖片" : view==="cutout" ? "透明去背預覽" : "簡化處理過程";
    return;
  }
  const canvas = $("chart"), pad = 30;
  const ratio = view==="physical" ? data.cell_ratio : 1;
  const availableW = Math.max(220,$("dropZone").clientWidth-48)-pad*2;
  const availableH = $("dropZone").clientHeight-48-pad*2;
  const cellH = Math.min(availableW/(data.width*ratio),availableH/data.height);
  const cellW = cellH*ratio;
  const width = data.width*cellW+pad*2, height = data.height*cellH+pad*2;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.ceil(width*dpr); canvas.height = Math.ceil(height*dpr);
  canvas.style.width = width+"px"; canvas.style.height = height+"px";
  const ctx = canvas.getContext("2d"); ctx.scale(dpr,dpr);
  ctx.fillStyle = "#fffefa"; ctx.fillRect(0,0,width,height);
  data.grid.forEach((row,y)=>row.forEach((index,x)=>{
    ctx.fillStyle = data.palette[index].hex;
    ctx.fillRect(pad+x*cellW,pad+y*cellH,cellW+.2,cellH+.2);
    if ($("showSymbols").checked && Math.min(cellW,cellH)>=10) {
      const hex = data.palette[index].hex;
      const lum = parseInt(hex.slice(1,3),16)*.2126+parseInt(hex.slice(3,5),16)*.7152+parseInt(hex.slice(5,7),16)*.0722;
      ctx.fillStyle = lum<125 ? "#ffffff" : "#24362e";
      ctx.font = Math.min(11,cellW*.64,cellH*.65)+"px monospace";ctx.textAlign="center";ctx.textBaseline="middle";
      ctx.fillText(data.palette[index].symbol,pad+(x+.5)*cellW,pad+(y+.5)*cellH);
    }
  }));
  const drawGrid = $("showGrid").checked;
  for (let x=0;x<=data.width;x++) {
    if(drawGrid){ctx.beginPath();ctx.strokeStyle=x%5===0?"#253b3466":"#253b3420";ctx.lineWidth=x%5===0?.8:.45;ctx.moveTo(pad+x*cellW,pad);ctx.lineTo(pad+x*cellW,pad+data.height*cellH);ctx.stroke();}
    if (x<data.width&&(x===0||(x+1)%5===0)&&cellW>=3){ctx.fillStyle="#88927e";ctx.font="9px monospace";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(String(x+1),pad+(x+.5)*cellW,pad-12);}
  }
  for (let y=0;y<=data.height;y++) {
    if(drawGrid){ctx.beginPath();ctx.strokeStyle=y%5===0?"#253b3466":"#253b3420";ctx.lineWidth=y%5===0?.8:.45;ctx.moveTo(pad,pad+y*cellH);ctx.lineTo(pad+data.width*cellW,pad+y*cellH);ctx.stroke();}
    if(y<data.height&&(y===0||(y+1)%5===0)&&cellH>=3){ctx.fillStyle="#88927e";ctx.font="9px monospace";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(String(y+1),pad-14,pad+(y+.5)*cellH);}
  }
  state.geometry={pad,cellW,cellH,width,height};
}
function loadFile(file) {
  if (!file) return;
  if (file.size>15*1024*1024){showError("請使用小於 15 MB 的圖片。");return;}
  state.file=file;state.palette=null;state.crop=null;state.backgroundMarks=[];
  $("backgroundDialog").close();
  $("sourceName").textContent=file.name || "你的圖片";
  schedule();
}
async function compare(kind="modes") {
  const version=state.version, config=options(), file=state.file;
  if(!file || state.committed!==version)return;
  if(comparisonController)comparisonController.abort();
  const controller=new AbortController();comparisonController=controller;
  $("compareButton").disabled=true;$("compareColorsButton").disabled=true;
  const button=kind==="colors" ? $("compareColorsButton") : $("compareButton");
  button.textContent="正在比較…";
  try {
    const variants=kind==="colors"
      ? (config.available_colors ? colorBudgets(Math.min(24,config.available_colors.length)) : [2,3,4,6]).map(colors=>({mode:"simplified",colors,name:colors+" 色"}))
      : ["faithful","simplified","outline"].map(mode=>({mode,colors:config.colors,name:names[mode]}));
    const results=[];
    for (const {mode,colors} of variants) {
      if (version!==state.version || controller.signal.aborted) return;
      results.push(await requestChart(file,{...config,mode,colors,palette:null},controller.signal));
    }
    if(version!==state.version || controller.signal.aborted)return;
    const root=$("comparison");root.replaceChildren();
    root.classList.toggle("color-comparison",kind==="colors");
    results.forEach((data,index)=>{
      const variant=variants[index];
      const card=document.createElement("button");card.className="compare-card";
      const img=document.createElement("img");img.src=data.pixel_image;img.alt=variant.name+"預覽";
      img.style.aspectRatio=data.width+"/"+data.height;
      const title=document.createElement("strong");title.textContent=variant.name;
      const detail=document.createElement("small");detail.textContent=data.stats.used_colors+" 色 · "+data.stats.row_color_changes+" 次換色";
      const regions=document.createElement("small");regions.textContent=data.stats.tiny_regions+" 個零碎色塊";
      card.append(img,title,detail,regions);card.addEventListener("click",()=>{
        if(kind==="colors")$("colors").value=variant.colors;
        selectMode(variant.mode);
      });root.append(card);
    });
    root.hidden=false;
    $("comparisonNote").textContent=config.available_colors
      ? "比較只使用你勾選的線色，各自依色數與模式重新配色。點選預覽套用；請一起比較主要物件與細節是否清楚。"
      : kind==="colors"
      ? "相同圖片、裁切、針數與密度，分別依色數簡化並自動配色。點選預覽套用；請比較物件是否仍可辨認，換色次數不是品質分數。"
      : "比較使用自動選色；忠實還原與色塊簡化使用 "+config.colors+" 色盤，輪廓固定 2 色。點選預覽即可套用。";
    $("comparisonNote").hidden=false;
  } catch(error){if(error.name!=="AbortError" && version===state.version)showFailure(error);}
  finally {
    if(comparisonController===controller){
      comparisonController=null;
      $("compareButton").textContent="比較三種模式 ↗";
      displayControls();
      $("compareButton").disabled=state.committed!==state.version;
      $("compareColorsButton").disabled=state.committed!==state.version;
    }
  }
}
function renderOutlineComparison() {
  const root = $("outlineComparisons"), view = $("outlineCompareView").value;
  root.replaceChildren();
  outlineResults.forEach(({method, data, error})=>{
    const card = document.createElement("article"); card.className = "outline-card";
    const title = document.createElement("h3"); title.textContent = method.name;
    const hint = document.createElement("p"); hint.className = "hint"; hint.textContent = method.hint;
    card.append(title,hint);
    if (error) {
      const message = document.createElement("p"); message.textContent = error; card.append(message);
    } else {
      const img = document.createElement("img"); img.src = data[view];
      img.alt = method.name + " · " + $("outlineCompareView").selectedOptions[0].textContent;
      img.classList.toggle("pixelated",view === "pixel_image");
      const info = document.createElement("p"); info.className = "hint";
      info.textContent = data.palette[1].count + " 線條針目 · " + data.stats.row_color_changes + " 次列內換色（僅供估算工作量）";
      const apply = document.createElement("button"); apply.className = "quiet small";
      apply.textContent = "套用這個方法";
      apply.addEventListener("click",()=>{
        $("outline_method").value = method.id;
        selectMode("outline");
      });
      card.append(img,info,apply);
    }
    root.append(card);
  });
}
async function compareOutlines() {
  if (!state.file || state.committed !== state.version) return;
  if (outlineController) outlineController.abort();
  const controller = new AbortController(); outlineController = controller;
  const version = state.version, config = options(), file = state.file;
  outlineResults = []; renderOutlineComparison();
  $("outlineReference").src = state.data.source_image;
  $("outlineComparisonSettings").textContent = `${config.width} × ${config.height} 針 · 簡化 ${config.strength} · 靈敏度 ${config.sensitivity} · 短線門檻 ${config.min_region} · 線寬 ${config.line_width} 針`;
  $("outlineDialog").showModal();
  $("outlineCompareButton").disabled = true;
  try {
    for (const method of outlineMethods) {
      if (version !== state.version || controller.signal.aborted) return;
      $("outlineProgress").textContent = `正在處理 ${outlineResults.length + 1} / ${outlineMethods.length}：${method.name}`;
      try {
        const data = await requestChart(file,{...config,mode:"outline",outline_method:method.id,palette:null},controller.signal);
        if (version !== state.version || controller.signal.aborted) return;
        outlineResults.push({method,data});
      } catch (error) {
        if (error.name === "AbortError" || controller.signal.aborted) return;
        outlineResults.push({method,error:error.message || "這個方法處理失敗。"});
      }
      renderOutlineComparison();
    }
    const failures = outlineResults.filter(result=>result.error).length;
    $("outlineProgress").textContent = failures ? `${failures} 種方法失敗；可關閉後重試。` : "比較完成，可切換階段查看或套用方法。";
  } finally {
    if (outlineController === controller) {
      outlineController = null;
      $("outlineCompareButton").disabled = state.committed !== state.version;
    }
  }
}
async function download() {
  if (!state.data || state.committed!==state.version) return;
  const button=$("downloadButton");button.disabled=true;
  try {
    const kind=$("exportFormat").value;
    const response=await fetchResponse("/api/export/"+kind,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(state.data)});
    const blob=await response.blob(),url=URL.createObjectURL(blob);
    const a=document.createElement("a");a.href=url;
    a.download="crochet-"+state.data.width+"x"+state.data.height+"-"+kind+"."+(kind==="physical"?"png":kind);
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
  }catch(error){showFailure(error);}
  finally{button.disabled=state.committed!==state.version;}
}
function drawCrop() {
  const canvas=$("cropCanvas"),ctx=canvas.getContext("2d");
  ctx.drawImage(cropImage,0,0,canvas.width,canvas.height);
  const [x0,y0,x1,y1]=cropRect;
  const x=x0*canvas.width,y=y0*canvas.height,w=(x1-x0)*canvas.width,h=(y1-y0)*canvas.height;
  ctx.fillStyle="#16282088";ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();ctx.drawImage(cropImage,0,0,canvas.width,canvas.height);ctx.restore();
  ctx.strokeStyle="#fffefa";ctx.lineWidth=2;ctx.setLineDash([7,4]);ctx.strokeRect(x,y,w,h);ctx.setLineDash([]);
  for (let i=1;i<3;i++){ctx.strokeStyle="#ffffff66";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x+w*i/3,y);ctx.lineTo(x+w*i/3,y+h);ctx.moveTo(x,y+h*i/3);ctx.lineTo(x+w,y+h*i/3);ctx.stroke();}
  $("cropX").value=Math.round(x0*100);$("cropY").value=Math.round(y0*100);
  $("cropW").value=Math.round((x1-x0)*100);$("cropH").value=Math.round((y1-y0)*100);
}
function openCrop() {
  if(!state.data)return;
  cropImage=new Image();
  cropImage.onload=()=>{
    const scale=Math.min(1,650/cropImage.width,480/cropImage.height);
    $("cropCanvas").width=Math.round(cropImage.width*scale);$("cropCanvas").height=Math.round(cropImage.height*scale);
    cropRect=state.crop ? [...state.crop] : [0,0,1,1];
    $("cropDialog").showModal();drawCrop();
  };
  cropImage.src=state.data.source_image;
}
function cropPoint(event) {
  const rect=$("cropCanvas").getBoundingClientRect();
  return [Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))];
}
$("cropCanvas").addEventListener("pointerdown",event=>{cropStart=cropPoint(event);$("cropCanvas").setPointerCapture(event.pointerId);});
$("cropCanvas").addEventListener("pointermove",event=>{
  if(!cropStart)return;
  const end=cropPoint(event);
  cropRect=[Math.min(cropStart[0],end[0]),Math.min(cropStart[1],end[1]),Math.max(cropStart[0],end[0]),Math.max(cropStart[1],end[1])];
  drawCrop();
});
$("cropCanvas").addEventListener("pointerup",()=>{cropStart=null;if(cropRect[2]-cropRect[0]<.01||cropRect[3]-cropRect[1]<.01)cropRect=[0,0,1,1];drawCrop();});
$("cropCanvas").addEventListener("pointercancel",()=>{cropStart=null;});
for(const key of ["cropX","cropY","cropW","cropH"]) $(key).addEventListener("change",()=>{
  const left=Math.max(0,Math.min(.99,Number($("cropX").value)/100)),top=Math.max(0,Math.min(.99,Number($("cropY").value)/100));
  const width=Math.max(.01,Math.min(1-left,Number($("cropW").value)/100)),height=Math.max(.01,Math.min(1-top,Number($("cropH").value)/100));
  cropRect=[left,top,left+width,top+height];drawCrop();
});
$("cropButton").addEventListener("click",openCrop);
$("closeCrop").addEventListener("click",()=>$("cropDialog").close());
$("cropFull").addEventListener("click",()=>{cropRect=[0,0,1,1];drawCrop();});
$("applyCrop").addEventListener("click",()=>{state.crop=[...cropRect];state.palette=null;$("cropDialog").close();schedule();});
$("clearCrop").addEventListener("click",()=>{state.crop=null;state.palette=null;schedule();});
$("helpButton").addEventListener("click",()=>$("helpDialog").showModal());
$("closeHelp").addEventListener("click",()=>$("helpDialog").close());
$("upload").addEventListener("change",event=>{loadFile(event.target.files[0]);event.target.value="";});
$("settings").addEventListener("submit",event=>event.preventDefault());
$("settings").addEventListener("input",event=>{
  if(event.target.id==="useOwnedColors")return;
  if(["colors","remove_background","background_method","background_tolerance"].includes(event.target.id))state.palette=null;
  if(event.target.id==="remove_background" && event.target.checked)state.view="cutout";
  schedule();
});
document.querySelectorAll("[data-mode]").forEach(button=>button.addEventListener("click",()=>selectMode(button.dataset.mode)));
document.querySelectorAll("[data-view]").forEach(button=>button.addEventListener("click",()=>{state.view=button.dataset.view;renderPreview();}));
for (const id of ["showGrid","showSymbols"])$(id).addEventListener("change",renderPreview);
$("paletteMode").addEventListener("change",schedule);
$("autoPalette").addEventListener("click",()=>{state.palette=null;schedule();});
$("compareButton").addEventListener("click",()=>compare());
$("compareColorsButton").addEventListener("click",()=>compare("colors"));
$("outlineCompareButton").addEventListener("click",compareOutlines);
$("outlineCompareView").addEventListener("change",renderOutlineComparison);
$("closeOutline").addEventListener("click",()=>$("outlineDialog").close());
$("outlineDialog").addEventListener("close",()=>{if(outlineController)outlineController.abort();});
$("downloadButton").addEventListener("click",download);
$("resetButton").addEventListener("click",()=>{
  $("settings").reset();$("paletteMode").value="replace";
  yarns.deactivate();
  state.mode="simplified";state.palette=null;state.crop=null;state.backgroundMarks=[];state.view="chart";
  $("showGrid").checked=true;$("showSymbols").checked=false;schedule();
});
$("chart").addEventListener("mousemove",event=>{
  if(!state.data||!state.geometry)return;
  const box=$("chart").getBoundingClientRect(),g=state.geometry;
  const x=Math.floor(((event.clientX-box.left)/box.width*g.width-g.pad)/g.cellW);
  const y=Math.floor(((event.clientY-box.top)/box.height*g.height-g.pad)/g.cellH);
  if(x>=0&&x<state.data.width&&y>=0&&y<state.data.height){
    const color=state.data.palette[state.data.grid[y][x]];
    $("viewCaption").textContent="第 "+(y+1)+" 列 · 第 "+(x+1)+" 針 · "+color.symbol+" "+color.hex.toUpperCase();
  }
});
$("chart").addEventListener("mouseleave",renderPreview);
let resizeTimer;window.addEventListener("resize",()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(renderPreview,100);});
let dragCount=0;
document.addEventListener("dragover",event=>event.preventDefault());
document.addEventListener("drop",event=>event.preventDefault());
$("dropZone").addEventListener("dragenter",event=>{event.preventDefault();dragCount++;$("dropZone").classList.add("dragging");});
$("dropZone").addEventListener("dragleave",()=>{dragCount--;if(dragCount<=0){dragCount=0;$("dropZone").classList.remove("dragging");}});
$("dropZone").addEventListener("drop",event=>{event.preventDefault();dragCount=0;$("dropZone").classList.remove("dragging");loadFile(event.dataTransfer.files[0]);});
async function start() {
  displayControls();setBusy(true);
  try {
    const response=await fetchResponse("/api/demo");
    const blob=await response.blob();
    // A user may choose an image before the demo has finished loading.
    if(state.file)return;
    state.file=new File([blob],"狐狸示範圖.png",{type:"image/png"});schedule();
  }catch(error){showFailure(error);setBusy(false);}
}
const openBackground = backgroundEditor(requestChart, marks=>{
  state.backgroundMarks=marks;state.palette=null;state.view="cutout";schedule();
});
$("editBackground").addEventListener("click",()=>{
  if(state.data?.cutout_image && state.committed===state.version)openBackground(state.data,state.file,options()).catch(showFailure);
});
$("downloadCutout").addEventListener("click",async()=>{
  if(!state.file || !state.data?.cutout_image || state.committed!==state.version)return;
  const version=state.version, form=new FormData();
  form.append("image",state.file,"source.png");form.append("options",JSON.stringify(options()));
  $("downloadCutout").disabled=true;
  try {
    const response=await fetchResponse("/api/cutout",{method:"POST",body:form});
    if(version!==state.version)return;
    const blob=await response.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download="crochet-cutout.png";document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),10000);
  }catch(error){if(version===state.version)showFailure(error);}
  finally{if(version===state.version)$("downloadCutout").disabled=state.committed!==state.version;}
});
const yarns = yarnLibrary(regenerate=>{
  if(regenerate){state.palette=null;schedule();}
  else{displayControls();if(state.data)renderPalette();}
});
const picker = yarnPicker(yarns,replaceColor);
start();
