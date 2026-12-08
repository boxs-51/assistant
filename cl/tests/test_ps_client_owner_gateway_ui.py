"""Real GatewayPanel ES-module behavior against a synthetic local DOM."""
import shutil
import subprocess
from pathlib import Path
import pytest

NODE = shutil.which("node")
JS = Path(__file__).resolve().parents[1] / "src" / "ui" / "web" / "js"

@pytest.fixture
def ui_modules(tmp_path):
    assert NODE, "Node required for Client UI tests"
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf8")
    (tmp_path / "js" / "components").mkdir(parents=True)
    (tmp_path / "js" / "utils").mkdir(parents=True)
    (tmp_path / "js" / "state").mkdir(parents=True)
    shutil.copyfile(JS / "state" / "conversationStore.js", tmp_path / "js" / "state" / "conversationStore.js")
    shutil.copyfile(JS / "components" / "gatewayPanel.js", tmp_path / "js" / "components" / "gatewayPanel.js")
    shutil.copyfile(JS / "utils" / "security.js", tmp_path / "js" / "utils" / "security.js")
    return tmp_path

FAKE = r"""
class FakeElement {
  constructor(name) {
    this.name=name; this.dataset={}; this.style={}; this.hidden=false;
    this.value=''; this.textContent=''; this.innerHTML='';
    this.classList={toggle(){},add(){},remove(){}};
    this.listeners={};
  }
  querySelector(s){return get(s);}
  querySelectorAll(s){return queryAll(s);}
  addEventListener(name, fn){this.listeners[name]=fn;}
}
const els = new Map();
function get(s) {if(!els.has(s))els.set(s,new FakeElement(s));return els.get(s);}
const modes=['login','register','reset'].map(mode=>{
 const e=get('[data-auth-mode="'+mode+'"]');e.dataset.authMode=mode;return e;
});
const views=['login','register','reset'].map(view=>{
 const e=get('[data-auth-view="'+view+'"]');e.dataset.authView=view;return e;
});
function queryAll(s) {
 if(s==='[data-auth-mode]')return modes;
 if(s==='[data-auth-view]')return views;
 return [];
}
globalThis.document={getElementById:()=>get('panel')};
globalThis.window={pywebview:{api:{
 get_app_snapshot: async()=>({
  gateway:{owner_only:OWNER,auth_required:OWNER&&!CONNECTED,connected:CONNECTED,principal_type:CONNECTED?'user':null},
  preferences:{},agents:[],capabilities:[],skills:[],tools:[],activity:[]
 })
}}};
const ui = await import('./js/components/gatewayPanel.js');
ui.initGatewayPanel();
await new Promise(resolve=>setTimeout(resolve,25));
const overview=get('[data-view="overview"]').innerHTML;
"""

def run_ui(path, owner_only, assertions, connected=None):
    if connected is None:
        connected = not owner_only
    source = ("const OWNER=" + ("true" if owner_only else "false") + ";\n"
              + "const CONNECTED=" + ("true" if connected else "false") + ";\n"
              + FAKE + assertions)
    proc = subprocess.run([NODE, "--input-type=module", "-e", source],
                          cwd=path, capture_output=True, text=True, timeout=12)
    assert proc.returncode == 0, proc.stderr


def test_owner_ui_shows_login_without_guest_or_registration(ui_modules):
    run_ui(ui_modules, True, r"""
if(!overview.includes('Sign in required'))throw Error('Missing Owner login status');
if(overview.includes('continue as guest'))throw Error('Owner UI offers Guest');
if(get('[data-auth-mode="register"]').style.display!=='none')
 throw Error('Registration incorrectly offered');
if(get('[data-auth-mode="reset"]').style.display!=='none')
 throw Error('Reset incorrectly offered');
if(get('[data-auth-view="login"]').style.display==='none')
 throw Error('Owner login form hidden');
if(get('#studio-connection').textContent!=='Sign in required')
 throw Error('Connection badge incorrectly marks Owner as offline');
""")


