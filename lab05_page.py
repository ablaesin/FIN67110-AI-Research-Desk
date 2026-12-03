#!/usr/bin/env python3
"""Local visual shell for the FIN 67110 research desk; it never alters desk logic."""
from __future__ import annotations
import html,json,mimetypes,os,re,secrets,shutil,subprocess,sys,tempfile,threading,time
from datetime import datetime
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs,quote,urlparse

ROOT=Path(__file__).parent; RUNS=ROOT/'runs'; ASSETS=ROOT/'assets/local-only'; JOBS={}; LOCK=threading.Lock()
ARTIFACTS={'final_report.md','verified_report.md','report.md','worksheet.md','evidence.json','nodes/research_analyst.json','nodes/financial_analyst.json','nodes/investment_advisor.json','nodes/strategy_manager.json','nodes/verifier.json'}
def e(x): return html.escape(str(x),quote=True)

CSS=r'''@import url('https://fonts.googleapis.com/css2?family=DM+Mono&family=DM+Sans:wght@400;600;700&family=Playfair+Display:ital,wght@0,600;0,800;1,600&display=swap');
:root{--ink:#3a1725;--paper:#fff8ed;--panel:#fffdf9e9;--pink:#f4b7c7;--cran:#9b2947;--green:#315d45;--gold:#d79a43;--line:#e7c4ca;--shadow:0 15px 40px #671f3624;--serif:'Playfair Display',Georgia,serif;--sans:'DM Sans',sans-serif}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 10% 0,#ffe3ea,transparent 29rem),var(--paper);color:var(--ink);font:16px/1.55 var(--sans);min-height:100vh}body[data-theme=professor]{--ink:#1c1a18;--paper:#f7f1e5;--panel:#fffdf7ed;--pink:#cfb991;--cran:#24211e;--line:#d7c49f;--shadow:0 17px 45px #1c191b29;--sans:Georgia,serif;background:radial-gradient(circle at 0 0,#e9dcc3,transparent 28rem),#f7f1e5}a{color:inherit}.shell{max-width:1450px;margin:auto;padding:18px 32px 42px;position:relative;z-index:1}.snow{position:fixed;inset:0;pointer-events:none;overflow:hidden;opacity:.65;z-index:0}.snow i{position:absolute;color:#fff;font-style:normal;animation:fall linear infinite;text-shadow:0 0 6px #b85b74}.snow i:nth-child(1){left:6%;animation-duration:10s}.snow i:nth-child(2){left:19%;animation-duration:14s;animation-delay:-7s}.snow i:nth-child(3){left:38%;animation-duration:9s}.snow i:nth-child(4){left:60%;animation-duration:13s}.snow i:nth-child(5){left:79%;animation-duration:11s}.snow i:nth-child(6){left:91%;animation-duration:15s}@keyframes fall{to{transform:translateY(105vh) rotate(300deg)}}body[data-theme=professor] .snow{opacity:.35;background-image:linear-gradient(90deg,transparent 49%,#cfb99120 50% 51%,transparent 52%),linear-gradient(transparent 49%,#cfb99118 50% 51%,transparent 52%);background-size:76px 76px;animation:grid 16s linear infinite}body[data-theme=professor] .snow i{color:#cfb991;animation-name:pulse}@keyframes grid{to{background-position:76px 76px}}@keyframes pulse{50%{opacity:.1;transform:scale(.7)}}
.top{display:flex;justify-content:space-between;gap:18px;align-items:center;border-bottom:2px solid var(--line);padding-bottom:16px}.brand{display:flex;align-items:center;gap:12px;text-decoration:none}.mark{width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:var(--cran);color:#fff;font-size:21px;box-shadow:inset 0 0 0 4px var(--paper)}.brand strong{font:700 24px/1 var(--serif);letter-spacing:-.8px}.brand small{display:block;font:500 10px/1.4 var(--sans);letter-spacing:1.2px;text-transform:uppercase;margin-top:4px}.switch{display:flex;border:1px solid var(--line);border-radius:999px;padding:4px;background:var(--panel);box-shadow:var(--shadow)}.switch button{border:0;background:none;color:var(--ink);border-radius:999px;padding:9px 14px;font:700 13px var(--sans);cursor:pointer}.switch button.active{background:var(--cran);color:#fff}.hero{display:grid;grid-template-columns:1.22fr .78fr;gap:28px;margin:27px 0;align-items:stretch}.heroCopy{padding:44px 8px 28px 18px}.eyebrow{font:700 11px var(--sans);letter-spacing:2px;text-transform:uppercase;color:var(--cran)}h1,h2,h3{font-family:var(--serif);letter-spacing:-1.1px}h1{font-size:clamp(42px,6vw,78px);line-height:.96;margin:12px 0 16px}.hero p{max-width:590px;margin:0;font-size:17px}.stamp{display:inline-block;transform:rotate(-4deg);border:2px solid var(--cran);color:var(--cran);padding:5px 9px;margin-top:20px;font:800 12px var(--sans);letter-spacing:1px;text-transform:uppercase}.photo{min-height:350px;position:relative;overflow:hidden;border-radius:26px 8px 26px 8px;border:10px solid #fff;box-shadow:var(--shadow);background:#e7c0c7}.photo img{width:100%;height:100%;object-fit:cover;position:absolute}.note{position:absolute;bottom:15px;left:15px;background:#fffc;padding:6px 10px;font:800 10px var(--sans);letter-spacing:.8px;text-transform:uppercase;transform:rotate(-2deg)}body[data-theme=professor] .photo{border-radius:2px;border:1px solid var(--gold);background:#211f1d}body[data-theme=professor] .stamp{transform:none}body[data-theme=professor] .note{background:#1f1d1b;color:#cfb991;transform:none}.grid{display:grid;grid-template-columns:minmax(300px,.78fr) minmax(0,1.22fr);gap:24px;align-items:start}.panel,.status,.tabs{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:24px;box-shadow:var(--shadow)}.panel h2,.status h2{font-size:28px;line-height:1;margin:0 0 8px}body[data-theme=professor] .panel,body[data-theme=professor] .status,body[data-theme=professor] .tabs{border-radius:3px}.intro,.hint{font-size:13px;margin:0 0 19px;color:#67505a}.fields{display:grid;grid-template-columns:1fr 1fr;gap:14px}.field{display:flex;flex-direction:column;gap:5px;font:800 12px var(--sans);letter-spacing:.4px;text-transform:uppercase}.full{grid-column:1/-1}input{width:100%;padding:11px 12px;border:1px solid var(--line);background:#fffdf8;color:var(--ink);border-radius:8px;font:16px var(--sans)}input:focus{outline:3px solid #f4b7c780;border-color:var(--cran)}.run{margin-top:18px;width:100%;border:0;border-radius:999px;padding:13px 18px;background:var(--cran);color:#fff;font:800 14px var(--sans);letter-spacing:.4px;box-shadow:0 7px 0 #0004;cursor:pointer}body[data-theme=professor] .run{border-radius:2px;box-shadow:none;border:1px solid #cfb991;color:#f4e6c7}.polaroids{display:grid;grid-template-columns:1fr 1fr;gap:15px}.polaroid{margin:0;background:#fff;padding:9px 9px 29px;box-shadow:0 10px 23px #501d3530;transform:rotate(-2deg)}.polaroid:nth-child(2){transform:rotate(3deg);margin-top:26px}.polaroid img{display:block;width:100%;height:142px;object-fit:cover;background:#ddd}.polaroid figcaption{font:italic 14px var(--serif);padding:9px 3px 0;color:#65243b}body[data-theme=professor] .polaroid{background:#24211e;border:1px solid #cfb991;transform:none;padding-bottom:12px}body[data-theme=professor] .polaroid:nth-child(2){margin-top:0}body[data-theme=professor] .polaroid figcaption{color:#e7d3ac;font:11px var(--sans);letter-spacing:1px;text-transform:uppercase}.minis{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:15px}.mini{padding:15px;border-radius:14px;background:linear-gradient(135deg,#fff,#ffeef1);border:1px solid var(--line);font-size:12px}.mini b{display:block;font-size:12px;letter-spacing:.8px;text-transform:uppercase;color:var(--cran)}.result{margin-top:25px}.status{padding:16px 19px}.verified{border-color:#6eaa7b;background:#f4fff4}.failure{border-color:#c87878;background:#fff6f3}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:17px 0}.metric{padding:17px;border:1px solid var(--line);border-radius:13px;background:var(--panel)}.metric small{display:block;text-transform:uppercase;letter-spacing:1px;font:800 10px var(--sans);color:var(--cran)}.metric strong{font:700 25px/1.15 var(--serif);display:block;margin-top:7px}.tabs{padding:0;overflow:hidden}.tabList{display:flex;overflow:auto;border-bottom:1px solid var(--line)}.tabList button{border:0;border-bottom:3px solid transparent;background:none;padding:14px 17px;color:var(--ink);font:800 12px var(--sans);white-space:nowrap;cursor:pointer}.tabList button.active{border-color:var(--cran);color:var(--cran)}.pane{display:none;padding:27px;overflow:auto}.pane.active{display:block}.report{max-width:950px}.report h1{font-size:38px;line-height:1.05}.report h2{font-size:28px;margin-top:29px}.report h3{font-size:20px;margin-top:24px}.report table{border-collapse:collapse;width:100%;font-size:13px;margin:16px 0}.report th,.report td{padding:9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}.report th{background:#f4b7c740}.report code{background:#eee5e6;padding:1px 4px}pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;background:#1f2427;color:#e8f2ec;border-radius:9px;padding:18px;font:12px/1.5 'DM Mono',monospace}.links{padding:20px 0 0}.links ul{columns:2;padding-left:19px;font-size:13px}.joblog{margin-top:14px;max-height:300px;overflow:auto}.spin{width:16px;height:16px;border:3px solid #9b294740;border-top-color:var(--cran);border-radius:50%;display:inline-block;vertical-align:-3px;animation:spin .8s linear infinite;margin-right:7px}@keyframes spin{to{transform:rotate(360deg)}}.facts{display:flex;gap:12px;flex-wrap:wrap;font-size:13px;margin:11px 0}.facts b{color:var(--cran)}.footer{padding-top:32px;text-align:center;font-size:11px;letter-spacing:.5px;color:#69545d}.credit{margin-top:7px}.credit a{color:var(--cran)}.only{display:none}body[data-theme=sabrina] .sabrina,body[data-theme=professor] .professor{display:block}@media(max-width:850px){.shell{padding:14px 17px 35px}.hero,.grid{grid-template-columns:1fr}.heroCopy{padding:22px 0 2px}.photo{min-height:290px}.metrics{grid-template-columns:repeat(2,1fr)}}@media(max-width:500px){.top{align-items:flex-start}.brand strong{font-size:19px}.switch button{padding:8px 9px;font-size:11px}.fields,.metrics{grid-template-columns:1fr}.full{grid-column:auto}.links ul{columns:1}}'''

