const $ = id=>document.getElementById(id);

export function yarnPicker(library, onChoose) {
  const dialog=$("yarnPickerDialog");
  const close=()=>dialog.close();
  $("closeYarnPicker").addEventListener("click",close);
  $("cancelYarnPicker").addEventListener("click",close);
  $("managePickerYarns").addEventListener("click",()=>{close();library.open();});
  function open(color, index, mode) {
    $("yarnPickerHeading").textContent=`替換線色 ${color.symbol}`;
    $("yarnPickerCurrent").style.background=color.hex;
    $("yarnPickerCurrentHex").textContent=color.hex.toUpperCase();
    $("yarnPickerHint").textContent=library.active
      ? "從本次勾選的線色選一色，替換此色塊並保持圖案位置。未勾選的顏色可至線色管理調整。"
      : mode==="remap"
        ? "選取已保存的線色後，依目前「重新計算配色」設定更新織圖；色塊位置可能改變。"
        : "選取已保存的線色，替換此色塊並保持圖案位置。";
    const choices=$("yarnPickerChoices"), entries=library.entries;
    choices.replaceChildren();
    $("yarnPickerEmpty").hidden=entries.length>0;
    for(const entry of entries) {
      const button=document.createElement("button");button.type="button";button.className="yarn-choice";
      const current=entry.hex===color.hex;
      button.disabled=library.active && !entry.enabled;
      button.classList.toggle("current",current);
      button.setAttribute("aria-label",`${entry.name || "未命名線色"} ${entry.hex.toUpperCase()}${current ? "（目前顏色）" : ""}${button.disabled ? "（未勾選）" : ""}`);
      const swatch=document.createElement("span");swatch.className="yarn-choice-color";swatch.style.background=entry.hex;
      const details=document.createElement("span");details.className="yarn-choice-details";
      const name=document.createElement("strong");name.textContent=entry.name || "未命名線色";name.title=name.textContent;
      const hex=document.createElement("code");hex.textContent=entry.hex.toUpperCase();
      const status=document.createElement("small");status.textContent=button.disabled ? "未勾選" : current ? "目前顏色" : "選用此色";
      details.append(name,hex,status);button.append(swatch,details);
      button.addEventListener("click",()=>{close();if(!current)onChoose(index,entry.hex);});
      choices.append(button);
    }
    dialog.showModal();
  }
  return {open,close};
}
