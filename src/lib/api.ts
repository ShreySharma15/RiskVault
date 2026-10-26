export type DocumentType = 'APPLICATION' | 'SOV' | 'LOSS_RUN' | 'INSPECTION';
export type Evidence = { evidence_id:string; document_id:string; filename:string; sha256:string; page_number:number|null; bounding_box:number[]|null; sheet_name:string|null; cell_reference:string|null; snippet:string };
export type Observation = { observation_id:string; document_id:string; scope:'S'|'P'|'C'; record_uid:string; canonical_key:string; raw_label:string; raw_value:unknown; normalized_value:unknown; value_type:string; currency_or_unit:string|null; extraction_status:string; normalization_status:string; evidence_ref:Evidence; context:Record<string,unknown> };
export type Review = { review_id:string; actor:string; timestamp:string; action:string; note:string; observation_id:string|null; corrected_value:unknown; normalized_corrected_value?:unknown };
export type Finding = { finding_id:string; rule_id:string; finding_type:string; field_key:string; record_ids:string[]; observation_ids:string[]; reason:string; severity:string; status:string; review_history:Review[] };
export type DocumentRecord = { document_id:string; filename:string; document_type:DocumentType; size:number; sha256:string; mime_type:string; uploaded_at:string; status:string; error:string|null };
export type Processing = {status:string; stage:string; progress:number; error:string|null};
export type Submission = { id:string; insured_name:string; industry:string; status:string; created_at:string; updated_at:string; documents:DocumentRecord[]; observations:Observation[]; properties:{property_uid:string; match_status:string}[]; claims:{claim_uid:string}[]; findings:Finding[]; reviews:Review[]; events:{timestamp:string; title:string; actor?:string; note?:string}[]; completeness:{present:number; required:number; percent:number|null; definition:string}; processing:Processing; arithmetic?:{tiv_checked:number; claims_checked:number; note:string} };
export type ReviewInput = {actor:string; action:'confirm'|'dismiss'|'correct'|'resolve'|'request_information'; note:string; observation_id?:string; corrected_value?:string};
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
