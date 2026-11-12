"use strict";
const $=id=>document.getElementById(id);
const state={meta:null,data:null,busy:false,tab:"analysis",submitted:""};
const fmt=(v,n=3)=>v==null||!Number.isFinite(Number(v))?"—":Number(v).toLocaleString("ko-KR",{minimumFractionDigits:n,maximumFractionDigits:n});
const pct=(v,n=2,signed=false)=>v==null?"—":`${signed&&v>0?"+":""}${fmt(v*100,n)}%`;
const pair=w=>`[${w[0]}, ${w[1]}]`;
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const shortDate=d=>String(d).slice(5).replace("-",".");
const finite=v=>v!==null&&v!==""&&Number.isFinite(Number(v));

function getInt(id){const raw=$(id).value.trim();if(!/^-?\d+$/.test(raw))throw Error("거래일과 검증 설정에는 정수를 입력하세요.");return Number(raw);}
function candidates(){
  const lines=$("candidates").value.trim().split(/[\n;]+/).filter(s=>s.trim());
  if(!lines.length)throw Error("비교 후보를 입력하세요.");
  return lines.map(line=>{const p=line.replace(/[\[\]()]/g,"").trim().split(/[:,]/).map(x=>x.trim());if(p.length!==2||p.some(x=>!/^[-]?\d+$/.test(x)))throw Error("후보는 한 줄에 시작,끝 형식으로 입력하세요. 예: -80,-21");return p.map(Number);});
}
function readForm(){return {stock:$("stock").value,market:$("market").value,reference_date:$("reference-date").value,
  estimation_window:[getInt("est-start"),getInt("est-end")],event_window:[getInt("event-start"),getInt("event-end")],
  candidates:candidates(),selection:$("use-cv").checked?"cv":"manual",n_folds:getInt("folds"),
  validation_size:getInt("validation-size"),validation_end:getInt("validation-end"),reference_kind:$("actual-event").checked?"event":"practice"};}
function applyDefaults(){
  const d=state.meta.defaults;
  $("stock").value=d.stock;$("market").value=d.market;$("reference-date").value=d.reference_date;
  $("est-start").value=d.estimation_window[0];$("est-end").value=d.estimation_window[1];
  $("event-start").value=d.event_window[0];$("event-end").value=d.event_window[1];
  $("candidates").value=d.candidates.map(v=>v.join(",")).join("\n");
  $("use-cv").checked=false;$("actual-event").checked=false;$("folds").value=d.n_folds;
  $("validation-size").value=d.validation_size;$("validation-end").value=d.validation_end;updateInputs();
}
function updateInputs(){
  const n=Number($("est-end").value)-Number($("est-start").value)+1;
  const m=Number($("event-end").value)-Number($("event-start").value)+1;
  $("est-count").textContent=n>0?`${n}거래일`:"구간 확인";$("event-count").textContent=m>0?`${m}거래일`:"구간 확인";
  const auto=$("use-cv").checked;$("est-start").disabled=auto;$("est-end").disabled=auto;
  $("est-start").closest("fieldset").classList.toggle("disabled",auto);
}
function markDirty(){updateInputs();if(!state.data)return;let same=false;try{same=JSON.stringify(readForm())===state.submitted;}catch{}$("dirty-note").hidden=same;}
function toast(message){$("toast").textContent=message;$("toast").hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$("toast").hidden=true,2800);}

