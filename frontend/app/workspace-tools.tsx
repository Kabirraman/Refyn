"use client";

import { useEffect, useState, type FormEvent } from "react";
import dynamic from "next/dynamic";
import { Button } from "./ui/button";
import { GitCompare } from "lucide-react";
import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis, Tooltip } from "recharts";

async function loadMonaco() {
  const monaco = await import("@monaco-editor/react");
  monaco.loader.config({ paths: { vs: "/monaco" } });
  return monaco;
}
const Editor = dynamic(() => loadMonaco().then(module => module.default));
const DiffEditor = dynamic(() => loadMonaco().then(module => module.DiffEditor));
type Data = Record<string, unknown>;
type Source = { path: string; language: string; source: string };
type Analysis = { snapshot: (Data & {commit_sha?:string;scope?:{directories:string[];files:string[];languages:string[]};counts?:Record<string,number>}) | null; files: { path: string; analysis: Data; scan: { findings: Finding[]; metrics: { maintainability_index:number|null; blocks:{name:string;complexity:number}[] } | null; status: Record<string,string>; scanner_states?:Record<string,string>; versions?:Record<string,string> } }[] };
type Finding = { language?:string; path: string; line: number; severity: string; tool: string; rule: string; message: string };
type Receipt = { backend?:string; runtime?:string; compiled: boolean; passed: number; failed?:number; collected: number; coverage: number | null; coverage_summary?: { branch_percent?: number | null } };
type Task = {id:string; priority:number; path:string; change:string; risk:string; testing:string[]; dependencies:string[]; references:string[]; strategy:string};
type FindingDelta = { available:boolean; complexity_delta?:number; maintainability_delta?:number|null; introduced?:Finding[]; resolved?:Finding[]; remaining?:number };
type CandidateEvidence = {
  execution: Receipt | null;
  static_status?: string;
  tree_sitter_checks?: Record<string, {grammar:string;valid:boolean}>;
  candidate_integrity?: {verified:boolean;sha256:string};
  syntax?: Record<string, {ast:boolean; compiled:boolean; runtime:string}>;
  static_summary?: {available:boolean; original:number; resolved:number; introduced:number; remaining:number; candidate:number; net_reduction:number};
  cleanup?: Record<string, {passes:number; introduced_by_patch:Finding[]|null; resolved_by_cleanup:Finding[]|null; findings_before:number; findings_after:number}>;
  comparisons?: Record<string, Record<string,FindingDelta>>;
  test_bundle_integrity?: {verified:boolean; generated_file_count:number; sha256:string};
  test_diagnostics?: Record<string, {assertion_warnings:Finding[]; other_findings:Finding[]; scanner_status:Record<string,Record<string,string>>}>;
};
type Verification = { verification_status: string; revision_id: string | null; baseline: Receipt | null; candidate: CandidateEvidence | null; errors: string[]; runtime_pending: string | null; runtime_supported?:boolean; test_recommendations?:Data[]; runtime_provenance?: {source:string; repository:string; run_id:string; run_attempt:string} } & Data;

export const MODEL_PREFERENCE = "refyn-gemini-model";
function preferredModel() { return localStorage.getItem(MODEL_PREFERENCE) || undefined; }

