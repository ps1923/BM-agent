import { request } from './client'
import type { Project, Receipt, Job, Template, Publication, Classroom, Draft } from '../types/online'
const base = '/online'
export const online = {
  list: () => request<Publication[]>(base + '/publications'),
  classes: () => request<Classroom[]>(base + '/classes'),
  template: () => request<Template>(base + '/templates/score-analysis'),
  createClass: (courseId: number, name: string) => request<{id:number}>(base+'/classes','POST',{courseId,name}),
  members: (id: number) => request<Array<{id:number;display_name:string;email:string;selected:number}>>(base+'/classes/'+id+'/members'),
  setMembers: (id: number, studentIds: number[]) => request(base+'/classes/'+id+'/members','PUT',{studentIds}),
  draft: (id: number) => request<Draft>(base+'/publications/'+id+'/config'),
  saveDraft: (d: Draft,id?:number) => request<{id:number} | null>(base+'/publications'+(id?'/'+id:''),id?'PUT':'POST',d),
  publish: (id: number) => request(base+'/publications/'+id+'/publish','POST'),
  close: (id: number, archive = false) => request(base+'/publications/'+id+(archive?'/archive':'/close'),'POST'),
  open: (id: number) => request<Project>(base+'/publications/'+id+'/projects','POST'),
  project: (id: number) => request<Project>(base+'/projects/'+id),
  run: (id: number,key: string,filePath:string,content:string,args?:unknown[]) =>
    request<Receipt>(base+'/projects/'+id+'/nodes/'+key+'/runs','POST',{filePath,content,args}),
  submit: (id: number,key:string,body:unknown) =>
    request<Receipt>(base+'/projects/'+id+'/nodes/'+key+'/submissions','POST',body),
  recheck: (id:number,body:{baseVersion:number;clientRequestId:string}) =>
    request<Receipt>(base+'/projects/'+id+'/rechecks','POST',body),
  retry: (jobId:number,body:{baseVersion:number;clientRequestId:string}) =>
    request<Receipt>(base+'/jobs/'+jobId+'/retry','POST',body),
  job: (id:number) => request<Job>(base+'/jobs/'+id),
  history: (id:number) => request<Array<{id:number;version:number;node_key:string;job_id:number;status:string;created_at:string;
    attempts?:Array<{id:number;kind:string;status:string;source_job_id:number|null;created_at:string;finished_at:string|null}>}>>(base+'/projects/'+id+'/submissions'),
  snapshot: (id:number) => request<{id:number;version:number;nodeKey:string;files:Record<string,string>;job:Job|null;attempts?:Job[]}>(base+'/snapshots/'+id),
}

