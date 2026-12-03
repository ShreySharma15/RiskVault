import { expect, test } from '@playwright/test';
import path from 'node:path';

const fixtures=path.resolve('RiskVault_Synthetic_Dataset/data/synthetic/submissions');
const artifacts=process.env.E2E_ARTIFACT_DIR||'reports';
const sources=[['Application PDF','01_commercial_property_application.pdf'],['Statement of values XLSX','02_statement_of_values.xlsx'],['Loss runs PDF','03_loss_runs.pdf'],['Inspection PDF','04_property_inspection_report.pdf']];
const cases=[{id:'RV-001',insured:'Aster Components Private Limited',observations:59,findings:0},{id:'RV-002',insured:'Meridian Packaging Industries LLP',observations:59,findings:4},{id:'RV-003',insured:'Cedar Logistics and Storage Private Limited',observations:68,findings:2}];

for(const scenario of cases){
  test(`${scenario.id}: upload, process, evidence, review, download and persistence`,async({page})=>{
    const errors:string[]=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=400)errors.push(`${r.status()} ${r.url()}`)});
    await page.goto('/');
    await page.getByRole('button',{name:'Analyze a submission',exact:true}).click();
    await page.getByRole('button',{name:'New submission',exact:true}).click();
    for(const [label,file] of sources)await page.getByLabel(label,{exact:true}).setInputFiles(path.join(fixtures,scenario.id,file));
    await expect(page.getByRole('button',{name:'Analyze submission',exact:true})).toBeEnabled();
    await page.getByRole('button',{name:'Analyze submission',exact:true}).click();
    await expect(page.getByRole('heading',{name:scenario.insured,exact:true})).toBeVisible();
    await expect(page.getByText('Ready for review',{exact:true})).toBeVisible();
    await expect(page.locator('.live-finding')).toHaveCount(scenario.findings);
    await expect(page.locator('.detail-metrics .metric-value').nth(1)).toHaveText(String(scenario.observations));
    await page.getByRole('tab',{name:'Extracted data',exact:true}).click();
    await expect(page.getByText(`${scenario.observations} observations · Original and normalized values retained`)).toBeVisible();
    await page.getByLabel('Find a field').fill('building_value');
    await page.locator('.field-table tbody tr').first().getByRole('button').first().click();
    await expect(page.getByRole('dialog',{name:'building value'})).toBeVisible();
    await expect(page.getByRole('link',{name:'Open original source'})).toHaveAttribute('href',/#page=1$/);
    await expect(page.locator('iframe[title="Original PDF evidence"]')).toHaveAttribute('src',/#page=1$/);
    await page.getByRole('button',{name:'Close evidence'}).click();
    if(scenario.findings){
      await page.getByRole('tab',{name:'Overview',exact:true}).click();
      await page.locator('.live-finding').first().getByRole('button',{name:'Review finding'}).click();
      await page.getByLabel('Reviewer name').fill('Browser test reviewer');
      await page.getByLabel('Review note').fill('Verified original source evidence in browser test');
      await page.getByRole('button',{name:'Save review',exact:true}).click();
      await expect(page.locator('.live-finding').first().getByText('confirmed',{exact:true})).toBeVisible();
      await page.locator('.live-finding').first().getByRole('button',{name:'Review finding'}).click();
      await expect(page.getByText('Browser test reviewer · confirm',{exact:true})).toBeVisible();
      await page.getByRole('button',{name:'Close review'}).click();
    }
    await page.getByRole('tab',{name:'Documents',exact:true}).click();
    await page.getByRole('button',{name:/02_statement_of_values.xlsx/}).click();
    await expect(page.getByRole('heading',{name:'Workbook source'})).toBeVisible();
    const downloaded=page.waitForEvent('download');
    await page.getByRole('link',{name:'Download source'}).click();
    expect((await downloaded).suggestedFilename()).toBe('02_statement_of_values.xlsx');
    await page.getByRole('tab',{name:'Timeline',exact:true}).click();
    await expect(page.getByText(new RegExp(`Processing ready: ${scenario.observations} observations`))).toBeVisible();
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:`${artifacts}/browser-${scenario.id}.png`,fullPage:true});
    await page.reload();
    await page.getByRole('button',{name:'Open workspace',exact:true}).click();
    await page.getByRole('button',{name:new RegExp(scenario.insured)}).first().click();
    await expect(page.getByRole('heading',{name:scenario.insured,exact:true})).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test('mobile intake remains usable',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await page.getByRole('button',{name:'Analyze a submission',exact:true}).click();
  await page.getByRole('button',{name:'New submission',exact:true}).click();
  await expect(page.getByLabel('Application PDF',{exact:true})).toBeVisible();
  await page.screenshot({path:`${artifacts}/browser-mobile.png`,fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
