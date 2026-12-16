// Tests the normalised tables, the legacy-data migration and the D1 store
// against SQLite, using a small D1-compatible wrapper around node:sqlite.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {fresh,mutate,ensureSuperUser,nextDay} from '../lib/domain.mjs';
import {loadWorkspace,createWorkspace,saveWorkspace,snapshot} from '../lib/workspace-store.ts';

const migrations=readdirSync(new URL('../drizzle/',import.meta.url)).filter(f=>f.endsWith('.sql')).sort().map(f=>readFileSync(new URL('../drizzle/'+f,import.meta.url),'utf8'));
const run=(db,sql)=>{for(const s of sql.split('--> statement-breakpoint'))if(s.replace(/--.*$/gm,'').trim())db.exec(s)};

function d1(db){
 const statement=(sql,args=[])=>({
  bind:(...a)=>statement(sql,a),
  first:async()=>db.prepare(sql).get(...args)??null,
  all:async()=>({results:db.prepare(sql).all(...args)}),
  run:async()=>({meta:{changes:db.prepare(sql).run(...args).changes}}),
  exec:()=>({results:db.prepare(sql).all(...args)}),
 });
 return {prepare:sql=>statement(sql),batch:async list=>{
  db.exec('BEGIN');
  try{const out=list.map(s=>s.exec());db.exec('COMMIT');return out}
  catch(e){db.exec('ROLLBACK');throw e}
 }};
}
function database(upTo=migrations.length){const db=new DatabaseSync(':memory:');db.exec('PRAGMA foreign_keys = ON');migrations.slice(0,upTo).forEach(m=>run(db,m));return db}
// The tables always store a phone (possibly empty); the legacy JSON sometimes omitted it.
const normal=s=>JSON.parse(JSON.stringify({...s,drivers:s.drivers.map(d=>({...d,phone:d.phone??''}))}));

function busyWorkspace(){
 const s=fresh({userId:'owner',email:'Owner@Test.ie',name:'Owner'});const admin=s.drivers[0];
 mutate(s,admin,'driver',{name:'Driver',email:'driver@test.ie',phone:'087 123 4567'});const driver=s.drivers[1];
 mutate(s,driver,'availability',{date:nextDay(1),start:'09:00',end:'20:00',locations:'Dublin City, Rathmines'});
 mutate(s,admin,'availability',{date:nextDay(1),start:'09:00',end:'20:00',locations:'Dublin City'});
 mutate(s,admin,'shift',{date:nextDay(1),start:'10:00',end:'12:00',location:'Dublin City',driverId:driver.id});
 mutate(s,admin,'shift',{date:nextDay(1),start:'13:00',end:'15:00',location:'Rathmines'});
 mutate(s,driver,'cover',{id:s.shifts[1].id});
 mutate(s,driver,'delivery',{name:'Emma',address:'12 Camden Street, Dublin 2',eircode:'D02 X285',km:4.2});
 mutate(s,admin,'delivery',{name:'Liam',address:'48 Rathmines Road',km:2,driverId:driver.id,paid:true});
 mutate(s,admin,'sample');
 return {s,admin,driver};
}

test('migration copies every record out of the legacy JSON document',async()=>{
 const {s}=busyWorkspace();
 const db=database(1);db.prepare('INSERT INTO workspace (id, revision, data) VALUES (?, 7, ?)').run('main',JSON.stringify(s));
 migrations.slice(1).forEach(m=>run(db,m));
 const loaded=await loadWorkspace(d1(db));
 assert.equal(loaded.revision,7);
 assert.deepEqual(loaded.state,normal(s));
 assert.deepEqual(db.prepare('PRAGMA foreign_key_check').all(),[]);
 assert.deepEqual(db.prepare("SELECT name FROM pragma_table_info('workspace')").all().map(r=>r.name),['id','revision','sample']);
});

