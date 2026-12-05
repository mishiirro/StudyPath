import {MockApi} from "./mockApi";
import {ApiError} from "./errors";
import type {AnswerResult,CreateSession,Dataset,DatasetId,EditInputs,ExperimentView,HistoryEvent,HistoryPage,Id,PlacementQuestion,SessionView,SubmitAnswer,SubmitPlacement,TaskKind,TaskView} from "./types";
export interface StudyApi {
 getPlacementTest(id: DatasetId): Promise<PlacementQuestion[]>;
 submitPlacement(id: DatasetId, body: SubmitPlacement): Promise<SessionView>;
 getDatasets():Promise<Dataset[]>;createSession(body:CreateSession):Promise<SessionView>;getSession(id:Id):Promise<SessionView>;
 getTask(id:Id,kind:TaskKind,topic:string):Promise<TaskView>;submitAnswer(id:Id,kind:TaskKind,body:SubmitAnswer):Promise<AnswerResult>;
 patchInputs(id:Id,body:EditInputs):Promise<SessionView>;getHistory(id:Id,after?:number,limit?:number):Promise<HistoryPage>;getExperiments():Promise<ExperimentView>;
}
class HttpApi implements StudyApi{
 constructor(private base:string){}
 private async req<T>(path:string,init?:RequestInit):Promise<T>{
  let response:Response;try{response=await fetch(this.base+path,{...init,headers:{"Content-Type":"application/json",...init?.headers}})}catch{throw new ApiError(0,"network_error","Нет связи с API. Проверьте backend и адрес.")}
  const data=await response.json().catch(()=>null);if(!response.ok){const e=data?.error;throw new ApiError(response.status,e?.code??"http_error",e?.message??"Ошибка API",e?.fields??[],e?.current_revision??null)}return data as T;
 }
 getPlacementTest(id: DatasetId) {
  return this.req<{questions: PlacementQuestion[]}>("/placement/" + encodeURIComponent(id)).then(({questions}) => questions);
 }
 submitPlacement(id: DatasetId, body: SubmitPlacement) {
  return this.req<SessionView>("/placement/" + encodeURIComponent(id), {method: "POST", body: JSON.stringify(body)});
 }
 getDatasets(){return this.req<{datasets:Dataset[]}>("/datasets").then((x)=>x.datasets)}
 createSession(body:CreateSession){return this.req<SessionView>("/sessions",{method:"POST",body:JSON.stringify(body)})}
 getSession(id:Id){return this.req<SessionView>("/sessions/"+encodeURIComponent(id))}
 getTask(id:Id,k:TaskKind,t:string){const r=k==="diagnostic"?"diagnostics":"lesson";return this.req<TaskView>("/sessions/"+encodeURIComponent(id)+"/"+r+"/tasks/"+encodeURIComponent(t))}
 submitAnswer(id:Id,k:TaskKind,b:SubmitAnswer){const r=k==="diagnostic"?"diagnostics":"lesson";return this.req<AnswerResult>("/sessions/"+encodeURIComponent(id)+"/"+r+"/answers",{method:"POST",body:JSON.stringify(b)})}
 patchInputs(id:Id,b:EditInputs){return this.req<SessionView>("/sessions/"+encodeURIComponent(id)+"/inputs",{method:"PATCH",body:JSON.stringify(b)})}
 getHistory(id:Id,after=0,limit=50){return this.req<HistoryPage>("/sessions/"+encodeURIComponent(id)+"/history?after_seq="+after+"&limit="+limit)}
 getExperiments(){return this.req<ExperimentView>("/experiments")}
}
export const newRequestId=()=>typeof crypto!=="undefined"&&"randomUUID"in crypto?crypto.randomUUID():"xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g,(c)=>{const r=Math.random()*16|0;return(c==="x"?r:(r&3|8)).toString(16)});
export const makeMutation=(expected_revision:number)=>({request_id:newRequestId(),expected_revision});
export const apiMode:"mock"|"http"=import.meta.env.VITE_API_MODE==="mock"?"mock":"http";
export const api:StudyApi=apiMode==="mock"?new MockApi():new HttpApi(import.meta.env.VITE_API_BASE_URL||"/api/v1");

export async function historyFor(view: SessionView): Promise<HistoryEvent[]> {
 const events: HistoryEvent[] = [];
 let after: number | null = 0;
 while (after !== null) {
  const page = await api.getHistory(view.session_id, after);
  events.push(...page.events.filter((event) => event.revision <= view.revision));
  after = events[events.length - 1]?.revision === view.revision ? null : page.next_after_seq;
 }
 return events;
}