def test_legacy_ui_keeps_registration_and_guest_semantics(ui_modules):
    run_ui(ui_modules, False, r"""
if(!overview.includes('Sign out and continue as guest'))
 throw Error('Guest-enabled UI changed');
if(get('[data-auth-mode="register"]').style.display==='none')
 throw Error('Legacy registration unexpectedly hidden');
if(get('#studio-connection').textContent!=='Online')
 throw Error('Connected Guest-enabled UI status changed');
""")

def test_signed_in_owner_ui_signout_has_no_guest_offer(ui_modules):
    run_ui(ui_modules, True, r"""
if(!overview.includes('>Sign out</button>'))
 throw Error('Owner sign out not available');
if(overview.includes('continue as guest'))
 throw Error('Owner sign out offers disabled Guest');
if(get('#studio-connection').textContent!=='Online')
 throw Error('Signed-in Owner not shown connected');
if(get('[data-auth-mode="register"]').style.display!=='none')
 throw Error('Owner registration route incorrectly offered');
""", connected=True)


def test_owner_agent_copy_preserves_hidden_definition_fields(ui_modules):
    source = FAKE.replace("  addEventListener(name, fn)", "  contains(){return true;}\n  addEventListener(name, fn)")
    source = source.replace(" if(s==='[data-auth-mode]')return modes;", """
 if(s==='[data-copy-agent]')return [copyButton];
 if(s==='[data-auth-mode]')return modes;""")
    source = source.replace("const modes=", """
const copyButton=get('copy-agent');copyButton.dataset.copyAgent='qa-agent';
const definition={name:'qa-agent',goal:'original goal',instruction:'original instruction',
 tools:[],skills:[],memory_config:{type:'summary',window_size:8},workflow_definition:{steps:[]}};
const saved=[];
const modes=""")
    source = source.replace("principal_type:CONNECTED?'user':null", "principal_type:CONNECTED?'user':null,user_id:'qa-owner'")
    source = source.replace("agents:[],capabilities:[]", """agents:[definition],capabilities:[{kind:'AGENT',capability_id:'qa-agent',
 definition:{source:'HTTP_CALLER',metadata:{provenance:'HTTP_CALLER',caller_owner_user_id:'qa-owner'}}}]""")
    source = source.replace(" get_app_snapshot: async()", """ get_personal_agent_configuration:async(name,generation)=>({success:true,auth_generation:generation,
 data:{definition,revision:1,state:'ACTIVE',canonical_digest:'a'.repeat(64)}}),
 save_agent:async(payload,generation)=>{saved.push(payload);return {success:true,data:{},auth_generation:generation};},
 get_app_snapshot: async()""")
    assertions=r"""
if(!get('[data-view="agents"]').innerHTML.includes('Copy / edit'))throw Error('missing copy');
await copyButton.listeners.click();
if(get('#agent-name').value!=='qa-agent-v2')throw Error('new ID required');
if(get('#agent-instruction').value!=='original instruction')throw Error('missing source instruction');
get('#agent-name').value='qa-agent';
await get('#save-agent').listeners.click();
if(saved.length)throw Error('source overwrite attempted');
get('#agent-name').value='qa-agent-v2';
get('#agent-goal').value='changed goal';
await get('#save-agent').listeners.click();
if(saved.length!==1||saved[0].name!=='qa-agent-v2'||saved[0].goal!=='changed goal')throw Error('copy not saved');
if(saved[0].memory_config.window_size!==8||!saved[0].workflow_definition)throw Error('hidden config lost');
if(definition.name!=='qa-agent'||definition.goal!=='original goal')throw Error('source mutated');
const store=await import('./js/state/conversationStore.js');
const previous=get('#save-agent').listeners.click;
store.resetConversationState(1);
await previous();
if(saved.length!==1)throw Error('stale form submitted');
"""
    proc=subprocess.run([NODE,"--input-type=module","-e","const OWNER=true;const CONNECTED=true;\n"+source+assertions],
                        cwd=ui_modules,capture_output=True,text=True,timeout=12)
    assert proc.returncode==0,proc.stderr