CSS += '.advanced{margin-top:14px;border-top:1px solid var(--line);padding-top:12px}.advanced summary{cursor:pointer;font:800 12px var(--sans);letter-spacing:.7px;text-transform:uppercase;color:var(--cran)}.advanced .fields{margin-top:14px}'

def page(body,title='fruitcake finance'):
 return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)}</title><style>{CSS}</style></head><body data-theme="sabrina"><div class="snow"><i>✦</i><i>❄</i><i>♥</i><i>✦</i><i>❄</i><i>♥</i></div><main class="shell"><header class="top"><a class="brand" href="/"><span class="mark">♥</span><span><strong class="sabrina only">fruitcake finance</strong><strong class="professor only">Zheng Capital</strong><small class="sabrina only">A nonsense-free research desk</small><small class="professor only">Where Finance Meets Intelligence</small></span></a><nav class="switch"><button data-mode="sabrina">♡ Sabrina Mode</button><button data-mode="professor">✦ Professor Mode</button></nav></header>{body}<footer class="footer"><span class="sabrina only">Sweet on the outside. Verified on the inside.</span><span class="professor only">FIN 67110 | Mastering AI for Finance</span><div class="credit sabrina only">Sabrina images are local-only presentation assets. Credits: <a href="https://www.obbmedia.com/projects/kimsmas-live" target="_blank" rel="noreferrer">OBB Media</a>, <a href="https://www.netflix.com/tudum/articles/a-nonsense-christmas-with-sabrina-carpenter-holiday-variety-music-special" target="_blank" rel="noreferrer">Netflix Tudum</a>, and <a href="https://www.teenvogue.com/story/sabrina-carpenter-a-nonsense-christmas-special-netflix-details" target="_blank" rel="noreferrer">Teen Vogue</a>.</div><div class="credit professor only">Independent course interface. It is not affiliated with or endorsed by Dr. Cinder Zheng. Portrait supplied locally and not redistributed.</div></footer></main><script>const modes=['sabrina','professor'];function setTheme(m){{if(!modes.includes(m))return;document.body.dataset.theme=m;localStorage.setItem('fin67110-theme',m);document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode===m))}}setTheme(localStorage.getItem('fin67110-theme')||'sabrina');document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>setTheme(b.dataset.mode));document.querySelectorAll('.tabList button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.pane').forEach(p=>p.classList.toggle('active',p.id===b.dataset.tab));document.querySelectorAll('.tabList button').forEach(x=>x.classList.toggle('active',x===b))}});const jp=document.querySelector('[data-job]');if(jp){{let id=jp.dataset.job;async function poll(){{try{{let d=await (await fetch('/api/job?job='+encodeURIComponent(id),{{cache:'no-store'}})).json();document.getElementById('job-state').innerHTML=(d.state==='running'?'<span class="spin"></span>':'')+d.message;document.getElementById('job-facts').innerHTML='<span><b>Status:</b> '+d.state+'</span><span><b>Elapsed:</b> '+d.elapsed+'</span>'+(d.completed_at?'<span><b>Completed:</b> '+d.completed_at+'</span>':'');let l=document.getElementById('job-log');l.textContent=d.output||'Preparing the desk…';l.scrollTop=l.scrollHeight;if(d.state==='running')setTimeout(poll,800);else if(d.run)document.getElementById('job-open').innerHTML='<a class="run" style="display:block;text-align:center;text-decoration:none" href="?run='+encodeURIComponent(d.run)+'">'+(d.state==='complete'?'Unwrap the research':'Open saved intermediate results')+'</a>'}}catch(x){{document.getElementById('job-state').textContent='Live status could not load; the desk may still be running.'}}}}poll()}}</script></body></html>'''.encode()

def folder(n):
 p=RUNS/n
 return p if re.fullmatch(r'[A-Za-z0-9_-]+',n) and p.is_dir() else None
def verify(p):
 report=p/'final_report.md'
 if not report.exists(): return 'The final report was not created; an earlier stage stopped.'
 r=subprocess.run([sys.executable,str(ROOT/'skills/spinoff-worksheet/report_hook.py'),str(report)],cwd=ROOT,text=True,capture_output=True)
 return None if r.returncode==0 else (r.stderr or r.stdout or 'The final-report verification failed.').strip()
def inline(s):
 s=e(s);s=re.sub(r'`([^`]+)`',r'<code>\1</code>',s);s=re.sub(r'\*\*([^*]+)\*\*',r'<strong>\1</strong>',s);return re.sub(r'\[([^]]+)\]\((https?://[^ )]+)\)',r'<a href="\2" target="_blank" rel="noreferrer">\1</a>',s)
def md(src):
 lines=src.splitlines();out=[];i=0;ul=False
 while i<len(lines):
  x=lines[i]
  if x.startswith('```'):
   i+=1;b=[]
   while i<len(lines) and not lines[i].startswith('```'):b.append(lines[i]);i+=1
   out.append('<pre><code>'+e('\n'.join(b))+'</code></pre>')
  elif re.match(r'^\|.*\|\s*$',x) and i+1<len(lines) and re.match(r'^\|?\s*:?-{3,}',lines[i+1]):
   hs=[z.strip() for z in x.strip().strip('|').split('|')];i+=2;rs=[]
   while i<len(lines) and re.match(r'^\|.*\|\s*$',lines[i]):rs.append('<tr>'+''.join('<td>'+inline(z.strip())+'</td>' for z in lines[i].strip().strip('|').split('|'))+'</tr>');i+=1
   out.append('<table><thead><tr>'+''.join('<th>'+inline(z)+'</th>' for z in hs)+'</tr></thead><tbody>'+''.join(rs)+'</tbody></table>');continue
  elif m:=re.match(r'^(#{1,3})\s+(.+)$',x):
   if ul:out.append('</ul>');ul=False
   out.append(f'<h{len(m.group(1))}>{inline(m.group(2))}</h{len(m.group(1))}>')
  elif re.match(r'^[-*]\s+',x):
   if not ul:out.append('<ul>');ul=True
   out.append('<li>'+inline(re.sub(r'^[-*]\s+','',x))+'</li>')
  elif not x.strip():
   if ul:out.append('</ul>');ul=False
  else:
   if ul:out.append('</ul>');ul=False
   out.append('<p>'+inline(x)+'</p>')
  i+=1
 if ul:out.append('</ul>')
 return ''.join(out)
def metrics(p):
 try:
  x=json.loads((p/'evidence.json').read_text());f=x.get('facts',{});m=f.get('market_data',{});q=f.get('financials',{});r=f.get('ratios',{})
 except (OSError,json.JSONDecodeError):return ''
 vals=[('Ticker',x.get('ticker') or p.name.split('-')[0].upper()),('Close',m.get('price')),('Revenue',q.get('revenue')),('Operating margin',r.get('operating_margin'))]
 return '<section class="metrics">'+''.join(f'<article class="metric"><small>{e(a)}</small><strong>{e("Not available" if b in (None,"") else b)}</strong></article>' for a,b in vals)+'</section>'
def runview(p):
 err=verify(p);avail=[x for x in ['final_report.md','worksheet.md','evidence.json','nodes/research_analyst.json','nodes/financial_analyst.json','nodes/investment_advisor.json','nodes/strategy_manager.json','nodes/verifier.json'] if(p/x).is_file()];bs=[];ps=[]
 for i,x in enumerate(avail):
  ident='tab-'+re.sub('[^a-z0-9]+','-',x.lower());label={'final_report.md':'Final report','worksheet.md':'Worksheet','evidence.json':'Evidence'}.get(x,x.rsplit('/',1)[-1].replace('.json','').replace('_',' ').title());raw=(p/x).read_text();content=md(raw) if x.endswith('.md') else '<pre>'+e(raw)+'</pre>'
  bs.append(f'<button class="{"active" if i==0 else ""}" data-tab="{ident}">{e(label)}</button>');ps.append(f'<section id="{ident}" class="pane {"active" if i==0 else ""}"><article class="report">{content}</article></section>')
 stat='<section class="status verified"><h2>♥ Naughty or nice? Verified.</h2><p>The final-report hook passed. The report below is the saved, verified output.</p></section>' if not err else f'<section class="status failure"><h2>Verification needs attention</h2><p>The final report is not labeled verified. {e(err)}</p><p>Saved worksheet, evidence, and agent output remain available below.</p></section>'
 links=''.join(f'<li><a href="/?run={quote(p.name)}&amp;file={quote(x)}">{e(x)}</a></li>' for x in sorted(ARTIFACTS) if(p/x).is_file())
 return f'<section class="result">{stat}{metrics(p)}<section class="tabs"><nav class="tabList">{"".join(bs)}</nav>{"".join(ps)}</section><section class="links"><h3>Saved intermediate results</h3><ul>{links}</ul></section></section>'
def home():return '''<section class="hero"><div class="heroCopy"><div class="eyebrow sabrina only">Santa's little analysts · FIN 67110</div><div class="eyebrow professor only">Independent research workspace · FIN 67110</div><h1 class="sabrina only">Make your<br>research wishlist.</h1><h1 class="professor only">Research,<br>with signal.</h1><p class="sabrina only">A festive equity-research terminal for serious work: source-aware evidence, worksheet methods, and a final report that must pass its checks.</p><p class="professor only">A disciplined local workspace for equity research, evidence review, and checked investment work.</p><span class="stamp sabrina only">Unwrap the research</span><span class="stamp professor only">Intelligence · discipline · judgment</span></div><div class="photo sabrina only"><img src="/assets/local-only/sabrina-hero.jpg" alt="Sabrina Carpenter holiday promotional portrait" onerror="this.style.display='none'"><span class="note">Holiday desk edition</span></div><div class="photo professor only"><img src="/assets/local-only/zheng.webp" alt="Professor portrait supplied by the user" onerror="this.style.display='none'"><span class="note">FIN 67110</span></div></section><section class="grid"><section class="panel"><h2 class="sabrina only">Unwrap the research</h2><h2 class="professor only">Launch research</h2><p class="intro">Saved tickers may use recorded inputs. For a new ticker, provide peers plus one complete close-data method.</p><form method="post" enctype="multipart/form-data"><div class="fields"><label class="field full">Ticker <input name="ticker" pattern="[A-Za-z]{1,6}" maxlength="6" required placeholder="AMPX"></label><label class="field full">Peer tickers <input name="peers" placeholder="MSFT, ORCL, CRM"></label><label class="field">Official close <input name="price" type="number" min="0.01" step="0.01" placeholder="123.45"></label><label class="field">Close date <input name="price_date" type="date"></label><label class="field full">Close source <input name="price_source" placeholder="LSEG Workspace export"></label><label class="field full">Optional LSEG market-data file <input name="market_file" type="file" accept=".csv,.xlsx"></label></div><button class="run"><span class="sabrina only">♡ Run the desk</span><span class="professor only">Run research</span></button></form><p class="hint">Use either one LSEG CSV/XLSX file or the close, date, and source together. A market file is held only for the run and then deleted.</p></section><aside class="panel"><div class="sabrina only"><h2>The sweetest returns</h2><div class="polaroids"><figure class="polaroid"><img src="/assets/local-only/sabrina-holiday.jpg" alt="Sabrina Carpenter holiday promotional image"><figcaption>All wrapped up</figcaption></figure><figure class="polaroid"><img src="/assets/local-only/sabrina-netflix.jpg" alt="Sabrina Carpenter Netflix promotional image"><figcaption>Holiday sparkle</figcaption></figure></div></div><div class="professor only"><h2>Institutional clarity</h2><div class="polaroids"><figure class="polaroid"><img src="/assets/local-only/zheng.webp" alt="Professor portrait"><figcaption>Finance meets intelligence</figcaption></figure><figure class="polaroid"><img src="/assets/local-only/zheng.webp" alt="Professor portrait"><figcaption>Evidence before conclusion</figcaption></figure></div></div><div class="minis"><div class="mini"><b>Verified reports</b>Final reports appear only after the report hook passes.</div><div class="mini"><b>Saved work</b>Worksheet, evidence, and each agent output stay available.</div></div></aside></section>'''
_base_home = home
def home():
 return _base_home().replace(
  '<label class="field full">Peer tickers <input name="peers" placeholder="MSFT, ORCL, CRM"></label><label class="field">Official close <input name="price" type="number" min="0.01" step="0.01" placeholder="123.45"></label><label class="field">Close date <input name="price_date" type="date"></label><label class="field full">Close source <input name="price_source" placeholder="LSEG Workspace export"></label><label class="field full">Optional LSEG market-data file <input name="market_file" type="file" accept=".csv,.xlsx"></label>',
  '</div><details class="advanced"><summary>Advanced Options — peers, market data, and presentation overrides</summary><div class="fields"><label class="field full">Peer tickers (optional) <input name="peers" placeholder="MSFT, ORCL, CRM"></label><label class="field">Official close <input name="price" type="number" min="0.01" step="0.01" placeholder="123.45"></label><label class="field">Close date <input name="price_date" type="date"></label><label class="field full">Close source <input name="price_source" placeholder="LSEG Workspace export"></label><label class="field full">Optional LSEG market-data file <input name="market_file" type="file" accept=".csv,.xlsx"></label><label class="field full">Earnings-release Exhibit 99.1 URL (optional) <input name="earnings_release_url" type="url" placeholder="https://www.sec.gov/Archives/..."></label><label class="field full">SEC Accepted time (optional) <input name="sec_acceptance_time" placeholder="YYYYMMDDHHMMSS or ISO 8601"></label>')