async function runAnalysis(event){
  if(event)event.preventDefault();if(state.busy)return;
  $("error-message").hidden=true;let payload;
  try{payload=readForm();if(!payload.reference_date)throw Error("기준일을 입력하세요.");}
  catch(e){$("error-message").textContent=e.message;$("error-message").hidden=false;return false;}
  state.busy=true;$("run-button").disabled=true;$("run-button").classList.add("loading");$("run-label").textContent="계산 중";
  $("results").setAttribute("aria-busy","true");$("run-status").textContent="회귀와 검증을 계산하고 있습니다";
  try{
    const response=await fetch("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data=await response.json();if(!response.ok)throw Error(data.error||"계산에 실패했습니다.");
    state.data=data;
    let unchanged=false;try{unchanged=JSON.stringify(readForm())===JSON.stringify(payload);}catch{}
    if(payload.selection==="cv"&&unchanged){$("est-start").value=data.settings.estimation_window[0];$("est-end").value=data.settings.estimation_window[1];payload.estimation_window=data.settings.estimation_window;updateInputs();}
    state.submitted=JSON.stringify(payload);renderResults();markDirty();return true;
  }catch(e){$("error-message").textContent=e.message;$("error-message").hidden=false;$("run-status").textContent="입력과 데이터 범위를 확인하세요";return false;}
  finally{state.busy=false;$("run-button").disabled=false;$("run-button").classList.remove("loading");$("run-label").textContent="분석 실행";$("results").setAttribute("aria-busy","false");}
}

function makeTable(id,columns,rows,rowClass){
  const root=$(id);root.replaceChildren();
  if(!rows.length){const p=document.createElement("p");p.className="info-note";p.textContent="표시할 관측치가 없습니다.";root.append(p);return;}
  const table=document.createElement("table"),head=document.createElement("thead"),hr=document.createElement("tr");
  columns.forEach(c=>{const th=document.createElement("th");th.scope="col";th.textContent=c.label;hr.append(th);});head.append(hr);table.append(head);
  const body=document.createElement("tbody");
  rows.forEach(row=>{const tr=document.createElement("tr");if(rowClass)tr.className=rowClass(row);
    columns.forEach(c=>{const td=document.createElement("td");if(c.render)c.render(td,row);else td.textContent=c.format?c.format(row[c.key],row):(row[c.key]??"—");if(c.color&&finite(row[c.key]))td.classList.add(row[c.key]>=0?"value-positive":"value-negative");if(row.reason)td.title=row.reason;tr.append(td);});body.append(tr);});
  table.append(body);root.append(table);
}

function applyButton(w,disabled=false){const b=document.createElement("button");b.type="button";b.className="small-button";b.textContent=disabled?"사용 중":"적용";b.disabled=disabled;b.dataset.applyWindow=JSON.stringify(w);return b;}
function renderResults(){
  const d=state.data,s=d.summary,c=d.settings;
  $("context-stock").textContent=s.stock;$("context-date").textContent=s.reference_date.replaceAll("-",".");$("context-market").textContent=s.market;
  $("kind-badge").textContent=c.reference_kind==="practice"?"연습 기준일":"사건 기준일";$("kind-badge").classList.toggle("actual",c.reference_kind!=="practice");
  $("practice-note").textContent=c.reference_kind==="practice"?"실제 공시 사례가 없는 연습 결과입니다. 가격 보정 기준은 확인 전입니다.":"입력한 반응 기준일을 사용했습니다. 공개시점·동시 정보·가격 보정 기준은 별도 확인이 필요합니다.";
  $("run-status").textContent=`계산 완료 · ${(d.elapsed_ms/1000).toFixed(2)}초`;
  $("car-window").textContent=`CAR ${pair(c.event_window)}`;$("metric-car").textContent=pct(s.CAR,2,true);$("metric-car").className="metric-value "+(s.CAR>=0?"positive":"negative");
  $("metric-beta").textContent=fmt(s.beta,3);$("metric-alpha").textContent=pct(s.alpha,3,true);$("metric-r2").textContent=pct(s.r_squared,1);
  const beta=d.coefficients.find(x=>x.parameter==="beta");$("beta-ci").textContent=`HC3 95% 구간 ${fmt(beta.ci95_hc3_low,3)} ~ ${fmt(beta.ci95_hc3_high,3)}`;
  $("training-foot").textContent=`학습 관측치 ${s.n_train}개 · 선택한 추정 구간`;
  $("formula-alpha").textContent=s.alpha.toFixed(5);$("formula-beta").textContent=s.beta.toFixed(3);
  $("detail-window").textContent=`${pair(c.estimation_window)} · ${s.n_train}일`;
  $("detail-dates").textContent=`${s.training_first_date.slice(2)} ~ ${s.training_last_date.slice(2)}`;
  $("detail-residual").textContent=pct(s.residual_std,3);$("detail-selection").textContent=c.selection==="cv"?"과거 검증 RMSE":"직접 지정";
  $("dw-value").textContent=`Durbin–Watson ${fmt(s.durbin_watson,3)}`;$("training-rows").textContent=`총 ${s.n_train}개 관측치`;
  const returnsColumns=[{key:"date",label:"날짜"},{key:"event_day",label:"거래일",format:v=>v>0?`+${v}`:v},
    {key:"stock_return",label:"실제 수익률",format:v=>pct(v,3,true)}, {key:"market_return",label:"시장 수익률",format:v=>pct(v,3,true)},
    {key:"expected_return",label:"모형 예상",format:v=>pct(v,3,true)}, {key:"AR",label:"AR",format:v=>pct(v,3,true),color:true}, {key:"CAR",label:"누적 CAR",format:v=>pct(v,3,true),color:true}];
  makeTable("event-table",returnsColumns,d.event);
  makeTable("coefficient-table",[{key:"parameter",label:"계수",format:v=>v==="alpha"?"α · 일별 %":"β · 기울기"},
    {key:"estimate",label:"추정값",format:(v,r)=>r.parameter==="alpha"?pct(v,4,true):fmt(v,4)},
    {key:"se_ols",label:"OLS 표준오차",format:(v,r)=>r.parameter==="alpha"?pct(v,4):fmt(v,4)},
    {key:"se_hc3",label:"HC3 표준오차",format:(v,r)=>r.parameter==="alpha"?pct(v,4):fmt(v,4)},
    {key:"ci95_hc3_low",label:"HC3 구간 하한",format:(v,r)=>r.parameter==="alpha"?pct(v,4,true):fmt(v,4)},
    {key:"ci95_hc3_high",label:"HC3 구간 상한",format:(v,r)=>r.parameter==="alpha"?pct(v,4,true):fmt(v,4)}],d.coefficients);
  makeTable("training-table",[{key:"date",label:"날짜"},{key:"stock_return",label:"종목 수익률",format:v=>pct(v,3,true)},
    {key:"market_return",label:"시장 수익률",format:v=>pct(v,3,true)},{key:"expected_return",label:"예상 수익률",format:v=>pct(v,3,true)},
    {key:"residual",label:"잔차",format:v=>pct(v,3,true)}],d.training.slice(0,30));
  makeTable("fold-table",[{key:"model",label:"모형",format:v=>v==="market_model"?"시장모형":"시장 차감"},
    {key:"est_start",label:"추정 구간",format:(v,r)=>v==null?"—":pair([v,r.est_end])},{key:"fold",label:"검증 구간"},
    {key:"train_last_date",label:"학습 종료"},{key:"validation_first_date",label:"검증 시작"},{key:"validation_last_date",label:"검증 종료"},
    {key:"rmse",label:"RMSE (%p)",format:v=>fmt(v*100,3)}],d.validation_folds);
  renderComparison();renderCharts();$("download-csv").disabled=false;$("download-json").disabled=false;
}

function renderComparison(){
  const d=state.data,c=d.settings;
  const completed=d.validation.filter(x=>x.status==="ok");
  $("comparison-notice").classList.toggle("error",Boolean(d.cv_error));
  $("comparison-notice").textContent=d.cv_error?`기간 비교를 계산하지 못했습니다: ${d.cv_error} 현재 CAR는 직접 지정한 구간의 결과입니다.`:
    `기준일 이전 ${c.n_folds}개 검증 구간 · 구간당 ${c.validation_size}거래일 · 검증 종료 t=${c.validation_end}. 각 검증일의 실제 시장 수익률을 입력해 비교합니다.`;
  const current=r=>r.model==="market_model"&&r.est_start===c.estimation_window[0]&&r.est_end===c.estimation_window[1];
  makeTable("validation-table",[{key:"model",label:"모형",format:v=>v==="market_model"?"시장모형":"시장 차감"},
    {key:"est_start",label:"추정 구간",format:(v,r)=>v==null?"고정 α=0, β=1":pair([v,r.est_end])},
    {key:"n_validation",label:"검증 관측치",format:(v,r)=>r.status==="ok"?`${v}개`:"자료 부족"},
    {key:"cv_rmse",label:"RMSE (%p)",format:v=>v==null?"—":fmt(v*100,3)},
    {key:"cv_mae",label:"MAE (%p)",format:v=>v==null?"—":fmt(v*100,3)},
    {key:"beta_sd_across_folds",label:"β 표준편차",format:v=>fmt(v,3)},
    {key:"mean_train_r2",label:"평균 학습 R²",format:v=>pct(v,1)},
    {label:"선택",render:(td,r)=>{if(r.model==="market_model"&&r.status==="ok")td.append(applyButton([r.est_start,r.est_end],current(r)));else td.textContent="—";}}
  ],d.validation,r=>current(r)?"selected-row":"");
  const suggestion=$("suggestion");suggestion.replaceChildren();
  const span=document.createElement("span");span.textContent=d.recommendation?`RMSE 기준 제안 ${pair(d.recommendation)}`:"비교 가능한 후보가 없습니다";suggestion.append(span);
  if(d.recommendation)suggestion.append(applyButton(d.recommendation,d.recommendation.every((v,i)=>v===c.estimation_window[i])));
  renderSensitivity();
}

function renderSensitivity(){
  const rows=state.data.sensitivity,root=$("sensitivity-table");root.replaceChildren();
  const ests=[...new Set(rows.map(r=>`${r.estimation_start},${r.estimation_end}`))];
  const evs=[...new Set(rows.map(r=>`${r.event_start},${r.event_end}`))];
  const max=Math.max(...rows.filter(r=>finite(r.CAR)).map(r=>Math.abs(r.CAR)),.001);
  const table=document.createElement("table"),thead=document.createElement("thead"),hr=document.createElement("tr");
  const first=document.createElement("th");first.textContent="추정 구간 / 반응 구간";hr.append(first);
  evs.forEach(k=>{const th=document.createElement("th");th.textContent=pair(k.split(",").map(Number));hr.append(th);});thead.append(hr);table.append(thead);
  const body=document.createElement("tbody");ests.forEach(est=>{const tr=document.createElement("tr"),label=document.createElement("td");label.textContent=pair(est.split(",").map(Number));tr.append(label);
    evs.forEach(ev=>{const r=rows.find(x=>`${x.estimation_start},${x.estimation_end}`===est&&`${x.event_start},${x.event_end}`===ev);const td=document.createElement("td");
      if(r&&r.status==="ok"&&finite(r.CAR)){td.textContent=pct(r.CAR,3,true);const a=.035+.12*Math.abs(r.CAR)/max;td.style.background=r.CAR>=0?`rgba(8,126,131,${a})`:`rgba(189,96,88,${a})`;td.className=r.CAR>=0?"value-positive":"value-negative";}else{td.textContent="—";td.title=r?.reason||"계산 불가";}tr.append(td);});body.append(tr);});table.append(body);root.append(table);
}

function svgBase(root,width,height,body,label){root.innerHTML=`<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}">${body}</svg>`;}
function lineChart(id,rows,{key,label,zero=false,numeric=false}={}){
  const root=$(id);if(!root.clientWidth)return;
  const valid=rows.filter(r=>finite(r[key]));if(!valid.length){root.innerHTML='<div class="empty-chart">표시할 관측치가 없습니다</div>';return;}
  const w=Math.max(root.clientWidth,320),h=root.clientHeight||275,m={l:55,r:20,t:23,b:37};
  const values=valid.map(r=>Number(r[key])*100),xs=valid.map((r,i)=>numeric?Number(r.event_day):i);
  let ymin=Math.min(...values),ymax=Math.max(...values);if(zero){ymin=Math.min(ymin,0);ymax=Math.max(ymax,0);}const pad=Math.max((ymax-ymin)*.15,.04);ymin-=pad;ymax+=pad;
  const xmin=Math.min(...xs),xmax=Math.max(...xs),x=v=>m.l+(v-xmin)/(xmax-xmin||1)*(w-m.l-m.r),y=v=>h-m.b-(v-ymin)/(ymax-ymin)*(h-m.t-m.b);
  let svg="";for(let i=0;i<5;i++){const v=ymin+(ymax-ymin)*i/4;svg+=`<line class="gridline" x1="${m.l}" y1="${y(v)}" x2="${w-m.r}" y2="${y(v)}"/><text class="axis-text" x="${m.l-10}" y="${y(v)+3}" text-anchor="end">${fmt(v,Math.abs(ymax-ymin)<.5?2:1)}</text>`;}
  if(ymin<0&&ymax>0)svg+=`<line class="zero-line" x1="${m.l}" y1="${y(0)}" x2="${w-m.r}" y2="${y(0)}"/>`;
  const count=Math.min(valid.length,Math.max(3,Math.floor(w/115)));const indices=[...new Set(Array.from({length:count},(_,i)=>Math.round(i*(valid.length-1)/(count-1||1))))];
  indices.forEach(i=>{const value=numeric?(xs[i]>0?`+${xs[i]}`:xs[i]):shortDate(valid[i].date);svg+=`<text class="axis-text" x="${x(xs[i])}" y="${h-10}" text-anchor="middle">${esc(value)}</text>`;});
  const path=valid.map((r,i)=>`${i?"L":"M"}${x(xs[i])},${y(values[i])}`).join(" ");
  if(zero){const base=y(Math.max(ymin,Math.min(ymax,0)));svg+=`<path d="${path} L${x(xs.at(-1))},${base} L${x(xs[0])},${base} Z" fill="#087e83" opacity=".055"/>`;}
  svg+=`<path class="data-line" d="${path}"/>`;
  valid.forEach((r,i)=>{const tip=`${r.date||""}${numeric?` · t=${r.event_day}`:""}\n${label}: ${fmt(values[i],3)}%`;svg+=`<circle cx="${x(xs[i])}" cy="${y(values[i])}" r="${valid.length<=30?4:5}" fill="${valid.length<=30?"#087e83":"transparent"}" data-tip="${esc(tip)}"/>`;});
  svg+=`<text class="axis-text" x="${m.l}" y="12">${esc(label)} (%)</text>`;svgBase(root,w,h,svg,label);
}
function rollingChart(){
  const root=$("rolling-chart"),rows=state.data.rolling;if(!root.clientWidth)return;
  // Reuse the line renderer's percentage scaling, then label the coefficient unit.
  const converted=rows.map(r=>({...r,scaled_beta:r.beta/100}));
  lineChart("rolling-chart",converted,{key:"scaled_beta",label:"β",zero:false});
  const svg=root.querySelector("svg");if(svg){svg.setAttribute("aria-label","기준일 이전 롤링 베타");const labels=svg.querySelectorAll("text");if(labels.length)labels[labels.length-1].textContent="β · 60거래일 이동 추정";root.querySelectorAll("[data-tip]").forEach((el,i)=>el.dataset.tip=`${rows[i].date}\nβ: ${fmt(rows[i].beta,4)}`);}
}
function scatterChart(){
  const root=$("scatter-chart");if(!root.clientWidth)return;const rows=state.data.training;
  const w=Math.max(root.clientWidth,320),h=root.clientHeight||275,m={l:50,r:20,t:20,b:51};
  const xx=rows.map(r=>r.market_return*100),yy=rows.map(r=>r.stock_return*100);
  let x0=Math.min(...xx),x1=Math.max(...xx),y0=Math.min(...yy),y1=Math.max(...yy);const xp=(x1-x0)*.12||1,yp=(y1-y0)*.12||1;x0-=xp;x1+=xp;y0-=yp;y1+=yp;
  const x=v=>m.l+(v-x0)/(x1-x0)*(w-m.l-m.r),y=v=>h-m.b-(v-y0)/(y1-y0)*(h-m.b-m.t);
  let body="";for(let i=0;i<5;i++){let vx=x0+(x1-x0)*i/4,vy=y0+(y1-y0)*i/4;body+=`<line class="gridline" x1="${m.l}" x2="${w-m.r}" y1="${y(vy)}" y2="${y(vy)}"/><text class="axis-text" x="${m.l-9}" y="${y(vy)+3}" text-anchor="end">${fmt(vy,1)}</text><text class="axis-text" x="${x(vx)}" y="${h-29}" text-anchor="middle">${fmt(vx,1)}</text>`;}
  rows.forEach((r,i)=>{body+=`<circle cx="${x(xx[i])}" cy="${y(yy[i])}" r="3" fill="#087e83" opacity=".46" data-tip="${esc(`${r.date}\n시장 ${pct(r.market_return,3,true)}\n종목 ${pct(r.stock_return,3,true)}`)}"/>`;});
  const s=state.data.summary;const fit=v=>s.alpha*100+s.beta*v;
  body+=`<line class="scatter-line" x1="${x(x0)}" y1="${y(fit(x0))}" x2="${x(x1)}" y2="${y(fit(x1))}"/><text class="axis-text" x="${m.l}" y="11">종목 수익률 (%)</text><text class="axis-text" x="${w-m.r}" y="${h-12}" text-anchor="end">시장 (%)</text>`;
  svgBase(root,w,h,body,"시장 수익률과 종목 수익률의 회귀선");
}
function cvChart(){
  const root=$("cv-chart");if(!root.clientWidth)return;const rows=state.data.validation.filter(r=>r.status==="ok"&&finite(r.cv_rmse));
  if(!rows.length){root.innerHTML='<div class="empty-chart">비교 가능한 과거 구간이 없습니다</div>';return;}
  const w=Math.max(root.clientWidth,320),h=Math.max(235,rows.length*38+35),left=103,right=60,top=12;root.style.height=h+"px";
  const max=Math.max(...rows.map(r=>r.cv_rmse*100))*1.15;let b="";
  rows.forEach((r,i)=>{const y=top+i*37,value=r.cv_rmse*100,bar=(w-left-right)*value/(max||1),active=state.data.recommendation&&r.est_start===state.data.recommendation[0]&&r.est_end===state.data.recommendation[1];
    const name=r.model==="market_adjusted"?"시장 차감":`${r.length}일 · ${r.gap}일 간격`;
    b+=`<text class="axis-text" x="${left-10}" y="${y+15}" text-anchor="end">${esc(name)}</text><rect x="${left}" y="${y}" width="${w-left-right}" height="22" rx="4" fill="#f4f7f8"/><rect x="${left}" y="${y}" width="${bar}" height="22" rx="4" fill="${active?"#087e83":r.model==="market_adjusted"?"#c8d2db":"#b9dad7"}" data-tip="${esc(`${name}\nRMSE: ${fmt(value,4)}%p\nMAE: ${fmt(r.cv_mae*100,4)}%p`)}"/><text class="axis-text" x="${left+bar+8}" y="${y+15}">${fmt(value,3)}</text>`;});
  svgBase(root,w,h,b,"후보별 과거 검증 RMSE 비교");
}
function renderCharts(){
  if(!state.data)return;
  lineChart("car-chart",state.data.event,{key:"CAR",label:"누적 CAR",zero:true,numeric:true});
  scatterChart();lineChart("residual-chart",state.data.training,{key:"residual",label:"잔차",zero:true});rollingChart();cvChart();
}
function setTab(name){
  state.tab=name;document.querySelectorAll("[data-tab]").forEach(b=>{const selected=b.dataset.tab===name;b.setAttribute("aria-selected",String(selected));b.tabIndex=selected?0:-1;});
  ["analysis","comparison","diagnostics","data"].forEach(k=>$("panel-"+k).hidden=k!==name);
  $("chart-tooltip").hidden=true;renderCharts();
}
function download(name,content,type){const blob=new Blob([content],{type}),a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
function downloadCSV(){
  if(!state.data)return;const kind=$("download-kind").value,rows=state.data[kind];if(!rows||!rows.length){toast("내려받을 관측치가 없습니다.");return;}
  const columns=[...new Set(rows.flatMap(r=>Object.keys(r)))],quote=v=>`"${String(v??"").replaceAll('"','""')}"`;
  const text="\ufeff"+[columns.map(quote).join(","),...rows.map(r=>columns.map(c=>quote(r[c])).join(","))].join("\r\n");
  download(`CAR_${state.data.summary.stock}_${state.data.summary.reference_date}_${kind}.csv`,text,"text/csv;charset=utf-8");toast("최근 실행 결과를 CSV로 저장했습니다.");
}
document.addEventListener("pointerover",e=>{const node=e.target.closest?.("[data-tip]");if(node){$("chart-tooltip").textContent=node.dataset.tip;$("chart-tooltip").hidden=false;}});
document.addEventListener("pointermove",e=>{if($("chart-tooltip").hidden)return;const t=$("chart-tooltip");t.style.left=Math.max(10,Math.min(e.clientX+14,innerWidth-t.offsetWidth-12))+"px";t.style.top=Math.max(10,Math.min(e.clientY+12,innerHeight-t.offsetHeight-12))+"px";});
document.addEventListener("pointerout",e=>{if(e.target.closest?.("[data-tip]"))$("chart-tooltip").hidden=true;});
document.addEventListener("click",async e=>{const b=e.target.closest("[data-apply-window]");if(!b||state.busy)return;const w=JSON.parse(b.dataset.applyWindow);$("est-start").value=w[0];$("est-end").value=w[1];$("use-cv").checked=false;markDirty();if(await runAnalysis())toast(`${pair(w)} 추정 구간을 적용했습니다.`);});
$("analysis-form").addEventListener("submit",runAnalysis);$("analysis-form").addEventListener("input",markDirty);$("analysis-form").addEventListener("change",markDirty);
$("preset").addEventListener("click",()=>{$("candidates").value=state.meta.defaults.candidates.map(v=>v.join(",")).join("\n");markDirty();});
$("reset-button").addEventListener("click",()=>{applyDefaults();markDirty();toast("설정을 초기화했습니다. 분석을 실행해 갱신하세요.");});
document.querySelectorAll("[data-tab]").forEach(b=>{b.addEventListener("click",()=>setTab(b.dataset.tab));b.addEventListener("keydown",e=>{if(!["ArrowLeft","ArrowRight"].includes(e.key))return;e.preventDefault();const names=["analysis","comparison","diagnostics","data"],i=names.indexOf(state.tab),next=names[(i+(e.key==="ArrowRight"?1:3))%4];setTab(next);$("tab-"+next).focus();});});
$("download-csv").addEventListener("click",downloadCSV);$("download-json").addEventListener("click",()=>{if(state.data)download("CAR_분석설정.json",JSON.stringify({settings:state.data.settings,summary:state.data.summary},null,2),"application/json;charset=utf-8");});
let resizeTimer;addEventListener("resize",()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(renderCharts,150);});

async function initialize(){
  try{const response=await fetch("/api/meta");if(!response.ok)throw Error("데이터 목록을 불러오지 못했습니다.");state.meta=await response.json();
    for(const [id,values] of [["stock",state.meta.stocks],["market",state.meta.markets]])values.forEach(v=>{const o=document.createElement("option");o.value=v;o.textContent=v;$(id).append(o);});
    $("reference-date").min=state.meta.first_date;$("reference-date").max=state.meta.last_date;
    $("source-count").textContent=`${state.meta.stocks.length}개 종목 · ${state.meta.n_dates.toLocaleString()}개 날짜`;
    $("source-range").textContent=`${state.meta.first_date} ~ ${state.meta.last_date}`;
    applyDefaults();if(matchMedia("(max-width:760px)").matches)$("settings-details").open=false;await runAnalysis();
  }catch(e){$("error-message").textContent=e.message;$("error-message").hidden=false;$("run-status").textContent="서버와 데이터 경로를 확인하세요";$("results").setAttribute("aria-busy","false");}
}
initialize();
