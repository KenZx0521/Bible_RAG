"""Build a private, self-contained offline reviewer. No server, telemetry or external assets."""
import json
from blind import HERE, OUT, csvrows, history, read, sha, truth, Verses


def make():
    notes = {}
    for name in ("A","B","decision","pilot","kin","main_a","main_b","other_a","other_b"):
        for line in (HERE / f"review_{name}.tsv").read_text().splitlines():
            key, grade, text = line.split(maxsplit=2)
            notes.setdefault(key,[]).append(f"{name} · {grade}　{text}")
    answers={}
    for name in ("archive","v3","cards","graphs","components","pilot"):
        if name=="archive":
            data=history()
        else:
            path="extended.json" if name in ("components","pilot") else "answers.json"
            data=read(OUT/name/path)
        for row in data:
            code=sha(row["qid"]+"\0"+row["answer"])[:12]
            answers[code]=row["answer"]
    refs=Verses()
    original=truth()
    groups={}
    for r in csvrows(HERE/"scores.csv"):
        k=r["qid"]
        key=r["id"]
        assert sha(answers[key])==r["answer_sha256"]
        section=r["run"]+r["round"]
        item=groups.setdefault(section,{}).setdefault(k,dict(q=original[k][0],ref=original[k][1],arms={}))
        item["arms"][r["arm"]] = [key,r["right"],r["cite"],r["steps"],r["initial"],r["supplement"],
                                 r["method"],r["truncated"],r["original"],r["cluster"]]
    records={k:[s,notes[k],refs.find(s)] for k,s in answers.items()}
    raw=json.dumps([groups,records],ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    (OUT/"review.html").write_text(PAGE.replace("/*INPUT*/",raw))


PAGE="""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>GraphRAG 補測 · 逐題審查</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#192f3a;font:16px/1.65 system-ui,sans-serif;background:#f6f6f1}
header{background:#193842;color:white;padding:22px 5%}h1{margin:0;font-size:1.55rem}header small{color:#bfdbdc}
main{max-width:1380px;width:92%;margin:22px auto}nav,section,.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
nav{margin-bottom:18px}select,input,button{font:inherit;background:white;border:1px solid #b9c7c7;padding:6px;border-radius:5px;color:#17383c;max-width:100%}
button{cursor:pointer;min-width:42px}button:hover{background:#c6e9dc}#counts{padding:12px 0;color:#215061;font-weight:700}
section{align-items:stretch}article{flex:1 1 390px;min-width:0;background:white;border:1px solid #dce0d8;padding:18px;border-radius:8px}
summary{cursor:pointer;color:#346371}details{margin:10px 0}h2{font-size:1.18em;margin:8px 0}
p{white-space:pre-wrap;overflow-wrap:anywhere}.good{color:#076154}.bad{color:#ad3c25}
aside{font-size:.92rem;color:#445a65}hr{border:0;border-top:1px solid #dce0d8}#question{font-size:1.15rem;font-weight:650}
strong{background:#e3efeb;padding:4px 9px;border-radius:3px}label{color:#3b535b;font-size:.9rem}select{display:block}
#proof{padding-bottom:2px}article details{border-top:1px solid #eee;padding-top:8px}
</style>
<header><h1>GraphRAG 補測　逐題審查</h1><small>2026.12.19　／　RCUV　／　本機完整回答與 AI 判讀，請保留於研究環境</small></header>
<main><nav>
<label>實驗<select id="run"></select></label><label>對照<select id="left"></select></label>
<label>比較<select id="right"></select></label>
<label>篩選<select id="filter"><option value="all">全部</option><option value="change">正誤改變</option>
<option value="gain">由錯轉對</option><option value="loss">由對轉錯</option><option value="miss">召回提高仍錯</option>
<option value="cite">至少一側錯引</option><option value="length">讀題達上限</option></select></label>
<label>題號或文字<br><input id="search" type="search" size="16"></label></nav>
<div id="counts" aria-live="polite"></div><div class="row"><button id="prev" aria-label="上一題">←</button>
<select id="choice" aria-label="選擇題目"></select><button id="next" aria-label="下一題">→</button></div>
<p id="question"></p><details id="proof"><summary>參考答案</summary><p id="ref"></p></details><section id="pair"></section>
<aside><p>引文 S 表示各節可支持所引的局部事實，E 表示至少一處有誤，N 表示缺少可定位的經節。列出的經文由程式擷取，可能漏掉簡寫。配對數只計兩側都有資料的題。兩側回答相同時共用判讀。</p></aside></main>
<script>
const [groups,answers]=/*INPUT*/;
const el=id=>document.getElementById(id), val=id=>el(id).value;
const modes={v31:['主比較 · 154 題','N','D1'],pilot1:['新題 · 34 題','N','D1'],cards1:['卡片與表達','relations','conclusion'],graphs1:['人物圖','stored','extended'],archive1:['舊回答盲評 · 第 1 輪','linked','checked'],archive2:['舊回答盲評 · 第 2 輪','linked','checked'],components1:['融合與 BM25','Z1','D1']};
const labels={N:'無走圖',L0:'題中名稱擴展',D1:'兩輪與替換',Z1:'無融合有替換',Z0:'無融合無替換',D0:'融合無替換',core:'五段核心',bm25:'BM25 參與重排',plain:'初始來源',linked:'最終卡片',event:'完整流程',checked:'核對後接手',quotes:'情節經文',full:'情節結論',steps:'情節關係',evidence:'前版卡片',sources:'初始來源',verses:'補經文',relations:'加入關係',conclusion:'附上推導',direct:'程式表達',verbalize:'模型表達',stored:'原圖',revised:'修訂圖',extended:'擴充圖'};
function options(id,rows){el(id).replaceChildren(...rows.map(([k,title])=>new Option(title,k)))}
function add(parent,tag,text,cls=''){const n=document.createElement(tag);n.className=cls;n.textContent=text;parent.append(n);return n}
function detail(parent,label,text){if(!text)return;let n=add(parent,'details','');add(n,'summary',label);add(n,'p',text)}
function display(){
 const k=val('choice'),x=groups[val('run')][k];el('pair').replaceChildren();el('proof').hidden=!x;
 el('question').textContent=x?x.q:'沒有符合的題目';el('ref').textContent=x?x.ref:'';if(!x)return;
 for(const arm of [val('left'),val('right')]){
  const [id,ok,cite,step,init,extra,method,trunc,old,cluster]=x.arms[arm];
  const [answer,notes,verses]=answers[id];const out=add(el('pair'),'article','');
  add(out,'strong',arm+' · '+labels[arm]);add(out,'h2',(ok==='1'?'整題正確':'整題錯誤')+'　引文 '+cite+(step?'　步驟 '+(step*100).toFixed(1)+'%':''),ok==='1'?'good':'bad');
  add(out,'aside',[method,trunc?'達上限 '+trunc:'',old?'原判 '+old:'',id,'群 '+cluster].filter(Boolean).join('　'));
  add(out,'p',answer||'未完成');add(out,'hr','');add(out,'p',notes.join('\\n'));
  detail(out,'節引原文',Object.entries(verses).map(i=>i.join('　')).join('\\n'));
  detail(out,'初始來源順序',init.split('|').join(' → '));detail(out,'卡片與核對經節',extra.split('|').join('、'));
 }
}
function update(){
 const x=groups[val('run')],p=val('left'),q=val('right'),subset=[];let a=0,b=0,gain=0,loss=0;
 for(const k of Object.keys(x).sort()){
  const l=x[k].arms[p],r=x[k].arms[q];if(!l||!r)continue;
  if(!(k+x[k].q).toLowerCase().includes(val('search').trim().toLowerCase()))continue;
  const d=r[1]-l[1];
  if(!({all:true,change:d!==0,gain:d>0,loss:d<0,miss:+r[3]>+l[3]&&r[1]==='0',cite:l[2]==='E'||r[2]==='E',length:l[7]||r[7]})[val('filter')])continue;
  a+=+l[1];b+=+r[1];gain+=d>0;loss+=d<0;subset.push([k,k+'　'+l[1]+' → '+r[1]]);
 }
 options('choice',subset);el('counts').textContent='目前 '+subset.length+' 題　／　答對 '+a+' → '+b+'　／　進步 '+gain+' 題　退步 '+loss+' 題';display();
}
function reset(){
 const id=val('run'),arms=[...new Set(Object.values(groups[id]).flatMap(t=>Object.keys(t.arms)))].map(a=>[a,a+' · '+labels[a]]);
 options('left',arms); options('right',arms);el('left').value=modes[id][1];el('right').value=modes[id][2];el('search').value='';el('filter').value='all';update();
}
options('run',Object.entries(modes).map(([k,x])=>[k,x[0]]));el('run').onchange=reset;el('choice').onchange=display;
for(const id of ['left','right','filter','search'])el(id).oninput=update;
for(const [id,step] of [['prev',-1],['next',1]])el(id).onclick=()=>{const e=el('choice');if(e.length)e.selectedIndex=(e.selectedIndex+step+e.length)%e.length;display()};
reset();
</script></html>"""


if __name__=="__main__":
    make()