def test_agent_monitor_stale_poll_and_duplicate_run_are_fenced(ui_modules):
    source=FAKE.replace("  addEventListener(name, fn)", "  contains(){return true;}\n  addEventListener(name, fn)")
    source=source.replace("globalThis.window=", """
let runResolve, pollResolve, runs=0, polls=0, cancels=0;
const timers=new Map();let serial=0;
globalThis.setInterval=fn=>{timers.set(++serial,fn);return serial;};
globalThis.clearInterval=id=>timers.delete(id);
globalThis.window=""")
    source=source.replace(" get_app_snapshot: async()", """ run_agent:async(payload,generation)=>{runs++;return new Promise(resolve=>{runResolve=()=>resolve({success:true,auth_generation:generation,data:{task:{task_id:'task-1'}}});});},
 get_agent_task_status:async(id,generation)=>{polls++;return new Promise(resolve=>{pollResolve=()=>resolve({success:true,auth_generation:generation,data:{task_id:id,status:'COMPLETED',output:'OLD_OWNER_OUTPUT'}});});},
 cancel_agent_task:async()=>{cancels++;return {success:false};},
 get_app_snapshot: async()""")
    assertions=r"""
const run=get('#run-agent');
const first=run.listeners.click();
await run.listeners.click();
if(runs!==1)throw Error('duplicate start');
runResolve();await first;
if(timers.size!==1)throw Error('no task monitor');
const poll=[...timers.values()][0];
const outstanding=poll();
await poll();
if(polls!==1)throw Error('overlapping status requests');
const oldCancel=get('#cancel-running-agent').listeners.click;
const store=await import('./js/state/conversationStore.js');
store.resetConversationState(1);
ui.resetGatewayPanelIdentity();
await oldCancel();
if(cancels!==0)throw Error('stale cancel');
pollResolve();await outstanding;
if(timers.size!==0)throw Error('stale monitor retained');
if(get('#studio-output').textContent.includes('OLD_OWNER_OUTPUT'))throw Error('old output shown');
if(get('#agent-monitor').innerHTML.includes('OLD_OWNER_OUTPUT'))throw Error('old result rendered');
"""
    proc=subprocess.run([NODE,"--input-type=module","-e","const OWNER=true;const CONNECTED=true;\n"+source+assertions],
                        cwd=ui_modules,capture_output=True,text=True,timeout=12)
    assert proc.returncode==0,proc.stderr


