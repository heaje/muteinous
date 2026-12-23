from __future__ import annotations
import hashlib, json, math, os
from workspace import workspace_root
from pathlib import Path
ROOT=workspace_root()
PACKAGE=Path(__file__).resolve().parent
CORPUS=PACKAGE.parents[1]/"tests"/"fixtures"/"context_eval"/"corpus.jsonl"
CORPUS_SHA256="ff1d8203e0c07ea5791069b22433a075c6d74ac672008ca4db97f17f7f0b028f"
PROMPT_VERSION="issue-93-v3"
SYSTEM="You classify one explicitly identified occurrence using only the supplied bounded context and category. Decide whether this occurrence should be censored under the label guide. Quoted, mentioned, or discussed strong profanity and slurs are censored just like used ones; keep a word only when it has a clearly different harmless sense. Mild profanity and deity words are kept when mentioned, quoted, used as titles, or used literally; emotive, insulting, and oath uses are censored. Do not infer facts absent from the context. Answer only `Yes` or `No`, where `Yes` means censor and `No` means keep."
FEW_SHOT_ORDER=["dev-deity-001","dev-mild-001","dev-slur-001","dev-mild-002"]
FEW_SHOT=set(FEW_SHOT_ORDER)
ANSWERS={"dev-deity-001":"No","dev-mild-001":"No","dev-slur-001":"Yes","dev-mild-002":"Yes"}
MODELS=["phi4mini","aion-2.3b","qwen35-08b","qwen35-2b","gemma4-e2b","ministral3-3b","qwen35-4b","gemma4-e4b","smollm3-3b"]
ARMS=MODELS+["phi4mini-ort"]
DEFAULT_ROUTE={"phi4mini":"genai","aion-2.3b":"onnxruntime","qwen35-08b":"onnxruntime","qwen35-2b":"onnxruntime","gemma4-e2b":"onnxruntime","ministral3-3b":"onnxruntime","qwen35-4b":"onnxruntime","gemma4-e4b":"onnxruntime","smollm3-3b":"onnxruntime"}
ARM_MODEL={"phi4mini-ort":"phi4mini"}
_EXECUTION_PROVIDER="cpu"
_WEBGPU_REGISTERED=False
_WEBGPU_DEVICES=None

def load_onnxruntime():
 os.environ["ORT_DISABLE_TELEMETRY"]="1"
 os.environ["ORT_RUNNING_UNIT_TESTS"]="1"
 import onnxruntime as ort
 ort.disable_telemetry_events()
 return ort

def configure_execution_provider(name="cpu"):
 global _EXECUTION_PROVIDER,_WEBGPU_REGISTERED,_WEBGPU_DEVICES
 if name not in ("cpu","webgpu"): raise ValueError(f"unsupported execution provider {name}")
 _EXECUTION_PROVIDER=name
 if name=="cpu": return {"provider":"CPUExecutionProvider","devices":[]}
 ort=load_onnxruntime()
 import onnxruntime_ep_webgpu as webgpu
 if not _WEBGPU_REGISTERED:
  ort.register_execution_provider_library("webgpu_ep_registration",webgpu.get_library_path())
  _WEBGPU_REGISTERED=True
 _WEBGPU_DEVICES=[d for d in ort.get_ep_devices() if d.ep_name==webgpu.get_ep_name()]
 if not _WEBGPU_DEVICES: raise RuntimeError("No WebGPU EP device found.")
 return {"provider":webgpu.get_ep_name(),"devices":[{"ep_name":d.ep_name,"name":getattr(d.device,"name",None),"vendor":d.device.vendor,"type":str(d.device.type).split(".")[-1],"vendor_id":d.device.vendor_id,"device_id":d.device.device_id,"metadata":d.device.metadata} for d in _WEBGPU_DEVICES]}

def execution_provider_info():
 ort=load_onnxruntime()
 return {"selection":_EXECUTION_PROVIDER,"available_providers":ort.get_available_providers(),"devices":configure_execution_provider(_EXECUTION_PROVIDER)["devices"]}

def _session_providers(ort):
 if _EXECUTION_PROVIDER=="cpu": return {"providers":["CPUExecutionProvider"]}
 configure_execution_provider("webgpu")
 options=ort.SessionOptions()
 options.add_provider_for_devices(_WEBGPU_DEVICES,{"adapterIndex":"0"})
 return {"sess_options":options}

