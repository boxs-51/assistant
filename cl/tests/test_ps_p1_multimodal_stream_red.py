"""Actual UI normalizer and late-stream rendering; no physical browser."""
import shutil
from cl.tests.test_p0_02_chat_conversation_store import node_harness,execute,JS

def test_canonical_stream_metadata_is_renderable(node_harness):
    r=execute(node_harness, """
const {normalizeToContentParts:n}=await import('./normalizer.js');
const image={type:'image',data:{attachment:{asset_id:'asset-a',source:'asset',uri:'asset://asset-a',mime_type:'image/png'}}};
const parts=n({role:'assistant',data:{choices:[{delta:{}}],metadata:{content_parts:[image]}}});
if(parts.length!==1 || parts[0].data.attachment.asset_id!=='asset-a')throw Error('canonical stream part lost');
""")
    assert r.returncode==0,r.stderr

def test_history_canonical_image_is_renderable(node_harness):
    r=execute(node_harness, """
const {normalizeToContentParts:n}=await import('./normalizer.js');
const image={type:'image',data:{attachment:{asset_id:'asset-a',source:'asset',uri:'asset://asset-a',mime_type:'image/png'}}};
const parts=n({role:'assistant',data:{response:{choices:[{message:{content:[{type:'text',text:'caption'},image]}}]}}});
if(parts.length!==2 || parts[1].data.attachment.uri!=='asset://asset-a')throw Error('history part lost');
""")
    assert r.returncode==0,r.stderr


def test_late_stream_media_is_rendered_after_caption(node_harness):
    root=node_harness
    console=root/"components"/"console"
    blocks=console/"blocks"
    blocks.mkdir(parents=True)
    utils=root/"utils"
    utils.mkdir()
    shutil.copyfile(JS/"components/console/streamHandler.js",console/"streamHandler.js")
    shutil.copyfile(JS/"components/console/normalizer.js",console/"normalizer.js")
    (utils/"sanitizer.js").write_text("export const renderMarkdownSafe=x=>x;")
    (blocks/"textBlock.js").write_text("""
export function createTextBlock(){
 const cls={add(){},remove(){}};
 const body={classList:cls,innerHTML:''};
 return {classList:cls,dataset:{},querySelector(){return body;}};
}
export function enhanceCodeBlocks(){}
""")
    (blocks/"thoughtBlock.js").write_text("export function appendThoughtToBlock(){};export function finishThoughtBlock(){}")
    (blocks/"citationBlock.js").write_text("export function appendCitationsToBlock(){};export function updateBlockWithCitations(){}")
    r=execute(root, """
const {StreamManager}=await import('./components/console/streamHandler.js');
const output=[];
const manager=new StreamManager(p=>({part:p}));
const surface={appendChild(b){output.push(b);}};
manager.handleStreamChunk({data:{choices:[{delta:{content:'caption'}}]}},surface,()=>{});
manager.handleStreamChunk({data:{choices:[{delta:{},finish_reason:'stop'}],
 metadata:{content_parts:[{type:'image',data:{attachment:{source:'asset',asset_id:'asset-a',uri:'asset://asset-a',mime_type:'image/png'}}}]}}},surface,()=>{});
if(output.filter(x=>x.part?.data?.attachment?.asset_id==='asset-a').length!==1)throw Error('late image lost');
const frame={execution_id:'e',conversation_id:'s',auth_generation:1,data:{id:'c',turn_id:'t',choices:[{delta:{},finish_reason:'stop'}],
 metadata:{content_parts:[{type:'image',data:{attachment:{source:'asset',asset_id:'asset-b',uri:'asset://asset-b',mime_type:'image/png'}}}]}}};
manager.handleStreamChunk(frame,surface,()=>{});
manager.handleStreamChunk(frame,surface,()=>{});
if(output.filter(x=>x.part?.data?.attachment?.asset_id==='asset-b').length!==1)throw Error('duplicate terminal image');
manager.handleStreamChunk({...frame,execution_id:'new',auth_generation:2},surface,()=>{});
if(output.filter(x=>x.part?.data?.attachment?.asset_id==='asset-b').length!==2)throw Error('new identity suppressed');
""")
    assert r.returncode==0,r.stderr


def test_stream_media_normalizer_order_and_raw_rejection(node_harness):
    r=execute(node_harness, """
const {normalizeToContentParts:n}=await import('./normalizer.js');
const image={type:'image',data:{attachment:{asset_id:'asset-a',source:'asset',uri:'asset://asset-a',mime_type:'image/png'}}};
const text=t=>({type:'text',text:t});
const frame=(parts,delta)=>({data:{choices:[{delta:{content:delta}}],metadata:{content_parts:parts}}});
const result=n(frame([text('before'),image,text('after')],'beforeafter'));
if(result.map(p=>p.type).join(',')!=='text,image,text' || result[0].text!=='before' || result[2].text!=='after')throw Error('order or duplicated text');
const direct=n(frame([text('before'),image,text('after')],null));
if(direct.map(p=>p.type).join(',')!=='text,image,text')throw Error('postcommit order lost');
const raw={type:'image',data:{attachment:{source:'base64',base64_data:'cWE=',mime_type:'image/png'}}};
const mixed=structuredClone(image);mixed.data.attachment.provider_file_id='qa';
if(n(frame([raw],null)).length || n(frame([mixed],null)).length)throw Error('noncanonical media exposed');
const f={type:'file',data:{asset_id:'asset-b',source:'asset',uri:'asset://asset-b',mime_type:'application/pdf'}};
if(n(frame([f],null))[0].data.attachment.asset_id!=='asset-b')throw Error('direct file attachment lost');
""")
    assert r.returncode==0,r.stderr
