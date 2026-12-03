import { expect, test, APIRequestContext, Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const api=process.env.E2E_API_URL||'http://localhost:8000';
const artifacts=process.env.E2E_ARTIFACT_DIR||'reports/v2-browser';
async function create(request:APIRequestContext,scenario:string){
  const response=await request.post(`${api}/api/submissions`,{data:{insured_name:'V2 browser test'}});
  expect(response.status()).toBe(201);const {id}=await response.json();
  const folder=path.resolve('RiskVault_Synthetic_Dataset/data/synthetic/submissions',scenario);
  const names=['01_commercial_property_application.pdf','02_statement_of_values.xlsx','03_loss_runs.pdf','04_property_inspection_report.pdf'];
  const body=new FormData();
  for(const name of names)body.append('files',new Blob([fs.readFileSync(path.join(folder,name))]),name);
  body.append('document_types',JSON.stringify(['APPLICATION','SOV','LOSS_RUN','INSPECTION']));
  const upload=await fetch(`${api}/api/submissions/${id}/documents`,{method:'POST',body});expect(upload.status).toBe(200);
  expect((await request.post(`${api}/api/submissions/${id}/process`)).status()).toBe(202);
  await expect.poll(async()=>{const r=await request.get(`${api}/api/submissions/${id}`);return (await r.json()).status},{timeout:20000}).toBe('ready');
  return (await request.get(`${api}/api/submissions/${id}`)).json();
}
async function open(page:Page,id:string){
  await page.goto('/');await page.getByRole('button',{name:'Analyze a submission',exact:true}).click();
  await page.getByRole('button',{name:new RegExp(id)}).click();
  await page.getByRole('tab',{name:'Resolution Plan',exact:true}).click();
  await expect(page.getByLabel('Local reviewer label (unverified)')).toBeVisible();
}

test('V2 plan persistence, source evidence, transitions, simulate/discard and stale state',async({page,request})=>{
  test.setTimeout(90000);const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  const s=await create(request,'RV-003');await open(page,s.id);
  await page.getByLabel('Local reviewer label (unverified)').fill('V2 browser reviewer');
  await page.getByRole('button',{name:'Generate verification plan',exact:true}).click();
  await expect(page.getByText('Fresh snapshot',{exact:true})).toBeVisible();
  await expect(page.locator('.v2-plan .v2-summary b').first()).toHaveText('8');
  await page.getByRole('button',{name:'View linked source',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'building id'})).toBeVisible();
  await page.getByRole('button',{name:'Close evidence'}).click();
  await page.getByRole('button',{name:'Accept action',exact:true}).click();
  await expect(page.locator('.v2-action').getByText('accepted',{exact:true})).toBeVisible();
  await page.reload();await page.getByRole('button',{name:'Open workspace',exact:true}).click();
  await page.getByRole('button',{name:new RegExp(s.id)}).click();await page.getByRole('tab',{name:'Resolution Plan'}).click();
  await expect(page.locator('.v2-action').getByText('accepted',{exact:true})).toBeVisible();
  await page.getByLabel('Canonical field').selectOption('year_built');
  const choices=page.getByLabel('Source observation');
  const options=await choices.locator('option').allTextContents();
  for(const cell of ['E2','E3']){
    const option=options.find(t=>t.includes(`Locations ${cell}`));expect(option).toBeTruthy();
    await choices.selectOption({label:option!});
    await page.getByLabel('Proposed normalized value').fill('2018');
    await page.getByLabel('Hypothesis rationale').fill('Explore independently correcting this original source slot');
    await page.getByRole('button',{name:'Add to scenario',exact:true}).click();
  }
  await page.getByRole('button',{name:'Simulate what-if',exact:true}).click();
  await expect(page.locator('.v2-preview')).toBeVisible();
  await expect(page.locator('.v2-preview .v2-summary b').first()).toHaveText('1');
  await expect(page.locator('.v2-preview .v2-summary b').nth(1)).toHaveText('1');
  const unchanged=await (await request.get(`${api}/api/submissions/${s.id}`)).json();expect(unchanged.observations).toEqual(s.observations);expect(unchanged.findings).toEqual(s.findings);
  await page.screenshot({path:`${artifacts}/v2-plan-simulation.png`,fullPage:true});
  await page.getByRole('button',{name:'Discard scenario',exact:true}).click();await expect(page.locator('.v2-preview')).toHaveCount(0);
  await page.getByLabel('Proposed normalized value').fill('impossible');await page.getByRole('button',{name:'Simulate what-if',exact:true}).click();await expect(page.locator('.v2-whatif .live-error')).toContainText('invalid');
  await request.post(`${api}/api/submissions/${s.id}/findings/${s.findings[0].finding_id}/reviews`,{data:{actor:'Separate reviewer',action:'confirm',note:'Trigger freshness invalidation'}});
  await page.getByRole('button',{name:'Refresh plans',exact:true}).click();await expect(page.getByText('Stale — regenerate',{exact:true})).toBeVisible();
  expect(errors).toEqual([]);
});

test('V2 mobile explicitly separates infeasible coverage from enabled manual triage',async({page,request})=>{
  test.setTimeout(90000);const s=await create(request,'RV-002');await page.setViewportSize({width:390,height:844});await open(page,s.id);
  await page.getByLabel('Local reviewer label (unverified)').fill('Mobile reviewer');
  await page.getByRole('button',{name:'Generate verification plan',exact:true}).click();
  await expect(page.getByText('Uncovered: prior losses declared',{exact:true})).toBeVisible();
  await expect(page.locator('.v2-plan .v2-summary b').nth(2)).toHaveText('75%');
  await page.getByLabel('Allow manual-review-only triage outcomes').check();
  await page.getByRole('button',{name:'Generate verification plan',exact:true}).click();
  await expect(page.locator('.v2-plan .v2-summary b').nth(3)).toHaveText('100%');
  await expect(page.locator('.v2-plan .v2-summary b').nth(2)).toHaveText('75%');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({path:`${artifacts}/v2-mobile-plan.png`,fullPage:true});
});