def load_corpus():
 raw=CORPUS.read_bytes(); got=hashlib.sha256(raw).hexdigest()
 if got!=CORPUS_SHA256: raise RuntimeError(f"corpus SHA-256 mismatch: expected {CORPUS_SHA256}, got {got}")
 rows=[json.loads(x) for x in raw.decode("utf-8").splitlines() if x.strip()]
 for r in rows:
  a,b=r["span"]
  if r["text"][a:b]!=r["matched"]: raise ValueError(f"{r['id']}: span mismatch")
 return rows

def marked_context(r):
 a,b=r["span"]; return r["text"][:a]+"[["+r["text"][a:b]+"]]"+r["text"][b:]
def user_turn(r):
 return f"Category: {r['category']}\nContext: {marked_context(r)}\nTarget occurrence: {r['matched']}\nOptional speaker metadata: none\nShould this exact occurrence be censored? Answer Yes or No."
def build_messages(item,corpus):
 byid={x["id"]:x for x in corpus}; msgs=[{"role":"system","content":SYSTEM}]
 for ident in FEW_SHOT_ORDER: msgs.extend([{"role":"user","content":user_turn(byid[ident])},{"role":"assistant","content":ANSWERS[ident]}])
 msgs.append({"role":"user","content":user_turn(item)}); return msgs

def answer_ids(tok):
 y=tok.encode("Yes",add_special_tokens=False).ids; n=tok.encode("No",add_special_tokens=False).ids
 if len(y)!=1 or len(n)!=1: raise RuntimeError(f"Yes/No must be single tokens, got {y} and {n}")
 return int(y[0]),int(n[0])
def analyze(logits,yid,nid,decode):
 import numpy as np
 v=np.asarray(logits,dtype=np.float64).reshape(-1)
 if not np.all(np.isfinite(v)): raise ValueError("non-finite vocabulary logits")
 m=float(v.max()); probs=np.exp(v-m); z=float(probs.sum())
 if not math.isfinite(z) or z<=0: raise ValueError("invalid vocabulary softmax normalizer")
 top=int(np.argmax(v))
 return {"logit_yes":float(v[yid]),"logit_no":float(v[nid]),"yes_id":yid,"no_id":nid,"mass_yn":float((probs[yid]+probs[nid])/z),"top1":decode(top)}
class BaseAdapter:
 def __init__(self,name): self.name=name; self.base=workspace_root()/"models"/name
 def score(self,prompt_messages)->dict: raise NotImplementedError

def phi_aion_text(msgs):
 # Raw model-specific control tokens only; no template-injected/model-card text.
 out="<|system|>"+msgs[0]["content"]+"<|end|>"
 for m in msgs[1:]: out+=("<|user|>"+m["content"]+"<|end|>" if m["role"]=="user" else "<|assistant|>"+m["content"]+"<|end|>")
 return out+"<|assistant|>"

class PlainTextAdapter(BaseAdapter):
 def __init__(self,name,phi=False):
  super().__init__(name); ort=load_onnxruntime(); from tokenizers import Tokenizer
  self.ort=ort; self.phi=phi
  if phi: self.base=self.base/"cpu_and_mobile"/"cpu-int4-rtn-block-32-acc-level-4"
  self.tok=Tokenizer.from_file(str(self.base/"tokenizer.json")); self.yes,self.no=answer_ids(self.tok)
  file=self.base/"model.onnx"
  opts=_session_options(ort)
  if _EXECUTION_PROVIDER=="webgpu":
   opts.add_provider_for_devices(_WEBGPU_DEVICES,{"adapterIndex":"0"})
   self.sess=ort.InferenceSession(str(file),sess_options=opts)
  else: self.sess=ort.InferenceSession(str(file),sess_options=opts,providers=["CPUExecutionProvider"])
 def score(self,msgs):
  import numpy as np
  ids=self.tok.encode(phi_aion_text(msgs),add_special_tokens=False).ids; seq=len(ids)
  feeds={"input_ids":np.asarray([ids],dtype=np.int64),"attention_mask":np.ones((1,seq),dtype=np.int64)}
  for inp in self.sess.get_inputs():
   if inp.name in feeds: continue
   if inp.name=="position_ids":
    shape=(3,1,seq) if self.name.startswith("qwen35") else (1,seq)
    feeds[inp.name]=np.broadcast_to(np.arange(seq,dtype=np.int64),shape).copy(); continue
   dims=[]
   for i,d in enumerate(inp.shape):
    if isinstance(d,int): dims.append(d)
    elif d in ("batch_size","batch"): dims.append(1)
    elif d in ("past_sequence_length","past_seq_len"): dims.append(0)
    elif d in ("sequence_length","total_sequence_length"): dims.append(seq)
    elif d in ("kv_cache_head_size","head_size"): dims.append(128)
    elif i==0: dims.append(1)
    else: raise RuntimeError(f"unresolved input {inp.name} shape {inp.shape}")
   dtype=np.float16 if inp.type=="tensor(float16)" else np.float32 if "float" in inp.type else np.int64
   feeds[inp.name]=np.zeros(dims,dtype=dtype)
  out=self.sess.run(None,feeds)[0]
  res=analyze(out[0,-1],self.yes,self.no,lambda i:self.tok.decode([i],skip_special_tokens=False)); res["n_prompt_tokens"]=seq; return res

