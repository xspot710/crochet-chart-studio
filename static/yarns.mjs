import {MAX_YARNS, normalizeHex, readYarns, saveYarns, selectedColors} from "./yarn-state.mjs";
const $ = id=>document.getElementById(id);

export function yarnLibrary(onChange) {
  let storage;
  try { storage=window.localStorage; } catch { storage=null; }
  const loaded=readYarns(storage), library=loaded.library;
  let warning=loaded.warning;
  const error=message=>{$("yarnError").textContent=message;$("yarnError").hidden=!message;};
  function save() {
    if(!saveYarns(storage,library))warning="這個瀏覽器無法儲存線色，目前仍可使用；關閉或重整頁面後可能遺失。";
  }
  function summary() {
    const selected=selectedColors(library);
    $("useOwnedColors").checked=library.active;
    $("yarnSummary").textContent=library.colors.length
      ? `已保存 ${library.colors.length} 色 · 本次勾選 ${selected.length} 色`+(library.active && selected.length<2 ? "。請至少勾選 2 色。" : "。")
      : "尚未新增線色。可用選色器或 HEX 色碼輸入。";
    $("yarnStorageNote").textContent=warning;$("yarnStorageNote").hidden=!warning;
    const chips=$("yarnChips");chips.replaceChildren();
    for(const color of library.colors.filter(c=>c.enabled)) {
      const chip=document.createElement("span");chip.style.background=color.hex;
      chip.title=(color.name || "未命名")+" "+color.hex.toUpperCase();chip.setAttribute("aria-label",chip.title);chips.append(chip);
    }
  }
  function changed(regenerate=true) {
    save();summary();render();onChange(regenerate && library.active);
  }
  function edit(index, hex) {
    hex=normalizeHex(hex);
    if(library.colors.some((color,i)=>i!==index && color.hex===hex))throw new Error("這個顏色已存在，請調整原有線色或選擇另一個顏色。");
    library.colors[index].hex=hex;error("");changed();
  }
  function render() {
    const root=$("yarnList");root.replaceChildren();
    const selected=selectedColors(library);
    $("yarnCount").textContent=`已保存 ${library.colors.length} / ${MAX_YARNS} 色 · 勾選 ${selected.length} 色`;
    $("applyYarns").disabled=selected.length<2;
    $("addYarn").disabled=library.colors.length>=MAX_YARNS;
    if(!library.colors.length) {
      const empty=document.createElement("p");empty.className="yarn-empty";empty.textContent="還沒有線色。從上方加入你手邊的第一個顏色。";root.append(empty);
    }
    library.colors.forEach((color,index)=>{
      const row=document.createElement("div");row.className="yarn-row";
      const enabled=document.createElement("input");enabled.type="checkbox";enabled.checked=color.enabled;enabled.setAttribute("aria-label",`納入第 ${index+1} 個線色`);
      enabled.addEventListener("change",()=>{color.enabled=enabled.checked;error("");changed();});
      const picker=document.createElement("input");picker.type="color";picker.value=color.hex;picker.setAttribute("aria-label",`第 ${index+1} 個線色選色器`);
      const hex=document.createElement("input");hex.type="text";hex.value=color.hex;hex.maxLength=7;hex.spellcheck=false;hex.className="yarn-hex";hex.setAttribute("aria-label",`第 ${index+1} 個線色 HEX`);
      for(const input of [picker,hex])input.addEventListener("change",()=>{try{edit(index,input.value);}catch(e){error(e.message);render();}});
      const name=document.createElement("input");name.type="text";name.value=color.name;name.maxLength=40;name.placeholder="名稱／線材色號";name.setAttribute("aria-label",`第 ${index+1} 個線色名稱`);
      name.addEventListener("change",()=>{color.name=name.value.trim();changed(false);});
      const remove=document.createElement("button");remove.type="button";remove.className="quiet yarn-remove";remove.textContent="×";remove.setAttribute("aria-label",`刪除第 ${index+1} 個線色`);
      remove.addEventListener("click",()=>{library.colors.splice(index,1);error("");changed();});
      row.append(enabled,picker,hex,name,remove);root.append(row);
    });
  }
  function open() {error("");render();$("yarnDialog").showModal();}
  $("newYarnColor").addEventListener("input",()=>{$("newYarnHex").value=$("newYarnColor").value;});
  $("newYarnHex").addEventListener("input",()=>{try{$("newYarnColor").value=normalizeHex($("newYarnHex").value);}catch{}});
  $("addYarnForm").addEventListener("submit",event=>{
    event.preventDefault();
    try {
      const hex=normalizeHex($("newYarnHex").value);
      if(library.colors.length>=MAX_YARNS)throw new Error("最多可保存 64 個線色。");
      if(library.colors.some(c=>c.hex===hex))throw new Error("這個顏色已存在，不需重複新增。");
      library.colors.push({hex,name:$("newYarnName").value.trim(),enabled:true});
      $("newYarnName").value="";$("newYarnHex").value=hex;error("");changed();
    }catch(e){error(e.message);}
  });
  for(const id of ["manageYarns","editUsedYarns"])$(id).addEventListener("click",open);
  for(const id of ["closeYarns","doneYarns"])$(id).addEventListener("click",()=>$("yarnDialog").close());
  $("applyYarns").addEventListener("click",()=>{
    if(selectedColors(library).length<2)return;
    library.active=true;save();summary();$("yarnDialog").close();onChange(true);
  });
  $("useOwnedColors").addEventListener("change",()=>{
    library.active=$("useOwnedColors").checked;save();summary();onChange(true);
    if(library.active && selectedColors(library).length<2)open();
  });
  summary();
  return {
    get active(){return library.active;},
    get colors(){return selectedColors(library);},
    get entries(){return library.colors.map(color=>({...color}));},
    name:hex=>library.colors.find(color=>color.hex===hex)?.name || "",
    open,
    deactivate(){library.active=false;save();summary();},
  };
}
