import { useEffect,useState } from "react";
import { AlertTriangle, ArrowUpRight, Check, RefreshCw, ShieldCheck, SkipForward, UserRoundCheck, X } from "lucide-react";
import { decideReview,escalateOverdueReviews,escalateReview,getOverdueReviews,getReviewDetail,getReviewQueue } from "../api/governance";
const PRESETS=["Insufficient verified evidence in the contract.","The finding needs legal counsel validation.","The analysis requires additional supporting information."];
const pretty=(v="")=>String(v).replaceAll("_"," ");
export default function HumanReviewPage(){
 const [tab,setTab]=useState("queue"),[items,setItems]=useState([]),[selected,setSelected]=useState(null),[note,setNote]=useState(""),[replacement,setReplacement]=useState(""),[error,setError]=useState(""),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false);
 async function load(which=tab){setError("");setLoading(true);try{setItems(which==="overdue"?await getOverdueReviews():await getReviewQueue());}catch(e){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{load(tab);},[tab]);
 async function open(id){setError("");setNote("");setReplacement("");try{setSelected(await getReviewDetail(id));}catch(e){setError(e.message);}}
 async function decide(decision){if(!selected)return;setBusy(true);setError("");try{await decideReview(selected.review.review_id,{decision,note:note.trim()||null,replacement_text:decision==="modify"?replacement.trim()||null:null});setSelected(null);await load(tab);}catch(e){setError(e.message);}finally{setBusy(false);}}
 async function escalate(){if(!selected)return;setBusy(true);try{await escalateReview(selected.review.review_id);setSelected(await getReviewDetail(selected.review.review_id));await load(tab);}catch(e){setError(e.message);}finally{setBusy(false);}}
 async function escalateOverdue(){setBusy(true);setError("");try{await escalateOverdueReviews();await load(tab);}catch(e){setError(e.message);}finally{setBusy(false);}}
 async function skip(){if(!selected||!items.length)return;const i=items.findIndex(x=>x.review_id===selected.review.review_id);await open(items[(i+1)%items.length].review_id);}
 const r=selected?.review,b=selected?.brief;
 return <div className="lm-page-stack">
  <div className="lm-page-heading"><div><span className="lm-eyebrow">HUMAN OVERSIGHT</span><h1>Human review</h1><p>Review findings that need a person to check the evidence before release.</p></div><button className="lm-secondary-button" onClick={escalateOverdue} disabled={busy}><ArrowUpRight size={15}/> Escalate overdue items</button></div>
  {error&&<div className="lm-alert lm-alert-error">{error}</div>}
  <div className="lm-review-tabs"><button className={tab==="queue"?"active":""} onClick={()=>setTab("queue")}>Pending review</button><button className={tab==="overdue"?"active":""} onClick={()=>setTab("overdue")}>Overdue items</button><button className="lm-review-refresh" onClick={()=>load(tab)}><RefreshCw size={14}/></button></div>
  <div className="lm-review-layout">
   <section className="lm-review-queue"><div className="lm-review-queue-heading"><div><h2>{tab==="overdue"?"Overdue reviews":"Waiting for a decision"}</h2><p>Select an item to see why it was flagged.</p></div><span className="lm-count-pill">{items.length} items</span></div>
    {loading?<div className="lm-empty-state">Loading review items…</div>:!items.length?<div className="lm-empty-state"><ShieldCheck size={25}/><strong>Nothing waiting here</strong><span>There are no {tab==="overdue"?"overdue reviews":"pending reviews"} right now.</span></div>:items.map(item=><button key={item.review_id} className={`lm-review-queue-item ${r?.review_id===item.review_id?"selected":""}`} onClick={()=>open(item.review_id)}><div className="lm-review-item-top"><strong>{pretty(item.workflow)||"Contract review"}</strong><span className={`lm-priority ${item.priority==="high"?"priority-high":"priority-normal"}`}>{pretty(item.priority||"normal")} priority</span></div><p>{item.reasons?.[0]||item.codes?.join(", ")||"Additional review required."}</p><small>{pretty(item.level)} · {item.review_id.slice(0,12)}…</small></button>)}
   </section>
   <section className="lm-review-detail">
    {!selected?<div className="lm-review-placeholder"><UserRoundCheck size={30}/><strong>Review details will appear here</strong><span>Choose a request from the list to inspect its summary and decide what happens next.</span></div>:<div className="lm-review-detail-inner">
     <div className="lm-review-detail-heading"><div><span className="lm-eyebrow">REVIEW REQUEST</span><h2>{b?.document_name||pretty(r.workflow)}</h2><small>{pretty(r.workflow)} · {pretty(r.level)} level</small></div><button className="lm-secondary-button" onClick={skip} disabled={busy}><SkipForward size={14}/> Next item</button></div>
     {r.reasons?.length>0&&<div className="lm-review-reasons"><AlertTriangle size={17}/><div><strong>Why this was flagged</strong><ul>{r.reasons.map((x,i)=><li key={i}>{x}</li>)}</ul></div></div>}
     {b?.overview&&<div className="lm-review-brief"><div className="lm-review-brief-top"><strong>Review summary</strong>{b.risk_level&&<span>{pretty(b.risk_level)} risk · {b.risk_points??0} points</span>}</div><p>{b.overview}</p>{b.withheld_items?.length>0&&<small>Not included in released findings: {b.withheld_items.join(", ")}</small>}</div>}
     {b?.model_answer&&<div className="lm-review-brief"><strong>AI-generated response</strong><p>{b.model_answer}</p></div>}
     <div className="lm-review-decision"><div><span className="lm-eyebrow">REVIEW DECISION</span><h3>What should happen to this result?</h3><p>Record a note so the decision is clear to the rest of the team.</p></div><div className="lm-review-presets">{PRESETS.map(p=><button key={p} onClick={()=>setNote(p)}>+ {p}</button>)}</div><label className="lm-review-label">Reviewer note<textarea rows={3} value={note} onChange={e=>setNote(e.target.value)} placeholder="Add context for your decision. A reason is required when rejecting."/></label>{selected.allowed_decisions?.includes("modify")&&<label className="lm-review-label">Replacement summary<textarea rows={3} value={replacement} onChange={e=>setReplacement(e.target.value)} placeholder="Enter the corrected summary to release."/></label>}
      <div className="lm-review-actions">{selected.allowed_decisions?.includes("approve")&&<button className="lm-decision-approve" disabled={busy} onClick={()=>decide("approve")}><Check size={15}/> Approve & release</button>}{selected.allowed_decisions?.includes("modify")&&<button className="lm-decision-modify" disabled={busy||!replacement.trim()} onClick={()=>decide("modify")}>Modify & release</button>}{selected.allowed_decisions?.includes("reject")&&<button className="lm-decision-reject" disabled={busy||note.trim().length<10} onClick={()=>decide("reject")}><X size={15}/> Reject result</button>}{r.level==="reviewer"&&<button className="lm-secondary-button" disabled={busy} onClick={escalate}><ArrowUpRight size={14}/> Escalate to senior</button>}</div>
     </div>
    </div>}
   </section>
  </div>
 </div>;
}