_advanced_home = home
def home():
 return _advanced_home().replace('placeholder="YYYYMMDDHHMMSS or ISO 8601"></label></div><button', 'placeholder="YYYYMMDDHHMMSS or ISO 8601"></label></div></details><button').replace('Saved tickers may use recorded inputs. For a new ticker, provide peers plus one complete close-data method.', 'Enter a ticker to start. SEC filings are automatic; peers and market data use the documented source-aware path.')

def parseform(h):
 n=int(h.headers.get('Content-Length','0'));b=h.rfile.read(n);ct=h.headers.get('Content-Type','')
 if ct.startswith('application/x-www-form-urlencoded'):return {k:v[0] for k,v in parse_qs(b.decode()).items()},None
 if not ct.startswith('multipart/form-data'):raise ValueError('Use a form submission with an optional CSV/XLSX market-data file.')
 msg=BytesParser(policy=policy.default).parsebytes(b'Content-Type: '+ct.encode()+b'\r\n\r\n'+b);fields={};up=None
 for part in msg.iter_parts():
  name=part.get_param('name',header='content-disposition');fn=part.get_filename();data=part.get_payload(decode=True)or b''
  if name and fn and name=='market_file' and data:up=(Path(fn).name,data)
  elif name:fields[name]=data.decode('utf-8',errors='replace')
 return fields,up
