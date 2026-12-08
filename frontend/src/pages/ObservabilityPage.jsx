import { useEffect,useState } from "react";
import { Activity, AlertTriangle, Check, Copy, Cpu, Gauge, RefreshCw, Search, ShieldCheck, Timer, Workflow, Zap } from "lucide-react";
import { getClientTraceLog } from "../api/client";
import { getObsAlerts,getObsHealth,getObsMetrics,getObsTraceDetail,listObsTraces } from "../api/governance";

const number=(v)=>new Intl.NumberFormat("en-IN").format(v??0);
const pretty=(v="")=>String(v).replaceAll("_"," ");
export default function ObservabilityPage(){
 const [health,setHealth]=useState(null),[metrics,setMetrics]=useState(null),[alerts,setAlerts]=useState([]),[traces,setTraces]=useState([]),[clientLogs,setClientLogs]=useState([]),[traceInput,setTraceInput]=useState(""),[trace,setTrace]=useState(null),[error,setError]=useState(""),[loading,setLoading]=useState(false),[copied,setCopied]=useState("");
 async function refresh(){setLoading(true);setError("");try{const [h,m,a,t]=await Promise.all([getObsHealth(),getObsMetrics(),getObsAlerts(),listObsTraces(30)]);setHealth(h);setMetrics(m);setAlerts(a);setTraces(t);setClientLogs(getClientTraceLog());}catch(e){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{refresh();},[]);
 async function inspect(id){if(!id?.trim())return;setError("");setTraceInput(id.trim());try{setTrace(await getObsTraceDetail(id.trim()));}catch(e){setTrace(null);setError(e.message);}}
 async function copy(id){try{await navigator.clipboard.writeText(id);setCopied(id);window.setTimeout(()=>setCopied(""),1200);}catch{}}
 const cards=metrics?[
  ["API requests",number(metrics.api_requests),"Requests received by the service",Activity],
  ["API errors",number(metrics.api_errors),"Requests that returned an error",AlertTriangle],
  ["API error rate",`${((metrics.api_error_rate||0)*100).toFixed(1)}%`,"Share of requests with errors",Gauge],
  ["AI requests",number(metrics.llm_calls),"Calls to the language model",Cpu],
  ["AI errors",number(metrics.llm_errors),"Failed language-model calls",AlertTriangle],
  ["Average AI response",`${Math.round(metrics.avg_llm_latency_ms||0)} ms`,"Average model response time",Timer],
  ["Input tokens",number(metrics.total_prompt_tokens),"Text sent to the model",Zap],
  ["Output tokens",number(metrics.total_completion_tokens),"Text returned by the model",Zap],
  ["Document searches",number(metrics.retrieval_calls),"Knowledge searches performed",Search],
  ["Agent tasks",number(metrics.agent_runs),"Specialized review tasks",Workflow],
  ["Agent failures",number(metrics.agent_failures),"Tasks that did not complete",AlertTriangle],
  ["Verification issues",number(metrics.verification_failures),"Results needing extra checks",ShieldCheck],
 ]:[];
 const maxMs=trace?.spans?.length?Math.max(...trace.spans.map(s=>(s.offset_ms||0)+(s.duration_ms||0)),1):1;
 return <div className="lm-page-stack">
  <div className="lm-page-heading"><div><span className="lm-eyebrow">SYSTEM OPERATIONS</span><h1>System activity</h1><p>See whether LegalMind is healthy and follow how a request moved through the system.</p></div><button className="lm-secondary-button" onClick={refresh}><RefreshCw size={15} className={loading?"lm-spin":""}/> Refresh data</button></div>
  {error&&<div className="lm-alert lm-alert-error">{error}</div>}
  {health&&<section className="lm-panel"><div className="lm-panel-heading"><div><h2>Service health</h2><p>Current status of connected LegalMind components.</p></div><span className="lm-status-pill status-ready">Live status</span></div><div className="lm-health-grid">{Object.entries(health.components||{}).map(([name,info])=><div className="lm-health-card" key={name}><span className={`lm-health-dot ${info.status==="healthy"?"healthy":"unhealthy"}`}/><div><strong>{pretty(name)}</strong><span className={info.status==="healthy"?"health-good":"health-bad"}>{pretty(info.status)}</span><small>{info.detail}</small></div></div>)}</div></section>}
  <section className="lm-page-stack lm-observe-metrics"><div className="lm-section-heading"><div><span className="lm-eyebrow">SERVICE PERFORMANCE</span><h2>What is happening behind the scenes?</h2><p>These measurements help the team monitor speed, reliability and AI usage.</p></div><span className="lm-count-pill">12 measurements</span></div><div className="lm-observe-grid">{cards.map(([label,value,desc,Icon])=><div className="lm-observe-card" key={label}><div className="lm-observe-card-top"><span>{label}</span><Icon size={16}/></div><strong>{value}</strong><small>{desc}</small></div>)}</div></section>
  <section className="lm-panel lm-trace-panel"><div className="lm-panel-heading"><div><h2>Follow a request</h2><p>Choose an activity to see the steps that ran, how long each took and where an error occurred.</p></div></div>
   <form className="lm-trace-search" onSubmit={e=>{e.preventDefault();inspect(traceInput);}}><input value={traceInput} onChange={e=>setTraceInput(e.target.value)} placeholder="Paste an activity ID (trace ID)"/><button className="lm-primary-button" type="submit"><Search size={15}/> Find activity</button></form>
   {trace&&<div className="lm-trace-detail"><div className="lm-trace-summary"><div><span className="lm-eyebrow">REQUEST JOURNEY</span><strong>{trace.root_name||"LegalMind request"}</strong><small className="lm-mono">{trace.trace_id}</small></div><div><strong>{trace.span_count} steps</strong><small>{maxMs.toFixed(1)} ms total</small></div><button className="lm-icon-button" onClick={()=>copy(trace.trace_id)} title="Copy activity ID">{copied===trace.trace_id?<Check size={16}/>:<Copy size={16}/>}</button></div><div className="lm-trace-map">{(trace.spans||[]).map((sp,i)=><div className="lm-trace-map-row" key={sp.span_id||i}><div className="lm-trace-map-rail"><span className={`lm-trace-map-node ${sp.status==="ERROR"?"trace-error":""}`}/>{i<(trace.spans.length-1)&&<i/>}</div><div className="lm-trace-map-content"><div><strong>{pretty(sp.name)}</strong><span className={sp.status==="ERROR"?"trace-status-error":"trace-status-ok"}>{sp.status==="ERROR"?"Failed":"Completed"}</span></div><small>Started at +{sp.offset_ms??0} ms · Took {sp.duration_ms??0} ms</small><div className="lm-trace-bar"><i style={{width:`${Math.max(2,((sp.duration_ms||0)/maxMs)*100)}%`,marginLeft:`${Math.min(92,((sp.offset_ms||0)/maxMs)*100)}%`}}/></div></div></div>)}</div></div>}
   {!trace&&<div className="lm-trace-empty"><Workflow size={24}/><strong>No activity selected</strong><span>Select a recent activity below to inspect its journey.</span></div>}
  </section>
  <div className="lm-two-column"><section className="lm-panel"><div className="lm-panel-heading"><div><h2>Recent system activity</h2><p>Recent requests processed by the backend.</p></div></div><div className="lm-activity-list">{traces.length?traces.map(t=><div className="lm-activity-row" key={t.trace_id}><button onClick={()=>inspect(t.trace_id)}><strong>{pretty(t.root_name)}</strong><small>{t.span_count} steps · {t.duration_ms} ms</small><code>{t.trace_id}</code></button><button className="lm-icon-button" onClick={()=>copy(t.trace_id)}>{copied===t.trace_id?<Check size={15}/>:<Copy size={15}/>}</button></div>):<div className="lm-empty-state">No activity has been recorded yet.</div>}</div></section>
   <section className="lm-panel"><div className="lm-panel-heading"><div><h2>Recent browser requests</h2><p>Requests initiated from this browser session.</p></div></div><div className="lm-activity-list">{clientLogs.length?clientLogs.map((l,i)=><div className="lm-activity-row" key={`${l.trace_id}-${i}`}><button onClick={()=>inspect(l.trace_id)}><strong>{l.method} · {l.path}</strong><small>Response status {l.status}</small><code>{l.trace_id}</code></button><button className="lm-icon-button" onClick={()=>copy(l.trace_id)}>{copied===l.trace_id?<Check size={15}/>:<Copy size={15}/>}</button></div>):<div className="lm-empty-state">No browser requests logged in this session.</div>}</div></section></div>
  <section className="lm-panel"><div className="lm-panel-heading"><div><h2>Active alerts</h2><p>Conditions that may need an operator's attention.</p></div></div>{alerts.length?alerts.map(a=><div className="lm-alert lm-alert-warning" key={a.code}><AlertTriangle size={16}/><span><strong>{pretty(a.severity)} · {a.code}</strong> — {a.message}</span></div>):<div className="lm-no-alerts"><Check size={16}/> No active alerts reported.</div>}</section>
 </div>;
}
