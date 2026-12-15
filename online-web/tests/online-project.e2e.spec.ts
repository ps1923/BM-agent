import { test, expect, type APIRequestContext } from '@playwright/test'

const env=process.env
const required=['ONLINE_E2E_TEACHER_EMAIL','ONLINE_E2E_TEACHER_PASSWORD','ONLINE_E2E_A_EMAIL',
  'ONLINE_E2E_A_PASSWORD','ONLINE_E2E_B_EMAIL','ONLINE_E2E_B_PASSWORD','ONLINE_E2E_COURSE_ID',
  'ONLINE_E2E_A_ID','ONLINE_E2E_B_ID'] as const
test.skip(required.some(k=>!env[k]),'需要隔离 MySQL、真实 Docker、已建课程及两个学生账号')

async function login(ctx:APIRequestContext,email:string,password:string) {
  const r=await ctx.post('/api/auth/login',{data:{email,password}})
  expect(r.ok()).toBeTruthy()
}
async function completed(ctx:APIRequestContext,id:number) {
  let job:any
  await expect.poll(async()=>{
    const r=await ctx.get('/api/online/jobs/'+id)
    expect(r.ok()).toBeTruthy(); job=await r.json()
    return job.status
  },{timeout:30000,intervals:[300,600,1000]}).toMatch(/^(passed|failed|pending|system_error)$/)
  return job
}
test('真实发布、隔离、快照、参数变化与七节点验收',async({playwright,page})=>{
  const teacher=await playwright.request.newContext({baseURL:env.ONLINE_E2E_URL||'http://127.0.0.1:8080'})
  const a=await playwright.request.newContext({baseURL:env.ONLINE_E2E_URL||'http://127.0.0.1:8080'})
  const b=await playwright.request.newContext({baseURL:env.ONLINE_E2E_URL||'http://127.0.0.1:8080'})
  try {
    await login(teacher,env.ONLINE_E2E_TEACHER_EMAIL!,env.ONLINE_E2E_TEACHER_PASSWORD!)
    await login(a,env.ONLINE_E2E_A_EMAIL!,env.ONLINE_E2E_A_PASSWORD!)
    await login(b,env.ONLINE_E2E_B_EMAIL!,env.ONLINE_E2E_B_PASSWORD!)
    const call=async(ctx:APIRequestContext,path:string,data?:unknown,method='POST')=>{
      const r=await ctx.fetch('/api/online'+path,{method,data})
      expect(r.ok(),await r.text()).toBeTruthy()
      const text=await r.text();return text?JSON.parse(text):null
    }
    const c=await call(teacher,'/classes',{courseId:Number(env.ONLINE_E2E_COURSE_ID),name:'e2e-'+Date.now()})
    await call(teacher,'/classes/'+c.id+'/members',{studentIds:[Number(env.ONLINE_E2E_A_ID),Number(env.ONLINE_E2E_B_ID)]},'PUT')
    const template=await call(teacher,'/templates/score-analysis',undefined,'GET')
    const pub=await call(teacher,'/publications',{classId:c.id,title:'在线实验验收',requirements:'完成七节点',
      deadline:new Date(Date.now()+86400000).toISOString(),template})
    await call(teacher,'/publications/'+pub.id+'/publish')
    let pa=await call(a,'/publications/'+pub.id+'/projects')
    const pb=await call(b,'/publications/'+pub.id+'/projects')
    expect(pa.files).toEqual(pb.files);expect(pa.projectId).not.toBe(pb.projectId)
    expect((await b.get('/api/online/projects/'+pa.projectId)).status()).toBeGreaterThanOrEqual(400)
    const implementations:Record<string,string>={
      passed:'PASS_SCORE = 80\ndef passed(score):\n    return score >= PASS_SCORE\n',
      average:'def average(scores):\n    return sum(scores)/len(scores) if scores else 0\n',
      percent:'def percent(rate):\n    return f"{rate:.1%}"\n',
      rate:'from passed import passed\ndef pass_rate(scores):\n    return sum(passed(s) for s in scores)/len(scores) if scores else 0\n',
      stats:'from average import average\nfrom rate import pass_rate\ndef stats(scores):\n    return [average(scores), pass_rate(scores)]\n',
      render:'from percent import percent\ndef render(avg, rate):\n    return f"平均分 {avg:.1f}，及格率 {percent(rate)}"\n',
      report:'from stats import stats\nfrom render import render\ndef report(scores):\n    return render(*stats(scores))\n',
    }
    const submit=async(key:string,content:string)=>{
      const body={baseVersion:pa.version,clientRequestId:crypto.randomUUID(),filePath:key+'.py',content}
      const path='/projects/'+pa.projectId+'/nodes/'+key+'/submissions'
      const r=await call(a,path,body)
      const retry=await call(a,path,body)
      expect(retry.snapshotId).toBe(r.snapshotId)
      const stale=await a.post('/api/online'+path,{data:{...body,clientRequestId:crypto.randomUUID()}})
      expect(stale.status()).toBe(409)
      const j=await completed(a,r.jobId)
      pa=await call(a,'/projects/'+pa.projectId,undefined,'GET')
      return j
    }
    const forbidden=await a.post('/api/online/projects/'+pa.projectId+'/nodes/rate/submissions',{data:{
      baseVersion:0,clientRequestId:crypto.randomUUID(),filePath:'passed.py',content:'pass'}})
    expect(forbidden.status()).toBe(403)
    expect((await submit('passed','PASS_SCORE=80\ndef passed(score):\n    return score >= 60\n')).status).toBe('failed')
    for(const key of ['passed','average','percent','rate','stats','render','report']) {
      const job=await submit(key,implementations[key])
      expect(job.status,JSON.stringify(job.result)).toBe('passed')
      for(const c of job.result.cases) if(c.input===undefined) {
        expect(c.expected).toBeUndefined();expect(c.actual).toBeUndefined()
      }
    }
    const completedProject=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    expect(completedProject.completed).toBe(true)
    const downstream=await submit('passed',implementations.passed+'\n# harmless edit triggers dependency recheck\n')
    expect(downstream.status).toBe('passed')
    const refreshed=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    const status=Object.fromEntries(refreshed.nodes.map((n:any)=>[n.key,n.status]))
    expect(status.passed).toBe('passed')
    expect(status.rate).toBe('recheck_required')
    expect(status.stats).toBe('recheck_required')
    expect(status.report).toBe('recheck_required')
    expect(status.average).toBe('passed')
    expect(status.percent).toBe('passed')
    expect(status.render).toBe('passed')
    expect(refreshed.completed).toBe(false)
    const history=await call(a,'/projects/'+pa.projectId+'/submissions',undefined,'GET')
    expect(history).toHaveLength(9)
    const old=await call(a,'/snapshots/'+history[8].id,undefined,'GET')
    expect(old.files['passed.py']).toContain('return score >= 60')
    expect(old.job.status).toBe('failed')
    expect((await call(b,'/projects/'+pb.projectId,undefined,'GET')).files).toEqual(pb.files)
    const brokenRate='from passed import passed\ndef pass_rate(scores):\n    return 0\n'
    const rateFailure=await submit('rate',brokenRate)
    expect(rateFailure.status).toBe('failed')
    pa=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    expect(pa.nodes.find((n:any)=>n.key==='rate').status).toBe('failed')
    const blockedReceipt=await call(a,'/projects/'+pa.projectId+'/rechecks',{
      baseVersion:pa.version,clientRequestId:crypto.randomUUID()})
    expect(blockedReceipt.targetKeys).toContain('stats')
    const blockedBatch=await completed(a,blockedReceipt.jobId)
    expect(blockedBatch.status).toBe('pending')
    expect(blockedBatch.result.nodeResults.find((n:any)=>n.nodeKey==='stats').status).toBe('blocked')
    pa=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    const repaired=await submit('rate',implementations.rate)
    expect(repaired.status).toBe('passed')
    pa=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    const resumed=await call(a,'/projects/'+pa.projectId+'/rechecks',{
      baseVersion:pa.version,clientRequestId:crypto.randomUUID()})
    const resumedBatch=await completed(a,resumed.jobId)
    expect(resumedBatch.status).toBe('passed')
    expect(resumedBatch.result.targetKeys).toEqual(['stats','report'])
    pa=await call(a,'/projects/'+pa.projectId,undefined,'GET')
    expect(pa.completed).toBe(true)
    const context=await page.context()
    const loginPage=await context.request.post('/api/auth/login',{data:{email:env.ONLINE_E2E_A_EMAIL,password:env.ONLINE_E2E_A_PASSWORD}})
    expect(loginPage.ok()).toBeTruthy()
    await page.goto('/online/index.html#/work/'+pa.projectId+'/passed')
    await expect(page.getByRole('button',{name:'保存节点'})).toBeVisible()
    await page.locator('.monaco-editor').click()
    await page.keyboard.press('Control+A')
    await page.keyboard.insertText(implementations.passed+'\n# browser recheck draft\n')
    await expect(page.getByText(/草稿已保存/)).toBeVisible({timeout:5000})
    await page.getByRole('button',{name:'保存节点'}).click()
    await page.getByRole('button',{name:'确认提交'}).click()
    await expect(page.getByText(/3 个节点待复验/)).toBeVisible({timeout:30000})
    await page.getByRole('button',{name:'继续复验'}).click()
    await expect(page.getByText(/节点验收已通过/)).toBeVisible({timeout:30000})
  } finally { await teacher.dispose();await a.dispose();await b.dispose() }
})