def test_agent_monitor_survives_same_owner_refresh(ui_modules):
    source=FAKE.replace("  addEventListener(name, fn)", """  contains(){return true;}
  set innerHTML(value){
    this.html=value;
    if(this.name==='[data-view="agents"]'){
      els.delete('#agent-monitor');
      els.delete('#run-agent');
    }
  }
  get innerHTML(){return this.html;}
  addEventListener(name, fn)""")
    source=source.replace("globalThis.window=", """
let polls=0,runs=0;
const timers=new Map();let serial=0;
globalThis.setInterval=fn=>{timers.set(++serial,fn);return serial;};
globalThis.clearInterval=id=>timers.delete(id);
globalThis.window=""")
    source=source.replace(" get_app_snapshot: async()", """ run_agent:async(payload,generation)=>({success:true,auth_generation:generation,
 data:{task:{task_id:'task-'+(++runs),status:'WAITING',wait_reasons:['CONNECTION']}}}),
 get_agent_task_status:async(id,generation)=>({success:true,auth_generation:generation,
 data:{task_id:id,status:++polls===1?'WAITING':'COMPLETED',wait_reasons:['CONNECTION'],
  output:polls>1?{text:'done'}:null,tool_risk_warnings:[
    {object:'tool_risk_warning',capability_id:'read <fixture>',attempt:1,sources:['project','session']}]}}),
 save_agent:async(payload,generation)=>({success:true,auth_generation:generation,data:{}}),
 get_app_snapshot: async()""")
    assertions=r"""
await get('#run-agent').listeners.click();
if(!get('#agent-monitor').innerHTML.includes('WAITING'))throw Error('start receipt state lost');
if(!get('#agent-monitor').innerHTML.includes('CONNECTION'))throw Error('wait reason lost');
const poll=[...timers.values()][0];await poll();
if(!get('#agent-monitor').innerHTML.includes('read &lt;fixture&gt;'))throw Error('safe Task warning missing');
if(!get('#agent-monitor').innerHTML.includes('project, session'))throw Error('warning scopes missing');
await get('#save-agent').listeners.click();
if(!get('#agent-monitor').innerHTML.includes('task-1'))throw Error('refresh lost task');
if(!get('#agent-monitor').innerHTML.includes('read &lt;fixture&gt;'))throw Error('refresh lost warning');
if(timers.size!==1)throw Error('refresh lost monitor');
await get('#run-agent').listeners.click();
if(runs!==1)throw Error('active task replaced');
await [...timers.values()][0]();
if(polls!==2||timers.size!==0)throw Error('terminal poll not settled');
if(!get('#agent-monitor').innerHTML.includes('done'))throw Error('result not rendered');
if(get('#run-agent').disabled)throw Error('start not reenabled');
"""
    proc=subprocess.run([NODE,"--input-type=module","-e","const OWNER=true;const CONNECTED=true;\n"+source+assertions],
                        cwd=ui_modules,capture_output=True,text=True,timeout=12)
    assert proc.returncode==0,proc.stderr


def test_agent_monitor_recovers_read_error_without_restarting_task(ui_modules):
    source=FAKE.replace("  addEventListener(name, fn)", "  contains(){return true;}\n  addEventListener(name, fn)")
    source=source.replace("globalThis.window=", """
let polls=0,runs=0;
const timers=new Map();let serial=0;
globalThis.setInterval=fn=>{timers.set(++serial,fn);return serial;};
globalThis.clearInterval=id=>timers.delete(id);
globalThis.window=""")
    source=source.replace(" get_app_snapshot: async()", """ run_agent:async(payload,generation)=>({success:true,auth_generation:generation,
 data:{task:{task_id:'task-'+(++runs),status:'RUNNING'}}}),
 get_agent_task_status:async(id,generation)=>++polls===1?{success:false,error:'read failed'}:
 ({success:true,auth_generation:generation,data:{task_id:id,status:'COMPLETED',output:{text:'done'}}}),
 get_app_snapshot: async()""")
    assertions=r"""
await get('#run-agent').listeners.click();
await [...timers.values()][0]();
if(timers.size!==0||!get('#agent-monitor').innerHTML.includes('Refresh task status'))throw Error('no read recovery');
if(!get('#run-agent').disabled)throw Error('lost task after read failure');
await get('#refresh-agent-status').listeners.click();
if(timers.size!==1)throw Error('monitor not resumed');
await [...timers.values()][0]();
if(runs!==1||polls!==2||timers.size!==0)throw Error('unexpected dispatch');
if(!get('#agent-monitor').innerHTML.includes('done'))throw Error('missing recovered result');
"""
    proc=subprocess.run([NODE,"--input-type=module","-e","const OWNER=true;const CONNECTED=true;\n"+source+assertions],
                        cwd=ui_modules,capture_output=True,text=True,timeout=12)
    assert proc.returncode==0,proc.stderr


