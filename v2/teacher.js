'use strict'
const $=id=>document.getElementById(id)
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;")
const md=s=>mathMD(String(s||''))
const modes={independent:'独立完成',assisted:'使用提示',unknown:'未标记',correction:'订正',retest:'独立复测'}
const statuses={correct:'正确',wrong:'错误',blank:'未作答',unclear:'待辨认'}
const names=['学情概览','作业记录','错题本','复测计划','学生档案','上传作业','旧版报告','助教']
const paths=['overview','records','mistakes','plan','students','upload','legacy','assistant']
const glyphs=['home','list','book','calendar','person','plus','list','spark']
const opts=(map,value)=>Object.entries(map).map(([k,v])=>'<option value="'+esc(k)+'" '+(k===value?'selected':'')+'>'+esc(v)+'</option>').join('')
const ico=i=>'<i><svg viewBox="0 0 24 24"><path d="'+icons[i]+'"/></svg></i>'
const modesList=(list,value)=>opts(Object.fromEntries(list.map(s=>[s,s])),value)
const panel=html=>'<section class=panel>'+html+'</section>'
let session,expires,refresh,meta,sid,students=[],epoch=0,period=30,offset=0,oldOffset=0,record,files=[],chosen=new Set(),busy=false
const side=document.querySelector('aside')
const base=()=>'/students/'+sid
const showError=e=>{$('error').hidden=false;$('error').textContent=e.message||String(e);$('error').scrollIntoView({block:'nearest'})}
const clearError=()=>{$('error').hidden=true}
function menu(on){side.classList.toggle('open',on)}
document.addEventListener('click',e=>{if(!side.contains(e.target)&&!$('mobile').contains(e.target))menu(false)})
document.onkeydown=e=>{if(e.key==='Escape')menu(false)}
async function request(url,method='GET',body,token,blob=false){
 const headers={}
 if(token)headers.Authorization='Bearer '+token
 if(body&&!(body instanceof FormData)){headers['Content-Type']='application/json';body=JSON.stringify(body)}
 const res=await fetch(url,{method,body,headers,cache:'no-store'})
 if(res.ok)return blob?res.blob():res.json()
 let problem=await res.json().catch(()=>({}))
 throw Error(Array.isArray(problem.detail)?problem.detail.map(e=>e.loc.join('.')+' '+e.msg).join('\n'):problem.detail||'请求失败，请检查网络与服务配置（'+res.status+'）')
}
async function auth(data){
 const result=await request('/auth/session','POST',data)
 session=result;expires=Date.now()+1000*(result.expires_in-60)
}
async function api(url,method,body,blob){
 if(Date.now()>expires){
   if(!refresh)refresh=auth({refresh_token:session.refresh_token}).finally(()=>refresh=null)
   await refresh
 }
 return request(url,method,body,session.access_token,blob)
}
async function logout(){
 const token=session?.access_token
 session=null;epoch++;document.body.hidden=true
 if(token&&token!=='demo')await request('/auth/logout','POST',null,token).catch(()=>{})
 location.replace('/')
 location.reload()
}
async function run(action){
 if(busy)return
 busy=true;clearError()
 document.querySelector('main').inert=true;side.inert=true
 try{await action()}catch(e){showError(e)}finally{busy=false;document.querySelector('main').inert=false;side.inert=false}
}
async function start(){
 meta=await api('/meta')
 students=await api('/students')
 sid=students[0]?.id
 $('signin').hidden=true;$('workspace').hidden=false
 if(meta.demo)document.querySelector('.cap').textContent='教学工作台 · 本机演示'
 syncStudents()
 await route()
}
function syncStudents(){
 $('student').innerHTML=students.length?opts(Object.fromEntries(students.map(s=>[s.id,s.name])),sid):'<option>请先建档</option>'
}
function clearFiles(){files.forEach(f=>URL.revokeObjectURL(f.url));files=[]}
$('student').onchange=()=>{sid=$('student').value;chosen.clear();clearFiles();record=null;offset=0;gotoPage(0)}
$('login').onsubmit=async e=>{
 e.preventDefault();$('info').textContent='正在登录…'
 try{await auth(Object.fromEntries(new FormData(e.target)));e.target.reset();if(session.role==='student'){sessionStorage.setItem('ys-handoff',JSON.stringify(session));location.replace('/student');return}await start()}catch(err){$('info').textContent=err.message}
}
function jump(hash){if(location.hash==='#'+hash)route();else location.hash=hash}
function gotoPage(n){jump(paths[n])}
const linkTo=r=>'<button class=link data-record="'+esc(r.id)+'" data-q="'+esc(r.number)+'">'+esc(r.day)+' · '+esc(r.number)+' →</button>'
$('page').addEventListener('click',e=>{
 let b=e.target.closest('[data-record]')
 if(b)jump('records/'+b.dataset.record+'/'+encodeURIComponent(b.dataset.q||''))
})
const heading=(title,other='')=>'<div class=row><h1>'+esc(title)+'</h1>'+other+'</div>'
function range(){
 if(!period)return ''
 let start=new Date(meta.today+'T00:00:00Z');start.setUTCDate(start.getUTCDate()-period+1)
 return '?start='+start.toISOString().slice(0,10)
}
async function route(){
 if(!meta||!session)return
 let [path,id,q]=location.hash.slice(1).split('/'),i=Math.max(paths.indexOf(path),0)
 if(i===7&&!meta.admin)i=0
 if(!sid&&i!==6&&i!==7)i=4
 const ver=++epoch
 menu(false);clearError();window.scrollTo(0,0)
 document.title='源数 · '+names[i]
 document.querySelector('nav').innerHTML=names.map((n,j)=>j===5||j===7&&!meta.admin?'':'<button '+(i===j?'aria-current="page"':'')+' onclick="gotoPage('+j+')">'+ico(glyphs[j])+n+'</button>').join('')
 $('page').innerHTML='<p>正在读取…</p>'
 try{
 let html
 if(i===4)html=profiles()
 if(i===0||i===2||i===3){
   const stats=await api(base()+'/analysis'+range())
   html=dashboard(stats,i)
 }
 if(i===1){
   if(id){
    const data=await api(base()+'/records/'+encodeURIComponent(id))
    if(ver!==epoch)return
    record=data;html=editor()
   }else html=historyPage(await api(base()+'/records?offset='+offset))
 }
 if(i===5)html=upload()
 if(i===6)html=legacy(await api('/legacy?offset='+oldOffset))
 if(i===7)html=assistant()
 if(ver!==epoch)return
 $('page').innerHTML=html
 if(i===5)previews()
 if(q){const target=[...document.querySelectorAll('[data-number]')].find(el=>el.dataset.number===decodeURIComponent(q));target?.scrollIntoView()}
 }catch(e){if(ver===epoch){$('page').innerHTML='<button class=link onclick="route()">重新加载</button>';showError(e)}}
}
window.onhashchange=route
function invitePanel(){
 if(!meta.admin)return ''
 return panel('<h3>学生注册邀请码</h3><p>新学生在 <a href="/student#register" target="_blank">邀请注册页</a> 填写。每个码仅限一人，有效期 7 天。已有邮箱账号直接登录即可。</p><div class=row><button class=primary onclick="run(makeInvite)">生成邀请码</button><button onclick="run(showInvites)">管理未使用的邀请码</button></div><p id=issued></p><div id=available></div>')
}
async function makeInvite(){
 const r=await api('/invites','POST')
 $('issued').innerHTML='邀请码 <strong>'+esc(r.code)+'</strong>　<button id=copyCode>复制</button><br><small>编号 '+esc(r.id.slice(0,8))+' · 仅本次显示，请私发给学生。</small>'
 $('copyCode').onclick=async()=>{try{await navigator.clipboard.writeText(r.code);$('copyCode').textContent='已复制'}catch{$('copyCode').textContent='请手动复制'}}
 await showInvites()
}
async function showInvites(){
 const list=await api('/invites')
 $('available').innerHTML=list.map(r=>'<div class=row><small>编号 '+esc(r.id.slice(0,8))+' · '+esc(new Date(r.expires).toLocaleString())+' 到期</small><button data-revoke="'+esc(r.id)+'">撤销</button></div>').join('')||'<p>没有未使用的邀请码。</p>'
 $('available').querySelectorAll('button').forEach(b=>b.onclick=()=>run(async()=>{await api('/invites/'+b.dataset.revoke,'DELETE');$('issued').textContent='';await showInvites()}))
}
function profiles(){
 return heading('学生档案')+invitePanel()+panel('<form class=row id=newStudent onsubmit="event.preventDefault();run(createStudent)"><label style="flex:1">学生姓名或代号<input name=name required maxlength=50></label><button class=primary>＋ 新建档案</button></form>')+
 (sid?panel('<h3>'+esc(students.find(s=>s.id===sid).name)+' · 学生访问</h3><p>学生打开 <a href="/student" target=_blank>'+esc(location.origin)+'/student</a>，选择「学生访问码登录」。有效期 7 天，重新签发后旧码立即失效。请只私发给本人。</p><div class=row><button class=primary onclick="issue(false)">签发访问码</button><button onclick="issue(true)">撤销访问码</button></div><p id=pin></p>')+panel(students.map(s=>'<button class=record onclick="selectStudent(this)" data-id="'+esc(s.id)+'">'+esc(s.name)+'　查看学情 →</button>').join('')):'')
}
function selectStudent(el){$('student').value=el.dataset.id;$('student').onchange()}
async function createStudent(){
 const s=await api('/students','POST',{name:$('newStudent').elements.name.value.trim()})
 students.push(s);sid=s.id;chosen.clear();clearFiles();offset=0;record=null;syncStudents();gotoPage(4)
}
function issue(revoke){
 if(!confirm(revoke?'确定撤销该学生访问码？':'确认签发？此前的访问码将失效。'))return
 run(async()=>{const r=await api(base()+'/access?revoke='+revoke,'POST');$('pin').textContent=revoke?'已撤销':r.token})
}
function pager(count,old=false){
 const pos=old?oldOffset:offset,n=old?10:20,key=old?'oldOffset':'offset'
 return '<div class=row>'+(pos?'<button onclick="'+key+'-='+n+';route()">← 上一页</button>':'')+'<small>第 '+(pos/n+1)+' 页</small>'+((old?count===n:pos+n<count)?'<button onclick="'+key+'+='+n+';route()">下一页 →</button>':'')+'</div>'
}
function legacy(data){
 return heading('旧版报告')+panel('<small>仅显示当前登录账号的旧报告，不计入新档案。</small>'+data.map(r=>'<details><summary>'+esc(r.timestamp?.slice(0,10))+'　'+esc(r.title)+'</summary>'+md(r.result_text)+'</details>').join('')+pager(data.length,true))
}
function historyPage(r){
 return heading('作业记录','<button class="right secondary" onclick="route()">刷新</button>')+panel('<div class=row><small>共 '+r.total+' 份，每页 20 份</small><button class="link right" onclick="selectedAnalysis()">分析勾选项</button><button onclick="chosen.clear();route()">清空选择</button></div><div id=selected></div>'+
 (r.items.map(t=>'<div class=record><input aria-label="勾选记录" type=checkbox value="'+esc(t.id)+'" '+(chosen.has(t.id)?'checked':'')+' onchange="this.checked?chosen.add(this.value):chosen.delete(this.value)"><button class=name data-record="'+esc(t.id)+'">'+esc(t.title)+'</button><small>'+esc(t.day)+' · '+modes[t.mode]+'</small><span class=badge>'+(t.confirmed?'已确认':'待复核')+'</span></div>').join('')||'<p>还没有记录。学生提交后，在这里复核。</p>')+pager(r.total))
}
function selectedAnalysis(){
 run(async()=>{if(!chosen.size)throw Error('请先勾选记录');let s=await api(base()+'/analysis?'+new URLSearchParams([...chosen].map(v=>['ids',v])));$('selected').innerHTML=panel(s.summary.map(x=>'<p>'+esc(x)+'</p>').join('')+plans(s))})
}
function plans(s){
 return s.plan.map(p=>'<div class=record><b>'+esc(p.topic)+'</b><span class=badge>'+p.error_days+' 天出错</span><small>'+p.due+' 复测</small>'+linkTo(p.source)+'</div>').join('')||'<p>当前范围暂无待复测项。</p>'
}
function dashboard(s,i){
 const head=heading(names[i],'<select aria-label="时间范围" class=right onchange="period=+this.value;route()">'+opts({7:'近 7 天',30:'近 30 天',90:'近 90 天',0:'全部时间'},String(period))+'</select>')
 if(i===2)return head+panel(s.errors.map(e=>'<h3>'+esc(e.topic)+' · '+esc(e.error_type)+'（'+e.count+'）</h3>'+e.evidence.map(r=>'<div class=record>'+linkTo(r)+'<div>'+md(r.evidence)+'</div></div>').join('')).join('')||'本时段尚无已确认的独立错题。')
 if(i===3)return head+(s.plan.map(p=>panel('<div class=row><h3>'+esc(p.topic)+'</h3><span class=badge>'+p.due+' 复测</span>'+linkTo(p.source)+'</div><p>'+esc(p.action)+'</p>'+md('**课堂追问**　'+p.source.hint+'\n\n**变式练习**　'+p.source.check)+'<button class=secondary onclick="gotoPage(5)">上传复测</button>')).join('')||panel('当前范围暂无待复测项。'))
 const priority=s.plan[0]
 const hero='<section class=hero>'+$('art').innerHTML+'<div><span class=kicker>'+ico('spark')+'备课建议</span><h2>'+esc(priority?'这节课，先练'+priority.topic:s.total?'继续用变式题检查掌握情况':'从第一份独立练习开始')+'</h2><p>'+esc(s.summary[1]||s.summary[0])+'</p>'+(priority?'<button class=primary data-record="'+priority.source.id+'" data-q="'+esc(priority.source.number)+'">查看典型错题 →</button>':'<button class=primary onclick="gotoPage(1)">查看作业记录 →</button>')+'</div></section>'
 const rate=(a,b)=>b?Math.round(1000*a/b)/10+'%':'—'
 let dates={},causes={}
 for(let t of s.topics)for(let e of t.evidence)if(['independent','retest'].includes(e.mode)){
  let v=dates[e.day]??=[0,0];v[0]+=Number(e.correct);v[1]++
 }
 for(let e of s.errors)causes[e.error_type]=(causes[e.error_type]||0)+e.count
 const days=Object.keys(dates).sort().slice(-12),dots=days.map((d,j)=>[days.length===1?175:15+j*320/(days.length-1),115-105*dates[d][0]/dates[d][1]])
 const trend=panel('<h3>独立作答正确率</h3><div class=metric><b>'+rate(s.hits,s.total)+'</b><small>答对 '+s.hits+' / '+s.total+' 题</small></div>'+(days.length?'<svg viewBox="0 0 350 140" width="100%"><path d="M0 10H350M0 62H350M0 115H350" stroke="#e0e1ef" stroke-dasharray="4 3"/><polyline fill="none" stroke="#4949c9" stroke-width="3" points="'+dots.join(' ')+'"/>'+dots.map(([x,y],j)=>'<circle cx="'+x+'" cy="'+y+'" r="5" fill="#4949c9"><title>'+days[j]+' '+rate(...dates[days[j]])+'</title></circle>'+(!j||j===days.length-1?'<text x="'+x+'" y="136" text-anchor="middle" fill="#737795" font-size="10">'+days[j].slice(5)+'</text>':'')).join('')+'</svg><small>最近 '+days.length+' 个作答日 · 包含独立复测</small>':'<p>等待教师确认练习及作答方式。</p>'))
 const bars=panel('<h3>错因分布</h3><p>共 '+(s.total-s.hits)+' 道错题</p>'+Object.entries(causes).sort((a,b)=>b[1]-a[1]).map(([k,n])=>'<div class=row>'+esc(k)+'<small class=right>'+n+' 题</small></div><div class=bar><div style="width:'+rate(n,s.total-s.hits)+'"></div></div>').join(''))
 return head+hero+'<div class=panels>'+trend+bars+'</div>'+panel('<div class=row><h3>待复测知识点</h3><button class="right link" onclick="gotoPage(3)">全部计划 →</button></div>'+plans(s))+
 panel('<h3>知识点表现</h3><p>'+s.records+' 份记录 · 排除 '+Object.values(s.excluded).reduce((a,b)=>a+b,0)+' 道未确认、未标记或无法判定的题</p>'+s.topics.map(t=>'<div class=record><b>'+esc(t.topic)+'</b><span>'+t.hits+' / '+t.total+' 题正确</span><span class="badge right">'+t.state+'</span></div>').join('')+'<button class=primary onclick="coach(this)" '+(!s.total?'disabled':'')+'>生成 AI 备课简报</button><div id=brief></div>')
}
function coach(b){run(async()=>{b.textContent='正在生成…';try{const r=await api(base()+'/coaching'+range(),'POST');$('brief').innerHTML=md(r.reply)}finally{b.textContent='生成 AI 备课简报'}})}
function upload(){return heading('上传作业')+panel('<p>同一份作业的试卷和答题卡可一起提交，按题号合并批改。支持 PDF、JPG、PNG。最多 9 个文件、20 页，单份 PDF ≤ 24 MB，图片 ≤ 8 MB，合计 ≤ 32 MB。请遮住个人信息。图片和 PDF 各页会发往配置的模型服务。</p><input id=images type=file multiple accept="image/jpeg,image/png,application/pdf,.pdf" onchange="addPhotos(this)"><div id=previews></div><label>作答方式<select id=method>'+opts(modes,'unknown')+'</select></label><button class=primary onclick="run(grade)">开始批改</button><p id=gradeStatus></p>')}
function fileRole(f,i,locked=false){
 return '<select aria-label="文件 '+(i+1)+' 用途" '+(locked?'disabled':'')+' onchange="files['+i+'].role=this.value">'+[['auto','自动识别'],['paper','试卷'],['answers','答题卡']].map(([v,label])=>'<option value="'+v+'" '+(f.role===v?'selected':'')+'>'+label+'</option>').join('')+'</select>'
}
function pdfFile(f){return f.type==='application/pdf'||/\.pdf$/i.test(f.name)}
function fileIssue(batch){
 const all=[...files.map(f=>f.file),...batch]
 if(all.length>9||all.reduce((a,b)=>a+b.size,0)>32*1024**2)return '最多 9 个文件，合计不超过 32 MB。'
 for(const f of batch){
  if(!pdfFile(f)&&!['image/jpeg','image/png'].includes(f.type))return '仅支持 PDF、JPG 和 PNG。'
  if(!f.size||f.size>(pdfFile(f)?24:8)*1024**2)return '文件为空或过大，每份 PDF 最多 24 MB，每张图片最多 8 MB。'
 }
 return ''
}
function addPhotos(input){
 const batch=Array.from(input.files);input.value='';clearError()
 const issue=fileIssue(batch)
 if(issue){showError(Error('本次选择未添加。'+issue));return}
 for(const file of batch)files.push({file,pdf:pdfFile(file),role:'auto',url:pdfFile(file)?'':URL.createObjectURL(file)})
 previews()
}
function previews(){
 $('previews').innerHTML=files.map((f,i)=>'<div style="width:167px;overflow-wrap:anywhere;padding:12px;border:1px solid #e4e5f0;border-radius:14px">'+(f.pdf?'<b style="display:grid;place-items:center;height:108px;background:#ebedff;color:#4949c9;border-radius:9px">PDF</b>':'<a target=_blank rel=noopener href="'+f.url+'"><img alt="作业照片" src="'+f.url+'"></a>')+'<p>'+esc(f.file.name)+'</p>'+fileRole(f,i)+'<div style="display:flex;gap:20px;color:#4949c9;margin-top:10px">'+(i?'<button onclick="files.splice('+ (i-1)+',0,files.splice('+i+',1)[0]);previews()">前移</button>':'')+'<button onclick="URL.revokeObjectURL(files.splice('+i+',1)[0].url);previews()">移除</button></div></div>').join('')
}
async function grade(){
 if(!files.length)throw Error('请先选择图片或 PDF')
 const body=new FormData(),student=sid,mode=$('method').value
 files.forEach(f=>{body.append('files',f.file);body.append('roles',f.role)})
 $('gradeStatus').textContent='正在逐题批改，请勿关闭页面。'
 try{
 const report=await api('/grade','POST',body)
 if(sid!==student)return
 record={id:crypto.randomUUID(),student,mode,report,day:meta.today,version:0,confirmed:false}
 $('page').innerHTML=editor()
 }finally{if($('gradeStatus'))$('gradeStatus').textContent=''}
}
function assistant(){return heading('管理员助教')+panel('<label>单次提问<textarea id=prompt></textarea></label><input type=file id=pics accept="image/jpeg,image/png,application/pdf,.pdf" multiple><button class=primary onclick="run(ask)">发送</button><div id=answer></div>')}
async function ask(){
 let form=new FormData();form.append('message',$('prompt').value)
 for(const f of $('pics').files)form.append('files',f)
 $('answer').innerHTML=md((await api('/admin/chat','POST',form)).reply)
}