export async function request(path: string, token: string, init?: RequestInit) {
  const response = await fetch("/api/v1/" + path, {
    ...init, cache: "no-store", headers: {
      ...(token ? {Authorization: "Bearer " + token} : {"X-Refyn-Session": "1"}),
      ...(init?.body ? { "Content-Type": "application/json" } : {})
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error((response.status === 401 ? "Token rejected or session expired." : body?.error?.message ?? body?.message) ?? "Request failed (HTTP " + response.status + ")");
  }
  return response;
}

async function download(path: string, token: string, filename: string) {
  const response = await request(path, token);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useData<T>(path: string, token: string, poll = false) {
  const [value, setValue] = useState<{path: string; data?: T; error?: string}>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const response = await request(path, token, { signal: controller.signal });
        const data: T = await response.json();
        if (!controller.signal.aborted) setValue({ path, data });
      } catch (error) {
        if (!controller.signal.aborted) setValue({ path, error: String(error) });
      } finally {
        if (poll && !controller.signal.aborted) timer = setTimeout(load, 4000);
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path, token, poll]);
  return value?.path === path ? value : undefined;
}

type Benchmark = {
  fixtures: number; candidate_scans: number; runtime_evaluated: number; sandbox_evaluated: number;
  repair_evaluated: number; repair_attempts: number;
  verified: number|null; regression_passed: number|null; regression_collected: number|null;
  net_reduction: number|null; resolved: number|null; new_security: number|null; new_high: number|null;
  complexity_delta: number|null; maintainability_delta: number|null; mean_seconds: number|null;
  tokens: number|null; unmetered_requests: number|null; provider_calls: number|null;
  cached_responses: number|null; repair_succeeded: number|null; heldout_failures: number|null;
};
type BenchmarkCase = {fixture:string; arm:string; status:string; reason:string|null; provenance:string|null};
type BenchmarkReport = {started:string; complete:boolean; model:string; runtime_mode:string; arms:Record<string,Benchmark>; cases:BenchmarkCase[]};
const benchmarkNames: Record<string,string> = {ruff:"Ruff-only", direct_llm:"Direct LLM", refyn_hybrid:"Refyn hybrid"};

function benchmarkRate(passed:number|null, collected:number|null) {
  return passed !== null && collected ? `${passed}/${collected} (${(100*passed/collected).toFixed(1)}%)` : "Pending";
}

export function BenchmarkSummary({token}:{token:string}) {
  const result=useData<BenchmarkReport>("benchmarks",token);
  const [metric,setMetric]=useState<"net_reduction"|"verified"|"mean_seconds"|"provider_calls">("net_reduction");
  const [downloadError,setDownloadError]=useState("");
  const chartNames={net_reduction:"Net static findings reduced",verified:"Sandbox-verified fixtures",mean_seconds:"Mean elapsed seconds",provider_calls:"Fresh API requests"};
  if(result?.error)return <p role="alert" className="notice danger">{result.error}</p>;
  if(!result?.data)return <p role="status">Loading recorded benchmark evidence…</p>;
  const evidence=result.data;
  const arms=Object.entries(evidence.arms);
  const chart=arms.filter(([,value])=>value[metric]!==null).map(([arm,value])=>({name:benchmarkNames[arm]??arm,value:value[metric]}));
  const show=(n:number|null,digits=0)=>n===null?"Pending":n.toLocaleString(undefined,{maximumFractionDigits:digits});
  return <>
    <div className="panel panel-padding">
      <p>Recorded {new Date(evidence.started).toLocaleString()} · {evidence.model} · Runtime {evidence.runtime_mode}</p>
      <p>{evidence.complete?"All fixture rows recorded.":"Partial artifact."} Rates reflect executed cases. Each fixture outcome shows its availability and source.</p>
      <Button variant="outline" onClick={()=>{
        setDownloadError("");
        void download("benchmarks/evidence",token,"refyn-benchmark.json").catch(error=>setDownloadError(String(error)));
      }}>Download raw JSON</Button>
      {downloadError && <p role="alert">{downloadError}</p>}
    </div>
    <div className="panel panel-padding">
      <label>Chart metric <select value={metric} onChange={event=>setMetric(event.target.value as typeof metric)}>
        {Object.entries(chartNames).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
      {chart.length ? <>
        <p>{chart.map(row=>`${row.name} ${show(row.value,3)}`).join(" · ")}</p>
        <div aria-hidden="true"><ResponsiveContainer width="100%" height={200}><BarChart data={chart}>
          <XAxis dataKey="name"/><YAxis/><Tooltip/><Bar dataKey="value" name={chartNames[metric]} fill="#69dfb6"/>
        </BarChart></ResponsiveContainer></div>
      </> : <p>No measured values for this metric.</p>}
    </div>
    <div className="section-title"><h2>Comparison</h2></div>
    <div className="panel table-scroll"><table><thead><tr>{["Approach","Static scans","Net findings reduced","New security / high","Complexity Δ","Maintainability Δ","Runtime fixtures","Sandbox verified","Regression passed","Held-out failures","Sandbox repairs","Repair attempts","Mean elapsed","Metered tokens / unmetered requests","Fresh API calls / cached responses"].map(v=><th scope="col" key={v}>{v}</th>)}</tr></thead>
      <tbody>{arms.map(([arm,v])=><tr key={arm}><th scope="row">{benchmarkNames[arm]??arm}</th><td>{v.candidate_scans}/{v.fixtures}</td><td>{show(v.net_reduction)}</td><td>{show(v.new_security)} / {show(v.new_high)}</td><td>{show(v.complexity_delta)}</td><td>{show(v.maintainability_delta,3)}</td><td>{v.runtime_evaluated}</td><td>{benchmarkRate(v.verified,v.sandbox_evaluated)}</td><td>{benchmarkRate(v.regression_passed,v.regression_collected)}</td><td>{show(v.heldout_failures)}</td><td>{benchmarkRate(v.repair_succeeded,v.repair_evaluated)}</td><td>{v.repair_attempts}</td><td>{v.mean_seconds===null?"Pending":show(v.mean_seconds,3)+" s"}</td><td>{show(v.tokens)} / {show(v.unmetered_requests)}</td><td>{show(v.provider_calls)} / {show(v.cached_responses)}</td></tr>)}</tbody>
    </table></div>
    <details className="panel panel-padding"><summary>Fixture outcomes ({evidence.cases.length})</summary><div className="table-scroll">
      <table><thead><tr>{["Fixture","Approach","Outcome","Source","Reason"].map(v=><th scope="col" key={v}>{v}</th>)}</tr></thead>
      <tbody>{evidence.cases.map(row=><tr key={row.fixture+":"+row.arm}><th scope="row">{row.fixture}</th><td>{benchmarkNames[row.arm]??row.arm}</td><td>{row.status.replaceAll("_"," ")}</td><td>{row.provenance??"—"}</td><td>{row.reason?.replaceAll("_"," ")??"—"}</td></tr>)}</tbody></table>
    </div></details>
  </>;
}

export function StaticLanguageBenchmark({token}:{token:string}) {
  const data=useData<{language_detection:number;checks:Record<string,number>;cases:{language:string;elapsed_ms:number;
    candidate_syntax:boolean;expected_rule:string;known_finding_detected:boolean|null;
    scanner_deltas:Record<string,FindingDelta>}[]}>("benchmarks/static-languages",token);
  return <section className="panel panel-padding"><h2>Five-language static benchmark</h2>
    {data?.error?<p role="alert">{data.error}</p>:data?.data?<>
      <p>Language detection {data.data.language_detection}/{data.data.cases.length} · {Object.entries(data.data.checks).map(([state,count])=>count+" "+state.toLowerCase()).join(" · ")}</p>
      <p>Hand-authored candidates evaluated with local scanners.</p>
      <div className="table-scroll"><table><thead><tr><th>Language</th><th>Known finding</th><th>Syntax</th><th>Changes by scanner</th><th>Elapsed</th></tr></thead>
      <tbody>{data.data.cases.map(row=><tr key={row.language}><th scope="row">{row.language}</th><td>{row.expected_rule} · {row.known_finding_detected===null?"Unavailable":row.known_finding_detected?"Detected":"Missed"}</td>
      <td>{row.candidate_syntax?"Passed":"Failed"}</td><td><ul>{Object.entries(row.scanner_deltas).map(([tool,delta])=><li key={tool}>{tool} · {!delta.available?"Unavailable":delta.complexity_delta!==undefined?"Complexity change "+delta.complexity_delta:(delta.resolved?.length??0)+" resolved / "+(delta.introduced?.length??0)+" introduced"}</li>)}</ul></td><td>{(row.elapsed_ms/1000).toFixed(2)} s</td></tr>)}</tbody></table></div>
    </>:<p role="status">Loading static benchmark…</p>}
  </section>;
}

function Evidence({ value }: { value: unknown }) {
  return value == null ? <p>No evidence recorded.</p> : <pre>{JSON.stringify(value, null, 2)}</pre>;
}

function isTestPath(path:string) {
  return /(^|[/_.-])(tests?|specs?|__tests__|fixtures)([/_.-]|$)|(?:Test|Tests)[.]java$/.test(path);
}

export function ImportRepository({ token, done }: { token: string; done: (id: string) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [preflight,setPreflight] = useState<{repository_url:string;limits:{bytes:number;files:number;lines:number}}>();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const repository_url = fields.get("repository_url");
    const approve_for_analysis = fields.has("approve_for_analysis");
    const scope = {
      directories: String(fields.get("directories") || "").split(",").map(value=>value.trim()).filter(Boolean),
      files: String(fields.get("files") || "").split(",").map(value=>value.trim()).filter(Boolean),
      languages: fields.getAll("languages"),
    };
    setBusy(true); setError("");
    try {
      const body=JSON.stringify({ repository_url, approve_for_analysis, scope });
      const submitter=(event.nativeEvent as SubmitEvent).submitter;
      if (submitter?.getAttribute("value")==="preflight") {
        const preview=await request("imports/preflight",token,{method:"POST",body});
        setPreflight(await preview.json());
        return;
      }
      const response = await request("projects", token, { method: "POST", body });
      form.reset(); done((await response.json()).project_id);
    } catch (error) { setError(String(error)); }
    finally { setBusy(false); }
  }
  return <form className="toolbar" onSubmit={submit}>
    <label htmlFor="repository_url">Public GitHub repository URL</label>
    <div className="actions"><input id="repository_url" name="repository_url" type="url" placeholder="https://github.com/owner/repository" required onChange={()=>setPreflight(undefined)}/>
    <Button type="submit" disabled={busy}>{busy ? "Checking…" : "Import repository"}</Button>
    <Button type="submit" value="preflight" variant="outline" disabled={busy}>Check repository</Button></div>
    {preflight&&<p role="status">Valid URL · <code>{preflight.repository_url}</code> · Limit {preflight.limits.files} files and {preflight.limits.lines.toLocaleString()} indexed lines. Counts are measured during import.</p>}
    <details><summary>Analysis scope</summary>
      <label>Directories, separated by commas<input name="directories" placeholder="src, lib"/></label>
      <label>Files, separated by commas<input name="files" placeholder="scripts/example.ts"/></label>
      <label>Languages<select name="languages" multiple>
        {["python","javascript","typescript","java","cpp"].map(language=><option key={language} value={language}>{language}</option>)}
      </select></label>
    </details>
    <label><input type="checkbox" name="approve_for_analysis"/> Approve this repository for static analysis only</label>
    {error && <p role="alert">{error}</p>}
  </form>;
}

type Folder = { folders: Map<string, Folder>; files: Source[] };

function FileTree({ files, current, select }: { files: Source[]; current?: string; select: (path: string) => void }) {
  const root: Folder = { folders: new Map(), files: [] };
  for (const file of files) {
    let folder = root;
    for (const part of file.path.split("/").slice(0, -1)) {
      let child = folder.folders.get(part);
      if (!child) {
        child = { folders: new Map(), files: [] };
        folder.folders.set(part, child);
      }
      folder = child;
    }
    folder.files.push(file);
  }
  function render(folder: Folder) {
    return <>
      {Array.from(folder.folders, ([name, child]) => <details key={name} open><summary>{name}/</summary>{render(child)}</details>)}
      {folder.files.map(file => <button key={file.path} title={file.path} onClick={() => select(file.path)} aria-current={current === file.path}>{file.path.split("/").at(-1)}</button>)}
    </>;
  }
  return <aside aria-label="Repository files">{render(root)}</aside>;
}

export function ProjectTools({ id, token, started, view, theme, runId }: { id:string; token:string; started:(id:string)=>void; view:string; theme:string; runId?:string }) {
  const [jump,setJump]=useState(false);
  const tab = jump ? "Files" : view;
  const [fileSearch,setFileSearch]=useState("");
  const [expanded,setExpanded]=useState(false);
  const [tool,setTool]=useState("");
  const [language,setLanguage]=useState("");
  const [fileKind,setFileKind]=useState("");
  const [order,setOrder]=useState<{column:keyof Finding; descending:boolean}>({column:"path",descending:false});
  const [line,setLine]=useState(1);
  const [path, setPath] = useState("");
  const [severity, setSeverity] = useState("");
  const [filter, setFilter] = useState("");
  const [consent, setConsent] = useState(false);
  const [mode,setMode]=useState<"modernization"|"multilanguage">("modernization");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const base = "projects/" + id;
  const index = useData<Source[]>(base + "/files", token, true);
  const analysis = useData<Analysis>(base + "/analysis", token, !index?.data?.length);
  const current = path || index?.data?.[0]?.path;
  const source = useData<Source>(tab === "Files" && current ? base + "/files?path=" + encodeURIComponent(current) : "", token);
  const details = analysis?.data?.files.find(file => file.path === current);
  const rows = analysis?.data?.files ?? [];
  const settings=useData<{provider_configured:boolean;scanner_inventory?:{languages:Record<string,{scanners:string[];runtime:boolean}>}}> (view==="Overview"?"workspace/settings":"",token);
  const recommendations=useData<{checkpoints:Data[]}>(view==="Analysis"&&runId?"jobs/"+runId+"/workflow":"",token);
  const engineAdvice=recommendations?.data?.checkpoints.find(item=>Array.isArray(item.recommendations))?.recommendations as {path:string;line:number;recommendation:string;source?:string;risk?:string}[]|undefined;
  const scanStates = rows.flatMap(file=>Object.values(file.scan?.scanner_states??file.scan?.status??{}));
  const completeScans=scanStates.filter(value=>value.toLowerCase()==="completed").length;
  const languages=[...new Set(index?.data?.map(file=>file.language)??[])];
  const allFindings = rows.flatMap(file => [
    ...(file.scan?.findings ?? []),
    ...((file.analysis.diagnostics as {kind:string; name:string; start_line:number}[] | undefined) ?? []).map(d => ({
      path:file.path,line:d.start_line,severity:"error",tool:"tree-sitter",rule:d.kind,message:d.name,
    })),
  ].map(f=>({...f,language:file.analysis.language as string})));
  const findings = allFindings.filter(f => (!severity || f.severity === severity) && (!tool || f.tool === tool)
    && (!language || language===f.language)
    && (!fileKind || (fileKind==="test")===isTestPath(f.path))
    && [f.path, f.rule, f.message].some(v=>v.toLowerCase().includes(filter.toLowerCase())))
    .sort((a,b)=>(order.column==="line"?a.line-b.line:String(a[order.column]).localeCompare(String(b[order.column]))) * (order.descending?-1:1));
  async function start() {
    setBusy(true); setNotice("");
    try {
      const response = await request(base + "/runs", token, { method: "POST", body: JSON.stringify({ mode, allow_provider_source: consent, provider_model: preferredModel() }) });
      started((await response.json()).job_id);
    } catch (error) { setNotice(String(error)); }
    finally { setBusy(false); }
  }
  return <div className="tools">
    {index?.error && <p role="alert">{index.error}</p>}
    {analysis?.error && <p role="alert">{analysis.error}</p>}
    {tab === "Files" && <div className="explorer">
      <div className="panel"><label className="file-search">Find a file<input value={fileSearch} onChange={e=>setFileSearch(e.target.value)} placeholder="Search files"/></label>
      <FileTree files={(index?.data??[]).filter(f=>f.path.toLowerCase().includes(fileSearch.toLowerCase()))} current={current} select={p=>{setPath(p);setLine(1);}}/></div>
      <div className="panel source-panel">
        {jump && <button className="compact" onClick={()=>setJump(false)}>Back to findings</button>}
        {source?.error ? <p role="alert">{source.error}</p> : source?.data ? <>
          <div className="editor-toolbar"><code>{source.data.path}</code><span className="muted">{source.data.language}</span><div className="actions"><button className="compact" onClick={()=>navigator.clipboard.writeText(source.data!.source).then(()=>setNotice("Source copied.")).catch(()=>setNotice("Clipboard unavailable."))}>Copy code</button><button className="compact" onClick={()=>setExpanded(!expanded)}>{expanded?"Reduce editor":"Expand editor"}</button></div></div>
          <Editor key={source.data.path+line} line={line} height={expanded?"73vh":"490px"} theme={theme==="light"?"light":"vs-dark"} language={source.data.language==="tsx"?"typescript":source.data.language} value={source.data.source} options={{readOnly:true,automaticLayout:true,minimap:{enabled:false},ariaLabel:"Original source"}}/>
        </> : <p className="panel-padding" role="status">{current?"Loading source...":"Files appear after import finishes."}</p>}
        {details&&<div className="panel-padding">{(["symbols","dependencies","diagnostics"] as const).map(key=>{
          const entries=details.analysis[key] as {name:string;kind:string;start_line:number}[]|undefined;
          return <details key={key}><summary>{key==="symbols"?"Symbols":key==="dependencies"?"Imports and dependencies":"Syntax diagnostics"} ({entries?.length??0})</summary>
            {entries?.length?<ul>{entries.map((entry,i)=><li key={i}><button className="link-button" onClick={()=>setLine(entry.start_line)}>{entry.name} / {entry.kind} / line {entry.start_line}</button></li>)}</ul>:<p>No entries recorded.</p>}</details>;
        })}<details><summary>Tree-sitter syntax details</summary><Evidence value={details.analysis.tree}/></details></div>}
      </div>
    </div>}
    {tab === "Analysis" && <>
      <div className="analysis-heading"><div><h2>Static findings</h2><p>{analysis?.data?allFindings.length+" recorded findings · "+completeScans+" of "+scanStates.length+" scanner checks completed":"Waiting for analysis"}</p></div><Button variant="outline" disabled={!analysis?.data?.snapshot?.source_hash} onClick={()=>download(base+"/analysis-report",token,"refyn-analysis.json").catch(e=>setNotice(String(e)))}>Download analysis JSON</Button></div>
      <div className="filters"><select aria-label="Filter finding language" value={language} onChange={e=>setLanguage(e.target.value)}><option value="">All languages</option>{languages.map(value=><option key={value}>{value}</option>)}</select>
      <select aria-label="Filter source category" value={fileKind} onChange={e=>setFileKind(e.target.value)}><option value="">All source</option><option value="production">Production</option><option value="test">Tests</option></select>
      <input aria-label="Search findings" placeholder="Search file, rule or description" value={filter} onChange={e=>setFilter(e.target.value)}/><select aria-label="Filter severity" value={severity} onChange={e=>setSeverity(e.target.value)}><option value="">All severities</option>{[...new Set(allFindings.map(f=>f.severity))].map(s=><option key={s}>{s}</option>)}</select><select aria-label="Filter tool" value={tool} onChange={e=>setTool(e.target.value)}><option value="">All tools</option>{[...new Set(allFindings.map(f=>f.tool))].map(t=><option key={t}>{t}</option>)}</select></div>
      <div className="panel table-scroll">{findings.length?<table><thead><tr>{([["severity","Severity"],["rule","Rule"],["tool","Tool"],["message","Description"],["path","File"],["line","Line"]] as const).map(([column,title])=><th key={column} aria-sort={order.column===column?(order.descending?"descending":"ascending"):"none"}><button className="table-sort" onClick={()=>setOrder({column,descending:order.column===column&&!order.descending})}>{title}</button></th>)}<th>Status</th></tr></thead><tbody>{findings.map((f,i)=><tr key={i}><td className={"severity-"+f.severity}>{f.severity}</td><td><code>{f.rule}</code></td><td>{f.tool}</td><td>{f.message}</td><td><button className="link-button" onClick={()=>{setPath(f.path);setLine(f.line);setJump(true);}}>{f.path}</button></td><td>{f.line}</td><td>{isTestPath(f.path)?"Test fixture":"Production"}</td></tr>)}</tbody></table>:<p className="panel-padding" role="status">{analysis?.data?(!scanStates.length||completeScans!==scanStates.length?"No matching recorded findings. Scanner coverage is incomplete.":"No matching findings."):"Awaiting analysis evidence."}</p>}</div>
      <details><summary>Complexity and scanner coverage</summary><div className="table-scroll"><table><thead><tr><th>File</th><th>Maintainability</th><th>Maximum block complexity and tool</th><th>Scanner status</th></tr></thead><tbody>
        {rows.map(f=><tr key={f.path}><td><code>{f.path}</code></td><td>{f.scan?.metrics?.maintainability_index?.toFixed(1)??"Unavailable"}</td><td>{f.scan?.metrics?.blocks?.length?Math.max(...f.scan.metrics.blocks.map(b=>b.complexity))+" · "+(f.scan.status.radon?"Radon":"Lizard"):"Unavailable"}</td><td>{Object.entries(f.scan?.scanner_states??f.scan?.status??{}).map(([tool,status])=>tool+" "+status.replaceAll("_"," ").toLowerCase()).join(", ")||"Unavailable"}</td></tr>)}
      </tbody></table></div></details>
      <details><summary>Modernization recommendations</summary>{engineAdvice?.length?<ul>{engineAdvice.map((advice,i)=><li key={i}><button className="link-button" onClick={()=>{setPath(advice.path);setLine(advice.line);setJump(true);}}>{advice.path}:{advice.line}</button><p>{advice.source==="ruff"?"Deterministic Ruff":"AI suggestion"}{advice.risk?" · "+advice.risk+" risk":""} · {advice.recommendation}</p></li>)}</ul>:<p>No recommendations recorded for this run.</p>}</details>
    </>}
    {tab==="Overview"&&analysis?.data?.snapshot&&<section className="panel panel-padding"><h2>Analysis coverage</h2>
      {analysis.data.snapshot.counts&&<p>{analysis.data.snapshot.counts.indexed_files} indexed files · {analysis.data.snapshot.counts.indexed_lines} source lines · {analysis.data.snapshot.counts.repository_files} repository files</p>}
      <p>Scope · {[...(analysis.data.snapshot.scope?.directories??[]),...(analysis.data.snapshot.scope?.files??[]),...(analysis.data.snapshot.scope?.languages??[])].join(", ")||"All eligible source"}</p>
      <ul>{languages.map(value=>{
        const capability=settings?.data?.scanner_inventory?.languages[value];
        return <li key={value}>{value} · {capability?.scanners.join(", ")||"Scanner inventory pending"} · {capability?.runtime?"Python runtime with reviewed runner":"Static review"} </li>;
      })}</ul><p>{completeScans} of {scanStates.length} scanner checks completed.</p>
    </section>}
    {tab === "Overview" && <div className="panel panel-padding"><h2>Modernize code</h2><p>Generate and inspect a candidate revision from the imported snapshot.</p><label>Workflow mode<select value={mode} onChange={e=>{setMode(e.target.value==="multilanguage"?"multilanguage":"modernization");setConsent(false);}}><option value="modernization">Python modernization</option><option value="multilanguage">Multi-language static review</option></select></label><div className="actions"><label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> Send scoped source context to Gemini</label><Button disabled={busy||!consent||settings?.data?.provider_configured===false||!index?.data?.some(f=>mode==="multilanguage"||f.language==="python")} onClick={start}>{busy?"Queueing...":"Start modernization"}</Button></div>{!index?.data?.some(f=>mode==="multilanguage"||f.language==="python")&&<small>This mode requires matching indexed source.</small>}{settings?.data?.provider_configured===false&&<p>Configure the Gemini key in the worker environment to start a run.</p>}</div>}
    {notice && <p role="alert">{notice}</p>}
  </div>;
}

function StaticVerification({candidate}:{candidate:CandidateEvidence}) {
  const counts=candidate.static_summary;
  const bundle=candidate.test_bundle_integrity;
  const files=Object.entries(candidate.syntax??{});
  const cleanup=Object.entries(candidate.cleanup??{});
  const comparisons=Object.entries(candidate.comparisons??{});
  const receipt=candidate.execution;
  const dockerCompiled=receipt?.backend==="docker"&&receipt.runtime==="3.12";
  return <div className="tools">
    <div className="section-title"><h2>Static verification</h2></div>
    {candidate.static_status&&<div className="panel panel-padding">
      <p>Static status · {candidate.static_status}</p>
      {Object.entries(candidate.tree_sitter_checks??{}).map(([path,check])=><p key={path}><code>{path}</code> · {check.grammar} syntax {check.valid?"passed":"failed"}</p>)}
      <p>Candidate integrity · {candidate.candidate_integrity?.verified?"Matched":"Unavailable"}</p>
    </div>}
    <div className="panel table-scroll">
      {counts?.available?<table>
        <caption className="panel-padding">Ruff and Bandit findings in indexed Python production source</caption>
        <thead><tr>{["Original","Resolved","Introduced","Remaining original","Candidate total","Net reduction"].map(label=><th key={label}>{label}</th>)}</tr></thead>
        <tbody><tr>{[counts.original,counts.resolved,counts.introduced,counts.remaining,counts.candidate,counts.net_reduction].map((count,i)=><td key={i}>{count}</td>)}</tr></tbody>
      </table>:<p className="panel-padding">Production finding totals are unavailable for this revision.</p>}
    </div>
    <div className="panel panel-padding">
      <p>Python 3.12 container compilation: <strong>{dockerCompiled ? receipt.compiled?"Passed":"Failed" : "Not run"}</strong></p>
      {receipt?.backend==="trusted_local"&&<p>Reviewed local runner compilation (Python {receipt.runtime}): {receipt.compiled?"Passed":"Failed"}</p>}
      {bundle&&<p><strong>{bundle.generated_file_count}</strong> generated regression files · Frozen bundle integrity: <strong>{bundle.verified?"Matched":"Mismatch"}</strong> <code title={bundle.sha256}>{bundle.sha256.slice(0,12)}</code></p>}
      {!!files.length&&<details><summary>Local syntax and compilation</summary><div className="table-scroll"><table>
        <thead><tr><th>File</th><th>Local Python</th><th>Syntax</th><th>Local compilation</th></tr></thead>
        <tbody>{files.map(([path,check])=><tr key={path}><td><code>{path}</code></td><td>{check.runtime}</td><td>{check.ast?"Passed":"Failed"}</td><td>{check.compiled?"Passed":"Failed"}</td></tr>)}</tbody>
      </table></div></details>}
    </div>
    {!!cleanup.length&&<details><summary>Deterministic Ruff cleanup</summary><div className="table-scroll"><table>
      <thead><tr><th>File</th><th>Passes that changed bytes</th><th>Before cleanup</th><th>After cleanup</th><th>Resolved rules</th></tr></thead>
      <tbody>{cleanup.map(([path,details])=><tr key={path}><td><code>{path}</code></td><td>{details.passes}</td><td>{details.findings_before}</td><td>{details.findings_after}</td><td>{details.resolved_by_cleanup?.map(f=>f.rule).join(", ")||"—"}</td></tr>)}</tbody>
    </table></div></details>}
    {!!comparisons.length&&<details><summary>Resolved, introduced, and remaining findings by file</summary><div className="table-scroll"><table>
      <thead><tr><th>File</th><th>Tool</th><th>Resolved rules</th><th>Introduced rules</th><th>Remaining original</th></tr></thead>
      <tbody>{comparisons.flatMap(([path,tools])=>Object.keys(tools).filter(tool=>tool!=="radon"&&tool!=="lizard").map(tool=>{
        const delta=tools[tool];
        return <tr key={path+tool}><td><code>{path}</code></td><td>{tool}</td><td>{delta?.available?delta.resolved?.map(f=>f.rule).join(", ")||"—":"Unavailable"}</td><td>{delta?.available?delta.introduced?.map(f=>f.rule).join(", ")||"—":"Unavailable"}</td><td>{delta?.remaining??"—"}</td></tr>;
      }))}</tbody>
    </table></div></details>}
    {comparisons.some(([,tools])=>tools.radon?.available||tools.lizard?.available)&&<details><summary>Complexity change by comparable tool</summary><ul>
      {comparisons.flatMap(([path,tools])=>Object.entries(tools).filter(([tool,delta])=>(tool==="radon"||tool==="lizard")&&delta.available)
        .map(([tool,delta])=><li key={path+tool}><code>{path}</code> · {tool} · {delta.complexity_delta??"Unavailable"}</li>))}
    </ul></details>}
    {candidate.test_diagnostics&&<details><summary>Test-only diagnostics</summary>
      <p>B101 assertion notices are reported separately. Cleanup preserves test assertions and test files.</p>
      {Object.entries(candidate.test_diagnostics).map(([group,details])=><div key={group}><h3>{group==="generated"?"Generated regression tests":"Existing tests"}</h3>
        <p>{details.assertion_warnings.length} assertion notices · {details.other_findings.length} other findings</p>
        <Evidence value={{...details}}/>
      </div>)}
    </details>}
  </div>;
}

const roles = [["Code analysis","analysis_agent"],["Migration planning","planning_agent"],["Test engineering","test_agent"],["Code transformation","transformation_agent"],["Verification and repair","coordinator"]];
const tabs = ["Workflow", "Plan", "Diff", "Verification", "Report"];
export function RunTools({ id, token, view, theme = "dark" }: { id:string; token:string; view?:string; theme?:string }) {
  const base = "jobs/" + id;
  const [localTab,setTab]=useState("Workflow");
  const tab=view??localTab;
  const [inline,setInline]=useState(false);
  const [wide,setWide]=useState(false);
  const [file, setFile] = useState("");
  const [explanation, setExplanation] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const workflow = useData<{status: string; mode?:string; error_code?:string; error_message?:string; message?:string; resumable?:boolean; provider_model?:string; metrics: Record<string, number>; checkpoints: Data[]; provider_calls: Data[]}>(base + "/workflow", token, true);
  const events = useData<{id:number; event:string; at:string; status:string}[]>(tab === "Workflow" ? base + "/events" : "", token, true);
  const plan = useData<{ tasks: Task[]; task_reviews?: Record<string, {risk: string; reason: string}> }>(tab === "Plan" ? base + "/plan" : "", token, true);
  const report = useData<Verification>(base + "/verification", token, true);
  const revision = report?.data?.revision_id;
  const compare = revision ? base + "/comparison?revision_id=" + encodeURIComponent(revision) : "";
  const changed = useData<{ files: string[] }>(["Diff","Report"].includes(tab) ? compare : "", token);
  const selected = tab==="Diff" ? changed?.data?.files.includes(file) ? file : changed?.data?.files[0] : undefined;
  const runner=useData<{execution_backend:string}>(tab==="Report"||tab==="Verification"?"workspace/settings":"",token);
  const pair = useData<{ original: string; candidate: string; added: number; removed: number; language?:string }>(compare && selected ? compare + "&path=" + encodeURIComponent(selected) : "", token);
  const status = workflow?.data?.status;
  const providerSettings=useData<{provider_model:string}>(status==="FAILED"?"workspace/settings":"",token);
  const [resumeModel,setResumeModel]=useState("");
  const result = report?.data;
  const latestCall=workflow?.data?.provider_calls.at(-1);
  async function action(name: string, body?: Data) {
    setBusy(true); setNotice("");
    try {
      if (name === "export" || name === "verification") {
        await download(base + "/" + name, token, "refyn-" + id + (name === "export" ? ".zip" : ".json"));
        setNotice("Download ready.");
      } else {
        await request(base + "/" + name, token, { method: "POST", body: body ? JSON.stringify(body) : undefined });
        setNotice("Request accepted.");
      }
    } catch (error) { setNotice(String(error)); }
    finally { setBusy(false); }
  }
  async function resumeRun() {
    setBusy(true); setNotice("");
    try {
      await request(base+"/resume",token,{method:"POST",body:JSON.stringify({provider_model:resumeModel||null})});
      setNotice("Resume queued. Completed stages will be reused.");
    } catch(error) { setNotice(String(error)); }
    finally { setBusy(false); }
  }
  async function retry() {
    const model=preferredModel();
    if (!confirm("Start a new run and authorize sending scoped source context to Gemini?")) return;
    setBusy(true); setNotice("");
    try {
      const response=await request(base+"/retry", token, {
        method:"POST",body:JSON.stringify({mode: workflow?.data?.mode==="multilanguage"?"multilanguage":"modernization",allow_provider_source:true,provider_model:model}),
      });
      const run=await response.json();
      location.hash="runs/"+run.job_id;
    } catch(error) { setNotice(String(error)); }
    finally { setBusy(false); }
  }
  const coverage = [{name:"Baseline", value:result?.baseline?.coverage_summary?.branch_percent}, {name:"Candidate", value:result?.candidate?.execution?.coverage_summary?.branch_percent}];
  if (status==="NO_CHANGES_REQUIRED") {
    const summary=workflow?.data?.checkpoints.at(-1)?.analysis_summary;
    return <div className="tools panel panel-padding">
      <h2>No changes required</h2>
      <p role="status">{workflow?.data?.message ?? "Analysis completed. No applicable modernization changes were identified."}</p>
      <p>No candidate was created. Runtime verification and export were skipped.</p>
      {workflow?.data?.metrics && <p>Measured model tokens: {workflow.data.metrics.measured_tokens?.toLocaleString() ?? "Unavailable"}</p>}
      {summary!=null && <details><summary>Analysis evidence counts</summary><Evidence value={summary}/></details>}
    </div>;
  }
  return <div className="tools">
    {!view && <div className="tabs">{tabs.map(t => <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>{t === "Diff" && <GitCompare size={16}/>} {t}</button>)}</div>}
    <p role="status">{status?.replaceAll("_", " ") ?? "Loading modernization run…"}</p>
    {workflow?.error && <p role="alert">{workflow.error}</p>}
    {workflow?.data?.provider_model && <p>Gemini model <code>{workflow.data.provider_model}</code></p>}
    {status==="FAILED" && <div className="notice danger" role="alert">
      <span>{workflow?.data?.error_message ?? workflow?.data?.error_code?.replaceAll("_"," ") ?? "This modernization run failed."}</span>
      {workflow?.data?.resumable ? <div className="actions">
        <label>Resume model <select value={resumeModel} onChange={e=>setResumeModel(e.target.value)}>
          <option value="">Keep {workflow?.data?.provider_model ?? "run model"}</option>
          {providerSettings?.data?.provider_model && providerSettings.data.provider_model!==workflow?.data?.provider_model &&
           <option value={providerSettings.data.provider_model}>Service model: {providerSettings.data.provider_model}</option>}
        </select></label><button disabled={busy} onClick={resumeRun}>Resume run</button>
      </div> : <button disabled={busy} onClick={retry}>Retry run</button>}
    </div>}
    {tab === "Workflow" && <>
      <ol className="roles">{roles.map(([role,event])=>{
        const checkpoint=workflow?.data?.checkpoints.filter(step=>step.event===event).at(-1);
        return <li key={event} data-done={!!checkpoint&&checkpoint.status!=="FAILED"}><strong>{role}</strong><small className="table-note">{checkpoint?String(checkpoint.status).toLowerCase().replaceAll("_"," "):"Awaiting stage"}{typeof checkpoint?.stage_elapsed_ms==="number"?" / "+checkpoint.stage_elapsed_ms+" ms":""}</small></li>;
      })}</ol>
      <dl className="stats">{Object.entries(workflow?.data?.metrics ?? {}).map(([k,v]) => <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{v.toLocaleString()}</dd></div>)}</dl>
      {workflow?.data?.checkpoints.map((step, i) => <details key={i}><summary>{String(step.event ?? "Checkpoint").replaceAll("_", " ")} · {String(step.status ?? "")} {step.attempt ? "· Attempt " + step.attempt : ""}</summary><Evidence value={step}/></details>)}
      <details><summary>AI modernization recommendations</summary><Evidence value={workflow?.data?.checkpoints.find(step => step.recommendations)?.recommendations}/></details>
      <details><summary>Job events</summary>
        {events?.error ? <p role="alert">{events.error}</p> : <ul>{events?.data?.map(event => <li key={event.id}><time dateTime={event.at}>{new Date(event.at).toLocaleString()}</time> · {event.event.replaceAll("_", " ")} · {event.status}</li>)}</ul>}
      </details>
      <details><summary>Provider calls and retry attempts</summary>
      <p>{latestCall ? "Last recorded provider attempt: " + String(latestCall.error_code??"response received").replaceAll("_"," ") : "No provider attempts recorded."}</p><div className="table-scroll"><table><thead><tr><th>Stage</th><th>Model</th><th>Attempt</th><th>HTTP</th><th>Provider diagnostic</th><th>Latency</th><th>Retry wait</th><th>Tokens</th></tr></thead>
      <tbody>{workflow?.data?.provider_calls.map((call,i)=><tr key={i}>
        {[call.role,call.model,call.attempt,call.http_status,[call.provider_status,call.exception_class,call.provider_diagnostic,call.error_code].filter(Boolean).join(" / ")||"Response received",typeof call.latency_ms==="number"?call.latency_ms+" ms":null,typeof call.retry_delay_ms==="number"?call.retry_delay_ms+" ms":null,call.tokens].map((value,index)=><td key={index}>{value==null?"—":String(value).replaceAll("_"," ")}</td>)}
      </tr>)}</tbody></table></div></details>
      {status && ["QUEUED","QUEUED_VERIFY","QUEUED_VERIFY_REPAIR","QUEUED_RESUME","RESUMING","ANALYZING","PLANNING","BASELINING","TRANSFORMING","VERIFYING","VERIFICATION_PENDING"].includes(status) && <button disabled={busy} onClick={() => action("cancel")}>Cancel run</button>}
    </>}
    {status === "MANUAL_REVIEW_REQUIRED" && <p role="status">Review the migration plan for tasks that require manual changes.</p>}
    {status === "PARTIAL_MODERNIZATION" && <p role="status">A candidate is available. Some tasks require manual review.</p>}
    {tab === "Plan" && (plan?.error ? <p role="alert">{plan.error}</p> : plan?.data?.tasks.length ? <ol className="plan">{plan.data.tasks.map(task => <li key={task.id}><strong>Priority {task.priority} · {task.risk} risk · {task.strategy}</strong><p><code>{task.path}</code></p><p>{task.change}</p>{plan.data?.task_reviews?.[task.id] && <p>{plan.data.task_reviews[task.id].reason}</p>}<p>Testing · {task.testing.join(", ")}</p>{task.dependencies.length > 0 && <p>Depends on {task.dependencies.join(", ")}</p>}<details><summary>Supporting evidence</summary><Evidence value={task.references}/></details></li>)}</ol> : <p role="status">{plan?.data ? "No migration tasks yet." : "Loading migration plan…"}</p>)}
    {tab === "Diff" && <>
      {changed?.error && <p role="alert">{changed.error}</p>}
      {!revision ? <p>No candidate revision yet.</p> : <label>Changed file <select value={selected ?? ""} onChange={e => setFile(e.target.value)}>{changed?.data?.files.map(f => <option key={f}>{f}</option>)}</select></label>}
      {revision && <p>Original <code>{String(result?.original_hash ?? "unavailable").slice(0,12)}</code> / Candidate <code title={revision}>{revision.slice(0,14)}</code></p>}
      {pair?.error && <p role="alert">{pair.error}</p>}
      {selected && pair?.data && <><div className="editor-toolbar"><span className="added">+{pair.data.added}</span> <span className="removed">−{pair.data.removed}</span><div className="actions"><button className="compact" onClick={()=>setInline(!inline)}>{inline?"Side-by-side":"Inline view"}</button><button className="compact" onClick={()=>setWide(!wide)}>{wide?"Reduce diff":"Expand diff"}</button><button className="compact" onClick={()=>navigator.clipboard.writeText(pair.data!.candidate).then(()=>setNotice("Candidate copied.")).catch(()=>setNotice("Clipboard unavailable."))}>Copy candidate</button></div></div><DiffEditor height={wide?"72vh":"500px"} theme={theme==="light"?"light":"vs-dark"} language={pair.data.language==="tsx"?"typescript":pair.data.language??"python"} original={pair.data.original} modified={pair.data.candidate} options={{readOnly:true, originalEditable:false, renderSideBySide:!inline, useInlineViewWhenSpaceIsLimited:true, automaticLayout:true}}/></>}
      <details><summary>Unified diff</summary><pre>{String(result?.diff ?? "No diff available.")}</pre></details>
    </>}
    {(tab === "Verification" || tab === "Report") && <>
      {report?.error && <p role="alert">{report.error}</p>}
      <p><strong>{result?.verification_status === "LOCAL_DEVELOPMENT_PASSED" ? "Trusted local development passed" : result?.verification_status === "SANDBOX_VERIFIED" ? "Docker sandbox verified" : result?.verification_status ?? "Awaiting verification evidence"}</strong></p>
      {result?.runtime_supported===false&&<p className="notice warning">Runtime verification is unsupported for this review mode.</p>}
      {result?.runtime_supported===false&&!!result.test_recommendations?.length&&<details><summary>Suggested tests for human review</summary><Evidence value={result.test_recommendations}/></details>}
      {result?.runtime_pending && result.runtime_supported!==false && <p className="notice warning">Runtime evidence pending · {result.runtime_pending.replaceAll("_", " ")}.</p>}
      {result?.runtime_pending?.startsWith("remote_runner_") && <p>Check the private Codespaces tunnel and runner key, then request verification again.</p>}
      {result?.runtime_pending?.startsWith("actions_") && <p>Check the signed Actions result, repository and staged evidence file, then request verification again.</p>}
      {result?.runtime_provenance?.source === "github_actions" && <p>GitHub Actions · {result.runtime_provenance.repository} · Run {result.runtime_provenance.run_id}, attempt {result.runtime_provenance.run_attempt}</p>}
      {result?.runtime_pending?.includes("fixture_review_required") && <p>Ask the runner operator to register the exact original, candidate and frozen test bundle hashes.</p>}
      {result?.candidate && <StaticVerification candidate={result.candidate}/>}
      {coverage.some(row => row.value != null) && <div aria-label="Branch coverage comparison" role="img"><p>{coverage.map(row => row.name + ": " + (row.value == null ? "Unavailable" : row.value.toFixed(1) + "%")).join(" · ")}</p><ResponsiveContainer width="100%" height={160}><BarChart data={coverage}><XAxis dataKey="name"/><YAxis domain={[0,100]}/><Tooltip/><Bar dataKey="value" fill="#69dfb6"/></BarChart></ResponsiveContainer></div>}
      <div className="panel table-scroll"><table><thead><tr><th>Evidence</th><th>Baseline · Python 3.10</th><th>Candidate · Python 3.12</th></tr></thead><tbody>
        <tr><td>Runtime runner compilation</td>{[result?.baseline,result?.candidate?.execution].map((v,i)=><td key={i}>{v ? v.compiled?"Passed":"Failed" : "Unavailable"}</td>)}</tr>
        <tr><td>Tests collected</td>{[result?.baseline,result?.candidate?.execution].map((v,i)=><td key={i}>{v?.collected??"Unavailable"}</td>)}</tr>
        <tr><td>Tests passed / failed</td>{[result?.baseline,result?.candidate?.execution].map((v,i)=><td key={i}>{v ? v.passed+" / "+(v.failed??"Unavailable") : "Unavailable"}</td>)}</tr>
        <tr><td>Branch coverage</td>{coverage.map(v=><td key={v.name}>{v.value==null?"Unavailable":v.value.toFixed(1)+"%"}</td>)}</tr>
      </tbody></table></div>
      <details><summary>Security, complexity, integrity and repair evidence</summary><Evidence value={result && {baseline:result.baseline, candidate:result.candidate, failures:result.failure_evidence, attempts:result.attempts, test_bundle:result.test_bundle, original_hash:result.original_hash, candidate_hash:result.candidate_hash}}/></details>
      {status && ["VERIFICATION_PENDING","LOCAL_DEVELOPMENT_PASSED"].includes(status) && <button disabled={busy||runner?.data?.execution_backend==="pending"} onClick={() => action("verify")}>Request verification</button>}
      {status==="FAILED" && result?.baseline && result?.candidate?.execution
        && typeof result.attempt==="number" && result.attempt<3 &&
        <button disabled={busy} onClick={()=>{if(confirm("Authorize Gemini to attempt a repair? A changed revision requires a separate exact runtime review."))void action("verify?allow_repair=true");}}>Request bounded repair</button>}
      {runner?.data?.execution_backend==="pending"&&<p>The workspace execution backend is pending. Configure a reviewed runner to request runtime verification.</p>}
      {tab === "Report" && <><div className="section-title"><h2>Revision review</h2></div><p>Review the candidate changes and frozen regression evidence before approving.</p><Button variant="outline" disabled={busy || !result} onClick={() => action("verification")}>Download verification JSON</Button><p>Revision <code>{revision ?? "Awaiting candidate"}</code></p>{changed?.data?.files.length ? <details><summary>Changed files ({changed.data.files.length})</summary><ul>{changed.data.files.map(path=><li key={path}><code>{path}</code></li>)}</ul></details> : null}
        {status === "SANDBOX_VERIFIED" && revision && <><label>Review explanation<textarea value={explanation} onChange={e => setExplanation(e.target.value)} maxLength={2000}/></label><div className="actions">{["approve","reject"].map(decision => <button key={decision} disabled={busy} onClick={() => {if (confirm(decision === "approve" ? "Approve this exact sandbox-verified revision?" : "Reject this revision?")) void action("approval",{decision,revision_id:revision,explanation});}}>{decision === "approve" ? "Approve revision" : "Reject revision"}</button>)}</div></>}
        <Button disabled={busy || (status !== "APPROVED" && status !== "EXPORTED")} onClick={() => action("export")}>Download approved ZIP</Button>
        {status !== "APPROVED" && status !== "EXPORTED" && <p>Production export requires sandbox verification and revision approval.</p>}
      </>}
    </>}
    {notice && <p role="status">{notice}</p>}
  </div>;
}