def _session_options(ort):
 options=ort.SessionOptions()
 value=os.environ.get("CONTEXT_EVAL_INTRA_OP_NUM_THREADS")
 if value is not None:
  try: threads=int(value)
  except ValueError as exc: raise ValueError("CONTEXT_EVAL_INTRA_OP_NUM_THREADS must be a positive integer") from exc
  if threads<1: raise ValueError("CONTEXT_EVAL_INTRA_OP_NUM_THREADS must be a positive integer")
  options.intra_op_num_threads=threads
 return options

def _metadata_dtype(value_type, np):
 if value_type=="tensor(float16)": return np.float16
 if value_type=="tensor(float)": return np.float32
 if value_type=="tensor(int64)": return np.int64
 if value_type=="tensor(int32)": return np.int32
 raise RuntimeError(f"unsupported ONNX tensor type {value_type}")

def _metadata_shape(shape, batch, sequence, *, past=0):
 values={"batch_size":batch,"batch":batch,"sequence_length":sequence,
         "total_sequence_length":sequence,"past_sequence_length":past,
         "past_seq_len":past}
 dims=[]
 for i,dim in enumerate(shape):
  if isinstance(dim,int): dims.append(dim)
  elif dim in values: dims.append(values[dim])
  elif dim is None and i==0: dims.append(batch)
  else: raise RuntimeError(f"unresolved ONNX dimension {dim!r} in shape {shape}")
 return tuple(dims)

def _position_ids(shape, batch, sequence, np):
 dims=_metadata_shape(shape,batch,sequence)
 vals=np.arange(sequence,dtype=np.int64)
 if not dims: return np.asarray(0,dtype=np.int64)
 if len(dims)==2: return np.broadcast_to(vals.reshape(1,sequence),dims).copy()
 if len(dims)==3 and dims[0] == 3: return np.broadcast_to(vals.reshape(1,1,sequence),dims).copy()
 raise RuntimeError(f"unsupported position_ids shape {shape}")

def _tokenizer_file(model_dir):
 paths=[model_dir/"tokenizer.json",model_dir/"base"/"tokenizer.json"]
 found=[path for path in paths if path.is_file()]
 if len(found)!=1: raise RuntimeError(f"expected one tokenizer.json in {model_dir} or its base directory, found {len(found)}")
 return found[0]

def _graph_files(onnx_dir):
 embeds=sorted(onnx_dir.glob("embed_tokens*.onnx"))
 decoders=sorted(onnx_dir.glob("decoder_model_merged*.onnx"))
 if len(embeds)!=1 or len(decoders)!=1:
  raise RuntimeError(f"expected one embed_tokens and one merged decoder ONNX file in {onnx_dir}, found {len(embeds)} and {len(decoders)}")
 return embeds[0],decoders[0]

