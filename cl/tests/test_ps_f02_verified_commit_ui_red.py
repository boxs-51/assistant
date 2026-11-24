"""P0-02 RED-first active conversationStore and Personal readback UI."""
from cl.tests.test_p0_02_chat_conversation_store import node_harness, execute
from cl.tests.test_ps_f02_ui_reconciliation import web_modules, run


def test_verified_commit_requires_reconciling_same_owner_and_execution(node_harness):
    script = """
const s=await import("./store.js");
s.beginConversationSelection("s");
if (!s.setConversationExecutionState("s","e","BUSY",0)) throw Error("start");
if (!s.setConversationExecutionState("s","e","INDETERMINATE",0)) throw Error("unknown");
if (s.setConversationExecutionState("s","e","RECOVERED_COMMITTED",0))
 throw Error("Unverified direct recovery accepted");
if (!s.setConversationExecutionState("s","e","RECONCILING",0))
 throw Error("READ-only reconciliation state missing");
if (s.setConversationExecutionState("s","another","RECOVERED_COMMITTED",0))
 throw Error("Foreign execution may unlock first");
if (!s.setConversationExecutionState("s","e","RECOVERED_COMMITTED",0))
 throw Error("Verified recovery state missing");
if (s.setConversationExecutionState("s","e","BUSY",0))
 throw Error("Late busy reopened committed turn");
if (!s.setConversationExecutionState("s","e2","BUSY",0))
 throw Error("Fresh turn remains blocked after proved commit");
s.resetConversationState(7);
if (s.setConversationExecutionState("s","e","RECOVERED_COMMITTED",0))
 throw Error("Old Owner recovery unlocked new Owner");
"""
    result=execute(node_harness,script)
    assert result.returncode==0, result.stderr


def test_failed_readback_returns_to_sticky_unknown(node_harness):
    script = """
const s=await import("./store.js");
s.beginConversationSelection("s");
s.setConversationExecutionState("s","e","BUSY",0);
s.setConversationExecutionState("s","e","INDETERMINATE",0);
if (!s.setConversationExecutionState("s","e","RECONCILING",0)) throw Error("no read");
if (!s.setConversationExecutionState("s","e","INDETERMINATE",0))
 throw Error("Read failure cannot return to unknown");
if (s.setConversationExecutionState("s","e2","BUSY",0))
 throw Error("Failed read reopened second POST");
"""
    result=execute(node_harness,script)
    assert result.returncode==0,result.stderr


def test_readback_button_reports_only_verified_commit(web_modules):
    run(web_modules, """
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"BUSY",auth_generation:0});
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"INDETERMINATE",auth_generation:0});
let reads=0;
window.pywebview.api.reconcile_indeterminate_turn=async (cid) => {
 reads++;
 if(cid!=="s")throw Error("Wrong session");
 window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"RECONCILING",auth_generation:0});
 window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"RECOVERED_COMMITTED",auth_generation:0});
 return {success:true,status:"RECOVERED_COMMITTED",resolved:true,message_count:2};
};
await button.listeners.click();
if(reads!==1)throw Error("GET readback duplicated");
if(state.getConversationExecutionState("s").state!=="RECOVERED_COMMITTED")throw Error("Not verified");
if(!button.hidden)throw Error("Still clickable");
if(!status.textContent.includes("Đã xác minh"))throw Error("No success status");
""")


def test_fake_success_without_bridge_proof_stays_unknown(web_modules):
    run(web_modules, """
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"BUSY",auth_generation:0});
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"INDETERMINATE",auth_generation:0});
window.pywebview.api.reconcile_indeterminate_turn=async () => ({
 success:true,status:"RECOVERED_COMMITTED",resolved:true,message_count:2
});
await button.listeners.click();
if(state.getConversationExecutionState("s").state!=="INDETERMINATE")throw Error("Forged proof");
if(status.textContent.includes("Đã xác minh"))throw Error("Forged success shown");
""")


def test_old_owner_readback_never_unlocks_new_owner(web_modules):
    run(web_modules, """
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"BUSY",auth_generation:0});
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"INDETERMINATE",auth_generation:0});
window.pywebview.api.reconcile_indeterminate_turn=async () => {
 state.resetConversationState(7);
 state.beginConversationSelection("s");
 return {success:true,status:"RECOVERED_COMMITTED",resolved:true};
};
await button.listeners.click();
if(state.getConversationExecutionState("s").state!=="IDLE")
 throw Error("Old Owner readback changed new identity");
""")
