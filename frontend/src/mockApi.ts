import questionBank from "../../data/placement-questions.json";
import lessonBank from "../../data/tasks.json";
import {ApiError} from "./errors";
import type {AnswerResult,Budget,CreateSession,Dataset,EditInputs,ExperimentView,Goal,GoalPlan,HistoryEvent,HistoryPage,Id,InputChange,OptimizePlan,Recommendation,Score,ScoreMap,SessionView,Step,SubmitAnswer,TaskKind,TaskView,Topic,TopicId,TopicStatus,DatasetId,PlacementQuestion,PlacementReport,SubmitPlacement} from "./types";
const STORE="studypath.mock.sessions.v1",copy=<T,>(x:T):T=>JSON.parse(JSON.stringify(x)) as T,now=()=>new Date().toISOString();
const cmp=(a:string,b:string)=>a<b?-1:a>b?1:0,uid=()=>typeof crypto!=="undefined"&&"randomUUID"in crypto?crypto.randomUUID():"mock-"+Date.now()+"-"+Math.random();
export const MOCK_DATASETS:Dataset[]=[
 {id:"base-a-d",title:"Базовый · A–D",mastery_threshold:70,topics:[{id:"A",title:"Переменные",duration_minutes:10,prerequisite_ids:[]},{id:"B",title:"Условия",duration_minutes:15,prerequisite_ids:["A"]},{id:"C",title:"Циклы",duration_minutes:20,prerequisite_ids:["B"]},{id:"D",title:"Массивы",duration_minutes:10,prerequisite_ids:["A"]}],initial_scores:{A:80,B:40,C:50,D:60},default_goals:[]},
 {id:"extended-a-e",title:"Расширенный · A–E",mastery_threshold:70,topics:[{id:"A",title:"Переменные",duration_minutes:10,prerequisite_ids:[]},{id:"B",title:"Условия",duration_minutes:15,prerequisite_ids:["A"]},{id:"C",title:"Циклы",duration_minutes:20,prerequisite_ids:["B"]},{id:"D",title:"Массивы",duration_minutes:10,prerequisite_ids:["A"]},{id:"E",title:"Поиск",duration_minutes:15,prerequisite_ids:["B","D"]}],initial_scores:{A:80,B:40,C:50,D:60,E:0},default_goals:[{topic_id:"C",weight:6},{topic_id:"E",weight:9}]}
];
type PlacementReceipt = {requestId: Id; signature: string; snapshot: SessionView};
type Rec={view:SessionView;events:HistoryEvent[];placementReceipt?:PlacementReceipt};type Store=Record<string,Rec>;
const fail=(s:number,c:string,m:string,f:ApiError["fields"]=[],rev:number|null=null)=>new ApiError(s,c,m,f,rev);
const budget=(total:number,spent:number):Budget=>({total_minutes:total,spent_minutes:spent,remaining_minutes:total-spent});
const mastered=(s:Score,t:number)=>s!==null&&s>=t,byId=(topics:Topic[])=>new Map(topics.map((t)=>[t.id,t]));
const prompts:Record<string,{l:string;d:string;h:string;a:string}>={
 A:{l:"Создайте переменную x и присвойте ей число 4.",d:"Как задать x равным 4?",h:"Переменная хранит значение по имени.",a:"x = 4"},
 B:{l:"Запишите условие, истинное, когда x строго больше нуля.",d:"Как проверить, что x строго больше нуля?",h:"Условие сравнивает значение и выбирает ветвь.",a:"x > 0"},
 C:{l:"Цикл начинается с i = 0 и идёт, пока i < 3. Сколько раз он повторится?",d:"Сколько значений примет i, пока i < 3?",h:"Цикл повторяет блок, пока условие истинно.",a:"3"},
 D:{l:"Какой элемент стоит по индексу 2 в [1, 3, 4]?",d:"Что стоит по индексу 1 в [2, 4, 6]?",h:"Индексация массива начинается с нуля.",a:"4"},
 E:{l:"Сколько раз значение 3 встречается в [3, 1, 3]?",d:"Какое значение в [5, 2, 5] встречается дважды?",h:"Поиск проверяет каждый элемент.",a:"2"}
};
function route(v:SessionView,id:string):string[]{
 const map=byId(v.topics),seen=new Set<string>(),path=new Set<string>(),out:string[]=[];
 const visit=(x:string)=>{if(mastered(v.scores[x],v.mastery_threshold)||seen.has(x)||path.has(x))return;path.add(x);for(const p of [...(map.get(x)?.prerequisite_ids??[])].sort(cmp))visit(p);path.delete(x);seen.add(x);out.push(x)};
 visit(id);return out;
}
const steps=(v:SessionView,ids:string[]):Step[]=>ids.map((id)=>({topic_id:id,duration_minutes:v.topics.find((t)=>t.id===id)!.duration_minutes,diagnostic_required:v.scores[id]===null}));
function plans(v:SessionView):{one:GoalPlan|null;many:OptimizePlan|null}{
 let one:GoalPlan|null=null;if(v.inputs.goal_topic_id){const s=steps(v,route(v,v.inputs.goal_topic_id)),n=s.reduce((a,b)=>a+b.duration_minutes,0),short=Math.max(0,n-v.budget.remaining_minutes);one={goal_topic_id:v.inputs.goal_topic_id,status:!s.length?"already_mastered":short?"insufficient_budget":"feasible",steps:s,total_minutes:n,shortfall_minutes:short}}
 const goals=[...v.inputs.weighted_goals].sort((a,b)=>cmp(a.topic_id,b.topic_id));if(!goals.length)return{one,many:null};
 const closures=goals.map((g)=>new Set(route(v,g.topic_id))),map=byId(v.topics);
 const order=(set:Set<string>)=>{const seen=new Set<string>(),out:string[]=[];const visit=(id:string)=>{if(seen.has(id)||!set.has(id))return;for(const p of [...(map.get(id)?.prerequisite_ids??[])].sort(cmp))if(set.has(p))visit(p);seen.add(id);out.push(id)};[...set].sort(cmp).forEach(visit);return out};
 let best=-1,maskBest=0,minBest=Infinity,keyBest="";
 for(let mask=0;mask<2**goals.length;mask++){const set=new Set<string>();let weight=0;goals.forEach((g,i)=>{if(mask&(1<<i)){weight+=g.weight;closures[i].forEach((x)=>set.add(x))}});const ids=order(set),minutes=ids.reduce((n,x)=>n+map.get(x)!.duration_minutes,0),key=ids.join(">");if(minutes<=v.budget.remaining_minutes&&(weight>best||(weight===best&&minutes<minBest)||(weight===best&&minutes===minBest&&key<keyBest))){best=weight;minBest=minutes;keyBest=key;maskBest=mask}}
 const chosen=goals.filter((_,i)=>Boolean(maskBest&(1<<i))),chosenIds=new Set(chosen.map((g)=>g.topic_id)),wanted=new Set<string>();chosen.forEach((g)=>closures[goals.indexOf(g)].forEach((x)=>wanted.add(x)));
 const ids=order(wanted),stepsOut=steps(v,ids),total=stepsOut.reduce((n,s)=>n+s.duration_minutes,0);
 const excluded=goals.filter((g)=>!chosenIds.has(g.topic_id)).map((g)=>{const n=route(v,g.topic_id).reduce((sum,x)=>sum+map.get(x)!.duration_minutes,0),short=Math.max(0,n-v.budget.remaining_minutes);return{topic_id:g.topic_id,reason:short?"over_budget" as const:"not_in_optimal_set" as const,required_minutes:n,shortfall_minutes:short}});
 const shared=[...wanted].sort(cmp).map((x)=>({topic_id:x,goal_ids:chosen.filter((g)=>g.topic_id!==x&&closures[goals.indexOf(g)].has(x)).map((g)=>g.topic_id),duration_minutes:map.get(x)!.duration_minutes})).filter((x)=>x.goal_ids.length>1);
 const rem=goals.filter((g)=>!chosenIds.has(g.topic_id)),fits=rem.some((g)=>route(v,g.topic_id).reduce((n,x)=>n+map.get(x)!.duration_minutes,0)<=v.budget.remaining_minutes);let next:OptimizePlan["next_reachable_goal"]=null;
 if(rem.length&&!fits){const nearest=rem.map((g)=>{const ids=route(v,g.topic_id),n=ids.reduce((a,x)=>a+map.get(x)!.duration_minutes,0);return{g,ids,n}}).sort((a,b)=>a.n-b.n||cmp(a.g.topic_id,b.g.topic_id))[0];if(nearest&&nearest.n>v.budget.remaining_minutes)next={topic_id:nearest.g.topic_id,additional_minutes:nearest.n-v.budget.remaining_minutes,total_minutes:nearest.n,steps:steps(v,nearest.ids)}}
 return{one,many:{status:chosen.length===goals.length?"all_goals_reached":chosen.length?"partial":"none_achievable",selected_goals:chosen.map((g)=>g.topic_id),excluded_goals:excluded,steps:stepsOut,total_minutes:total,total_weight:Math.max(0,best),remaining_minutes:v.budget.remaining_minutes-total,shared_prerequisites:shared,next_reachable_goal:next}};
}
function derive(v:SessionView):SessionView{
 const topic_statuses=v.topics.slice().sort((a,b)=>cmp(a.id,b.id)).map((t)=>{
  const score=v.scores[t.id],done=mastered(score,v.mastery_threshold),missing=t.prerequisite_ids.filter((x)=>!mastered(v.scores[x],v.mastery_threshold)).sort(cmp),blockers:TopicStatus["blockers"]=[];
  if(done)blockers.push("mastered");else{if(score===null)blockers.push("diagnostic_required");if(missing.length)blockers.push("missing_prerequisites");if(t.duration_minutes>v.budget.remaining_minutes)blockers.push("over_budget")}
  return{topic_id:t.id,score,mastered:done,lesson_available:score!==null&&!done&&!missing.length&&t.duration_minutes<=v.budget.remaining_minutes,blockers,missing_prerequisite_ids:missing,extra_minutes:Math.max(0,t.duration_minutes-v.budget.remaining_minutes)}
 });
 const diagnostic_topic_ids=topic_statuses.filter((x)=>x.score===null).map((x)=>x.topic_id),eligible_topic_ids=topic_statuses.filter((x)=>x.lesson_available).sort((a,b)=>(a.score??0)-(b.score??0)||byId(v.topics).get(a.topic_id)!.duration_minutes-byId(v.topics).get(b.topic_id)!.duration_minutes||cmp(a.topic_id,b.topic_id)).map((x)=>x.topic_id);
 const all=topic_statuses.length>0&&topic_statuses.every((x)=>x.mastered),over=topic_statuses.some((x)=>x.score!==null&&!x.mastered&&!x.missing_prerequisite_ids.length&&x.extra_minutes>0);
 const recommendation:Recommendation={topic_id:eligible_topic_ids[0]??null,status:eligible_topic_ids.length?"available":all?"all_mastered":diagnostic_topic_ids.length?"diagnostic_needed":over?"insufficient_budget":"prerequisites_unmet",eligible_topic_ids,diagnostic_topic_ids,topic_statuses};
 const p=plans(v);return{...v,recommendation,goal_plan:p.one,optimize_plan:p.many};
}
function load():Store{try{return JSON.parse(localStorage.getItem(STORE)||"{}") as Store}catch{return{}}}
export class MockApi{
 private data=load();private persist(){try{localStorage.setItem(STORE,JSON.stringify(this.data))}catch{/* storage optional */}}
 async getDatasets(){return copy(MOCK_DATASETS)}
 async createSession(b: CreateSession): Promise<SessionView> {
  return this.startSession(b);
 }
 private startSession(b: CreateSession, placement?: PlacementReport, signature?: string): SessionView {
  const fields=[];if(!Number.isInteger(b.budget_minutes)||b.budget_minutes<0||b.budget_minutes>10080)fields.push({path:"/budget_minutes",code:"out_of_range",message:"Бюджет должен быть от 0 до 10 080 минут"});
  const ds=MOCK_DATASETS.find((d)=>d.id===b.dataset_id);if(fields.length)throw fail(422,"validation_error","Проверьте входы",fields);if(!ds)throw fail(422,"validation_error","Набор не найден");
  const sid=uid(),time=now(),scores:ScoreMap=b.profile==="blank"?Object.fromEntries(ds.topics.map((t)=>[t.id,null])):copy(ds.initial_scores);
  if (placement) {
   for (const topic of placement.topics) scores[topic.topic_id] = topic.score;
  }
  const v=derive({session_id:sid,dataset_id:ds.id,revision:1,mastery_threshold:70,created_at:time,updated_at:time,topics:copy(ds.topics),scores,inputs:{budget_minutes:b.budget_minutes,goal_topic_id:null,weighted_goals:copy(ds.default_goals)},budget:budget(b.budget_minutes,0),recommendation:{topic_id:null,status:"prerequisites_unmet",eligible_topic_ids:[],diagnostic_topic_ids:[],topic_statuses:[]},goal_plan:null,optimize_plan:null,...(placement ? {placement} : {})});
  const event:HistoryEvent={seq:1,revision:1,occurred_at:time,type:"session_started",dataset_id:ds.id,
   profile:placement ? "placement" : b.profile,reset_from_session_id:null,budget:v.budget};
  const placementReceipt = signature === undefined ? undefined :
   {requestId:b.request_id, signature, snapshot:copy(v)};
  this.data[sid]={view:v,events:[event],placementReceipt};
  this.persist();
  return copy(v);
 }
 async getPlacementTest(id: DatasetId): Promise<PlacementQuestion[]> {
  return this.questionsFor(id).map(({question_id, topic_id, prompt, options}) =>
   ({question_id, topic_id, prompt, options:[...options]}));
 }
 private questionsFor(id: DatasetId) {
  const dataset = MOCK_DATASETS.find((item) => item.id === id);
  if (!dataset) throw fail(422, "validation_error", "Набор не найден");
  const topicIds = new Set(dataset.topics.map((topic) => topic.id));
  return questionBank.filter((question) => topicIds.has(question.topic_id));
 }
 async submitPlacement(id: DatasetId, body: SubmitPlacement): Promise<SessionView> {
  const dataset = MOCK_DATASETS.find((item) => item.id === id)!;
  const questions = this.questionsFor(id);
  const signature = JSON.stringify([id, body.budget_minutes, Object.entries(body.answers).sort(([a], [b]) => cmp(a,b))]);
  const receipt = Object.values(this.data).find((record) =>
   record.placementReceipt?.requestId === body.request_id)?.placementReceipt;
  if (receipt) {
   if (receipt.signature !== signature) throw fail(409, "request_id_conflict", "Этот ключ уже связан с другим запросом");
   return copy(receipt.snapshot);
  }
  if (Object.keys(body.answers).length !== questions.length || questions.some((question) => {
   const selected = body.answers[question.question_id];
   return !Number.isInteger(selected) || selected < 0 || selected >= question.options.length;
  })) throw fail(422, "validation_error", "Проверьте ответы на все вопросы");
  const percent = (correct: number, total: number) => Math.floor(correct * 100 / total);
  const mistakes = questions.filter((question) => body.answers[question.question_id] !== question.correct_option)
   .map((question) => ({...question, selected_option:body.answers[question.question_id]}));
  const topics = dataset.topics.map((topic) => {
   const total = questions.filter((question) => question.topic_id === topic.id).length;
   const correct = total - mistakes.filter((question) => question.topic_id === topic.id).length;
   return {topic_id:topic.id, title:topic.title, correct, total, score:percent(correct,total)};
  });
  const weak = new Set(topics.filter((topic) => topic.score < dataset.mastery_threshold).map((topic) => topic.topic_id));
  const route: PlacementReport["steps"] = [];
  while (weak.size) {
   const topic = dataset.topics.find((item) => weak.has(item.id) && item.prerequisite_ids.every((p) => !weak.has(p)))!;
   weak.delete(topic.id);
   const instructions = lessonBank.find((item) => item.topic_id === topic.id && item.kind === "lesson_check")?.instructions ?? "";
   route.push({topic_id:topic.id, duration_minutes:topic.duration_minutes, diagnostic_required:false, instructions});
  }
  const correct = questions.length - mistakes.length;
  const totalMinutes = route.reduce((sum, step) => sum + step.duration_minutes, 0);
  return this.startSession(
   {request_id:body.request_id, dataset_id:id, profile:"blank", budget_minutes:body.budget_minutes},
   {correct, total:questions.length, score:percent(correct,questions.length), topics, mistakes, steps:route,
    total_minutes:totalMinutes, shortfall_minutes:Math.max(0,totalMinutes - body.budget_minutes)},
   signature,
  );
 }
 async getSession(id:Id){return copy(this.require(id).view)}
 async getTask(id:Id,k:TaskKind,topicId:string):Promise<TaskView>{
  const v=this.require(id).view,s=v.scores[topicId],d=prompts[topicId];if(s===undefined||!d)throw fail(404,"topic_not_found","Тема не найдена");
  if(k==="diagnostic"&&s!==null)throw fail(409,"task_unavailable","Диагностика уже пройдена",[],v.revision);
  if(k==="lesson_check"&&!v.recommendation.eligible_topic_ids.includes(topicId))throw fail(409,"task_unavailable","Занятие недоступно",[],v.revision);
  return{session_id:id,revision:v.revision,task_id:"task-"+k+"-"+topicId,topic_id:topicId,kind:k,instructions:k==="lesson_check"?d.h:null,prompt:k==="lesson_check"?d.l:d.d,answer_kind:"text",cost_minutes:k==="lesson_check"?v.topics.find((t)=>t.id===topicId)!.duration_minutes:0};
 }
 async submitAnswer(id:Id,k:TaskKind,b:SubmitAnswer):Promise<AnswerResult>{
  const r=this.require(id),v=r.view;if(b.expected_revision!==v.revision)throw fail(409,"revision_conflict","Попытка обновилась. Проверьте свежие данные.",[],v.revision);
  if(!b.answer.trim()||b.answer.trim().length>2000)throw fail(422,"validation_error","Проверьте ответ",[{path:"/answer",code:"out_of_range",message:"Ответ должен содержать 1–2 000 символов"}],v.revision);
  const pre="task-"+k+"-";if(!b.task_id.startsWith(pre))throw fail(404,"task_not_found","Задание не найдено");const idTopic=b.task_id.slice(pre.length),d=prompts[idTopic];if(!d)throw fail(404,"task_not_found","Задание не найдено");
  await this.getTask(id,k,idTopic);const correct=b.answer.trim().replace(/\s+/g," ").toLowerCase()===d.a.toLowerCase(),charged=k==="lesson_check"?v.topics.find((t)=>t.id===idTopic)!.duration_minutes:0,score=correct?100:0,time=now(),explanation=idTopic==="B"?"Условие x > 0 истинно только для положительного x.":"Ответ сопоставлен с решением короткой проверки.";
  const next=derive({...v,revision:v.revision+1,updated_at:time,scores:{...v.scores,[idTopic]:score},budget:budget(v.budget.total_minutes,v.budget.spent_minutes+charged)});
  const event:HistoryEvent={seq:r.events.length+1,revision:next.revision,occurred_at:time,type:k==="diagnostic"?"diagnostic_answered":"lesson_answered",task_id:b.task_id,topic_id:idTopic,correct,previous_score:v.scores[idTopic],score,explanation,minutes_charged:charged,budget:next.budget};r.view=next;r.events.push(event);this.persist();
  return{task_id:b.task_id,topic_id:idTopic,kind:k,correct,explanation,previous_score:v.scores[idTopic],score,minutes_charged:charged,event_seq:event.seq,session:copy(next)};
 }
 async patchInputs(id:Id,b:EditInputs):Promise<SessionView>{
  const r=this.require(id),v=r.view;if(b.expected_revision!==v.revision)throw fail(409,"revision_conflict","Ревизия изменилась. Черновик сохранён.",[],v.revision);
  const d=copy(v),fields:ApiError["fields"]=[],changes:InputChange[]=[],add=(path:string,code:string,message:string)=>fields.push({path,code,message});
  if(b.budget_minutes!==undefined){if(!Number.isInteger(b.budget_minutes)||b.budget_minutes<0||b.budget_minutes>10080)add("/budget_minutes","out_of_range","Бюджет должен быть целым числом от 0 до 10 080");else if(b.budget_minutes<v.budget.spent_minutes)add("/budget_minutes","below_spent","Бюджет меньше потраченного времени");else{d.inputs.budget_minutes=b.budget_minutes;d.budget=budget(b.budget_minutes,v.budget.spent_minutes)}}
  const seenEdit=new Set<string>();(b.topic_edits??[]).forEach((e,i)=>{const n=d.topics.findIndex((t)=>t.id===e.topic_id);if(n<0){add("/topic_edits/"+i+"/topic_id","unknown_topic","Тема не найдена");return}if(seenEdit.has(e.topic_id)){add("/topic_edits/"+i+"/topic_id","duplicate","Тема повторяется");return}seenEdit.add(e.topic_id);
   const before=d.topics[n],after={...before};if(e.title!==undefined){if(!e.title.trim()||e.title.trim().length>120)add("/topic_edits/"+i+"/title","out_of_range","Название должно содержать 1–120 символов");else after.title=e.title.trim()}
   if(e.duration_minutes!==undefined){if(!Number.isInteger(e.duration_minutes)||e.duration_minutes<1||e.duration_minutes>10080)add("/topic_edits/"+i+"/duration_minutes","out_of_range","Длительность должна быть 1–10 080 минут");else after.duration_minutes=e.duration_minutes}
   if(e.prerequisite_ids!==undefined){const seen=new Set<string>();e.prerequisite_ids.forEach((p,j)=>{if(!d.topics.some((t)=>t.id===p))add("/topic_edits/"+i+"/prerequisite_ids/"+j,"unknown_topic","Предпосылка не найдена");if(p===e.topic_id)add("/topic_edits/"+i+"/prerequisite_ids/"+j,"cycle","Нельзя ссылаться на себя");if(seen.has(p))add("/topic_edits/"+i+"/prerequisite_ids/"+j,"duplicate","Предпосылка повторяется");seen.add(p)});after.prerequisite_ids=[...e.prerequisite_ids].sort(cmp)}d.topics[n]=after;if(JSON.stringify(before)!==JSON.stringify(after))changes.push({field:"topic",topic_id:e.topic_id,before,after})});
  if(b.score_updates)for(const[id,s]of Object.entries(b.score_updates)){if(!d.topics.some((t)=>t.id===id))add("/score_updates/"+id,"unknown_topic","Тема не найдена");else if(s!==null&&(!Number.isInteger(s)||s<0||s>100))add("/score_updates/"+id,"out_of_range","Балл должен быть 0–100 или null");else d.scores[id]=s}
  if(Object.prototype.hasOwnProperty.call(b,"goal_topic_id")){const g=b.goal_topic_id??null;if(g!==null&&!d.topics.some((t)=>t.id===g))add("/goal_topic_id","unknown_topic","Тема не найдена");else d.inputs.goal_topic_id=g}
  if(b.weighted_goals){const seen=new Set<string>();b.weighted_goals.forEach((g,i)=>{if(!d.topics.some((t)=>t.id===g.topic_id))add("/weighted_goals/"+i+"/topic_id","unknown_topic","Цель не найдена");if(seen.has(g.topic_id))add("/weighted_goals/"+i+"/topic_id","duplicate","Цель повторяется");if(!Number.isInteger(g.weight)||g.weight<1||g.weight>1000000)add("/weighted_goals/"+i+"/weight","out_of_range","Вес должен быть 1–1 000 000");seen.add(g.topic_id)});d.inputs.weighted_goals=copy(b.weighted_goals)}
  const graph = byId(d.topics);
  const visiting = new Set<string>();
  const visited = new Set<string>();
  let cycle: string[] = [];
  function hasCycle(id: string): boolean {
   if (visiting.has(id)) {
    const path = [...visiting];
    cycle = [...path.slice(path.indexOf(id)), id];
    return true;
   }
   if (visited.has(id)) return false;
   visiting.add(id);
   if (graph.get(id)?.prerequisite_ids.some(hasCycle)) return true;
   visiting.delete(id);
   visited.add(id);
   return false;
  }
  if (d.topics.some((topic) => hasCycle(topic.id))) {
   for (const [index, edit] of (b.topic_edits ?? []).entries()) {
    if (edit.prerequisite_ids && cycle.includes(edit.topic_id)) {
     add("/topic_edits/" + index + "/prerequisite_ids", "cycle", "Цикл зависимостей " + cycle.join(" → "));
    }
   }
  }
  if(fields.length)throw fail(422,"validation_error","Исправьте поля. Последний корректный снимок сохранён.",fields,v.revision);
  if(d.inputs.budget_minutes!==v.inputs.budget_minutes)changes.push({field:"budget_minutes",before:v.inputs.budget_minutes,after:d.inputs.budget_minutes});
  if(d.inputs.goal_topic_id!==v.inputs.goal_topic_id)changes.push({field:"goal_topic_id",before:v.inputs.goal_topic_id,after:d.inputs.goal_topic_id});
  if(JSON.stringify(d.inputs.weighted_goals)!==JSON.stringify(v.inputs.weighted_goals))changes.push({field:"weighted_goals",before:v.inputs.weighted_goals,after:d.inputs.weighted_goals});
  Object.entries(d.scores).forEach(([topic_id,after])=>{if(after!==v.scores[topic_id])changes.push({field:"score",topic_id,before:v.scores[topic_id],after})});
  if(!changes.length)throw fail(422,"validation_error","Измените хотя бы одно поле.",[{path:"/",code:"no_change",message:"Нет изменений"}],v.revision);
  const time=now(),next=derive({...d,revision:v.revision+1,updated_at:time}),event:HistoryEvent={seq:r.events.length+1,revision:next.revision,occurred_at:time,type:"inputs_updated",changes,budget:next.budget};r.view=next;r.events.push(event);this.persist();return copy(next);
 }
 async getHistory(id:Id,after=0,limit=50):Promise<HistoryPage>{const r=this.require(id),events=r.events.filter((e)=>e.seq>after).slice(0,Math.min(200,Math.max(1,limit))),last=events.at(-1)?.seq??after;return{session_id:id,revision:r.view.revision,events:copy(events),next_after_seq:r.events.some((e)=>e.seq>last)?last:null}}
 async getExperiments(): Promise<ExperimentView> {
  try {
   const {default: report} = await import("../../experiments/results/report.json");
   return {status: "ready", report: report as NonNullable<ExperimentView["report"]>};
  } catch {
   throw fail(500, "experiment_report_unavailable", "Не удалось загрузить отчёт эксперимента");
  }
 }
 private require(id:Id){const r=this.data[id];if(!r)throw fail(404,"session_not_found","Попытка не найдена");return r}
}