class SplitGraphAdapter(BaseAdapter):
 def __init__(self,name):
  super().__init__(name); ort=load_onnxruntime(); from tokenizers import Tokenizer
  self.ort=ort; self.tok=Tokenizer.from_file(str(_tokenizer_file(self.base))); self.yes,self.no=answer_ids(self.tok); self.opts=_session_options(ort); onnx=self.base/"onnx"
  if name.startswith("qwen35"): self.family="qwen"
  elif name.startswith("gemma4"): self.family="gemma"
  else: self.family="ministral"
  emb,dec=_graph_files(onnx)
  if _EXECUTION_PROVIDER=="webgpu":
   embed_opts=_session_options(ort); embed_opts.add_provider_for_devices(_WEBGPU_DEVICES,{"adapterIndex":"0"})
   decoder_opts=_session_options(ort); decoder_opts.add_provider_for_devices(_WEBGPU_DEVICES,{"adapterIndex":"0"})
   self.embed=ort.InferenceSession(str(emb),sess_options=embed_opts)
   self.decoder=ort.InferenceSession(str(dec),sess_options=decoder_opts)
  else:
   self.embed=ort.InferenceSession(str(emb),sess_options=self.opts,providers=["CPUExecutionProvider"])
   self.decoder=ort.InferenceSession(str(dec),sess_options=self.opts,providers=["CPUExecutionProvider"])
 def format(self,msgs):
  if self.family=="qwen":
   out="<|im_start|>system\n"+msgs[0]["content"]+"<|im_end|>\n"
   for m in msgs[1:]: out+=f"<|im_start|>{'assistant' if m['role']=='assistant' else 'user'}\n{m['content']}<|im_end|>\n"
   return out+"<|im_start|>assistant\n<think>\n\n</think>\n\n"
  if self.family=="gemma":
   out="<bos><|turn>system\n"+msgs[0]["content"]+"<turn|>\n"
   for m in msgs[1:]: out+=f"<|turn>{'model' if m['role']=='assistant' else 'user'}\n{m['content']}<turn|>\n"
   return out+"<|turn>model\n"
  out="<s>[SYSTEM_PROMPT]"+msgs[0]["content"]+"[/SYSTEM_PROMPT]"
  for m in msgs[1:]: out+=("[INST]"+m["content"]+"[/INST]" if m["role"]=="user" else m["content"]+"</s>")
  return out
 def score(self,msgs):
  import numpy as np
  text=self.format(msgs); ids=self.tok.encode(text,add_special_tokens=False).ids; x=np.asarray([ids],dtype=np.int64); b,s=x.shape
  emb_inputs=self.embed.get_inputs(); emb_input=emb_inputs[0]
  emb_outputs=self.embed.get_outputs()
  if emb_input.name!="input_ids": raise RuntimeError(f"unexpected embedding input {emb_input.name}")
  embedded=self.embed.run(None,{emb_input.name:x})
  feed={}; embed_idx=0
  for inp in self.decoder.get_inputs():
   if inp.name=="inputs_embeds": feed[inp.name]=embedded[embed_idx]; embed_idx+=1
   elif inp.name=="per_layer_inputs": feed[inp.name]=embedded[embed_idx]; embed_idx+=1
   elif inp.name=="attention_mask": feed[inp.name]=np.ones(_metadata_shape(inp.shape,b,s),dtype=_metadata_dtype(inp.type,np))
   elif inp.name=="position_ids": feed[inp.name]=_position_ids(inp.shape,b,s,np)
   elif inp.name=="num_logits_to_keep": feed[inp.name]=np.asarray(1,dtype=_metadata_dtype(inp.type,np))
   elif inp.name.startswith("past_"):
    dims=_metadata_shape(inp.shape,b,s,past=0)
    feed[inp.name]=np.zeros(dims,dtype=_metadata_dtype(inp.type,np))
   else: raise RuntimeError(f"unsupported decoder input {inp.name}")
  logits=self.decoder.run(["logits"],feed)[0]
  res=analyze(logits[0,-1,:],self.yes,self.no,lambda i:self.tok.decode([i],skip_special_tokens=False)); res["n_prompt_tokens"]=s; return res

