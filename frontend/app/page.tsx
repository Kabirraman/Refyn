"use client";
import {useEffect,useState,type FormEvent,type ReactNode} from "react";
import {Activity,ArrowLeft,ArrowRight,ArrowUpRight,BookOpen,ChartNoAxesColumnIncreasing,ChevronRight,Command,Eye,EyeOff,FileText,GitBranch,GitPullRequest,LayoutDashboard,LogOut,Menu,Moon,Plus,Search,Settings2,ShieldCheck,Sun,X} from "lucide-react";
import {Button} from "./ui/button";
import {BenchmarkSummary,StaticLanguageBenchmark,ImportRepository,ProjectTools,RunTools,request,useData,MODEL_PREFERENCE} from "./workspace-tools";

type Repo={id:string;repository_url:string;commit_sha?:string;languages:string[];file_count:number;analysis_status?:string;updated_at?:string};
type Job={id:string;status:string;stage:string;created_at:string;attempts:number;modernization?:boolean;repository_url?:string;error_code?:string};
type Data={repositories:Repo[];activity:Job[];counts:{repositories:number;runs:number;verified:number;review:number}};
type Config={operator:string;provider_configured:boolean;provider_model:string;default_provider_model:string;fallback_provider_model?:string;execution_backend:string;repository_approvals:string[];configured_allowlist:string[];limits:{bytes:number;clone_bytes?:number;files:number;lines:number;ai_context_bytes?:number};scanner_inventory?:{tools:Record<string,{status:string;version:string|null}>;languages:Record<string,{scanners:string[];runtime:boolean}>}};
type Theme="dark"|"light";
const links=[["overview","Overview",LayoutDashboard],["repositories","Repositories",BookOpen],["runs","Modernization Runs",GitPullRequest],["reports","Reports",FileText],["benchmarks","Benchmarks",ChartNoAxesColumnIncreasing],["settings","Settings",Settings2]] as const;
const repoTabs=["Overview","Files","Analysis","Migration Plan","Code Changes","Verification","Activity"];
const runTabs:Record<string,string>={"Migration Plan":"Plan","Code Changes":"Diff",Verification:"Verification"};
const label=(v:string)=>v.toLowerCase().replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const name=(url:string)=>url.replace(/^https:\/\/github\.com\//,"").replace(/\.git$/,"");
const date=(v?:string)=>v?new Date(v).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}):"—";

