import type {FieldIssue} from "./types";
export class ApiError extends Error { constructor(public status:number,public code:string,message:string,public fields:FieldIssue[]=[],public currentRevision:number|null=null){super(message);this.name="ApiError"} }