def test_history_reopens_saved_task_without_post(ui_modules):
    source=FAKE.replace("  addEventListener(name, fn)", "  contains(){return true;}\n  addEventListener(name, fn)")
    source=source.replace("globalThis.window=", """
let reads=0,runs=0;
globalThis.window=""")
    source=source.replace(" get_app_snapshot: async()", """ list_agent_tasks:async(generation)=>({success:true,auth_generation:generation,
 data:[{task_id:'saved-task',assigned_agent_id:'qa-agent',status:'COMPLETED'}]}),
 get_agent_task_status:async(id,generation)=>{reads++;return {success:true,auth_generation:generation,data:{task_id:id,status:'COMPLETED',output:{text:'saved result'}}};},
 run_agent:async()=>{runs++;throw Error('unexpected POST');},
 get_app_snapshot: async()""")
    assertions=r"""
await get('#load-agent-history').listeners.click();
if(!get('#agent-history-id').innerHTML.includes('saved-task'))throw Error('history missing');
get('#agent-history-id').value='foreign-id';
await get('#reopen-agent-task').listeners.click();
if(reads!==0)throw Error('unlisted task requested');
get('#agent-history-id').value='saved-task';
await get('#reopen-agent-task').listeners.click();
if(reads!==1||runs!==0)throw Error('unexpected dispatch');
if(!get('#agent-monitor').innerHTML.includes('saved result'))throw Error('saved result not shown');
const store=await import('./js/state/conversationStore.js');
const stale=get('#reopen-agent-task').listeners.click;
store.resetConversationState(1);
ui.resetGatewayPanelIdentity();
await stale();
if(reads!==1)throw Error('stale read');
"""
    proc=subprocess.run([NODE,"--input-type=module","-e","const OWNER=true;const CONNECTED=true;\n"+source+assertions],
                        cwd=ui_modules,capture_output=True,text=True,timeout=12)
    assert proc.returncode==0,proc.stderr


def test_memory_panel_explicit_read_edit_revoke_and_identity_fence(ui_modules):
    run_ui(ui_modules, True, r"""
const store=await import('./js/state/conversationStore.js');
store.beginConversationSelection('qa-session');
const mid='a'.repeat(64);
const api=window.pywebview.api;
let calls=[], resolveRead;
api.list_session_memory=async(sid,limit,after,generation)=>{
  calls.push(['list',sid,limit,after,generation]);
  return {success:true,data:[{memory_id:mid,state:'ORIGINAL',revision:0}]};
};
api.read_session_memory=async(sid,id,generation)=>{
  calls.push(['read',sid,id,generation]);
  return {success:true,data:{memory_id:mid,revision:0,state:'ORIGINAL',content:'<img src=x onerror=evil()>'}};
};
api.update_session_memory=async(...args)=>{
  calls.push(['update',...args]);return {success:true,data:{revision:1,state:'CORRECTED'}};
};
if(!get('[data-view="memory"]').innerHTML.includes('Memory'))throw Error('missing Memory view');
get('#memory-session').value='qa-session';
await get('#memory-load').listeners.click();
if(calls.length!==1||calls[0][1]!=='qa-session')throw Error('list not scoped');
get('#memory-record').value=mid;
await get('#memory-read').listeners.click();
if(get('#memory-content').textContent!=='<img src=x onerror=evil()>')throw Error('content not inert text');
get('#memory-correction').value='corrected';
await get('#memory-correct').listeners.click();
if(!calls.some(c=>c[0]==='update'&&c[3]===0&&c[4]==='correct'&&c[5]==='corrected'))throw Error('correction not revision scoped');
get('#memory-record').value=mid;
await get('#memory-read').listeners.click();
const before=calls.length;
await get('#memory-revoke').listeners.click();
if(calls.length!==before)throw Error('unconfirmed revoke');
get('#memory-confirm-revoke').checked=true;
await get('#memory-revoke').listeners.click();
if(!calls.some(c=>c[0]==='update'&&c[4]==='revoke'))throw Error('revoke not sent');
get('#memory-record').value=mid;
api.read_session_memory=async()=>new Promise(resolve=>{resolveRead=resolve;});
const pending=get('#memory-read').listeners.click();
store.resetConversationState(1);ui.resetGatewayPanelIdentity();
resolveRead({success:true,data:{memory_id:mid,revision:0,content:'OLD_OWNER_MEMORY'}});
await pending;
if(get('#memory-content').textContent.includes('OLD_OWNER_MEMORY'))throw Error('old owner content shown');
""",connected=True)
