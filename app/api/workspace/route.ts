import { env } from 'cloudflare:workers';
import { getChatGPTUser } from '../../chatgpt-auth';
import { fresh, member, ensureSuperUser, view, mutate } from '../../../lib/domain.mjs';
import { isSystemSuperUser } from '../../../lib/system-access.mjs';
import { loadWorkspace, createWorkspace, saveWorkspace, snapshot } from '../../../lib/workspace-store';
export const dynamic = 'force-dynamic';
const json=(data:unknown,status=200)=>Response.json(data,{status,headers:{'Cache-Control':'no-store'}});
async function context(){
 const u=await getChatGPTUser();if(!u)return {error:json({error:'Please sign in to your workspace.'},401)};
 const db=env.DB;if(!db)return {error:json({error:'Database is not configured.'},503)};
 const user={...u,name:u.fullName||u.email};
 const isSuperUser=isSystemSuperUser(u.email);
 for(let attempt=0;attempt<3;attempt++){
  const loaded=await loadWorkspace(db);
  if(!loaded){await createWorkspace(db,fresh(user));continue;}
  const {state}=loaded;let {revision}=loaded;let me=member(state,user);
  if(isSuperUser){
   const before=snapshot(state);me=ensureSuperUser(state,user);
   if(JSON.stringify(state)!==JSON.stringify(before)){
    if(!await saveWorkspace(db,before,state,revision))continue;
    revision++;
   }
  }else if(!me)return {error:json({error:'Your email is not on this team. Ask the manager to add '+u.email+'.'},403)};
  return {state,me,revision,db};
 }
 return {error:json({error:'The workspace is being updated. Please retry.'},409)};
}
export async function GET(){try{const c=await context();if(c.error)return c.error;return json({state:view(c.state,c.me),revision:c.revision});}catch(e){console.error(e);return json({error:'Unable to load the workspace. Please try again.'},500)}}
export async function POST(request:Request){
 try{
 const origin=request.headers.get('origin');if(origin&&origin!==new URL(request.url).origin)return json({error:'Invalid request origin.'},403);
 if(Number(request.headers.get('content-length')||0)>25000)return json({error:'Request too large.'},413);
 const c=await context();if(c.error)return c.error;
 const b:any=await request.json();if(b.revision!==c.revision)return json({error:'Workspace changed. Your view has been refreshed; please try again.'},409);
 const before=snapshot(c.state);
 mutate(c.state,c.me,b.action,b.payload);
 if(!await saveWorkspace(c.db!,before,c.state,c.revision!))return json({error:'Workspace changed. Please try again.'},409);
 return json({state:view(c.state,c.me),revision:c.revision!+1});
 }catch(e){return json({error:e instanceof Error?e.message:'Unable to save changes.'},400)}
}
