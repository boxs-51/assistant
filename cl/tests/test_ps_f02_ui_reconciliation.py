"""PS-F02 browser-logic controls using real Node ES modules and synthetic local DOM."""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path("cl/src/ui/web/js")
NODE = shutil.which("node")

FAKE = r"""
const nodes = {};
const listeners = {};
const area = {
  firstChild: null,
  insertBefore(node) { nodes[node.id] = node; },
  appendChild(node) { nodes[node.id] = node; },
};
globalThis.document = {
  readyState: "complete",
  querySelector(selector) { return selector === ".action-right" ? area : null; },
  getElementById(id) { return nodes[id] || null; },
  createElement() {
    return {
      style: {}, listeners: {},
      setAttribute(k,v) { this[k] = v; },
      addEventListener(k,cb) { this.listeners[k] = cb; },
    };
  },
};
globalThis.window = {
  onConversationExecutionState: null,
  addEventListener(k,cb) { listeners[k] = cb; },
  pywebview: { api: { reconcile_indeterminate_turn: async () => {
    throw Error("Test did not override GET stub");
  }}},
};
const state = await import("./store.js");
state.beginConversationSelection("s");
window.onConversationExecutionState = (p) =>
  state.setConversationExecutionState(
    p.conversation_id, p.execution_id, p.state, p.auth_generation
  );
await import("./readback.js");
await Promise.resolve();
await Promise.resolve();
const button = nodes["ps-f02-reconcile"];
const status = nodes["ps-f02-readback-status"];
if (!button || !status) throw Error("Read-only control was not mounted");
"""


@pytest.fixture
def web_modules(tmp_path):
    assert NODE, "Node.js required for actual JS module safety verification"
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf8")
    shutil.copyfile(JS / "state/conversationStore.js", tmp_path / "store.js")
    script = (JS / "ps_f02_reconcile.js").read_text(encoding="utf8")
    (tmp_path / "readback.js").write_text(
        script.replace("./state/conversationStore.js", "./store.js"),
        encoding="utf8",
    )
    return tmp_path


def run(path, code):
    completed = subprocess.run(
        [NODE, "--input-type=module", "-e", FAKE + "\n" + code],
        cwd=path, capture_output=True, text=True, timeout=12, check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_ps02_frontend_blocks_spoofed_second_busy_and_reads_only(web_modules):
    run(web_modules, r"""
if (button.hidden !== true) throw Error("Readback visible before error");
if (!window.onConversationExecutionState({conversation_id:"s",execution_id:"e1",state:"BUSY",auth_generation:0}))
 throw Error("Initial execution denied");
if (!window.onConversationExecutionState({conversation_id:"s",execution_id:"e1",state:"INDETERMINATE",auth_generation:0}))
 throw Error("Unknown transition denied");
if (button.hidden) throw Error("GET-only action missing when outcome unknown");
const staleSameExecution = window.onConversationExecutionState({
 conversation_id:"s",execution_id:"e1",state:"BUSY",auth_generation:0
});
if (staleSameExecution !== false ||
    state.getConversationExecutionState("s").state !== "INDETERMINATE")
 throw Error("Late BUSY of the same execution overwrote uncertain outcome");
const rejected = window.onConversationExecutionState({
 conversation_id:"s",execution_id:"e2",state:"BUSY",auth_generation:0
});
if (rejected !== false || state.getConversationExecutionState("s").executionId !== "e1")
 throw Error("An unrelated new BUSY replaced the unknown execution");
let calls=0;
window.pywebview.api.reconcile_indeterminate_turn=async (id) => {
 calls++;
 if(id!=="s")throw Error("Wrong session readback");
 return {success:true,status:"INDETERMINATE",resolved:false,message_count:2};
};
await button.listeners.click();
if(calls!==1 || !status.textContent.includes("2 tin nhắn"))
 throw Error("Only one GET-only readback should be reported");
if(state.getConversationExecutionState("s").state!=="INDETERMINATE")
 throw Error("GET readback must not clear the unknown outcome");
""")


def test_ps02_frontend_switching_and_identity_reset_keep_boundaries(web_modules):
    run(web_modules, r"""
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"BUSY",auth_generation:0});
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"INDETERMINATE",auth_generation:0});
if(button.hidden)throw Error("Unknown chat must reveal GET action");
state.beginConversationSelection("new-chat");
listeners["clui:conversation-active-changed"]();
if(!button.hidden)throw Error("Other conversation leaked uncertain state");
state.resetConversationState(7);
listeners["clui:conversation-active-changed"]();
if(!button.hidden)throw Error("Old Owner's pending action was not fenced");
""")


def test_ps02_frontend_readback_is_singleflight(web_modules):
    run(web_modules, r"""
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"BUSY",auth_generation:0});
window.onConversationExecutionState({conversation_id:"s",execution_id:"e",state:"INDETERMINATE",auth_generation:0});
let calls=0, done;
window.pywebview.api.reconcile_indeterminate_turn=async () => {
 calls++;
 return await new Promise(resolve => {done=resolve;});
};
const first=button.listeners.click();
await Promise.resolve();
const second=button.listeners.click();
done({success:true,status:"INDETERMINATE",resolved:false,message_count:0});
await Promise.all([first,second]);
if(calls!==1)throw Error("Concurrent button activation issued two GET requests");
if(state.getConversationExecutionState("s").state!=="INDETERMINATE")
 throw Error("GET success unlocked an unproven operation");
""")


def test_ps02_html_loads_reconciliation_without_editing_app():
    html=Path("cl/src/ui/web/index.html").read_text(encoding="utf8")
    assert 'src="js/app.js"' in html
    assert 'src="js/ps_f02_reconcile.js"' in html
    readback=(JS/"ps_f02_reconcile.js").read_text(encoding="utf8")
    assert "reconcile_indeterminate_turn(cid)" in readback
    assert "submit_prompt(" not in readback
    assert "replaceConversationHistory" not in readback
