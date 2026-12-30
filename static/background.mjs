const $ = id => document.getElementById(id);

export function backgroundEditor(requestChart, apply) {
  let source = new Image(), config, file, marks = [], active = null, controller = null, revision = 0;
  const canvas = $("backgroundCanvas");
  const status = message => { $("backgroundEditorStatus").textContent = message; };
  const point = event => {
    const box = canvas.getBoundingClientRect();
    return [Math.max(0, Math.min(1, (event.clientX-box.left)/box.width)), Math.max(0, Math.min(1, (event.clientY-box.top)/box.height))];
  };
  const total = () => marks.reduce((sum, mark) => sum + mark.points.length, 0);
  function draw() {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(source,0,0,canvas.width,canvas.height);
    ctx.lineCap = ctx.lineJoin = "round";
    for (const mark of marks) {
      ctx.strokeStyle = ctx.fillStyle = mark.kind === "keep" ? "#16a465bf" : "#e34148bf";
      const radius = mark.radius * Math.min(canvas.width, canvas.height);
      ctx.lineWidth = radius*2;
      ctx.beginPath();
      mark.points.forEach(([x,y],i) => i ? ctx.lineTo(x*canvas.width,y*canvas.height) : ctx.moveTo(x*canvas.width,y*canvas.height));
      ctx.stroke();
      for (const [x,y] of [mark.points[0],mark.points.at(-1)]) {
        ctx.beginPath();ctx.arc(x*canvas.width,y*canvas.height,radius,0,Math.PI*2);ctx.fill();
      }
    }
    $("undoBackground").disabled = $("clearBackground").disabled = !marks.length;
  }
  function changed() {
    revision++;
    controller?.abort();
    $("previewBackground").disabled = false;
    status("標記已變更。點「預覽修正」查看效果，或直接套用生成織圖。");
    draw();
  }
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0 || active) return;
    if (marks.length >= 120 || total() >= 5000) { status("標記已達上限，請先復原部分筆畫或清除標記。"); return; }
    active = {kind:document.querySelector('[name="backgroundBrush"]:checked').value,
      radius:Number($("backgroundBrushSize").value)/200, points:[point(event)]};
    marks.push(active);canvas.setPointerCapture(event.pointerId);changed();
  });
  canvas.addEventListener("pointermove", event => {
    if (!active || active.points.length >= 300 || total() >= 5000) return;
    const p = point(event), previous = active.points.at(-1);
    if (Math.hypot(p[0]-previous[0],p[1]-previous[1]) < .003) return;
    active.points.push(p);draw();
  });
  for (const name of ["pointerup","pointercancel","lostpointercapture"]) canvas.addEventListener(name,()=>{active=null;});
  $("backgroundBrushSize").addEventListener("input",()=>{$("backgroundBrushSizeValue").textContent=$("backgroundBrushSize").value+"%";});
  $("undoBackground").addEventListener("click",()=>{marks.pop();changed();});
  $("clearBackground").addEventListener("click",()=>{marks=[];changed();});
  $("closeBackground").addEventListener("click",()=>$("backgroundDialog").close());
  $("backgroundDialog").addEventListener("close",()=>{controller?.abort();active=null;revision++;});
  $("previewBackground").addEventListener("click",async()=>{
    controller?.abort();controller=new AbortController();
    const current=revision, signal=controller.signal;
    $("previewBackground").disabled=true;status("正在依標記重新估計背景…");
    try {
      const data=await requestChart(file,{...config,background_marks:structuredClone(marks)},signal);
      if(current!==revision || signal.aborted)return;
      $("backgroundResult").src=data.cutout_image;
      status((data.background_removal.warning || "修正預覽已更新，請確認主體邊界。")+" 透明區域約 "+data.background_removal.removed_percent+"%。");
    } catch(error) { if(error.name!=="AbortError" && current===revision)status(error.message || "預覽失敗，請重試。"); }
    finally { if(current===revision)$("previewBackground").disabled=false; }
  });
  $("applyBackground").addEventListener("click",()=>{
    const result=structuredClone(marks);$("backgroundDialog").close();apply(result);
  });
  return async (data, currentFile, currentOptions) => {
    controller?.abort();revision++;
    const current=revision;
    config=structuredClone(currentOptions);file=currentFile;marks=structuredClone(config.background_marks);active=null;
    source=new Image();source.src=data.source_image;
    await source.decode();
    if(current!==revision)return;
    const scale=Math.min(1,480/source.width,360/source.height);
    canvas.width=Math.max(1,Math.round(source.width*scale));canvas.height=Math.max(1,Math.round(source.height*scale));
    $("backgroundResult").src=data.cutout_image;
    $("previewBackground").disabled=false;
    status(data.background_removal?.warning || "少量標記即可提供線索；誤刪的部位畫綠色，多餘背景畫紅色。關閉視窗會放棄尚未套用的標記。");
    $("backgroundDialog").showModal();draw();
  };
}
