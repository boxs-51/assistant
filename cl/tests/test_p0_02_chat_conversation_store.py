"""P0-02 RED01 Node UI contracts; uses real JS store/normalizer (no browser)."""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path("cl/src/ui/web/js")
NODE = shutil.which("node")


@pytest.fixture
def node_harness(tmp_path):
    assert NODE, "Node.js required for executable Client UI contract"
    (tmp_path / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    shutil.copyfile(JS / "state/conversationStore.js", tmp_path / "store.js")
    shutil.copyfile(JS / "components/console/normalizer.js", tmp_path / "normalizer.js")
    return tmp_path


def execute(harness, script):
    return subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        cwd=harness, capture_output=True, text=True, check=False,
    )


def test_c16_stale_history_selection_is_rejected(node_harness):
    code = """
const s = await import("./store.js");
const first = s.beginConversationSelection("A");
const second = s.beginConversationSelection("B");
if (s.markSelectionReady("A", first.generation)) throw Error("Stale A accepted");
if (!s.markSelectionReady("B", second.generation)) throw Error("Live B rejected");
if (s.shouldAcceptConversationEvent({conversation_id:"A",execution_id:"old",auth_generation:0}))
  throw Error("Cross-conversation callback accepted");
"""
    result = execute(node_harness,code)
    assert result.returncode == 0, result.stderr


def test_c21_error_and_unknown_terminal_stays_distinguishable(node_harness):
    code = """
const s = await import("./store.js");
s.beginConversationSelection("s");
s.setConversationExecutionState("s","e","BUSY",0);
s.setConversationExecutionState("s","e","INDETERMINATE",0);
if(s.getConversationExecutionState("s").state !== "INDETERMINATE")
 throw Error("Unknown outcome collapsed into success-like TERMINAL");
"""
    result = execute(node_harness,code)
    assert result.returncode == 0, "P0: "+result.stderr


def test_c22_console_normalizer_preserves_text_history_envelopes(node_harness):
    code = """
const m = await import("./normalizer.js");
const text = m.normalizeToContentParts({
 role:"assistant",
 data:{response:{choices:[{message:{content:[{type:"text",text:"new"},
 {type:"text",data:"legacy"}]}}]}}
});
if(text.length !== 2 || text[0].text !== "new" || text[1].text !== "legacy")
 throw Error("Text history envelope was lost during UI normalization");
"""
    result = execute(node_harness,code)
    assert result.returncode == 0, result.stderr