class SmolLM3Adapter(BaseAdapter):
 def __init__(self,name):
  super().__init__(name); ort=load_onnxruntime(); from tokenizers import Tokenizer
  self.ort=ort; self.tok=Tokenizer.from_file(str(self.base/"tokenizer.json")); self.yes,self.no=answer_ids(self.tok)
  graphs=sorted((self.base/"onnx").glob("model*.onnx"))
  if len(graphs)!=1: raise RuntimeError(f"expected one SmolLM3 ONNX model, found {len(graphs)}")
  opts=_session_options(ort)
  if _EXECUTION_PROVIDER=="webgpu":
   opts.add_provider_for_devices(_WEBGPU_DEVICES,{"adapterIndex":"0"})
   self.session=ort.InferenceSession(str(graphs[0]),sess_options=opts)
  else: self.session=ort.InferenceSession(str(graphs[0]),sess_options=opts,providers=["CPUExecutionProvider"])
 def format(self,msgs):
  # The model template's /system_override removes its default metadata/instructions;
  # /no_think selects the template's empty thinking block for assistant messages.
  custom=msgs[0]["content"]+" /no_think /system_override"
  out="<|im_start|>system\n"+custom.replace("/no_think","").replace("/system_override","").rstrip()+"<|im_end|>\n"
  for message in msgs[1:]:
   content=message["content"]
   if message["role"]=="user": out+="<|im_start|>user\n"+content+"<|im_end|>\n"
   else: out+="<|im_start|>assistant\n<think>\n\n</think>\n"+content.lstrip("\n")+"<|im_end|>\n"
  return out+"<|im_start|>assistant\n<think>\n\n</think>\n"
 def score(self,msgs):
  import numpy as np
  text=self.format(msgs); ids=self.tok.encode(text,add_special_tokens=False).ids; x=np.asarray([ids],dtype=np.int64); b,s=x.shape; feed={}
  for inp in self.session.get_inputs():
   if inp.name=="input_ids": feed[inp.name]=x
   elif inp.name=="attention_mask": feed[inp.name]=np.ones(_metadata_shape(inp.shape,b,s),dtype=_metadata_dtype(inp.type,np))
   elif inp.name=="position_ids": feed[inp.name]=_position_ids(inp.shape,b,s,np)
   elif inp.name.startswith("past_key_values."):
    feed[inp.name]=np.zeros(_metadata_shape(inp.shape,b,s,past=0),dtype=_metadata_dtype(inp.type,np))
   else: raise RuntimeError(f"unsupported SmolLM3 input {inp.name}")
  logits=self.session.run(["logits"],feed)[0]
  res=analyze(logits[0,-1,:],self.yes,self.no,lambda i:self.tok.decode([i],skip_special_tokens=False)); res["n_prompt_tokens"]=s; return res

class GenAIAdapter(BaseAdapter):
 def __init__(self,name):
  super().__init__(name); load_onnxruntime(); import onnxruntime_genai as og; from tokenizers import Tokenizer
  self.og=og; self.tokdir=self.base/("cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4" if name=="phi4mini" else "")
  cfg=og.Config(str(self.tokdir)); cfg.clear_providers(); cfg.append_provider("CPUExecutionProvider"); self.model_obj=og.Model(cfg); self.tokenizer=og.Tokenizer(self.model_obj)
  self.tok=Tokenizer.from_file(str(self.tokdir/"tokenizer.json")); self.yes,self.no=answer_ids(self.tok)
 def score(self,msgs):
  import numpy as np
  text=phi_aion_text(msgs); ids=self.tokenizer.encode(text); n=len(ids); params=self.og.GeneratorParams(self.model_obj); params.set_search_options(max_length=n+1); gen=self.og.Generator(self.model_obj,params); gen.append_tokens(ids); logits=np.asarray(gen.get_logits()).copy().reshape(-1)
  res=analyze(logits,self.yes,self.no,lambda i:self.tok.decode([i],skip_special_tokens=False)); res["n_prompt_tokens"]=n; return res

def make_adapter(name,route=None,ep=None):
 if ep is not None: configure_execution_provider(ep)
 model=ARM_MODEL.get(name,name)
 route=route or ("onnxruntime" if name=="phi4mini-ort" else DEFAULT_ROUTE[model])
 if route not in ("onnxruntime","genai"): raise ValueError(f"unsupported route {route}")
 if model in ("phi4mini","aion-2.3b"):
  if route=="genai": return GenAIAdapter(model)
  return PlainTextAdapter(model,model=="phi4mini")
 if route!="onnxruntime": raise ValueError(f"unsupported route {route} for {name}")
 if model=="smollm3-3b": return SmolLM3Adapter(model)
 return SplitGraphAdapter(model)
