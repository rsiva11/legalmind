import { useEffect, useState } from "react";
import { Cpu, DollarSign, IndianRupee, Layers3, RefreshCw, Wallet } from "lucide-react";
import { getObsCosts } from "../api/governance";

const USD_INR=Number(import.meta.env.VITE_USD_INR_RATE||83.5);
export default function CostAnalysisPage(){
 const [costs,setCosts]=useState(null),[error,setError]=useState(""),[loading,setLoading]=useState(true),[currency,setCurrency]=useState("INR");
 async function refresh(){setError("");setLoading(true);try{setCosts(await getObsCosts());}catch(e){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{refresh();},[]);
 const money=(usd)=>currency==="INR"?new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:4}).format((Number(usd)||0)*USD_INR):new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:6}).format(Number(usd)||0);
 const agents=Object.entries(costs?.cost_by_agent_usd||{}),max=Math.max(...agents.map(([,v])=>Number(v)||0),0.000001);
 return <div className="lm-page-stack">
  <div className="lm-page-heading"><div><span className="lm-eyebrow">WORKSPACE OPERATIONS</span><h1>Cost analysis</h1><p>Understand estimated model usage and spend across LegalMind workflows.</p></div><div className="lm-heading-actions"><div className="lm-currency-switch"><button className={currency==="INR"?"selected":""} onClick={()=>setCurrency("INR")}><IndianRupee size={14}/> INR</button><button className={currency==="USD"?"selected":""} onClick={()=>setCurrency("USD")}><DollarSign size={14}/> USD</button></div><button className="lm-secondary-button" onClick={refresh}><RefreshCw size={15}/> Refresh</button></div></div>
  {error&&<div className="lm-alert lm-alert-error">{error}</div>}
  {loading&&!costs?<div className="lm-loading-state"><RefreshCw className="lm-spin"/> Loading cost information…</div>:costs&&<>
   <section className="lm-cost-hero"><div><span className="lm-eyebrow lm-eyebrow-light">ESTIMATED TOTAL MODEL COST</span><div className="lm-cost-total">{money(costs.estimated_cost_usd)}</div><p>Based on usage reported by the backend.</p></div><div className="lm-cost-hero-icon"><Wallet size={34}/></div></section>
   <div className="lm-stats-grid lm-cost-stats">
    <div className="lm-stat-card"><div className="lm-stat-icon lm-tone-blue"><Cpu size={19}/></div><div className="lm-stat-label">AI text units</div><div className="lm-stat-value">{(costs.total_tokens||0).toLocaleString("en-IN")}</div><div className="lm-stat-detail">Input and response text units</div></div>
    <div className="lm-stat-card"><div className="lm-stat-icon lm-tone-green"><Layers3 size={19}/></div><div className="lm-stat-label">AI requests</div><div className="lm-stat-value">{costs.total_llm_calls||0}</div><div className="lm-stat-detail">Recorded model calls</div></div>
    <div className="lm-stat-card"><div className="lm-stat-icon lm-tone-violet"><ActivityIcon/></div><div className="lm-stat-label">Input / response</div><div className="lm-stat-value lm-stat-value-small">{(costs.prompt_tokens||0).toLocaleString("en-IN")} / {(costs.completion_tokens||0).toLocaleString("en-IN")}</div><div className="lm-stat-detail">Token breakdown</div></div>
   </div>
   <div className="lm-two-column">
    <section className="lm-panel"><div className="lm-panel-heading"><div><h2>Cost by AI reviewer</h2><p>Estimated cost grouped by specialized agent.</p></div></div>{agents.length?<div className="lm-cost-bars">{agents.map(([agent,usd])=><div className="lm-cost-bar-row" key={agent}><div><strong>{agent.replaceAll("_"," ")}</strong><span>{(costs.tokens_by_agent?.[agent]||0).toLocaleString("en-IN")} tokens · {money(usd)}</span></div><div className="lm-bar-track"><i style={{width:`${Math.max(2,(Number(usd)/max)*100)}%`}}/></div></div>)}</div>:<div className="lm-empty-state">No agent cost records yet.</div>}</section>
    <section className="lm-panel"><div className="lm-panel-heading"><div><h2>Cost by model</h2><p>Reported cost for each configured model.</p></div></div><div className="lm-model-list">{Object.entries(costs.cost_by_model_usd||{}).map(([model,usd])=><div key={model}><span>{model}</span><strong>{money(usd)}</strong></div>)}{!Object.keys(costs.cost_by_model_usd||{}).length&&<div className="lm-empty-state">No model cost records yet.</div>}</div></section>
   </div>
   <section className="lm-panel lm-table-panel"><div className="lm-panel-heading"><div><h2>Recent analysis costs</h2><p>Estimated usage for recently completed workflows.</p></div></div><div className="lm-table-scroll"><table className="lm-table"><thead><tr><th>Workflow ID</th><th>Type</th><th>AI requests</th><th>Tokens</th><th className="align-right">Estimated cost</th></tr></thead><tbody>{(costs.recent_jobs||[]).map(j=><tr key={j.job_id}><td className="lm-mono">{j.job_id}</td><td>{j.workflow}</td><td>{j.llm_calls}</td><td>{(j.tokens||0).toLocaleString("en-IN")}</td><td className="align-right lm-table-cost">{money(j.estimated_cost_usd)}</td></tr>)}</tbody></table>{!costs.recent_jobs?.length&&<div className="lm-empty-state">No completed workflows yet.</div>}</div></section>
   <p className="lm-disclaimer">Currency display: INR amounts are converted from the backend's USD estimates using a configurable display rate of ₹{USD_INR.toFixed(2)} per USD. This is an estimate for display, not a live exchange quote or an invoice.</p>
  </>}
 </div>;
}
function ActivityIcon(){return <span className="lm-activity-glyph">↗</span>}