test('each action round-trips through the tables',async()=>{
 const db=d1(database());
 const s0=fresh({userId:'owner',email:'owner@test.ie',name:'Owner'});
 assert.equal(await createWorkspace(db,s0),true);
 assert.equal(await createWorkspace(db,fresh({userId:'late',email:'late@test.ie'})),false);
 let {state,revision}=await loadWorkspace(db);
 assert.deepEqual(state,normal(s0));
 const step=async(me,action,payload)=>{
  const before=snapshot(state);mutate(state,me,action,payload);
  assert.equal(await saveWorkspace(db,before,state,revision),true,action);revision++;
  const again=await loadWorkspace(db);assert.equal(again.revision,revision);assert.deepEqual(again.state,normal(state),action);
  state=again.state;
 };
 const admin=()=>state.drivers[0],driver=()=>state.drivers[1];
 await step(admin(),'driver',{name:'Driver',email:'driver@test.ie'});
 await step(driver(),'availability',{date:nextDay(1),start:'09:00',end:'20:00',locations:'Dublin City, Rathmines'});
 await step(admin(),'shift',{date:nextDay(1),start:'10:00',end:'12:00',location:'Dublin City',driverId:driver().id});
 await step(driver(),'decline',{id:state.shifts[0].id});
 await step(driver(),'cover',{id:state.shifts[0].id});
 assert.equal(state.requests.length,1);
 await step(admin(),'review',{id:state.requests[0].id,approve:true});
 assert.equal(state.requests.length,0);assert.equal(state.shifts[0].driverId,driver().id);
 await step(driver(),'delivery',{name:'Emma',address:'Dublin',km:4.2});
 await step(admin(),'delivery',{name:'Liam',address:'Dublin',km:1});
 assert.deepEqual(state.deliveries.map(d=>d.name),['Liam','Emma']);
 await step(driver(),'updateDelivery',{id:state.deliveries[1].id,status:'delivered',paid:true});
 await step(admin(),'settings',{base:5,perKm:1});
 await step(admin(),'access',{id:driver().id,role:'admin'});
 await step(admin(),'sample',{});
 await step(admin(),'clearSample',{});
 assert.equal(state.drivers.length,2);assert.equal(state.deliveries.length,2);
 await step(driver(),'removeAvailability',{id:state.availability[0].id});
 const su=snapshot(state);ensureSuperUser(state,{userId:'su',email:'suemurphy24@gmail.com',name:'Super'});
 assert.equal(await saveWorkspace(db,su,state,revision),true);
});

test('a stale revision is rejected and writes nothing',async()=>{
 const raw=database();const db=d1(raw);
 await createWorkspace(db,fresh({userId:'owner',email:'owner@test.ie'}));
 const {state}=await loadWorkspace(db);const before=snapshot(state);
 mutate(state,state.drivers[0],'settings',{base:9,perKm:9});
 assert.equal(await saveWorkspace(db,before,state,5),false);
 const after=await loadWorkspace(db);assert.equal(after.revision,0);assert.equal(after.state.settings.base,3.5);
});

test('the database itself enforces keys and constraints',async()=>{
 const raw=database();const db=d1(raw);
 await createWorkspace(db,fresh({userId:'owner',email:'owner@test.ie'}));
 assert.throws(()=>raw.prepare("INSERT INTO drivers (id, workspace_id, name, email, role) VALUES ('x','main','X','OWNER@test.ie','driver')").run(),/UNIQUE/);
 assert.throws(()=>raw.prepare("INSERT INTO shifts (id, workspace_id, driver_id, date, start_time, end_time, location, status) VALUES ('s','main','nobody','2030-01-01','10:00','12:00','A','assigned')").run(),/FOREIGN KEY/);
 assert.throws(()=>raw.prepare("INSERT INTO deliveries (id, workspace_id, driver_id, date, customer_name, address, km, fee, status) VALUES ('d','main','owner','2030-01-01','A','B',1,1,'lost')").run(),/CHECK/);
});
