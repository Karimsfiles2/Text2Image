const $ = id => document.getElementById(id);
async function loadHistory(){
  const box=$("history"); box.innerHTML="Загрузка...";
  try { const rows=await (await fetch("/api/history")).json(); box.innerHTML="";
    if(!rows.length){box.textContent="Пока нет сохранённых генераций.";return}
    rows.forEach(r=>{const el=document.createElement("div");el.className="item";
      const img=document.createElement("img");img.src=r.image_url;img.alt=r.prompt;
      const p=document.createElement("p");p.textContent=r.prompt;
      const small=document.createElement("small");small.textContent=`${r.width}×${r.height} · ${r.elapsed_seconds} с`;
      el.append(img,p,small);box.append(el);});
  } catch(e){box.textContent="Не удалось загрузить историю."}
}
$("generate").onclick=async()=>{
  const prompt=$("prompt").value.trim(); if(prompt.length<3){$("status").textContent="Введите описание длиной не менее 3 символов.";return}
  const btn=$("generate");btn.disabled=true;$("status").textContent="Генерация выполняется. Это может занять несколько минут...";
  $("meta").textContent="Ожидание ответа модели…";
  const payload={prompt,width:+$("width").value,height:+$("height").value};
  try{
    const response=await fetch("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data=await response.json();if(!response.ok)throw new Error(data.detail||"Ошибка запроса");
    $("result").src=data.image_url+"?t="+Date.now();$("result").hidden=false;
    $("meta").textContent=`Провайдер: ${data.model} · Время: ${data.elapsed_seconds} с · ID: ${data.id}`;
    $("status").textContent="Изображение создано и сохранено.";await loadHistory();
  }catch(e){$("status").textContent=e.message;$("meta").textContent="Генерация не завершена."}
  finally{btn.disabled=false}
};
$("refresh").onclick=loadHistory;loadHistory();
