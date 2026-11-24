"""G1 RED-only: actual Node conversationStore, no browser or network."""
from cl.tests.test_p0_02_chat_conversation_store import node_harness, execute


def check(node_harness, script):
    result = execute(node_harness, 'const s = await import("./store.js");\n' + script)
    assert result.returncode == 0, result.stderr


def test_sr_r05_late_history_selection_from_other_chat_is_fenced(node_harness):
    check(node_harness, """
const old = s.beginConversationSelection("A");
const active = s.beginConversationSelection("B");
if (s.markSelectionReady("A", old.generation)) throw Error("Late A mutated B");
if (!s.markSelectionReady("B", active.generation)) throw Error("Live B blocked");
if (s.shouldAcceptConversationEvent({
 conversation_id:"A",execution_id:"old",auth_generation:0
})) throw Error("A event leaked into B");
""")


def test_sr_r06_old_owner_generation_cannot_unlock_new_owner(node_harness):
    check(node_harness, """
s.beginConversationSelection("s");
s.setConversationExecutionState("s", "old-exec", "BUSY", 0);
s.resetConversationState(7);
s.beginConversationSelection("s");
if (s.setConversationExecutionState("s", "old-exec", "TERMINAL", 0))
 throw Error("Old owner event was accepted");
if (s.shouldAcceptConversationEvent({
 conversation_id:"s",execution_id:"old-exec",auth_generation:0
})) throw Error("Stale owner callback accepted");
""")


def test_sr_r07_second_send_cannot_supersede_unknown_attempt(node_harness):
    """Intentional RED: current store accepts BUSY with new execution_id."""
    check(node_harness, """
s.beginConversationSelection("s");
if (!s.setConversationExecutionState("s", "first", "BUSY", 0))
 throw Error("Initial execution not admitted");
s.setConversationExecutionState("s", "first", "INDETERMINATE", 0);
if (s.setConversationExecutionState("s", "second", "BUSY", 0))
 throw Error("SR-R07: second POST can supersede unknown first POST");
if (s.getConversationExecutionState("s").executionId !== "first")
 throw Error("Unresolved operation identity overwritten");
""")


def test_sr_r08_identical_text_cannot_automatically_confirm_turn(node_harness):
    check(node_harness, """
s.beginConversationSelection("s");
s.setConversationExecutionState("s", "first", "BUSY", 0);
s.setConversationExecutionState("s", "first", "INDETERMINATE", 0);
const sel=s.beginConversationSelection("s");
if (!s.markSelectionReady("s",sel.generation))
 throw Error("History read was rejected");
if (s.getConversationExecutionState("s").state !== "INDETERMINATE")
 throw Error("Identical-history text promoted into false success");
""")


def test_sr_r09_get_only_reconciler_singleflight_contract(node_harness):
    """Intentional RED: no owner-scoped read-only reconciler exists yet."""
    check(node_harness, """
if (typeof s.beginConversationReconciliation !== "function")
 throw Error("SR-R09: GET-only reconciliation/singleflight API absent");
""")


def test_sr_r10_committed_state_must_require_correlated_reconciliation(node_harness):
    """Intentional RED: no RECONCILING/RECOVERED_COMMITTED transition exists."""
    check(node_harness, """
s.beginConversationSelection("s");
s.setConversationExecutionState("s","e","BUSY",0);
s.setConversationExecutionState("s","e","INDETERMINATE",0);
if (!s.setConversationExecutionState("s","e","RECONCILING",0))
 throw Error("SR-R10: cannot enter bounded read-only reconciliation");
if (!s.setConversationExecutionState("s","e","RECOVERED_COMMITTED",0))
 throw Error("SR-R10: cannot represent canonical committed recovery");
""")


def test_sr_r11_truncated_history_does_not_clear_unknown(node_harness):
    check(node_harness, """
s.beginConversationSelection("s");
s.setConversationExecutionState("s","e","BUSY",0);
s.setConversationExecutionState("s","e","INDETERMINATE",0);
const sel=s.beginConversationSelection("s");
s.markSelectionReady("s",sel.generation);
if (s.getConversationExecutionState("s").state !== "INDETERMINATE")
 throw Error("100 row history was misinterpreted as proof of failure");
""")
