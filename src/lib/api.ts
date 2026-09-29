const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers: { ...(init?.body instanceof FormData ? {} : {'Content-Type':'application/json'}), ...init?.headers }, cache:'no-store' });
  if (!response.ok) throw new Error(`RiskVault API returned ${response.status}`);
  return response.json() as Promise<T>;
}
export const riskVaultApi = {
  health: () => api<{status:string}>('/api/health'),
  loadDemo: () => api('/api/demo/load',{method:'POST'}),
  submissions: () => api<unknown[]>('/api/submissions'),
  submission: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}`),
  createSubmission: (insured_name:string,industry:string) => api('/api/submissions',{method:'POST',body:JSON.stringify({insured_name,industry})}),
  upload: (id:string,files:File[]) => {const body=new FormData();files.forEach(file=>body.append('files',file));return api(`/api/submissions/${encodeURIComponent(id)}/documents`,{method:'POST',body});},
  process: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/process`,{method:'POST'}),
  processingStatus: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/processing-status`),
  fields: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/fields`),
  conflicts: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/conflicts`),
  missing: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/missing-information`),
  evidence: (id:string) => api(`/api/submissions/${encodeURIComponent(id)}/evidence`),
};