function Logo(){return <span className="wordmark"><span className="brand-mark"><Command size={18}/></span>Refyn</span>}
function Status({value}:{value:string}){
 const tone=["ANALYZED","COMPLETED","STATIC_REVIEW_READY","PARTIAL_MODERNIZATION","NO_CHANGES_REQUIRED","SANDBOX_VERIFIED","APPROVED","EXPORTED"].includes(value)?"completed":["FAILED","INTERRUPTED","REJECTED"].includes(value)?"failed":value==="CANCELLED"?"cancelled":["QUEUED","MANUAL_REVIEW_REQUIRED","VERIFICATION_PENDING"].includes(value)?"pending":"running";
 return <span className="badge" data-state={tone}><i aria-hidden="true"/>{value==="VERIFICATION_PENDING"?"Runtime verification pending":label(value)}</span>;
}
function Empty({title,detail}:{title:string;detail?:string}){return <div className="empty"><span className="empty-icon"><GitBranch size={17}/></span><strong>{title}</strong>{detail&&<p>{detail}</p>}</div>}
function Loading(){return <div className="skeleton" aria-label="Loading" role="status"><span/><span/><span/></div>}
function Heading({title,detail,action}:{title:string;detail?:string;action?:ReactNode}){return <div className="page-heading"><div><h1>{title}</h1>{detail&&<p>{detail}</p>}</div>{action}</div>}
function AppShell({view,crumb,theme,toggle,disconnect,operator,api,worker,children}:{view:string;crumb?:string;theme:Theme;toggle:()=>void;disconnect:()=>void;operator?:string;api?:boolean;worker?:boolean;children:ReactNode}){
 const [collapsed,setCollapsed]=useState(false);
 return <div className="application" data-collapsed={collapsed}><a className="skip-link" href="#main-content" onClick={e=>{e.preventDefault();document.getElementById("main-content")?.focus();}}>Skip to content</a>
 <header className="topbar"><button className="icon-button" aria-label="Toggle sidebar" aria-expanded={!collapsed} onClick={()=>setCollapsed(!collapsed)}><Menu size={18}/></button><a href="#overview" aria-label="Refyn overview"><Logo/></a>
 <nav className="breadcrumbs" aria-label="Breadcrumb"><span>Workspace</span><ChevronRight size={13}/><a href={"#"+view}>{links.find(x=>x[0]===view)?.[1]}</a>{crumb&&<><ChevronRight size={13}/><strong>{crumb}</strong></>}</nav>
 <div className="top-actions"><button className="icon-button" title="Toggle theme" aria-label={theme==="dark"?"Switch to light theme":"Switch to dark theme"} onClick={toggle}>{theme==="dark"?<Sun size={17}/>:<Moon size={17}/>}</button><details className="operator"><summary aria-label="Operator menu">{(operator??"Operator")[0].toUpperCase()}</summary><div className="operator-menu"><strong>{operator??"Operator"}</strong><button onClick={disconnect}><LogOut size={15}/> Disconnect</button></div></details></div></header>
 <aside className="sidebar"><div className="workspace-name"><span className="workspace-mark"><GitBranch size={17}/></span><span><strong>Workspace</strong><small>Repository modernization</small></span></div><nav aria-label="Workspace navigation"><p className="nav-caption">Workspace</p>{links.map(([id,title,Icon])=><div key={id}>{id==="settings"&&<p className="nav-caption system-caption">System</p>}<a title={title} aria-label={title} aria-current={view===id?"page":undefined} href={"#"+id}><Icon size={17}/><span>{title}</span></a></div>)}</nav>
 <div className="sidebar-footer"><a href="#settings" aria-label="Service diagnostics"><i className={"service-dot "+(api&&worker?"online":"")}/><span>{api===undefined?"Checking services":!api?"API unavailable":worker?"Services online":"Worker unavailable"}</span></a></div></aside><main id="main-content" className="main-content" tabIndex={-1}>{children}</main></div>;
}
function Repositories({items,filter=false}:{items:Repo[];filter?:boolean}){
 const [query,setQuery]=useState(""),[lang,setLang]=useState(""),[status,setStatus]=useState("");
 const visible=items.filter(r=>name(r.repository_url).toLowerCase().includes(query.toLowerCase())&&(!lang||r.languages.includes(lang))&&(!status||r.analysis_status===status));
 return <>{filter&&<div className="filters"><label className="search-field"><Search size={16}/><input aria-label="Search repositories" placeholder="Find a repository…" value={query} onChange={e=>setQuery(e.target.value)}/></label><select aria-label="Language" value={lang} onChange={e=>setLang(e.target.value)}><option value="">All languages</option>{[...new Set(items.flatMap(r=>r.languages))].map(v=><option key={v}>{v}</option>)}</select><select aria-label="Analysis status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option>{[...new Set(items.flatMap(r=>r.analysis_status?[r.analysis_status]:[]))].map(v=><option key={v} value={v}>{label(v)}</option>)}</select></div>}
 <div className="panel">{visible.length?visible.map(r=><a key={r.id} className="repo-row" href={"#repositories/"+r.id}><span className="row-icon"><BookOpen size={16}/></span><span className="row-body"><strong>{name(r.repository_url)}</strong><span>{r.languages.length?r.languages.map(label).join(", "):"Languages pending"} <span className="meta-divider">·</span> {r.file_count} indexed files</span></span><span className="row-trailing">{r.analysis_status&&<Status value={r.analysis_status}/>}<small>{date(r.updated_at)}</small></span><ChevronRight className="row-chevron" size={16}/></a>):<Empty title={items.length?"No matching repositories":"No repositories yet"} detail={items.length?"Adjust your search or filters.":"Import a public GitHub repository to get started."}/>}</div></>;
}
function Jobs({jobs,open}:{jobs:Job[];open:(id:string)=>void}){
 return <div className="panel table-scroll">{jobs.length?<table><thead><tr>{["Run","Status","Stage","Started","Attempts",""].map((v,i)=><th key={i} aria-label={v?undefined:"Actions"}>{v}</th>)}</tr></thead><tbody>{jobs.map(j=><tr key={j.id}><td><strong>{j.repository_url?name(j.repository_url):j.modernization?"Modernization":"Repository import"}</strong>{j.error_code&&<small className="table-note">{label(j.error_code)}</small>}</td><td><Status value={j.status}/></td><td>{label(j.stage)}</td><td>{date(j.created_at)}</td><td>{j.attempts}</td><td>{j.modernization&&<button className="compact" onClick={()=>open(j.id)}>Open run</button>}</td></tr>)}</tbody></table>:<Empty title="No runs yet" detail="Job history will appear here."/>}</div>;
}
function Repository({repo,theme}:{repo:Repo;theme:Theme}){
 const [tab,setTab]=useState("Overview"),[run,setRun]=useState(""),[error,setError]=useState("");
 const jobs=useData<Job[]>("projects/"+repo.id+"/jobs","",true);
 const picked=run||jobs?.data?.find(j=>j.modernization)?.id;
 const failedImport=jobs?.data?.find(job=>!job.modernization&&job.status==="FAILED");
 const [retrying,setRetrying]=useState(false);
 async function retryImport(jobId:string) {
  setRetrying(true);
  setError("");
  try {
   const response=await request("imports/"+jobId+"/retry","",{method:"POST"});
   const queued=await response.json();
   location.hash="repositories/"+queued.project_id;
  } catch (error) {
   setError(String(error));
  } finally {
   setRetrying(false);
  }
 }
 return <><a href="#repositories" className="back-link"><ArrowLeft size={15}/> Repositories</a>
 <Heading title={name(repo.repository_url)} action={<a className="button-link" href={repo.repository_url.replace(/\.git$/,"")} target="_blank" rel="noreferrer">View on GitHub <ArrowUpRight size={14}/></a>}/>
 {failedImport&&<button disabled={retrying} onClick={()=>void retryImport(failedImport.id)}>{retrying?"Retrying…":"Retry import"}</button>}
 <div className="repository-meta">{repo.analysis_status&&<Status value={repo.analysis_status}/>}<span><GitBranch size={15}/><code title={repo.commit_sha}>{repo.commit_sha?.slice(0,10)??"Commit pending"}</code></span><span>{repo.languages.map(label).join(", ")||"Languages pending"}</span><span>{repo.file_count} files</span></div>
 <nav className="tabs" aria-label="Repository sections">{repoTabs.map(t=><button key={t} aria-pressed={tab===t} onClick={()=>setTab(t)}>{t}</button>)}</nav>
 {["Overview","Files","Analysis"].includes(tab)&&<ProjectTools key={tab} id={repo.id} token="" view={tab} theme={theme} runId={picked} started={id=>{setRun(id);setTab("Activity");}}/>}
 {(tab==="Overview"||tab==="Activity")&&<><div className="section-title"><h2>{tab==="Overview"?"Recent activity":"Job history"}</h2></div>{jobs?.error?<p role="alert" className="notice danger">{jobs.error}</p>:jobs?.data?<Jobs jobs={tab==="Overview"?jobs.data.slice(0,5):jobs.data} open={id=>{setRun(id);setTab("Activity");}}/>:<Loading/>}</>}
 {tab==="Activity"&&picked&&<RunTools key={picked} id={picked} token="" theme={theme}/>}
 {runTabs[tab]&&(picked?<RunTools key={picked+tab} id={picked} token="" view={runTabs[tab]} theme={theme}/>:<div className="panel"><Empty title="No run evidence yet" detail="Start modernization from the repository overview."/></div>)}
 {tab==="Overview"&&<div className="repository-actions"><button className="danger-button" onClick={async()=>{if(!confirm("Remove this repository from your workspace?"))return;try{await request("projects/"+repo.id,"",{method:"DELETE"});location.hash="repositories";}catch(e){setError(String(e));}}}>Remove repository</button></div>}
 {error&&<p role="alert" className="notice danger">{error}</p>}</>;
}
function GeminiSettings({config}:{config?:Config}) {
 const [model,setModel]=useState("");
 const [feedback,setFeedback]=useState("");
 const [busy,setBusy]=useState(false);
 useEffect(()=>{queueMicrotask(()=>setModel(localStorage.getItem(MODEL_PREFERENCE)??""));},[]);
 async function save(event:FormEvent<HTMLFormElement>) {
   event.preventDefault();
   const selected=model.trim();
   if(selected)localStorage.setItem(MODEL_PREFERENCE,selected);
   else localStorage.removeItem(MODEL_PREFERENCE);
   setBusy(true);setFeedback("");
   try {
     const response=await request("workspace/gemini/test","",{method:"POST",body:JSON.stringify({model:selected||null})});
     const result=await response.json();
     setFeedback("Connected to "+result.model+". Structured JSON validated.");
   } catch(error) {setFeedback(String(error));}
   finally {setBusy(false);}
 }
 return <section className="panel settings-section"><h2>Gemini model</h2><p>Choose a model for new runs and retries. An empty field uses the service default.</p>
   <form onSubmit={save}>
    <label htmlFor="provider-model">Model ID</label>
    <input id="provider-model" list="gemini-models" value={model} onChange={e=>setModel(e.target.value)} pattern="gemini-[a-z0-9][a-z0-9.\-]{0,70}" placeholder={config?.provider_model ?? "gemini-3.5-flash-lite"}/>
    <datalist id="gemini-models">{[...new Set([config?.default_provider_model??"gemini-3.5-flash-lite",config?.provider_model??"gemini-3.5-flash-lite"])].map(v=><option key={v} value={v}/>)}</datalist>
    <p>The test sends a small JSON probe without repository content.</p><p>Fallback {config?.fallback_provider_model ? <code>{config.fallback_provider_model}</code> : "disabled"}</p>
    <div className="actions"><Button type="submit" disabled={busy}>{busy?"Testing…":"Save and test connectivity"}</Button><Button variant="outline" disabled={busy} onClick={()=>{setModel("");localStorage.removeItem(MODEL_PREFERENCE);setFeedback("Service default selected.");}}>Use service default</Button></div>
   </form>
   {feedback&&<p role="status">{feedback}</p>}
 </section>;
}
function Settings({config,api,worker,theme,toggle}:{config?:Config;api?:boolean;worker?:boolean;theme:Theme;toggle:()=>void}){
 return <><Heading title="Settings" detail="Workspace preferences and service configuration."/><div className="settings-grid"><GeminiSettings config={config}/>
 <section className="panel settings-section"><h2>Workspace</h2><dl><dt>Operator</dt><dd>{config?.operator??"Unavailable"}</dd><dt>Authentication</dt><dd>Operator session</dd><dt>Appearance</dt><dd><button onClick={toggle}>{label(theme)} theme · Change</button></dd></dl></section>
 <section className="panel settings-section"><h2>Service diagnostics</h2><dl><dt>API and database</dt><dd>{api===undefined?"Checking":api?"Ready":"Unavailable"}</dd><dt>Worker</dt><dd>{worker===undefined?"Checking":worker?"Available":"Offline"}</dd><dt>Gemini</dt><dd>{config?config.provider_configured?"Configured":"Key missing":"Unknown"}</dd><dt>Execution backend</dt><dd>{label(config?.execution_backend??"Unknown")}</dd></dl><p>Run <code>status.bat</code> for local diagnostics.</p></section>
 <section className="panel settings-section"><h2>Repository approvals</h2>{config?.repository_approvals.length?<ul>{config.repository_approvals.map(url=><li key={url}><code>{name(url)}</code></li>)}</ul>:<p>No operator approvals recorded.</p>}{!!config?.configured_allowlist.length&&<p>Configured allowlist: {config.configured_allowlist.join(", ")}</p>}<a href="#repositories">Manage imports <ArrowRight size={14}/></a></section>
 <section className="panel settings-section"><h2>Scanner configuration</h2>
 {config?.scanner_inventory?<><dl>{Object.entries(config.scanner_inventory.tools).map(([name,tool])=>
 <div key={name}><dt>{name}</dt><dd>{label(tool.status)}{tool.version?" · "+tool.version:""}</dd></div>)}</dl>
 <p>Open a repository analysis to see which scanners completed.</p>
 {Object.values(config.scanner_inventory.tools).some(tool=>tool.status==="unavailable")&&<p>Run <code>setup.bat</code> to provision supported optional tools on Windows.</p>}</>:<p>Scanner inventory unavailable.</p>}</section>
 <section className="panel settings-section"><h2>Repository limits</h2>
 {config?.limits&&<dl><dt>Indexed files</dt><dd>{config.limits.files}</dd><dt>Indexed lines</dt><dd>{config.limits.lines.toLocaleString()}</dd><dt>Inventory bytes</dt><dd>{config.limits.bytes.toLocaleString()}</dd><dt>Clone bytes</dt><dd>{config.limits.clone_bytes?.toLocaleString()??"Unavailable"}</dd><dt>AI context bytes</dt><dd>{config.limits.ai_context_bytes?.toLocaleString()??"Unavailable"}</dd></dl>}</section>
 <section className="panel settings-section"><h2>Runtime verification</h2><p>Analysis consent permits static inspection. Runtime verification requires a reviewed bundle and an available runner.</p><p>Production export requires sandbox verification and revision approval.</p></section></div></>;
}
function ImportDialog({close,limits,done}:{close:()=>void;limits?:Config["limits"];done:(id:string)=>void}){
 const [dialog,setDialog]=useState<HTMLDialogElement|null>(null);
 useEffect(()=>{if(dialog&&!dialog.open)dialog.showModal();},[dialog]);
 return <dialog ref={setDialog} onCancel={close} aria-labelledby="import-title"><div className="dialog-header"><div><h2 id="import-title">Import a repository</h2><p>Clone a public GitHub repository for static analysis.</p></div><button aria-label="Close import" className="icon-button" onClick={close}><X size={17}/></button></div>
 {limits&&<p className="limit-note">Limits: {(limits.bytes/1048576).toLocaleString()} MiB, {limits.files} indexed files, {limits.lines.toLocaleString()} total indexed lines.</p>}<ImportRepository token="" done={done}/></dialog>;
}
export default function Console(){
 const [connected,setConnected]=useState(false),[authError,setAuthError]=useState(""),[busy,setBusy]=useState(false),[show,setShow]=useState(false);
 const [theme,setTheme]=useState<Theme>("dark"),[route,setRoute]=useState("overview"),[importing,setImporting]=useState(false),[toast,setToast]=useState("");
 useEffect(()=>{
   const controller=new AbortController();
   const change=()=>setRoute(location.hash.slice(1)||"overview");
   queueMicrotask(()=>{if(!controller.signal.aborted){change();if(localStorage.getItem("refyn-theme")==="light")setTheme("light");}});
   window.addEventListener("hashchange",change);
   fetch("/api/v1/session",{cache:"no-store",signal:controller.signal}).then(r=>{if(r.ok)setConnected(true);}).catch(()=>{});
   return ()=>{controller.abort();window.removeEventListener("hashchange",change);};
 },[]);
 useEffect(()=>{document.documentElement.dataset.theme=theme;},[theme]);
 useEffect(()=>{if(toast){const id=setTimeout(()=>setToast(""),4200);return ()=>clearTimeout(id);}},[toast]);
 const summary=useData<Data>(connected?"workspace":"","",true), config=useData<Config>(connected?"workspace/settings":"","",true);
 const worker=useData<{available:boolean}>(connected?"worker/status":"","",true), health=useData<{status:string}>(connected?"health/ready":"","",true);
 const api=health?health.data?.status==="ready":undefined, workerUp=worker?.data?.available;
 const [section,id]=route.split("/");
 const view=links.some(x=>x[0]===section)?section:"overview";
 const data=summary?.data, repo=data?.repositories.find(r=>id===r.id);
 const latest=[...(data?.repositories??[])].sort((a,b)=>(b.updated_at??"").localeCompare(a.updated_at??"")).slice(0,5);
 function toggle(){const next=theme==="dark"?"light":"dark";setTheme(next);localStorage.setItem("refyn-theme",next);}
 async function connect(event:FormEvent<HTMLFormElement>){
   event.preventDefault();const form=event.currentTarget;const token=String(new FormData(form).get("token")).trim();
   setBusy(true);setAuthError("");
   try{await request("session",token,{method:"POST"});form.reset();setConnected(true);}catch(e){setAuthError(String(e));}finally{setBusy(false);}
 }
 async function disconnect(){
   try{await request("session","",{method:"DELETE"});setConnected(false);setAuthError("");}catch(e){setToast(String(e));}
 }
 if(!connected)return <main className="auth-shell"><form className="auth-form panel" onSubmit={connect}><Logo/><h1>Connect your workspace</h1><p>Import repositories, inspect analysis, and review modernization runs.</p><label htmlFor="token">Access token</label><div className="input-group"><input id="token" name="token" type={show?"text":"password"} required minLength={32} maxLength={128} spellCheck={false} autoComplete="off" aria-describedby="token-help"/><button className="icon-button" type="button" aria-label={show?"Hide token":"Show token"} onClick={()=>setShow(!show)}>{show?<EyeOff size={17}/>:<Eye size={17}/>}</button></div><p className="field-help" id="token-help">Retrieve your operator token with <code>token.bat</code>.</p>{authError&&<p role="alert" className="notice danger">{authError}</p>}<Button type="submit" disabled={busy}>{busy?"Connecting…":"Connect"}<ArrowRight size={16}/></Button></form></main>;
 const importAction=<Button onClick={()=>setImporting(true)}><Plus size={16}/> Import repository</Button>;
 return <AppShell view={view} crumb={repo?name(repo.repository_url):id?.slice(0,8)} theme={theme} toggle={toggle} disconnect={disconnect} operator={config?.data?.operator} api={api} worker={workerUp}>
 {summary?.error&&<p role="alert" className="notice danger">{summary.error}</p>}
 {workerUp===false&&<div className="notice warning"><Activity size={16}/><span><strong>Background worker offline</strong> · Queued jobs wait for a worker. Check <code>status.bat</code>.</span></div>}
 {view==="overview"&&<><Heading title="Workspace overview" detail="Track repository analysis, modernization runs, and revisions awaiting review." action={importAction}/>
 <div className="overview-metrics">{([["repositories","Repositories","In this workspace",BookOpen,"repositories"],["runs","Modernization runs","Tracked workflow runs",GitPullRequest,"runs"],["verified","Verified revisions","Passed sandbox verification",ShieldCheck,"reports"],["review","Pending review","Ready for human review",FileText,"reports"]] as const).map(([key,title,caption,Icon,to])=><a key={key} href={"#"+to} className="metric panel"><span><Icon size={16}/>{title}<ArrowUpRight size={14}/></span><strong>{data?.counts[key]??"—"}</strong><small>{caption}</small></a>)}</div>
 <div className="section-title"><h2>Recent repositories</h2><a href="#repositories">All repositories <ArrowRight size={14}/></a></div>{data?<Repositories items={latest}/>:<Loading/>}
 <div className="section-title"><h2>Modernization activity</h2><a href="#runs">All runs <ArrowRight size={14}/></a></div>{data?<Jobs jobs={data.activity.slice(0,5)} open={j=>{location.hash="runs/"+j;}}/>:<Loading/>}
 <div className="workspace-health"><Activity size={16}/><strong>Service status</strong><span>API {api===undefined?"checking":api?"ready":"unavailable"}</span><span>Worker {workerUp===undefined?"checking":workerUp?"available":"offline"}</span><a href="#settings">Diagnostics <ChevronRight size={14}/></a></div></>}
 {view==="repositories"&&(id?repo?<Repository key={repo.id} repo={repo} theme={theme}/>:data?<div className="panel"><Empty title="Repository still being registered"/></div>:<Loading/>:<><Heading title="Repositories" detail="Browse source snapshots and analysis status." action={importAction}/>{data?<Repositories items={data.repositories} filter/>:<Loading/>}</>)}
 {(view==="reports"||view==="runs")&&<><Heading title={id?(view==="reports"?"Revision report":"Modernization run"):(view==="reports"?"Reports":"Modernization runs")} detail={view==="reports"?"Review verification evidence and download approved revisions.":"Monitor agent execution and inspect candidate evidence."}/>{id?<RunTools key={route} id={id} token="" theme={theme} view={view==="reports"?"Report":undefined}/>:data?<Jobs jobs={data.activity} open={j=>{location.hash=view+"/"+j;}}/>:<Loading/>}</>}
 {view==="benchmarks"&&<><Heading title="Benchmarks" detail="Recorded evaluations of curated legacy Python fixtures."/><BenchmarkSummary token=""/><StaticLanguageBenchmark token=""/></>}
 {view==="settings"&&<Settings config={config?.data} api={api} worker={workerUp} theme={theme} toggle={toggle}/>}
 {importing&&<ImportDialog close={()=>setImporting(false)} limits={config?.data?.limits} done={j=>{setImporting(false);setToast("Repository import queued.");location.hash="repositories/"+j;}}/>}
 {toast&&<div className="toast" role="status">{toast}<button className="icon-button" aria-label="Dismiss message" onClick={()=>setToast("")}><X size={16}/></button></div>}
 </AppShell>;
}
