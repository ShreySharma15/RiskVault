export type DocumentType = 'APPLICATION' | 'SOV' | 'LOSS_RUN' | 'INSPECTION';
export type Evidence = { evidence_id:string; document_id:string; filename:string; sha256:string; page_number:number|null; bounding_box:number[]|null; sheet_name:string|null; cell_reference:string|null; snippet:string };
export type Observation = { observation_id:string; document_id:string; scope:'S'|'P'|'C'; record_uid:string; canonical_key:string; raw_label:string; raw_value:unknown; normalized_value:unknown; value_type:string; currency_or_unit:string|null; extraction_status:string; normalization_status:string; evidence_ref:Evidence; context:Record<string,unknown> };
export type Review = { review_id:string; actor:string; timestamp:string; action:string; note:string; observation_id:string|null; corrected_value:unknown; normalized_corrected_value?:unknown };
export type Finding = { finding_id:string; rule_id:string; finding_type:string; field_key:string; record_ids:string[]; observation_ids:string[]; reason:string; severity:string; status:string; review_history:Review[] };
export type DocumentRecord = { document_id:string; filename:string; document_type:DocumentType; size:number; sha256:string; mime_type:string; uploaded_at:string; status:string; error:string|null };
export type Processing = {status:string; stage:string; progress:number; error:string|null};
export type Submission = { id:string; insured_name:string; industry:string; status:string; created_at:string; updated_at:string; documents:DocumentRecord[]; observations:Observation[]; properties:{property_uid:string; match_status:string}[]; claims:{claim_uid:string}[]; findings:Finding[]; reviews:Review[]; events:{timestamp:string; title:string; actor?:string; note?:string}[]; completeness:{present:number; required:number; percent:number|null; definition:string}; processing:Processing; arithmetic?:{tiv_checked:number; claims_checked:number; note:string} };
export type ReviewInput = {actor:string; action:'confirm'|'dismiss'|'correct'|'resolve'|'request_information'; note:string; observation_id?:string; corrected_value?:string};
export type VerificationAction = {id:string;template_key:string;target_scope:Record<string,unknown>;estimated_effort_minutes:number;evidence_requirement:string;explanation:string;status:string;eligible:boolean;outcome:string;dependencies:string[];finding_ids:string[];coverage:{finding_id:string;coverage_reason:string;eligibility_basis:Record<string,unknown>}[];source_evidence:Evidence[];uncertainty:string[]};
export type ResolutionPlan = {id:string;submission_id:string;finding_ids:string[];status:string;solver_method:string;objective_effort_minutes:number;catalog_version:string;source_snapshot:string;created_at:string;stale:boolean;evidence_complete:boolean;coverage_percent:number|null;evidence_coverage_percent:number|null;selected_action_ids:string[];uncovered_findings:{finding_id:string;reasons:string[]}[];actions:VerificationAction[];assumptions:string[];events:{id:string;timestamp:string;kind:string;actor:string;reason:string;old_state:unknown;new_state:unknown;action_id:string|null}[];solver_details:Record<string,unknown>};
export type EffortOverride = {action_id:string;estimated_effort_minutes:number;actor:string;reason:string};
export type HypotheticalOverlay = {observation_id:string;scope:'S'|'P'|'C';record_uid:string;canonical_key:string;proposed_normalized_value:unknown;currency_or_unit?:string;valuation_basis?:string;period?:string;rationale:string;replaces_review_id?:string};
export type SemanticFinding = Finding & {semantic_id:string};
export type Simulation = {simulation_id:string;hypothetical:boolean;persisted:boolean;base_snapshot:string;overlays:(HypotheticalOverlay&{original_observed_value:unknown;current_effective_value:unknown;hypothetical_value:unknown;evidence_ref:Evidence})[];before:SemanticFinding[];after:SemanticFinding[];resolved_in_simulation:SemanticFinding[];unchanged:SemanticFinding[];newly_introduced:SemanticFinding[];changed:{semantic_id:string;before:SemanticFinding;after:SemanticFinding}[];warnings:string[]};
export type ActionCatalog = {version:string;objective_unit:string;source_snapshot:string;assumptions:string[];actions:{key:string;minutes:number;description:string}[]};
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
async function api<T>(path:string, init?:RequestInit):Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {...init, headers:{...(init?.body instanceof FormData ? {} : {'Content-Type':'application/json'}), ...init?.headers}, cache:'no-store'});
  if (!response.ok) {
    const body = await response.json().catch(()=>null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : `RiskVault API returned ${response.status}`);
  }
  return response.json() as Promise<T>;
}
const path = (id:string)=>`/api/submissions/${encodeURIComponent(id)}`;
export const riskVaultApi = {
  schema:()=>api<{business_fields:string[]}>('/api/schema'),
  catalog:(id:string)=>api<ActionCatalog>(`${path(id)}/resolution-actions/catalog`),
  plans:(id:string)=>api<ResolutionPlan[]>(`${path(id)}/resolution-plans`),
  plan:(id:string)=>api<ResolutionPlan>(`/api/resolution-plans/${encodeURIComponent(id)}`),
  generatePlan:(id:string,body:{finding_ids:string[];actor:string;allow_manual_review_only:boolean;overrides:EffortOverride[];source_snapshot?:string})=>api<ResolutionPlan>(`${path(id)}/resolution-plans`,{method:'POST',body:JSON.stringify(body)}),
  actionEvent:(id:string,actionId:string,body:{status:string;actor:string;reason:string})=>api<ResolutionPlan>(`/api/resolution-plans/${encodeURIComponent(id)}/actions/${encodeURIComponent(actionId)}/events`,{method:'POST',body:JSON.stringify(body)}),
  simulate:(id:string,overlays:HypotheticalOverlay[],source_snapshot?:string)=>api<Simulation>(`${path(id)}/simulate`,{method:'POST',body:JSON.stringify({overlays,source_snapshot})}),
  health:()=>api<{status:string}>('/api/health'),
  submissions:()=>api<Submission[]>('/api/submissions'),
  submission:(id:string)=>api<Submission>(path(id)),
  createSubmission:(insured_name:string,industry='Commercial Property')=>api<Submission>('/api/submissions',{method:'POST',body:JSON.stringify({insured_name,industry})}),
  upload:(id:string,files:{file:File; type:DocumentType}[])=>{
    const body=new FormData(); files.forEach(({file})=>body.append('files',file)); body.append('document_types',JSON.stringify(files.map(f=>f.type)));
    return api<DocumentRecord[]>(`${path(id)}/documents`,{method:'POST',body});
  },
  process:(id:string)=>api<{job_id:string;status:string}>(`${path(id)}/process`,{method:'POST'}),
  processingStatus:(id:string)=>api<Processing>(`${path(id)}/processing-status`),
  review:(id:string,finding:string,body:ReviewInput)=>api<Finding>(`${path(id)}/findings/${encodeURIComponent(finding)}/reviews`,{method:'POST',body:JSON.stringify(body)}),
  source:(id:string,evidence:Pick<Evidence,'document_id'|'page_number'>,download=false)=>`${API_BASE}${path(id)}/documents/${encodeURIComponent(evidence.document_id)}${download?'?download=true':''}${!download&&evidence.page_number?`#page=${evidence.page_number}`:''}`,
};