def start(ticker,cmd,temp):
 jid=secrets.token_urlsafe(12)
 with LOCK:JOBS[jid]={'state':'running','message':"Santa's little analysts are working…",'started':time.time(),'completed':None,'output':[],'run':None}
 def work():
  s=JOBS[jid]
  try:
   env=os.environ.copy();env['PYTHONUNBUFFERED']='1';p=subprocess.Popen(cmd,cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
   for line in p.stdout:
    with LOCK:s['output'].append(line.rstrip())
   code=p.wait();latest=max((x for x in RUNS.glob(ticker.lower()+'-*')if x.is_dir()),default=None,key=lambda x:x.stat().st_mtime)
   with LOCK:s.update(run=latest.name if latest else None,completed=time.time(),state='complete' if code==0 else 'failed',message='Research complete. Verification results are ready.' if code==0 else 'The desk stopped. Review the saved output and intermediate results.')
  except Exception as x:
   with LOCK:s.update(state='failed',message=f'The desk could not start: {x}',completed=time.time())
  finally:
   if temp:shutil.rmtree(temp,ignore_errors=True)
 threading.Thread(target=work,daemon=True).start();return jid
class H(BaseHTTPRequestHandler):
 def reply(self,code,body):self.send_response(code);self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(page(body))
 def do_GET(self):
  u=urlparse(self.path);q=parse_qs(u.query)
  if u.path.startswith('/assets/local-only/'):
   p=ASSETS/Path(u.path).name
   if p.is_file():self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0]or'application/octet-stream');self.end_headers();self.wfile.write(p.read_bytes())
   else:self.send_error(404)
   return
  if u.path=='/api/job':
   with LOCK:s=JOBS.get(q.get('job',[''])[0])
   if not s:self.send_response(404);self.end_headers();self.wfile.write(b'{}');return
   now=s['completed']or time.time();out={'state':s['state'],'message':s['message'],'elapsed':f"{now-s['started']:.1f}s",'completed_at':datetime.fromtimestamp(s['completed']).astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')if s['completed']else None,'output':'\n'.join(s['output'][-500:]),'run':s['run']};self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(json.dumps(out).encode());return
  p=folder(q.get('run',[''])[0]);f=q.get('file',[''])[0]
  if p and f in ARTIFACTS and(p/f).is_file():
   raw=(p/f).read_text();content=md(raw)if f.endswith('.md')else'<pre>'+e(raw)+'</pre>';self.reply(200,f'<section class="result"><p><a href="/?run={quote(p.name)}">← Return to run</a></p><section class="tabs"><section class="pane active"><article class="report"><h2>{e(f)}</h2>{content}</article></section></section></section>')
  elif p:self.reply(200,runview(p))
  else:self.reply(200,home())
 def do_POST(self):
  temp=None
  try:
   d,up=parseform(self);ticker=d.get('ticker','').upper().strip();peers=d.get('peers','').upper().replace(' ','');price,date,source=(d.get(x,'').strip()for x in ['price','price_date','price_source']);release_url=d.get('earnings_release_url','').strip();acceptance=d.get('sec_acceptance_time','').strip();manual=(price,date,source)
   def bad(t):self.reply(400,f'<section class="result"><section class="status failure"><h2>Request needs attention</h2><p>{e(t)}</p></section></section>')
   if not re.fullmatch(r'[A-Z]{1,6}',ticker):bad('Use a 1–6 letter ticker.');return
   if up and any(manual):bad('Use either an LSEG file or a manual close, date, and source.');return
   if any(manual)and not all(manual):bad('Enter the manual close, date, and source together.');return
   if peers and not re.fullmatch(r'[A-Z]{1,6}(,[A-Z]{1,6})+',peers):bad('Enter at least two 1–6 letter peer tickers, separated by commas.');return
   cmd=[sys.executable,str(ROOT/'one_desk.py'),ticker]
   if peers:cmd+=['--peers',peers]
   if up:
    if Path(up[0]).suffix.lower()not in{'.csv','.xlsx'}:bad('Market data must be a CSV or XLSX file.');return
    temp=Path(tempfile.mkdtemp(prefix='fin67110-market-'));x=temp/up[0];x.write_bytes(up[1]);cmd+=['--market-file',str(x)]
   elif all(manual):
    try:
     if float(price)<=0:raise ValueError
    except ValueError:bad('Official close must be a positive number.');return
    cmd+=['--price',price,'--price-date',date,'--price-source',source]
   if release_url:cmd+=['--earnings-release-url',release_url]
   if acceptance:cmd+=['--sec-acceptance-time',acceptance]
   jid=start(ticker,cmd,temp);temp=None;self.reply(202,f'<section class="result"><section class="status"><h2 class="sabrina only">Unwrapping your research…</h2><h2 class="professor only">Research in progress</h2><p id="job-state">Preparing the desk…</p><div id="job-facts" class="facts"></div><pre id="job-log" class="joblog">Preparing the desk…</pre><div id="job-open"></div></section></section><section data-job="{e(jid)}" hidden></section>')
  except ValueError as x:self.reply(400,f'<section class="result"><section class="status failure"><h2>Request needs attention</h2><p>{e(x)}</p></section></section>')
  finally:
   if temp:shutil.rmtree(temp,ignore_errors=True)
if __name__=='__main__':
 s=ThreadingHTTPServer(('127.0.0.1',8000),H);print('Open http://127.0.0.1:8000');s.serve_forever()