const fields={number:'题号',problem:'题干',work:'学生作答',solution:'解题步骤',first_error:'首个错误',consequences:'连带影响',hypothesis:'待验证假设',hint:'课堂追问',check:'复测题'}
function step(s){
 return '<div class="row step"><input aria-label="评分点" placeholder="评分点" value="'+esc(s.criterion)+'" style="width:42%"><input aria-label="得分" type=number min=0 step=any value="'+s.earned+'" style="width:20%"> / <input aria-label="满分" type=number min=0 step=any value="'+s.possible+'" style="width:20%"><button onclick="this.parentNode.remove()">删除</button></div>'
}
function questionBlock(q,i){
 return '<section class="panel reading question" data-number="'+esc(q.number)+'"><div class=row><h3>'+esc(q.number)+' · '+esc(q.topic)+'</h3><span class="badge right">'+statuses[q.status]+'</span></div>'+md(q.problem)+'<div class=paper>'+md('**原作答**　'+q.work)+'</div>'+md(q.first_error)+'<details><summary>查看解析和复测题</summary>'+md(q.solution+'\n\n'+q.check)+'</details><details class=edit><summary>编辑评分与判定</summary><div class=fields><label>判定<select name=status>'+opts(statuses,q.status)+'</select></label><label>主知识点<select name=topic>'+modesList(Object.keys(meta.topics),q.topic)+'</select></label><label>错误类型<select name=error_type>'+modesList(meta.errors,q.error_type||'待确认')+'</select></label><label>关联知识点（逗号分隔）<input name=related value="'+esc(q.related.join(','))+'"></label>'+Object.entries(fields).map(([k,v])=>'<label>'+v+'<textarea name="'+k+'">'+esc(q[k])+'</textarea></label>').join('')+'</div><p>步骤评分 · 得分 / 满分</p><div>'+q.rubric.map(step).join('')+'</div><button class=link onclick="this.previousElementSibling.insertAdjacentHTML(\'beforeend\',step({criterion:\'\',earned:0,possible:1}))">＋ 增加评分点</button><button style="float:right" onclick="this.closest(\'.question\').remove()">删除本题</button></details></section>'
}
function editor(){
 let r=record
 return heading(r.version?'复核报告':'批改完成 · 未保存','<button class="right link" onclick="gotoPage(1)">返回记录</button>')+panel('<label>标题<input id=title value="'+esc(r.report.title)+'"></label><div class=fields><label>练习日期<input id=day type=date value="'+r.day+'" max="'+meta.today+'"></label><label>作答方式<select id=mode>'+opts(modes,r.mode)+'</select></label></div><p>'+(r.confirmed?'已确认':'待教师复核')+'　'+(r.score?'已评分 '+r.score.scored_questions+' 题，合计 '+r.score.earned+' / '+r.score.possible:'')+'</p><small>学生端仅统计确认后的独立完成和独立复测。改判正确会清除该题错因。原图不入库。</small>'+(r.version?'':'<div id=previews>'+files.map(f=>'<a target=_blank href="'+f.url+'"><img src="'+f.url+'"></a>').join('')+'</div>'))+
 '<div id=questions>'+r.report.questions.map(questionBlock).join('')+'</div><button class=link onclick="addQuestion()">＋ 补录题目</button>'+
 panel('<div class=row><button class=primary onclick="run(()=>save(true))">确认并保存</button><button class=secondary onclick="run(()=>save(false))">保存为草稿</button>'+(r.version?'<button class=link onclick="run(download)">下载已保存报告</button>':'')+'</div><p role=status id=saved></p>')
}
function addQuestion(){
 $('questions').insertAdjacentHTML('beforeend',questionBlock({number:'新题',status:'unclear',topic:'其他',problem:'',work:'',solution:'',check:'',related:[],rubric:[]}))
 $('questions').lastElementChild.querySelector('.edit').open=true
}
function collect(el){
 let val=k=>el.querySelector('[name="'+k+'"]').value.trim()
 let q={topic:val('topic'),status:val('status'),related:val('related').split(/[,，]/).map(s=>s.trim()).filter(Boolean)}
 for(let k in fields)q[k]=val(k)
 if(q.status==='wrong')q.error_type=val('error_type')
 else for(const k of ['first_error','consequences','hypothesis'])q[k]=''
 q.rubric=['blank','unclear'].includes(q.status)?[]:[...el.querySelectorAll('.step')].map(row=>{
 let [criterion,earned,possible]=[...row.querySelectorAll('input')].map(e=>e.value)
 return {criterion,earned:+earned,possible:+possible}
 })
 return q
}
async function save(confirmed){
 if(record.student!==sid)throw Error('学生已切换，请重新载入')
 const body={confirmed,version:record.version,day:$('day').value,mode:$('mode').value,report:{title:$('title').value,questions:[...document.querySelectorAll('.question')].map(collect)}}
 const response=await api(base()+'/records/'+record.id,'PUT',body)
 Object.assign(record,body,response)
 clearFiles()
 history.replaceState(null,'','#records/'+record.id)
 $('page').innerHTML=editor()
 $('saved').textContent=confirmed?'已确认保存。':'已保存草稿。'
 $('saved').scrollIntoView()
}
async function download(){
 let url=URL.createObjectURL(await api(base()+'/records/'+record.id+'/download','GET',null,true))
 let a=document.createElement('a');a.href=url;a.download=record.id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000)
}
if(sessionStorage.getItem('ys-handoff')){
 session=JSON.parse(sessionStorage.getItem('ys-handoff'));sessionStorage.removeItem('ys-handoff');expires=Date.now()+1000*(session.expires_in-60);start().catch(e=>$('info').textContent=e.message)
}else request('/auth/config').then(async c=>{if(c.demo){session={access_token:'demo'};expires=Infinity;await start()}}).catch(e=>$('info').textContent=e.message)
